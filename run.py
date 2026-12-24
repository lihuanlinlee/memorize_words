"""Launch the local English dictation + OCR web tool.

Usage:
    .venv\\Scripts\\python.exe run.py [--host 127.0.0.1] [--port 8000] [--no-browser]
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
from pathlib import Path

import uvicorn

DEFAULT_HOST = os.getenv("OCR_HOST") or "127.0.0.1"
MAX_PORT_ATTEMPTS = 20


def _env_port(default: int = 8000) -> int:
    raw = os.getenv("OCR_PORT")
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError:
        return default
    return value if 1 <= value <= 65535 else default


def _port_available(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    try:
        with socket.socket(family, socket.SOCK_STREAM) as sock:
            sock.bind((host, port))
    except OSError:
        return False
    return True


def _pick_port(host: str, start_port: int) -> int | None:
    for port in range(start_port, min(65535, start_port + MAX_PORT_ATTEMPTS - 1) + 1):
        if _port_available(host, port):
            return port
    return None


def _display_host(host: str) -> str:
    if host in ("0.0.0.0", "::", ""):
        return "127.0.0.1"
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="英语默写与 OCR 本地工具")
    parser.add_argument("--host", default=DEFAULT_HOST, help="监听地址（默认 127.0.0.1）")
    parser.add_argument(
        "--port",
        type=int,
        default=_env_port(),
        help="监听端口（默认 8000；被占用时自动尝试后续端口）",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="启动后不自动打开浏览器",
    )
    args = parser.parse_args(argv)

    if not 1 <= args.port <= 65535:
        print("端口号必须在 1 到 65535 之间。", file=sys.stderr)
        return 2

    project_root = Path(__file__).resolve().parent
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    port = _pick_port(args.host, args.port)
    if port is None:
        print(
            f"端口 {args.port} 起连续 {MAX_PORT_ATTEMPTS} 个端口均被占用，"
            "请使用 --port 指定其他端口。",
            file=sys.stderr,
        )
        return 1
    if port != args.port:
        print(f"端口 {args.port} 已被占用，改用端口 {port}。", flush=True)

    # The app reads these during import (via app.config).
    os.environ["OCR_HOST"] = args.host
    os.environ["OCR_PORT"] = str(port)
    os.environ["OCR_OPEN_BROWSER"] = "0" if args.no_browser else "1"

    url = f"http://{_display_host(args.host)}:{port}/"
    print(f"英语默写与 OCR 工具 已启动：{url}", flush=True)
    if args.no_browser:
        print("按 Ctrl+C 停止服务。", flush=True)

    uvicorn.run("app.main:app", host=args.host, port=port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
