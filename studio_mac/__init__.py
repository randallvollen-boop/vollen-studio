"""Studio Mac - the Mac-local picture studio.

Version only. Nothing here imports the app, the database or a connector, so
that importing the package never touches the disk, the network or the
environment.
"""

__version__ = "0.1.0"

__all__ = ["__version__"]
