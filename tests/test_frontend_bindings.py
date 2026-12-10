"""Bindings in the frontend's templates that Lit cannot carry out."""

from pathlib import Path
import re

REPO = Path(__file__).resolve().parents[1]
FRONTEND = REPO / "frontend" / "src"
# A public property its component switches on in the constructor
ON_BY_DEFAULT = re.compile(r"^\s+this\.([a-z][A-Za-z]*) = true;$", re.MULTILINE)


def test_no_boolean_attribute_for_a_property_that_is_on_by_default() -> None:
    """`?name=${false}` only removes an attribute; where none was set the property keeps its `true`, so these are bound as `.name`."""
    sources = {path: path.read_text() for path in sorted(FRONTEND.rglob("*.js")) if "locales" not in path.parts}
    names = {name for source in sources.values() for name in ON_BY_DEFAULT.findall(source)}
    # The scene's lines to the info labels are such a property
    assert "leaders" in names
    bound = {f"{path.relative_to(REPO)}: ?{name}" for path, source in sources.items() for name in names if f"?{name}=" in source}
    assert not bound
