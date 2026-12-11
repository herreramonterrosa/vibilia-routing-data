#!/usr/bin/env python3
"""Archive one completed catalog cohort byte for byte; default is a metadata-only plan.

The archive holds the cohort directory (report, audit, runs, and the copies of the
origin reports and audits its recovered runs cite), the workspace pointers, any named
run log, and the comparison publication generated from the cohort. The manifest is
compatible with tools/restore-benchmark-workspace.py. Run --write only after the
measurement, its audit and the viewer export are complete.
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile


CATALOG = Path("benchmarks/catalog-comparison")
PUBLICATION = Path("comparisons/catalog.json")
COHORT = re.compile(r"catalog-\d{4}-\d{2}-\d{2}-[a-z0-9-]+-[0-9a-f]{16}")
MAX_COMPRESSED = 25 * 1024 * 1024
TARGET_RAW = 32 * 1024 * 1024


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha_stream(stream):
    result = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        result.update(block)
    return result.hexdigest()


def digest(path):
    with path.open("rb") as stream:
        return sha_stream(stream)


def require_completed(root, cohort):
    """The cohort is the finished, audited latest one."""
    execution = load(root / CATALOG / "execution.json")
    assert execution.get("state") == "complete" and execution.get("finishedAt"), "Benchmark is not complete"
    assert not (root / CATALOG / "execution.lock").exists(), "Benchmark execution lock is still present"
    latest = load(root / CATALOG / "latest.json")
    assert latest["directory"] == (CATALOG / cohort).as_posix(), "The cohort is not the latest one"
    report_path, audit_path = root / latest["reportPath"], root / latest["auditPath"]
    assert report_path.parent == audit_path.parent == root / CATALOG / cohort, "Latest report or audit is outside the cohort"
    report = load(report_path)
    assert report["scheduling"]["activeRun"] is None, "The cohort still has an active execution"
    audit = load(audit_path)
    assert audit.get("valid") is True and not audit.get("issues"), "The cohort audit is not valid"
    assert audit["reportSha256"] == digest(report_path), "The audit belongs to a different report"
    return report_path, audit_path, report


def summarize(report):
    fresh = [run for run in report["runs"] if not run.get("origin")]
    origins = sorted({run["origin"]["reportSha256"] for run in report["runs"] if run.get("origin")})
    return {
        "label": report["label"],
        "cohortId": report["cohortId"],
        "runs": len(report["runs"]),
        "recovered": len(report["runs"]) - len(fresh),
        "originReports": origins,
        "measured": [
            {key: run.get(key) for key in ("exampleId", "method", "budgetSeconds", "outcome", "cost", "measuredAt")}
            for run in fresh
        ],
    }


def verify_application(app_root, report):
    """The report's hashed sources match a clean application checkout; returns its commit."""
    app = app_root.resolve()
    differ = [name for name, sha in report["sha256"].items() if not (app / name).is_file() or digest(app / name) != sha]
    assert not differ, f"Application sources differ from the report: {differ[:5]}"
    status = subprocess.check_output(["git", "status", "--porcelain", "--", *report["sha256"]], cwd=app, text=True)
    assert not status.strip(), "Application sources have uncommitted changes"
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=app, text=True).strip()
    return {"commit": commit, "verifiedSources": len(report["sha256"])}


def selected_files(root, cohort, extras):
    folder = root / CATALOG / cohort
    assert folder.is_dir() and not folder.is_symlink(), folder
    paths = set()
    for path in folder.rglob("*"):
        assert not path.is_symlink(), f"Symlinks are not archival evidence: {path}"
        if path.is_file():
            paths.add(path)
    for relative in (CATALOG / "latest.json", CATALOG / "execution.json", *extras):
        path = root / relative
        assert path.is_file(), f"Required provenance is missing: {relative}"
        paths.add(path)
    for path in paths:
        assert path.resolve().is_relative_to(root) and stat.S_ISREG(path.lstat().st_mode), path
    return sorted(paths)


def stamp(root, paths):
    return {path.relative_to(root).as_posix(): (path.stat().st_size, path.stat().st_mtime_ns) for path in paths}


def verify_archives(folder, manifest):
    expected = {row["path"]: row for row in manifest["files"]}
    seen = set()
    for archive in manifest["archives"]:
        path = folder / archive["path"]
        assert path.stat().st_size <= MAX_COMPRESSED and digest(path) == archive["sha256"], path
        with tarfile.open(path, "r:gz") as source:
            for member in source:
                assert member.isfile() and member.name in expected and member.name not in seen, member.name
                row = expected[member.name]
                assert member.size == row["bytes"], member.name
                with source.extractfile(member) as stream:
                    assert sha_stream(stream) == row["sha256"], member.name
                seen.add(member.name)
    assert seen == set(expected), "Incomplete archive"


