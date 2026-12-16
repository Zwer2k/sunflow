"""Keep the translation catalogs sorted, one entry per line, so parallel branches rarely collide.

Every branch used to add its texts at the end of the same file, so any two of them conflicted.
Sorted by the German source text, new entries land at different places instead.

    python3 tools/locales.py            sort every catalog in place
    python3 tools/locales.py --check    exit 1 if a catalog is not sorted (the tests do this too)
    python3 tools/locales.py --resolve  after `git merge`: settle conflicts in catalogs entry by entry

--resolve takes base, ours and theirs from the git index and merges them per key: what only one
side changed wins; a key both sides changed differently is reported and left for you.
"""

from collections.abc import Iterator
import json
from pathlib import Path
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
FRONTEND = REPO / "frontend" / "src" / "locales"
BACKEND = REPO / "backend" / "sunflow" / "locales"
OPENING = "export default {"


def catalogs() -> Iterator[Path]:
    """Every catalog file: the frontend's parts (not the index en.js) and the backend's JSON."""
    yield from sorted(FRONTEND.glob("*/*.js"))
    yield from sorted(BACKEND.glob("*.json"))


def order(key: str) -> tuple[str, str]:
    """Alphabetical, upper and lower case together; ties broken by the exact text."""
    return key.casefold(), key


def parse(path: Path, text: str) -> tuple[str, dict[str, str]]:
    """The text before the entries (header comment) and the entries of a catalog."""
    if path.suffix == ".json":
        return "", json.loads(text)
    start, end = text.index(OPENING), text.rindex("}")
    members = text[start + len(OPENING) : end].strip().removesuffix(",")
    return text[:start], json.loads("{" + members + "}")


def render(path: Path, header: str, entries: dict[str, str]) -> str:
    """The catalog sorted, one entry per line."""
    keys = sorted(entries, key=order)
    if path.suffix == ".json":
        lines = [f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(entries[k], ensure_ascii=False)}" for k in keys]
        return "{\n" + ",\n".join(lines) + "\n}\n"
    lines = [f"  {json.dumps(k, ensure_ascii=False)}: {json.dumps(entries[k], ensure_ascii=False)}," for k in keys]
    return header + OPENING + "\n" + "\n".join(lines) + "\n};\n"


def unsorted() -> list[Path]:
    """Catalogs not in their sorted form."""
    result = []
    for path in catalogs():
        text = path.read_text()
        if render(path, *parse(path, text)) != text:
            result.append(path)
    return result


def sort_all() -> None:
    """Write every catalog in its sorted form."""
    for path in catalogs():
        text = path.read_text()
        path.write_text(render(path, *parse(path, text)))


def _stage(path: Path, number: int) -> str | None:
    """A file's version in a stage of the index (1 base, 2 ours, 3 theirs); None if absent."""
    result = subprocess.run(
        ["git", "show", f":{number}:{path.relative_to(REPO).as_posix()}"], cwd=REPO, capture_output=True, text=True, check=False
    )
    return result.stdout if result.returncode == 0 else None


def merge(base: dict[str, str], ours: dict[str, str], theirs: dict[str, str]) -> tuple[dict[str, str], list[str]]:
    """Three-way merge per key; the keys both sides changed differently are returned as conflicts."""
    merged, conflicts = {}, []
    missing = object()
    for key in base.keys() | ours.keys() | theirs.keys():
        b, o, t = base.get(key, missing), ours.get(key, missing), theirs.get(key, missing)
        if o == t or t == b:
            value = o
        elif o == b:
            value = t
        else:
            conflicts.append(key)
            value = o
        if value is not missing:
            merged[key] = value
    return merged, sorted(conflicts, key=order)


def resolve() -> int:
    """Settle merge conflicts in the catalogs from the index; 1 if a key needs a decision."""
    status = 0
    for path in catalogs():
        ours, theirs = _stage(path, 2), _stage(path, 3)
        if ours is None or theirs is None:
            continue
        base = _stage(path, 1)
        header, our_entries = parse(path, ours)
        merged, conflicts = merge(
            parse(path, base)[1] if base is not None else {}, our_entries, parse(path, theirs)[1]
        )
        path.write_text(render(path, header, merged))
        if conflicts:
            status = 1
            print(f"{path.relative_to(REPO)}: changed on both sides, ours kept: {conflicts}")
        else:
            print(f"{path.relative_to(REPO)}: merged, stage it with git add")
    return status


def main(argv: list[str]) -> int:
    """Command line: sort, check or resolve."""
    if argv == ["--check"]:
        if paths := unsorted():
            print("Not sorted (run python3 tools/locales.py):", *(str(p.relative_to(REPO)) for p in paths))
            return 1
        return 0
    if argv == ["--resolve"]:
        return resolve()
    if argv:
        print(__doc__)
        return 2
    sort_all()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
