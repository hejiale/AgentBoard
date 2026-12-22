"""Command line entry points: ``serve`` (API only) and ``gui`` (pywebview)."""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
from pathlib import Path

import uvicorn

from agentboard.app import create_app
from agentboard.config import DEFAULT_PORT, Settings


def _port_available(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
        except OSError:
            return False
    return True


def _resolve_port(host: str, preferred: int) -> int:
    for port in range(preferred, preferred + 20):
        if _port_available(host, port):
            return port
    raise SystemExit(f"端口 {preferred}-{preferred + 19} 都被占用，请先释放端口")


def _window_geometry() -> tuple[int, int, int, int]:
    """Fit the desktop window inside the Windows work area."""
    try:
        import ctypes
        from ctypes import wintypes

        rect = wintypes.RECT()
        if not ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):
            raise OSError("SystemParametersInfoW failed")
        avail_w = rect.right - rect.left
        avail_h = rect.bottom - rect.top
        width = min(1440, max(1024, avail_w - 80))
        height = min(920, max(640, avail_h - 80))
        x = rect.left + max(0, (avail_w - width) // 2)
        y = rect.top + max(0, (avail_h - height) // 2)
        return width, height, x, y
    except Exception:  # noqa: BLE001
        return 1280, 800, 40, 40


def _window_icon() -> Path | None:
    candidate = Path(__file__).resolve().parent / "assets" / "agentboard.ico"
    return candidate if candidate.is_file() else None


def _set_windows_app_id() -> None:
    """Give the process its own taskbar identity instead of pythonw.exe."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "AgentBoard.Desktop"
        )
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


def _agentboard_ready(host: str, port: int) -> bool:
    """Return True when a healthy AgentBoard backend is already listening."""
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(
            f"http://{host}:{port}/api/health", timeout=1.5
        ) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:  # noqa: BLE001 - probe only
        return False
    return data.get("status") == "ok"


def run_gui(host: str, port: int, *, attach: bool = False) -> None:
    try:
        import webview
    except Exception:  # noqa: BLE001
        print("未安装 pywebview（uv sync --extra gui）。已回退为浏览器模式。")
        if attach:
            import webbrowser

            webbrowser.open(f"http://{host}:{port}")
            return
        run_server(host, port)
        return

    # pywebview 默认禁止 download（ALLOW_DOWNLOADS=False），会把导出 zip 的下载静默取消。
    webview.settings['ALLOW_DOWNLOADS'] = True
    _set_windows_app_id()
    server: uvicorn.Server | None = None
    if not attach:
        settings = Settings()
        app = create_app(settings)
        config = uvicorn.Config(app, host=host, port=port, log_level="warning")
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()

        # First run may import a large project / migrate the DB; 60s avoids
        # reporting a false failure while the backend is still starting.
        deadline = time.time() + 60
        while not server.started and time.time() < deadline:
            time.sleep(0.15)
        if not server.started:
            server.should_exit = True
            raise SystemExit(
                f"AgentBoard 后端启动超时（端口 {port}）。"
                "请确认端口未被其他程序占用，或查看数据目录下的 logs\\agentboard.log。"
            )

    width, height, x, y = _window_geometry()
    webview.create_window(
        "AgentBoard",
        f"http://{host}:{port}",
        width=width,
        height=height,
        x=x,
        y=y,
        min_size=(1024, 640),
    )
    icon = _window_icon()
    webview.start(icon=str(icon) if icon else None)
    if server is not None:
        server.should_exit = True


def run_server(host: str, port: int, *, reload: bool = False) -> None:
    settings = Settings()
    if reload and not getattr(sys, "frozen", False):
        # Reload needs an import string + factory; the worker calls create_app()
        # again, which also reuses the same data dir / launcher resolution.
        uvicorn.run(
            "agentboard.app:create_app",
            factory=True,
            host=host,
            port=port,
            log_level="info",
            reload=True,
            reload_dirs=[str(Path(__file__).resolve().parent)],
            reload_includes=["*.py"],
            reload_delay=0.4,
        )
        return
    uvicorn.run(create_app(settings), host=host, port=port, log_level="info")


def run_api_diagnose(args: argparse.Namespace) -> None:
    """CLI entry used by the api-doctor agent and manual debugging."""

    import json

    from agentboard.services.api_diagnose import (
        diagnose_image,
        diagnose_text,
        resolve_project,
    )
    from agentboard.services.api_index import ApiIndexStore
    from agentboard.services.knowledge import KnowledgeStore
    from agentboard.services.ocr import OcrUnavailable

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - console may not support it
        pass
    if not args.image and not args.text:
        raise SystemExit("请提供截图路径，或使用 --text 传入 OCR 文本")
    settings = Settings()
    try:
        project = resolve_project(settings, args.project, args.project_path)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    knowledge = KnowledgeStore(settings)
    api_index = ApiIndexStore(settings)
    try:
        if args.text:
            result = diagnose_text(
                args.text,
                str(project["id"]),
                settings,
                knowledge,
                api_index,
            )
        else:
            result = diagnose_image(
                Path(args.image),
                str(project["id"]),
                settings,
                knowledge,
                api_index,
            )
    except OcrUnavailable as exc:
        raise SystemExit(str(exc)) from exc
    if args.save:
        has_signal = bool(
            result.get("endpoints")
            or result.get("errors")
            or result.get("similar")
            or (result.get("hints") or {}).get("status")
        )
        if has_signal:
            run_id = next(
                (
                    hit.get("runId")
                    for hit in result.get("similar", [])
                    if hit.get("runId")
                ),
                None,
            )
            try:
                result["savedNote"] = knowledge.add_ocr_note(
                    str(project["id"]),
                    result["markdown"],
                    title=args.title,
                    run_id=run_id,
                    author="api-doctor",
                )
            except Exception as exc:  # noqa: BLE001 - diagnosis must still print
                result["saveError"] = str(exc)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["markdown"])
        note = result.get("savedNote")
        if note:
            print(f"\n---\n已保存到知识库：{note['documentId']}")


def run_classify_image(args: argparse.Namespace) -> None:
    """Classify a screenshot for routing (API-error vs UI)."""

    import json

    from agentboard.services.api_diagnose import classify_image, classify_ocr_text
    from agentboard.services.ocr import OcrUnavailable

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    try:
        if args.text:
            result = classify_ocr_text(args.text)
        else:
            result = classify_image(Path(args.image))
    except OcrUnavailable as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, ensure_ascii=False))


def run_save_note(args: argparse.Namespace) -> None:
    """Persist a final troubleshooting report as a KB note.

    Used by the OpenCode ``api-doctor`` plugin after a session finishes. The
    plugin writes the final Markdown to a temp file and passes ``--file`` so
    stdin encoding never matters on Windows.
    """

    import json

    from agentboard.services.api_diagnose import resolve_project
    from agentboard.services.knowledge import KnowledgeStore

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - console may not support it
        pass

    if args.file:
        path = Path(args.file).expanduser()
        if not path.is_file():
            raise SystemExit(f"文件不存在：{path}")
        markdown = path.read_text(encoding="utf-8")
    else:
        markdown = sys.stdin.read()
    markdown = markdown.strip()
    if not markdown:
        raise SystemExit("排查报告为空")

    settings = Settings()
    try:
        project = resolve_project(settings, args.project, args.project_path)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if getattr(args, "with_evidence", False):
        from agentboard.services.evidence import EvidenceService

        bundle = EvidenceService(settings).bundle(str(project["id"]), limit=10)
        markdown = (
            markdown.rstrip()
            + "\n\n"
            + EvidenceService.render_markdown(bundle)
        )

    knowledge = KnowledgeStore(settings)
    try:
        note = knowledge.add_ocr_note(
            str(project["id"]),
            markdown,
            title=args.title,
            run_id=args.run_id or None,
            author=args.author,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    if args.json:
        print(json.dumps(note, ensure_ascii=False, indent=2))
    else:
        target = note.get("documentId") or note.get("id")
        print(f"已保存排查记录：{target}")


def run_api_index_scan(args: argparse.Namespace) -> None:
    """Re-scan API index with the source venv Python.

    Useful when a packaged client is blocked by endpoint-security software that
    returns encrypted source bytes to unknown executables.
    """

    import json

    from agentboard.services.api_diagnose import resolve_project
    from agentboard.services.api_index import ApiIndexStore

    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    settings = Settings()
    try:
        project = resolve_project(settings, args.project, args.project_path)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    store = ApiIndexStore(settings)
    try:
        result = store.scan(str(project["id"]))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(json.dumps(result, ensure_ascii=False, indent=2))


def cli() -> None:
    parser = argparse.ArgumentParser(prog="agentboard", description="AgentBoard local workbench")
    sub = parser.add_subparsers(dest="command")
    for name in ("serve", "gui"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--host", default=os.environ.get("AGENTBOARD_HOST", "127.0.0.1"))
        cmd.add_argument(
            "--port", type=int, default=int(os.environ.get("AGENTBOARD_PORT", DEFAULT_PORT))
        )
        cmd.add_argument("--strict-port", action="store_true")
    sub.choices["serve"].add_argument(
        "--reload", action="store_true", help="开发模式：后端代码变更后自动重启"
    )
    sub.choices["gui"].add_argument(
        "--attach",
        action="store_true",
        help="只打开桌面窗口，连接到已运行的 AgentBoard 后端",
    )
    diagnose = sub.add_parser("api-diagnose")
    diagnose.add_argument("image", nargs="?", default="")
    diagnose.add_argument("--text", default="")
    diagnose.add_argument("--project", default="")
    diagnose.add_argument("--project-path", default="")
    diagnose.add_argument("--save", action="store_true")
    diagnose.add_argument("--title", default="截图排查")
    diagnose.add_argument("--json", action="store_true")
    classify = sub.add_parser("classify-image")
    classify.add_argument("image", nargs="?", default="")
    classify.add_argument("--text", default="")
    save_note = sub.add_parser("save-note")
    save_note.add_argument("--file", default="", help="Markdown 文件；不传则从 stdin 读取")
    save_note.add_argument("--title", default="api-doctor 排查记录")
    save_note.add_argument("--project", default="")
    save_note.add_argument("--project-path", default="")
    save_note.add_argument("--run-id", default="")
    save_note.add_argument("--author", default="api-doctor")
    save_note.add_argument(
        "--with-evidence",
        action="store_true",
        help="附加最近的 check_runs / test_runs 验证证据",
    )
    save_note.add_argument("--json", action="store_true")
    api_scan = sub.add_parser("api-index-scan")
    api_scan.add_argument("--project", default="")
    api_scan.add_argument("--project-path", default="")
    args = parser.parse_args()

    command = args.command or "gui"
    if command == "api-diagnose":
        run_api_diagnose(args)
        return
    if command == "classify-image":
        run_classify_image(args)
        return
    if command == "save-note":
        run_save_note(args)
        return
    if command == "api-index-scan":
        run_api_index_scan(args)
        return
    host = getattr(args, "host", "127.0.0.1")
    preferred = getattr(args, "port", DEFAULT_PORT)
    attach = bool(getattr(args, "attach", False))
    if attach and not _agentboard_ready(host, preferred):
        raise SystemExit(f"没有检测到 AgentBoard 后端：http://{host}:{preferred}")
    if command == "gui" and not attach and _agentboard_ready(host, preferred):
        # A dev server or an earlier client already owns the port: reuse it
        # instead of failing to bind a second backend.
        run_gui(host, preferred, attach=True)
        return
    port = (
        preferred
        if (attach or getattr(args, "strict_port", False))
        else _resolve_port(host, preferred)
    )
    if command == "serve":
        run_server(host, port, reload=bool(getattr(args, "reload", False)))
    else:
        run_gui(host, port, attach=attach)


if __name__ == "__main__":
    cli()