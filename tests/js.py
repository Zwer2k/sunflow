"""Runs the frontend's modules that need no page in node, for tests of what they work out.

node is taken from PATH, or from the variable SUNFLOW_NODE. Without it these tests are skipped, but not in CI: there nobody would notice.
"""

import atexit
import functools
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any

import pytest

REPO = Path(__file__).parents[1]
NODE = os.environ.get("SUNFLOW_NODE") or shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None and not os.environ.get("CI"), reason="needs node in PATH or in SUNFLOW_NODE")

MODULES = {
    "rooms": "frontend/src/lib/site/rooms.js", "openings": "frontend/src/lib/site/openings.js",
    "homography": "frontend/src/lib/site/homography.js", "lengths": "frontend/src/lib/site/lengths.js",
    "stairs": "frontend/src/lib/site/stairs.js", "daylight": "frontend/src/lib/site/daylight.js", "scene": "tests/js/scene.mjs",
    "plans": "tests/js/plans.mjs", "measure": "frontend/src/lib/site/plan-measure.js", "chance": "tests/js/chance.mjs", "palette": "frontend/src/lib/site/palette.js", "wells": "frontend/src/lib/site/wells.js", "attic": "frontend/src/lib/site/attic.js",
    "roomStates": "frontend/src/lib/site/room-states.js", "siteTile": "frontend/src/lib/site-tile.js",
    "story": "frontend/src/lib/plan-story.js",
}


@functools.cache
def _copied() -> Path:
    """The modules in a directory that calls them ES modules: older versions of node take a .js file for CommonJS."""
    folder = Path(tempfile.mkdtemp(prefix="sunflow-js-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    for part in ("frontend/src/lib", "frontend/vendor/three", "tests/js"):
        shutil.copytree(REPO / part, folder / part)
    (folder / "package.json").write_text('{"type": "module"}')
    return folder


def js(code: str, **values: Any) -> Any:
    """What a piece of code returns, awaited where it is a promise. It knows the modules above and the values by their names: js("return rooms.area(ring)", ring=[[0, 0], [2, 0], [0, 2]])."""
    assert NODE, "node is missing"
    folder = _copied()
    imports = "".join(f"import * as {name} from {json.dumps((folder / path).as_uri())};\n" for name, path in MODULES.items())
    script = f"{imports}const {{ {', '.join(values)} }} = {json.dumps(values)};\nconst run = async () => {{\n{code}\n}};\nconsole.log(JSON.stringify((await run()) ?? null));\n"
    done = subprocess.run([NODE, "--input-type=module", "-"], input=script, cwd=folder, capture_output=True, text=True, timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)