def preserve_publication(root, staging, cohort_id):
    """Compress the comparison publication generated from the cohort, verifying the round trip."""
    source = root / PUBLICATION
    assert source.is_file() and not source.is_symlink(), f"Publication is missing: {PUBLICATION}"
    assert cohort_id in source.read_text(encoding="utf-8"), "The publication was not generated from this cohort"
    original_sha = digest(source)
    target = staging / f"catalog-comparison.{original_sha}.json.gz"
    with source.open("rb") as stream, target.open("wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as output:
            shutil.copyfileobj(stream, output, 1024 * 1024)
    with gzip.open(target, "rb") as stream:
        assert sha_stream(stream) == original_sha, "Publication round trip changed its bytes"
    assert target.stat().st_size <= MAX_COMPRESSED, "Compressed publication exceeds 25 MiB"
    index = {
        "kind": "catalog-comparison-publication",
        "sourcePath": PUBLICATION.as_posix(),
        "originalBytes": source.stat().st_size,
        "originalSha256": original_sha,
        "archive": target.name,
        "archiveBytes": target.stat().st_size,
        "archiveSha256": digest(target),
    }
    (staging / "comparison-publication.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    return index


def write_archive(root, destination, cohort, extras, application):
    assert not destination.exists(), f"Refusing to replace archive: {destination}"
    paths = selected_files(root, cohort, extras)
    initial_stamp = stamp(root, paths + [root / PUBLICATION])
    report_path, audit_path, report = require_completed(root, cohort)
    summary = summarize(report)
    rows = [{"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": digest(path)} for path in paths]
    by_path = {row["path"]: row for row in rows}
    for origin in summary["originReports"]:
        copy = (CATALOG / cohort / "origins" / origin / "report.json").as_posix()
        assert by_path.get(copy, {}).get("sha256") == origin, f"Origin report copy is missing or changed: {copy}"
    manifest = {
        "schemaVersion": 1,
        "kind": "catalog-cohort",
        "description": "One completed catalog cohort byte for byte (report, audit, runs and its copies of the origin reports and audits that recovered runs cite), the workspace pointers and the run log. The comparison publication is indexed separately. Current SPA exports and unrelated raw workspaces are excluded.",
        "archivedAt": datetime.now(timezone.utc).isoformat(),
        "sourceCommit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "application": application,
        "cohortDirectory": (CATALOG / cohort).as_posix(),
        "reportPath": report_path.relative_to(root).as_posix(),
        "reportSha256": by_path[report_path.relative_to(root).as_posix()]["sha256"],
        "auditSha256": by_path[audit_path.relative_to(root).as_posix()]["sha256"],
        "summary": summary,
        "maxCompressedPartBytes": MAX_COMPRESSED,
        "archives": [],
        "files": rows,
    }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".catalog-cohort-", dir=destination.parent) as temporary:
        staging = Path(temporary) / "archive"
        staging.mkdir()

        def pack(chunk):
            candidate = staging / "candidate.tar.gz"
            with tarfile.open(candidate, "w:gz", compresslevel=6) as output:
                for row in chunk:
                    output.add(root / row["path"], arcname=row["path"], recursive=False)
            if candidate.stat().st_size > MAX_COMPRESSED:
                candidate.unlink()
                assert len(chunk) > 1, f"A single compressed file exceeds 25 MiB: {chunk[0]['path']}"
                midpoint = len(chunk) // 2
                pack(chunk[:midpoint])
                pack(chunk[midpoint:])
                return
            target = staging / f"part-{len(manifest['archives']) + 1:03}.tar.gz"
            candidate.rename(target)
            manifest["archives"].append({"path": target.name, "bytes": target.stat().st_size, "sha256": digest(target)})
            print(f"Archived part {len(manifest['archives'])}", flush=True)

        chunk, size = [], 0
        for row in rows:
            if chunk and size + row["bytes"] > TARGET_RAW:
                pack(chunk)
                chunk, size = [], 0
            chunk.append(row)
            size += row["bytes"]
        if chunk:
            pack(chunk)
        manifest.update(
            fileCount=len(rows),
            originalBytes=sum(row["bytes"] for row in rows),
            compressedBytes=sum(row["bytes"] for row in manifest["archives"]),
        )
        verify_archives(staging, manifest)
        publication = preserve_publication(root, staging, summary["cohortId"])
        require_completed(root, cohort)
        assert stamp(root, selected_files(root, cohort, extras) + [root / PUBLICATION]) == initial_stamp, "Source evidence changed while archiving"
        (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        staging.rename(destination)
    result = {key: manifest[key] for key in ("fileCount", "originalBytes", "compressedBytes")}
    return {**result, "parts": len(manifest["archives"]), "publication": publication, "summary": summary}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--cohort", required=True, help="Cohort directory name under benchmarks/catalog-comparison")
    parser.add_argument("--archive", type=Path, required=True, help="Destination under history/benchmark-workspace")
    parser.add_argument("--include", type=Path, action="append", default=[], help="Another catalog workspace file, such as the run's console log")
    parser.add_argument("--app-root", type=Path, help="Application checkout whose sources the report hashed")
    parser.add_argument("--write", action="store_true", help="Hash, compress and independently verify")
    args = parser.parse_args()
    root = args.root.resolve()
    assert COHORT.fullmatch(args.cohort), f"Not a catalog cohort directory name: {args.cohort}"
    history = root / "history/benchmark-workspace"
    destination = (root / args.archive).resolve()
    assert destination.is_relative_to(history) and destination != history, "Archive must be in this data repository's benchmark history"
    extras = []
    for include in args.include:
        path = (root / include).resolve()
        assert path.is_relative_to(root / CATALOG) and path.is_file(), f"Include a file inside the catalog workspace: {include}"
        extras.append(path.relative_to(root))
    _, _, report = require_completed(root, args.cohort)
    application = verify_application(args.app_root, report) if args.app_root else None
    if args.write:
        result = write_archive(root, destination, args.cohort, extras, application)
    else:
        paths = selected_files(root, args.cohort, extras)
        result = {
            "mode": "plan-only-no-hashes-no-compression",
            "archive": str(destination),
            "fileCount": len(paths),
            "originalBytes": sum(path.stat().st_size for path in paths),
            "outsideCohort": [path.relative_to(root).as_posix() for path in paths if not path.is_relative_to(root / CATALOG / args.cohort)],
            "application": application,
            "summary": summarize(report),
        }
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
