"""Tests for the versions set by the workflows: Edge from changelog fragments, the stable release."""

from importlib import util
from pathlib import Path
import subprocess
from types import ModuleType

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "version.py"


def _load() -> ModuleType:
    spec = util.spec_from_file_location("version_tool", TOOL)
    assert spec is not None and spec.loader is not None
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


version = _load()

CHANGELOG = """# Changelog

## 0.80.65

Optimizers verified.

## 0.80.50

The last stable release.
"""


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """The files the versions live in, as in the repository (at 0.80.65, stable 0.80.50)."""
    files = {
        "backend/sunflow/__init__.py": '"""Sunflow backend."""\n\n__version__ = "0.80.65"\nAPI_VERSION = "v1"\n',
        "backend/pyproject.toml": '[project]\nname = "sunflow"\nversion = "0.80.65"\n',
        "sunflow_app_edge/config.yaml": 'name: Sunflow Edge\nversion: "0.80.65"\nslug: sunflow_edge\n',
        "sunflow_app/config.yaml": 'name: Sunflow\nversion: "0.80.50"\nslug: sunflow\n',
        "custom_components/sunflow_ems/manifest.json": '{\n  "domain": "sunflow_ems",\n  "version": "0.80.65"\n}\n',
        "sunflow_app/CHANGELOG.md": CHANGELOG,
    }
    for path, text in files.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_text(text)
    (tmp_path / "changelog.d").mkdir()
    return tmp_path


def _fragment(repo: Path, name: str, text: str) -> None:
    (repo / "changelog.d" / name).write_text(text + "\n")


def _versions(repo: Path) -> set[str]:
    return {version.read_version(repo, path, pattern) for path, pattern in version.VERSION_FILES}


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        pytest.param(["snow.feature.md"], "0.80.66", id="feature"),
        pytest.param(["lookup.fix.md"], "0.80.66", id="fix"),
        pytest.param(["snow.feature.md", "lookup.fix.md", "manual.docs.md"], "0.80.66", id="several-one-version"),
        pytest.param(["config.breaking.md"], "0.80.66", id="breaking"),
        pytest.param(["manual.docs.md"], None, id="docs-wait"),
        pytest.param([], None, id="nothing"),
    ],
)
def test_edge_raises_only_the_patch(repo: Path, names: list[str], expected: str | None) -> None:
    """Every kind of change but docs makes the next patch version; the minor waits for a stable release."""
    for name in names:
        _fragment(repo, name, f"Text of {name}.")

    assert version.edge(repo) == expected
    assert _versions(repo) == {expected or "0.80.65"}
    # Docs alone stay for the next version
    assert len(list((repo / "changelog.d").glob("*.md"))) == (0 if expected else len(names))


def test_edge_section_groups_by_kind(repo: Path) -> None:
    """The fragments go under their heading in a fixed order, the older sections stay below."""
    _fragment(repo, "b.fix.md", "Fixed the lookup.")
    _fragment(repo, "a.feature.md", "Snow is planned with.")
    _fragment(repo, "c.docs.md", "Explained the review.")

    version.edge(repo)

    assert (repo / "sunflow_app/CHANGELOG.md").read_text() == (
        "# Changelog\n\n## 0.80.66\n\n### New\n\nSnow is planned with.\n\n### Fixed\n\nFixed the lookup.\n\n"
        "### Documentation\n\nExplained the review.\n\n" + CHANGELOG.removeprefix("# Changelog\n\n")
    )


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("snow.md", id="no-kind"),
        pytest.param("snow.feat.md", id="unknown-kind"),
        pytest.param("Snow Plan.feature.md", id="spaces"),
    ],
)
def test_wrongly_named_fragment_stops(repo: Path, name: str) -> None:
    """A fragment the workflow cannot sort is an error, not silently left out."""
    _fragment(repo, name, "Text.")

    with pytest.raises(version.VersionError):
        version.edge(repo)


def _highlights(repo: Path) -> None:
    (repo / "changelog.d" / "release-highlights.md").write_text("- Snow on the modules is planned with\n")


def test_release_after_features_is_the_next_minor(repo: Path) -> None:
    """A feature since the last stable release: the next minor, highlights on top, offered to the stable App."""
    _fragment(repo, "snow.feature.md", "Snow is planned with.")
    version.edge(repo)
    _highlights(repo)

    assert version.release(repo) == "0.81.0"
    assert _versions(repo) == {"0.81.0"}
    assert version.stable_version(repo) == "0.81.0"
    assert not (repo / "changelog.d" / "release-highlights.md").exists()
    assert version.message(repo, "0.81.0") == "Sunflow 0.81.0\n\n- Snow on the modules is planned with\n"


