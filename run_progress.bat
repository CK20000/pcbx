@echo off
rem pcbx v2 - the progress dashboard (task C-002; the owner's order of 2026-12-06).
rem Starts the small local server hidden (pythonw: no console stays open) and opens the page in the browser:
rem http://127.0.0.1:8765/ - dark, refreshed every 10 s. A second start finds the server running and only opens the page.
rem The dashboard reads the swarm's files; it never writes them. Its own data: work\BUILDER-C\dashboard.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0tools\dashboard\server.py" --open
