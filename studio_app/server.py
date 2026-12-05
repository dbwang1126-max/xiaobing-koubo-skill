# /// script
# requires-python = ">=3.10"
# dependencies = [
#   "numpy",
#   "scipy",
#   "soundfile",
#   "noisereduce",
#   "pedalboard",
#   "nara-wpe",
#   "pillow",
# ]
# ///
# -*- coding: utf-8 -*-
"""
小柄口播免费精修 Skill — 本地可视化配置台后端 (studio_app/server.py)
仅监听 127.0.0.1:18660（纯本机运行，不上传任何用户素材到云端）
"""

from __future__ import annotations

import datetime
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

STUDIO_DIR = Path(__file__).resolve().parent
REPO_ROOT = STUDIO_DIR.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from doctor import run_doctor  # noqa: E402
from video_polish import COLOR_PRESETS, LIGHTING_MODES, render_ab_preview, run_full_polish  # noqa: E402

WEB_DIR = STUDIO_DIR / "web"
WORK_ROOT = STUDIO_DIR / "workspace"
UPLOAD_DIR = WORK_ROOT / "uploads"
OUTPUT_DIR = WORK_ROOT / "outputs"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

HOST = "127.0.0.1"
PORT = int(os.environ.get("KOUBO_STUDIO_PORT", "18660"))

JOBS_LOCK = threading.Lock()
JOBS: dict[str, dict[str, Any]] = {}


def sanitize_filename(name: str) -> str:
    base = Path(name or "file.bin").name
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", base).strip(" .")
    return clean or f"upload_{int(time.time())}.bin"


