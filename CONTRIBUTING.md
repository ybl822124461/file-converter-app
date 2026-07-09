# Contributing

Thanks for your interest in improving File Converter App.

## Development Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Run the web app:

```powershell
uvicorn app.main:app --reload
```

Run the desktop app:

```powershell
python desktop.py
```

## Checks

Run these before opening a pull request:

```powershell
python -m pytest
python -m compileall app
python -m py_compile desktop.py
```

## Pull Requests

- Keep changes focused.
- Add or update tests for behavior changes.
- Do not commit generated files, local databases, uploaded files, logs, build output, or packaged executables.
- Update `README.md` when changing user-facing behavior.

## Reporting Bugs

When reporting a bug, include:

- Operating system and Python version
- Whether you used web mode or desktop mode
- Steps to reproduce
- Expected behavior
- Actual behavior
