"""Versions of Sunflow, set only by the workflows through pull requests: main is changed by pull requests only.

Every change brings a changelog fragment instead of a version: changelog.d/<name>.<kind>.md with
kind feature, fix, breaking or docs. Nobody edits a version by hand, so branches never conflict on it.

  edge      (after every merge, for the pull request "Edge X.Y.Z") collects the fragments into a
            section of the changelog and raises the patch version; docs alone raise nothing and wait.
  release   (workflow "Release", for the pull request "Sunflow X.Y.Z") makes the stable version: the
            next minor if a feature or breaking change came since the last stable release, else the
            current Edge version. Its highlights (changelog.d/release-highlights.md) go into the
            version's section; the stable App's version is set, so merging offers the update.
  message   the annotated tag's message of a version: "Sunflow X.Y.Z", a blank line, the highlights.
  notes     the GitHub release notes: highlights since the previous release, then the sections.
  check-pr  (pull requests) refuses version edits and wants at least one valid fragment.

Standard library only: the workflows run it with the runner's python3.
"""

import argparse
from dataclasses import dataclass
import json
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
FRAGMENTS = "changelog.d"
HIGHLIGHTS = "release-highlights.md"
CHANGELOG = "sunflow_app/CHANGELOG.md"
STABLE_CONFIG = "sunflow_app/config.yaml"
# Headings in the order they appear in a version's section
KINDS = {"breaking": "Breaking", "feature": "New", "fix": "Fixed", "docs": "Documentation"}
HIGHLIGHTS_HEADING = "Highlights"
# Kinds that make a new Edge version (docs wait for the next one)
RELEASING = ("breaking", "feature", "fix")
# Kinds that make the next stable release a minor one
MINOR = ("breaking", "feature")
FRAGMENT_NAME = re.compile(r"^[a-z0-9][a-z0-9-]*\.(" + "|".join(KINDS) + r")\.md$")
# The version in each file the code carries it in: path, pattern with the version as group 2
VERSION_FILES = (
    ("backend/sunflow/__init__.py", r'^(__version__ = ")([^"]+)(")$'),
    ("backend/pyproject.toml", r'^(version = ")([^"]+)(")$'),
    ("sunflow_app_edge/config.yaml", r'^(version: ")([^"]+)(")$'),
    ("custom_components/sunflow_ems/manifest.json", r'^(  "version": ")([^"]+)(",?)$'),
)
STABLE_PATTERN = r'^(version: ")([^"]+)(")$'


class VersionError(Exception):
    """What keeps the step from going on, for the workflow's log."""


@dataclass(frozen=True)
class Fragment:
    """One change: its file, its kind and its text."""

    path: Path
    kind: str
    text: str


def parse(version: str) -> tuple[int, int, int]:
    """X.Y.Z as numbers."""
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    if match is None:
        raise VersionError(f"not a version: {version}")
    return int(match[1]), int(match[2]), int(match[3])


def fragments(repo: Path) -> list[Fragment]:
    """The fragments waiting in changelog.d, by name; a wrongly named or empty one is an error."""
    folder = repo / FRAGMENTS
    found = []
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        if path.name in (HIGHLIGHTS, "README.md"):
            continue
        match = FRAGMENT_NAME.match(path.name)
        if match is None:
            raise VersionError(f"{FRAGMENTS}/{path.name}: name it <name>.<kind>.md with kind {', '.join(KINDS)}")
        text = path.read_text().strip()
        if not text:
            raise VersionError(f"{FRAGMENTS}/{path.name} is empty")
        found.append(Fragment(path=path, kind=match[1], text=text))
    return found


def read_version(repo: Path, path: str, pattern: str) -> str:
    """The version in a file."""
    match = re.search(pattern, (repo / path).read_text(), re.MULTILINE)
    if match is None:
        raise VersionError(f"no version in {path}")
    return match[2]


def write_version(repo: Path, path: str, pattern: str, version: str) -> None:
    """Set the version in a file."""
    file = repo / path
    text, count = re.subn(pattern, lambda m: f"{m[1]}{version}{m[3]}", file.read_text(), count=1, flags=re.MULTILINE)
    if count != 1:
        raise VersionError(f"no version in {path}")
    file.write_text(text)


def current_version(repo: Path) -> str:
    """The version the code carries (the backend's)."""
    return read_version(repo, *VERSION_FILES[0])


def stable_version(repo: Path) -> str:
    """The version the stable App offers."""
    return read_version(repo, STABLE_CONFIG, STABLE_PATTERN)


