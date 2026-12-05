"""
Pathyderm CLI — entrypoint typer.

Usage:
    pathyderm --help
    pathyderm db upgrade
    pathyderm api start
    pathyderm ingest <path>
"""

from pathyderm.cli.main import app, main

__all__ = ["app", "main"]
