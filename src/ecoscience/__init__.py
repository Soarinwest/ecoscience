"""EcoScience: method registry and validation core (pre-alpha).

Structural validation only. Nothing in this package establishes that a
method is scientifically valid or has been scientifically reviewed.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("ecoscience")
except PackageNotFoundError:  # running from an uninstalled source tree
    __version__ = "unknown"