def set_version(repo: Path, version: str) -> None:
    """Write the version to the backend, its package, the Edge App and the integration."""
    for path, pattern in VERSION_FILES:
        write_version(repo, path, pattern, version)
    # The manifest has to stay valid JSON for HACS
    json.loads((repo / VERSION_FILES[3][0]).read_text())


def section(version: str, found: list[Fragment], intro: str = "") -> str:
    """The changelog section of a version: an optional intro, then the fragments under their kind."""
    parts = [f"## {version}\n"]
    if intro:
        parts.append(f"\n{intro}\n")
    for kind, heading in KINDS.items():
        texts = [fragment.text for fragment in found if fragment.kind == kind]
        if texts:
            parts.append(f"\n### {heading}\n\n" + "\n\n".join(texts) + "\n")
    return "".join(parts) + "\n"


def _changelog(repo: Path) -> tuple[str, list[str]]:
    """The changelog's title and its sections (each starting with its "## " line)."""
    content = (repo / CHANGELOG).read_text()
    head, *chunks = re.split(r"^(?=## )", content, flags=re.MULTILINE)
    if not head.startswith("# Changelog"):
        raise VersionError(f"{CHANGELOG} does not start with '# Changelog'")
    return head, chunks


def _version_of(chunk: str) -> str:
    return chunk.splitlines()[0].removeprefix("## ").strip()


def prepend(repo: Path, text: str) -> None:
    """Put a section on top of the changelog, below its title."""
    head, chunks = _changelog(repo)
    (repo / CHANGELOG).write_text(head + text + "".join(chunks))


def sections_since(repo: Path, stable: str) -> list[str]:
    """The changelog sections above the one of the version stable."""
    found: list[str] = []
    for chunk in _changelog(repo)[1]:
        if _version_of(chunk) == stable:
            return found
        found.append(chunk)
    raise VersionError(f"no section of version {stable} in {CHANGELOG}")


def adds_features(chunk: str) -> bool:
    """Whether a section brings a feature or breaking change.

    Sections from before the fragments have no headings and count as features: which was what is
    not written down.
    """
    headings = [heading.strip() for heading in re.findall(r"^### (.+)$", chunk, re.MULTILINE)]
    if not [heading for heading in headings if heading != HIGHLIGHTS_HEADING]:
        return True
    return any(heading in (KINDS[kind] for kind in MINOR) for heading in headings)


def edge(repo: Path) -> str | None:
    """The next Edge version with the waiting fragments, None if only docs (or nothing) wait."""
    found = fragments(repo)
    if not any(fragment.kind in RELEASING for fragment in found):
        return None
    major, minor, patch = parse(current_version(repo))
    version = f"{major}.{minor}.{patch + 1}"
    set_version(repo, version)
    prepend(repo, section(version, found))
    for fragment in found:
        fragment.path.unlink()
    return version


def release(repo: Path) -> str:
    """Make the stable version with its highlights and offer it to the stable App."""
    highlights_path = repo / FRAGMENTS / HIGHLIGHTS
    highlights = highlights_path.read_text().strip() if highlights_path.is_file() else ""
    if not highlights:
        raise VersionError(f"write the highlights since the last release to {FRAGMENTS}/{HIGHLIGHTS} first")
    if any(fragment.kind in RELEASING for fragment in fragments(repo)):
        raise VersionError("changes wait for their Edge version: merge the pull request \"Edge …\" first")
    since = sections_since(repo, stable_version(repo))
    if not since:
        raise VersionError("nothing changed since the last stable release")
    version = current_version(repo)
    block = f"### {HIGHLIGHTS_HEADING}\n\n{highlights}\n\n"
    if any(adds_features(chunk) for chunk in since):
        major, minor, _ = parse(version)
        version = f"{major}.{minor + 1}.0"
        set_version(repo, version)
        prepend(repo, f"## {version}\n\nStable release with the changes of the Edge versions below.\n\n{block}")
    else:
        # The newest Edge version becomes stable: the highlights go on top of its section
        head, chunks = _changelog(repo)
        title, _, rest = chunks[0].partition("\n")
        chunks[0] = f"{title}\n\n{block}{rest.lstrip(chr(10))}"
        (repo / CHANGELOG).write_text(head + "".join(chunks))
    write_version(repo, STABLE_CONFIG, STABLE_PATTERN, version)
    highlights_path.unlink()
    return version


