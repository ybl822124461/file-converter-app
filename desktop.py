from __future__ import annotations

import os
import re
import socket
import sys
import threading
import time
from pathlib import Path
from urllib.parse import unquote, urljoin
from urllib.request import Request, urlopen

import uvicorn
import webview


APP_NAME = "文件转换器"
APP_ID = "FileConverterApp"
HOST = "127.0.0.1"


class DesktopApi:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url

    def download_file(self, url: str) -> dict:
        download_url = urljoin(self.base_url, url)
        request = Request(download_url, headers={"User-Agent": "FileConverterDesktop"})

        try:
            with urlopen(request, timeout=60) as response:
                content = response.read()
                filename = filename_from_content_disposition(
                    response.headers.get("Content-Disposition")
                )
        except Exception as exc:
            return {"ok": False, "error": f"下载失败：{exc}"}

        filename = filename or "converted-file"
        target_path = unique_download_path(filename)
        try:
            target_path.write_bytes(content)
        except Exception as exc:
            return {"ok": False, "error": f"保存失败：{exc}"}

        return {"ok": True, "path": str(target_path)}


def filename_from_content_disposition(value: str | None) -> str | None:
    if not value:
        return None

    encoded = re.search(r"filename\*=UTF-8''([^;]+)", value, re.IGNORECASE)
    if encoded:
        return unquote(encoded.group(1))

    quoted = re.search(r'filename="([^"]+)"', value, re.IGNORECASE)
    if quoted:
        return quoted.group(1)

    plain = re.search(r"filename=([^;]+)", value, re.IGNORECASE)
    if plain:
        return plain.group(1).strip()

    return None


def downloads_dir() -> Path:
    target = Path.home() / "Downloads"
    target.mkdir(parents=True, exist_ok=True)
    return target


def safe_filename(filename: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", filename).strip()
    return cleaned or "converted-file"


def unique_download_path(filename: str) -> Path:
    target_dir = downloads_dir()
    safe_name = safe_filename(filename)
    candidate = target_dir / safe_name
    if not candidate.exists():
        return candidate

    stem = candidate.stem
    suffix = candidate.suffix
    index = 1
    while True:
        next_candidate = target_dir / f"{stem} ({index}){suffix}"
        if not next_candidate.exists():
            return next_candidate
        index += 1


def user_storage_dir() -> Path:
    configured = os.environ.get("FILE_CONVERTER_STORAGE")
    if configured:
        return Path(configured)

    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / APP_ID / "storage"

    return Path.home() / f".{APP_ID}" / "storage"


def reserve_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return int(sock.getsockname()[1])


def wait_for_server(port: int, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=0.3):
                return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("本地服务启动超时")


def run_server(server: uvicorn.Server) -> None:
    server.run()


def main() -> int:
    storage_dir = user_storage_dir()
    storage_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("FILE_CONVERTER_STORAGE", str(storage_dir))
    os.environ.setdefault("FILE_CONVERTER_DB", str(storage_dir / "app.db"))

    port = reserve_port()
    config = uvicorn.Config(
        "app.main:app",
        host=HOST,
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)
    server_thread = threading.Thread(target=run_server, args=(server,), daemon=True)
    server_thread.start()

    try:
        wait_for_server(port)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        server.should_exit = True
        return 1

    base_url = f"http://{HOST}:{port}"
    api = DesktopApi(base_url)
    window = webview.create_window(
        APP_NAME,
        base_url,
        width=980,
        height=760,
        min_size=(760, 620),
        js_api=api,
    )

    def stop_server() -> None:
        server.should_exit = True

    window.events.closed += stop_server
    webview.start(debug=False)
    server.should_exit = True
    server_thread.join(timeout=5)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