def create_job(kind: str, fn: Any, *args: Any, **kwargs: Any) -> str:
    job_id = uuid.uuid4().hex[:10]
    with JOBS_LOCK:
        JOBS[job_id] = {
            "id": job_id,
            "kind": kind,
            "status": "running",
            "progress": 2,
            "message": "任务已启动...",
            "result": None,
            "error": "",
            "created_at": datetime.datetime.now().strftime("%H:%M:%S"),
        }

    def _progress(pct: int, msg: str) -> None:
        with JOBS_LOCK:
            if job_id in JOBS:
                JOBS[job_id]["progress"] = max(0, min(100, int(pct)))
                JOBS[job_id]["message"] = str(msg)

    def _runner() -> None:
        try:
            res = fn(*args, progress_cb=_progress, **kwargs)
            with JOBS_LOCK:
                JOBS[job_id]["status"] = "done"
                JOBS[job_id]["progress"] = 100
                JOBS[job_id]["message"] = "处理完成！"
                JOBS[job_id]["result"] = res
        except Exception as exc:
            with JOBS_LOCK:
                JOBS[job_id]["status"] = "error"
                JOBS[job_id]["error"] = str(exc)
                JOBS[job_id]["traceback"] = traceback.format_exc()[-1500:]
                JOBS[job_id]["message"] = f"出错: {exc}"

    threading.Thread(target=_runner, daemon=True).start()
    return job_id


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "XiaobingKouboStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, obj: Any, status: int = 200) -> None:
        raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _serve_file_with_range(self, file_path: Path) -> None:
        """支持 HTTP Range 拖拽播放本地大体积 MP4 视频。"""
        if not file_path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        file_size = file_path.stat().st_size
        ctype, _ = mimetypes.guess_type(str(file_path))
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"

        range_hdr = self.headers.get("Range")
        if range_hdr and range_hdr.startswith("bytes="):
            try:
                spec = range_hdr.replace("bytes=", "").split(",")[0].strip()
                s_str, e_str = spec.split("-", 1)
                start = int(s_str) if s_str else 0
                end = int(e_str) if e_str else file_size - 1
                end = min(end, file_size - 1)
                if start > end or start < 0:
                    self.send_error(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    return
                length = end - start + 1
                self.send_response(HTTPStatus.PARTIAL_CONTENT)
                self.send_header("Content-Type", ctype)
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Range", f"bytes {start}-{end}/{file_size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with file_path.open("rb") as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = f.read(min(262144, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)
                return
            except Exception:
                pass

        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(file_size))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        with file_path.open("rb") as f:
            while True:
                chunk = f.read(262144)
                if not chunk:
                    break
                self.wfile.write(chunk)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path in ("/", "/index.html"):
            return self._serve_file_with_range(WEB_DIR / "index.html")
        if path.startswith("/static/"):
            target = (WEB_DIR / path[len("/static/") :]).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())):
                self.send_error(HTTPStatus.FORBIDDEN)
                return
            return self._serve_file_with_range(target)

        if path.startswith("/media/outputs/"):
            name = Path(urllib.parse.unquote(path[len("/media/outputs/") :])).name
            return self._serve_file_with_range(OUTPUT_DIR / name)
        if path.startswith("/media/uploads/"):
            name = Path(urllib.parse.unquote(path[len("/media/uploads/") :])).name
            return self._serve_file_with_range(UPLOAD_DIR / name)

        if path == "/api/health":
            return self._send_json({"ok": True, "service": "xiaobing-koubo-studio", "port": PORT})

        if path == "/api/doctor":
            video = (qs.get("video", [""])[0]).strip() or None
            try:
                rep = run_doctor(video)
                return self._send_json(rep)
            except Exception as exc:
                return self._send_json({"ok": False, "error": str(exc)}, status=400)

        if path == "/api/presets":
            return self._send_json({"ok": True, "color_presets": COLOR_PRESETS, "lighting_modes": LIGHTING_MODES})

        if path == "/api/job":
            jid = (qs.get("id", [""])[0]).strip()
            with JOBS_LOCK:
                job = JOBS.get(jid)
            if not job:
                return self._send_json({"ok": False, "error": "任务不存在"}, status=404)
            return self._send_json({"ok": True, "job": job})

        if path == "/api/outputs":
            files = []
            for f in sorted(OUTPUT_DIR.glob("*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True)[:20]:
                files.append({
                    "name": f.name,
                    "path": str(f.resolve()),
                    "url": f"/media/outputs/{urllib.parse.quote(f.name)}",
                    "size_mb": round(f.stat().st_size / 1048576, 2),
                    "mtime": datetime.datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
                })
            return self._send_json({"ok": True, "files": files, "output_dir": str(OUTPUT_DIR.resolve())})

        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        # 流式原始二进制上传（支持大体积 4K MP4 / 参考图 / BGM，不爆内存）
        if path == "/api/upload":
            kind = (qs.get("kind", ["video"])[0]).strip()
            raw_name = urllib.parse.unquote(self.headers.get("X-File-Name", f"{kind}.bin"))
            safe_name = f"{datetime.datetime.now().strftime('%H%M%S')}_{sanitize_filename(raw_name)}"
            dest = UPLOAD_DIR / safe_name
            total = int(self.headers.get("Content-Length") or 0)
            if total <= 0:
                return self._send_json({"ok": False, "error": "上传内容为空"}, status=400)
            try:
                with dest.open("wb") as f:
                    rem = total
                    while rem > 0:
                        chunk = self.rfile.read(min(1048576, rem))
                        if not chunk:
                            break
                        f.write(chunk)
                        rem -= len(chunk)
                return self._send_json({
                    "ok": True,
                    "kind": kind,
                    "filename": safe_name,
                    "path": str(dest.resolve()),
                    "url": f"/media/uploads/{urllib.parse.quote(safe_name)}",
                    "size_mb": round(dest.stat().st_size / 1048576, 2),
                })
            except Exception as exc:
                return self._send_json({"ok": False, "error": f"保存上传文件失败: {exc}"}, status=500)

        try:
            body = self._read_json()
        except Exception as exc:
            return self._send_json({"ok": False, "error": f"无效 JSON: {exc}"}, status=400)

        if path == "/api/preview-ab":
            vpath = str(body.get("video_path") or "").strip()
            if not vpath or not Path(vpath).is_file():
                return self._send_json({"ok": False, "error": f"找不到口播视频文件：{vpath}"}, status=400)
            opts = body.get("options") or {}
            stem = sanitize_filename(Path(vpath).stem)[:28]
            out_name = f"AB对比_{stem}_{datetime.datetime.now().strftime('%H%M%S')}.mp4"
            out_file = OUTPUT_DIR / out_name

            def _run(progress_cb=None):
                res = render_ab_preview(
                    Path(vpath), out_file, opts,
                    preview_start=body.get("start"),
                    preview_duration=float(body.get("duration") or 10.0),
                    progress_cb=progress_cb,
                )
                res["media_url"] = f"/media/outputs/{urllib.parse.quote(out_name)}"
                res["filename"] = out_name
                return res

            jid = create_job("preview-ab", _run)
            return self._send_json({"ok": True, "job_id": jid})

        if path == "/api/run":
            vpath = str(body.get("video_path") or "").strip()
            if not vpath or not Path(vpath).is_file():
                return self._send_json({"ok": False, "error": f"找不到口播视频文件：{vpath}"}, status=400)
            opts = body.get("options") or {}
            stem = sanitize_filename(Path(vpath).stem)[:28]
            tag = "4K精修" if opts.get("upscale_4k") else "精修"
            out_name = f"{stem}_{tag}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
            out_file = OUTPUT_DIR / out_name

            def _run(progress_cb=None):
                res = run_full_polish(Path(vpath), out_file, opts, progress_cb=progress_cb)
                res["media_url"] = f"/media/outputs/{urllib.parse.quote(out_name)}"
                res["filename"] = out_name
                return res

            jid = create_job("run", _run)
            return self._send_json({"ok": True, "job_id": jid})

        self.send_error(HTTPStatus.NOT_FOUND)


def main() -> None:
    srv = ThreadingHTTPServer((HOST, PORT), StudioHandler)
    print(f"[小柄口播免费精修工作台] 已启动: http://{HOST}:{PORT}/", flush=True)
    print(f"[输出目录] {OUTPUT_DIR.resolve()}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