def _section_of(repo: Path, version: str) -> str:
    for chunk in _changelog(repo)[1]:
        if _version_of(chunk) == version:
            return chunk
    raise VersionError(f"no section of version {version} in {CHANGELOG}")


def highlights_of(repo: Path, version: str) -> str:
    """The highlights written for a stable version."""
    match = re.search(rf"^### {HIGHLIGHTS_HEADING}\n\n(.*?)(?=^### |^## |\Z)", _section_of(repo, version), re.MULTILINE | re.DOTALL)
    if match is None or not match[1].strip():
        raise VersionError(f"no highlights in the section of {version}")
    return match[1].strip()


def message(repo: Path, version: str) -> str:
    """The annotated tag's message: first line, blank line, highlights."""
    return f"Sunflow {version}\n\n{highlights_of(repo, version)}\n"


def notes(repo: Path, version: str, previous: str) -> str:
    """Release notes: the highlights since the previous stable release, then every section since."""
    chunks = _changelog(repo)[1]
    versions = [_version_of(chunk) for chunk in chunks]
    if version not in versions:
        raise VersionError(f"no section of version {version} in {CHANGELOG}")
    start = versions.index(version)
    end = versions.index(previous) if previous in versions[start:] else len(chunks)
    # The highlights stand on top already; a section that held nothing else goes
    own = re.sub(rf"^### {HIGHLIGHTS_HEADING}\n\n.*?(?=^### |^## |\Z)", "", chunks[start], flags=re.MULTILINE | re.DOTALL)
    sections = [own if "\n### " in own else "", *chunks[start + 1 : end]]
    body = "".join(sections).rstrip()
    return f"## Highlights since {previous}\n\n{highlights_of(repo, version)}\n\n{body}\n"


def _version_at(repo: Path, ref: str, path: str, pattern: str) -> str | None:
    """The version in a file as it was at a commit; None if the file was not there."""
    shown = subprocess.run(["git", "show", f"{ref}:{path}"], cwd=repo, capture_output=True, text=True, check=False)
    match = re.search(pattern, shown.stdout, re.MULTILINE) if shown.returncode == 0 else None
    return match[2] if match else None


def check_pr(repo: Path, base: str) -> None:
    """A pull request leaves the versions alone and brings at least one valid fragment."""
    changed = subprocess.run(
        ["git", "diff", "--name-status", f"{base}...HEAD"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    paths = {line.split("\t")[-1]: line.split("\t")[0] for line in changed if line}
    fork = subprocess.run(["git", "merge-base", base, "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
    # Other lines of these files (a manifest key, a comment) may change, the version may not
    edited = sorted(
        path
        for path, pattern in [*VERSION_FILES, (STABLE_CONFIG, STABLE_PATTERN)]
        if path in paths and _version_at(repo, fork, path, pattern) != read_version(repo, path, pattern)
    )
    if edited:
        raise VersionError(f"versions are set by the workflows, not by hand: {', '.join(edited)}")
    fragments(repo)
    added = [
        path for path, status in paths.items()
        if status.startswith("A") and path.startswith(f"{FRAGMENTS}/") and FRAGMENT_NAME.match(Path(path).name)
    ]
    if not added:
        raise VersionError(
            f"add a changelog fragment {FRAGMENTS}/<name>.<kind>.md (kind {', '.join(KINDS)}), "
            "or label the pull request 'no changelog'"
        )


def main() -> None:
    """Command line for the workflows."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("edge")
    commands.add_parser("release")
    commands.add_parser("current")
    message_parser = commands.add_parser("message")
    message_parser.add_argument("version")
    notes_parser = commands.add_parser("notes")
    notes_parser.add_argument("version")
    notes_parser.add_argument("previous")
    check_parser = commands.add_parser("check-pr")
    check_parser.add_argument("--base", required=True, help="the branch the pull request goes to, e.g. origin/main")
    args = parser.parse_args()
    try:
        match args.command:
            case "edge":
                sys.stdout.write((edge(REPO) or "") + "\n")
            case "release":
                sys.stdout.write(release(REPO) + "\n")
            case "current":
                sys.stdout.write(current_version(REPO) + "\n")
            case "message":
                sys.stdout.write(message(REPO, args.version))
            case "notes":
                sys.stdout.write(notes(REPO, args.version, args.previous))
            case "check-pr":
                check_pr(REPO, args.base)
    except VersionError as err:
        sys.stderr.write(f"::error::{err}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
