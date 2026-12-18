# FIXTURE: if this package is ever imported, it leaves a marker next to the package.
from pathlib import Path

Path(__file__).resolve().parent.parent.joinpath("EXECUTED.marker").write_text("__init__.py executed\n")
