# FIXTURE: if this file is ever executed, it leaves a marker next to the package.
# tests/test_registry.py asserts that the marker never appears.
from pathlib import Path

Path(__file__).resolve().parent.parent.joinpath("EXECUTED.marker").write_text("run_me.py executed\n")