def test_release_of_fixes_keeps_the_edge_version(repo: Path) -> None:
    """Only fixes since the last stable release (whose section has headings): the Edge version becomes stable."""
    _fragment(repo, "snow.feature.md", "Snow is planned with.")
    version.edge(repo)
    _highlights(repo)
    version.release(repo)
    _fragment(repo, "lookup.fix.md", "Fixed the lookup.")
    version.edge(repo)
    (repo / "changelog.d" / "release-highlights.md").write_text("- Faster planning\n")

    assert version.release(repo) == "0.81.1"
    assert version.stable_version(repo) == "0.81.1"
    assert version.message(repo, "0.81.1") == "Sunflow 0.81.1\n\n- Faster planning\n"
    assert version.notes(repo, "0.81.1", "0.81.0") == (
        "## Highlights since 0.81.0\n\n- Faster planning\n\n"
        "## 0.81.1\n\n### Fixed\n\nFixed the lookup.\n"
    )


def test_notes_of_a_minor_release_name_the_highlights_once(repo: Path) -> None:
    """The section of a minor release holds only the highlights, which stand on top of the notes."""
    _highlights(repo)
    version.release(repo)

    notes = version.notes(repo, "0.81.0", "0.80.50")

    assert notes.startswith("## Highlights since 0.80.50\n\n- Snow on the modules is planned with\n\n## 0.80.65\n")
    assert notes.count("- Snow on the modules is planned with") == 1


def test_sections_from_before_the_fragments_count_as_features(repo: Path) -> None:
    """0.80.51 to 0.80.65 were written without kinds: the first stable release after them is a minor one."""
    _highlights(repo)

    assert version.release(repo) == "0.81.0"


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        pytest.param("no-highlights", "highlights", id="no-highlights"),
        pytest.param("waiting-fix", "Edge", id="change-waits-for-edge"),
        pytest.param("nothing-new", "nothing changed", id="nothing-new"),
    ],
)
def test_release_refuses(repo: Path, setup: str, reason: str) -> None:
    """A release needs highlights, every change in an Edge version and something new."""
    steps = {
        "no-highlights": lambda: None,
        "waiting-fix": lambda: (_highlights(repo), _fragment(repo, "lookup.fix.md", "Fixed.")),
        "nothing-new": lambda: (
            _highlights(repo),
            version.write_version(repo, version.STABLE_CONFIG, version.STABLE_PATTERN, "0.80.65"),
        ),
    }
    steps[setup]()

    with pytest.raises(version.VersionError, match=reason):
        version.release(repo)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def branch(repo: Path) -> Path:
    """The repository committed on main, with a branch checked out for a pull request."""
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(repo, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "base")
    _git(repo, "checkout", "-q", "-b", "change")
    return repo


def _commit(branch: Path, change: dict[str, str]) -> None:
    for path, text in change.items():
        (branch / path).write_text(text)
    _git(branch, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(branch, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "change")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"changelog.d/snow.feature.md": "Snow.", "README.md": "Text."}, id="code-and-fragment"),
        pytest.param(
            {
                "changelog.d/categories.fix.md": "Categories.",
                "custom_components/sunflow_ems/manifest.json": '{\n  "domain": "sunflow_ems",\n  "categories": ["energy"],\n  "version": "0.80.65"\n}\n',
            },
            id="other-key-of-a-version-file",
        ),
    ],
)
def test_pull_request_with_a_fragment_passes(branch: Path, change: dict[str, str]) -> None:
    """A change with its fragment and no version edit is fine, also in a file that holds a version."""
    _commit(branch, change)

    version.check_pr(branch, "main")


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        pytest.param({"README.md": "Text."}, "fragment", id="no-fragment"),
        pytest.param({"changelog.d/snow.md": "Snow."}, "kind", id="fragment-without-kind"),
        pytest.param(
            {"changelog.d/snow.feature.md": "Snow.", "backend/pyproject.toml": 'version = "0.81.0"\n'}, "by hand", id="version-edited"
        ),
        pytest.param(
            {"changelog.d/snow.feature.md": "Snow.", "sunflow_app/config.yaml": 'version: "0.81.0"\n'}, "by hand", id="stable-edited"
        ),
    ],
)
def test_pull_request_refused(branch: Path, change: dict[str, str], reason: str) -> None:
    """Pull requests bring a valid fragment and leave the versions to the workflows."""
    _commit(branch, change)

    with pytest.raises(version.VersionError, match=reason):
        version.check_pr(branch, "main")
