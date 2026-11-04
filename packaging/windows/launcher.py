from __future__ import annotations

import argparse
import copy
import logging
import os
from pathlib import Path
import shutil
import socket
import sys
import threading
import time
import urllib.request
import webbrowser


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Devtree Platform locally. Press Ctrl+C to stop.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("--port must be between 0 and 65535")

    frozen = getattr(sys, "frozen", False)
    root = Path(sys._MEIPASS) if frozen else Path(__file__).resolve().parents[2]
    if not frozen:
        sys.path.insert(0, str(root / "backend"))
    frontend = root / "frontend" / "dist"
    if not (frontend / "index.html").is_file():
        raise RuntimeError("Frontend build missing. Run npm --prefix frontend run build before packaging.")

    if args.data_dir:
        os.environ["DEVTREE_DATA_DIR"] = str(args.data_dir.resolve())
    elif not os.environ.get("DEVTREE_DATA_DIR", "").strip():
        os.environ["DEVTREE_DATA_DIR"] = str(Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "DevtreePlatform")

    from app.runtime_paths import data_dir

    user_data = data_dir()
    user_data.mkdir(parents=True, exist_ok=True)
    logs = user_data / "logs"
    logs.mkdir(exist_ok=True)
    example = root / "backend" / ".env.example"
    if example.is_file() and not (user_data / ".env.example").exists():
        shutil.copyfile(example, user_data / ".env.example")
    os.environ["DEVTREE_FRONTEND_DIR"] = str(frontend)

    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", args.port))
    except OSError:
        if not args.port:
            listener.close()
            raise
        listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    os.environ["DEVTREE_CORS_ORIGINS"] = url

    import uvicorn
    from uvicorn.config import LOGGING_CONFIG
    from app.main import app

    log_config = copy.deepcopy(LOGGING_CONFIG)
    log_config["handlers"]["file"] = {
        "class": "logging.handlers.RotatingFileHandler",
        "filename": str(logs / "devtree.log"),
        "maxBytes": 2_000_000,
        "backupCount": 3,
        "encoding": "utf-8",
        "formatter": "default",
    }
    log_config["loggers"]["uvicorn"]["handlers"].append("file")
    log_config["root"] = {"handlers": ["default", "file"], "level": "INFO"}
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=log_config,
                            loop="asyncio", http="h11", ws="none", access_log=False)
    server = uvicorn.Server(config)
    stop = threading.Event()

    def open_when_ready() -> None:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        deadline = time.monotonic() + 30
        while not stop.is_set() and time.monotonic() < deadline:
            try:
                with opener.open(url + "/api/health", timeout=1) as response:
                    if response.status == 200:
                        webbrowser.open(url)
                        return
            except OSError:
                pass
            stop.wait(0.25)
        if not stop.is_set():
            logging.getLogger("uvicorn.error").error("Browser startup timed out; check the server log.")

    browser_thread = None
    print(f"Devtree Platform: {url}", flush=True)
    print(f"User data: {user_data}", flush=True)
    print("Keep this window open. Press Ctrl+C to stop the server.", flush=True)
    if not args.no_browser:
        browser_thread = threading.Thread(target=open_when_ready, daemon=True)
        browser_thread.start()
    try:
        server.run(sockets=[listener])
    finally:
        stop.set()
        listener.close()
        if browser_thread:
            browser_thread.join(timeout=2)


if __name__ == "__main__":
    main()