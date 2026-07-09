# File Converter App

File Converter App is a local-first file conversion tool with both web and Windows desktop modes.

It supports image conversion, PDF conversion, previews, deletion, and Windows desktop packaging.

## Features

- Convert between `jpg`, `png`, and `webp`
- Convert images to PDF
- Convert PDF pages to `jpg` or `png` in a zip archive
- Merge multiple images into one PDF
- Preview images, PDFs, and image batches
- Delete uploaded files and related conversion results
- Persist metadata with SQLite
- Automatically clean expired files
- Run as a FastAPI web app or a Windows desktop app

## Supported Conversions

```text
jpg/png/webp -> jpg/png/webp/pdf
pdf          -> jpg/png
multiple images -> pdf
```

PDF-to-image conversion exports a zip file containing one image per page.

## Tech Stack

- FastAPI
- Pillow
- pypdfium2
- SQLite
- pywebview
- PyInstaller
- Inno Setup

## Project Structure

```text
app/
  converters/
  static/
  db.py
  main.py
  paths.py
  previews.py
installer/
scripts/
tests/
desktop.py
file-converter.spec
requirements.txt
```

## Development Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Run Web Mode

```powershell
uvicorn app.main:app --reload
```

Open:

```text
http://127.0.0.1:8000
```

## Run Desktop Mode

```powershell
python desktop.py
```

Desktop mode stores runtime data under:

```text
%LOCALAPPDATA%\FileConverterApp\storage
```

Web development mode stores runtime data under:

```text
storage/
```

## API

```text
POST   /api/files/upload
POST   /api/files/upload-batch
GET    /api/files/{file_id}/preview
DELETE /api/files/{file_id}
POST   /api/conversions
GET    /api/conversions/{task_id}
GET    /api/conversions/{task_id}/download
POST   /api/maintenance/cleanup
```

## Testing

```powershell
python -m pytest
python -m compileall app
python -m py_compile desktop.py
```

## Windows Desktop Build

Build the desktop app:

```powershell
.\scripts\build_desktop.ps1
```

Output:

```text
dist\FileConverter\FileConverter.exe
```

If an existing desktop app is running, close it before rebuilding because Windows locks loaded DLLs.

## Windows Installer Build

Install Inno Setup 6 first, then run:

```powershell
.\scripts\build_installer.ps1
```

Output:

```text
installer\Output
```

## Release Notes

Do not commit generated executables, installers, local databases, uploaded files, logs, or build output.

Publish packaged Windows builds as GitHub Release assets instead.

## Roadmap

- Task history view
- Batch conversion queue
- Faster PDF preview pipeline
- Automatic installer builds
- Code signing
- macOS and Linux desktop packaging
- More document formats

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security

See [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).
