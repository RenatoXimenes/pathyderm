@echo off
cd /d "%~dp0..\.."
uv run --locked python scripts\commands\run.py
