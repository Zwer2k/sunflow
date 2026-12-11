"""The catalogs stay sorted, and conflicts in them are settled entry by entry."""

from importlib import util
from pathlib import Path
from types import ModuleType

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "locales.py"


@pytest.fixture(name="locales")
def _locales() -> ModuleType:
    spec = util.spec_from_file_location("locales_tool", TOOL)
    assert spec is not None and spec.loader is not None
    module = util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_catalogs_are_sorted(locales: ModuleType) -> None:
    """Sorted catalogs keep branches from adding at the same place: run python3 tools/locales.py."""
    assert locales.unsorted() == []


def test_render_sorts_one_entry_per_line(locales: ModuleType) -> None:
    """Upper and lower case together, the header kept, every entry on a line of its own."""
    path = Path("app.js")
    text = '// Header\nexport default {\n  "b": "B",\n  "Ä": "Ae",\n  "a":\n    "A",\n};\n'

    assert locales.render(path, *locales.parse(path, text)) == '// Header\nexport default {\n  "a": "A",\n  "b": "B",\n  "Ä": "Ae",\n};\n'


@pytest.mark.parametrize(
    ("ours", "theirs", "merged", "conflicts"),
    [
        pytest.param({"x": "X", "a": "A"}, {"x": "X", "b": "B"}, {"x": "X", "a": "A", "b": "B"}, [], id="both-add"),
        pytest.param({"x": "X2"}, {"x": "X"}, {"x": "X2"}, [], id="ours-changed"),
        pytest.param({"x": "X"}, {"x": "X3"}, {"x": "X3"}, [], id="theirs-changed"),
        pytest.param({}, {"x": "X"}, {}, [], id="ours-removed"),
        pytest.param({"x": "X2"}, {"x": "X3"}, {"x": "X2"}, ["x"], id="both-changed"),
    ],
)
def test_merge_per_entry(
    locales: ModuleType, ours: dict[str, str], theirs: dict[str, str], merged: dict[str, str], conflicts: list[str]
) -> None:
    """What one side changed wins; a key both changed differently is reported."""
    assert locales.merge({"x": "X"}, ours, theirs) == (merged, conflicts)
