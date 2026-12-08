"""The HTTP API.

Each module owns one group of routes and is mounted by
``studio_mac/app.py`` on its own: there is no package-level export list
here, and nothing imports this package as a whole. A module is imported
by the one that needs it.
"""
