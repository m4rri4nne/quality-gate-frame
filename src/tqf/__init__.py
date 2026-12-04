"""TQF - Test Quality Framework: analyzes the quality of the tests themselves."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("tqf")
except PackageNotFoundError:  # pragma: no cover - running from a source tree
    __version__ = "0.0.0"

__all__ = ["__version__"]
