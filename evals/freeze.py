"""Owner-invoked task/grader/seed integrity manifest tooling for after GATE-3."""

import argparse
import hashlib
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_MANIFEST = ROOT / "FROZEN.sha256"


def collect_hashes(root: str | Path = ROOT) -> dict[str, str]:
    """Hash every task YAML, the grader implementation, and the seed database."""
    base = Path(root)
    paths = sorted((base / "tasks").rglob("*.yaml"))
    paths.extend((base / "graders.py", base / "fixtures" / "seed.sqlite"))
    result: dict[str, str] = {}
    for path in paths:
        if not path.is_file():
            raise FileNotFoundError(path)
        relative = path.relative_to(base).as_posix()
        payload = (
            _canonical_sql_dump(path)
            if relative == "fixtures/seed.sqlite"
            else path.read_bytes().replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        )
        result[relative] = hashlib.sha256(payload).hexdigest()
    return result


def _canonical_sql_dump(path: Path) -> bytes:
    """Hash logical SQLite content, independent of page layout and row order."""
    with sqlite3.connect(f"file:{path.resolve().as_posix()}?mode=ro", uri=True) as db:
        dump = sorted(db.iterdump())
    return ("\n".join(dump) + "\n").encode("utf-8")


def write_manifest(
    root: str | Path = ROOT, manifest: str | Path = DEFAULT_MANIFEST
) -> Path:
    """Write hashes on explicit owner invocation; M7 does not call this."""
    destination = Path(manifest)
    content = "".join(
        f"{digest}  {path}\n" for path, digest in sorted(collect_hashes(root).items())
    )
    destination.write_text(content, encoding="utf-8", newline="\n")
    return destination


def verify_manifest(
    root: str | Path = ROOT, manifest: str | Path = DEFAULT_MANIFEST
) -> bool:
    """Compare the current source hashes with a manifest created after approval."""
    path = Path(manifest)
    expected = path.read_text(encoding="utf-8")
    actual = "".join(
        f"{digest}  {name}\n" for name, digest in sorted(collect_hashes(root).items())
    )
    if actual != expected:
        raise ValueError("frozen eval artifacts have changed")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="write/update the owner-approved hash manifest",
    )
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    args = parser.parse_args(argv)
    if args.write:
        destination = write_manifest(manifest=args.manifest)
        print(f"Wrote eval integrity hashes to {destination}")
    else:
        verify_manifest(manifest=args.manifest)
        print(f"Verified eval integrity hashes in {args.manifest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
