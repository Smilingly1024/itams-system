"""เว็บเซิร์ฟเวอร์และ JSON API สำหรับดูเครือข่ายสำนักงาน.

ใช้ http.server ของ standard library ไม่ต้องติดตั้ง framework เพิ่ม.

เส้นทาง (routes):
  GET  /                 -> หน้า dashboard
  GET  /api/devices      -> รายการอุปกรณ์ทั้งหมด
  GET  /api/device/<ip>  -> รายละเอียดอุปกรณ์หนึ่งเครื่อง
  GET  /api/stats        -> สถิติภาพรวม
  GET  /api/status       -> สถานะการสแกนปัจจุบัน
  POST /api/scan         -> เริ่มสแกน (body ทางเลือก: {"cidr": "192.168.1.0/24"})
  DELETE /api/device/<ip>-> ลบอุปกรณ์ออกจากคลัง
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from . import scanner
from .store import DeviceStore

_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class ScanManager:
    """จัดการงานสแกนในเบื้องหลัง (ให้สแกนได้ครั้งละหนึ่งงาน)."""

    def __init__(self, store: DeviceStore) -> None:
        self.store = store
        self._lock = threading.Lock()
        self.running = False
        self.progress_done = 0
        self.progress_total = 0
        self.current_cidr: str | None = None
        self.error: str | None = None

    def status(self) -> dict:
        return {
            "running": self.running,
            "done": self.progress_done,
            "total": self.progress_total,
            "cidr": self.current_cidr,
            "error": self.error,
        }

    def start(self, cidr: str | None = None, port_scan: bool = True) -> bool:
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.error = None
            self.progress_done = 0
            self.progress_total = 0
            self.current_cidr = cidr or scanner.default_network()
        thread = threading.Thread(
            target=self._run, args=(self.current_cidr, port_scan), daemon=True
        )
        thread.start()
        return True

    def _run(self, cidr: str, port_scan: bool) -> None:
        try:
            sc = scanner.NetworkScanner(scan_ports=port_scan)

            def on_progress(done: int, total: int, _device) -> None:
                self.progress_done = done
                self.progress_total = total

            devices = sc.scan(cidr, progress=on_progress)
            self.store.update_from_scan(devices, cidr=cidr)
        except Exception as exc:  # noqa: BLE001
            self.error = str(exc)
        finally:
            self.running = False


class Handler(BaseHTTPRequestHandler):
    store: DeviceStore
    manager: ScanManager

    # ปิด log แบบละเอียดของ http.server (เปิดได้โดยตั้ง NETVIEWER_VERBOSE)
    def log_message(self, fmt: str, *args) -> None:  # noqa: A002
        if os.environ.get("NETVIEWER_VERBOSE"):
            super().log_message(fmt, *args)

    # -- helpers ------------------------------------------------------------
    def _send_json(self, data, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: str, content_type: str) -> None:
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            self._send_json({"error": "not found"}, status=404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0) or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    # -- routing ------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path

        if path in ("/", "/index.html"):
            self._send_file(os.path.join(_STATIC_DIR, "index.html"), "text/html; charset=utf-8")
            return
        if path == "/app.js":
            self._send_file(os.path.join(_STATIC_DIR, "app.js"), "application/javascript; charset=utf-8")
            return
        if path == "/style.css":
            self._send_file(os.path.join(_STATIC_DIR, "style.css"), "text/css; charset=utf-8")
            return

        if path == "/api/devices":
            self._send_json({"devices": [d.to_dict() for d in self.store.all()]})
            return
        if path == "/api/stats":
            self._send_json(self.store.stats())
            return
        if path == "/api/status":
            status = self.manager.status()
            status["local_ip"] = scanner.get_local_ip()
            status["default_cidr"] = scanner.default_network()
            self._send_json(status)
            return
        if path.startswith("/api/device/"):
            ip = path[len("/api/device/"):]
            device = self.store.get(ip)
            if device:
                self._send_json(device.to_dict())
            else:
                self._send_json({"error": "device not found"}, status=404)
            return

        self._send_json({"error": "not found"}, status=404)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/scan":
            body = self._read_json_body()
            cidr = body.get("cidr") or None
            port_scan = body.get("port_scan", True)
            started = self.manager.start(cidr=cidr, port_scan=port_scan)
            if started:
                self._send_json({"started": True, "cidr": self.manager.current_cidr})
            else:
                self._send_json({"started": False, "reason": "scan already running"}, status=409)
            return
        self._send_json({"error": "not found"}, status=404)

    def do_DELETE(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path.startswith("/api/device/"):
            ip = path[len("/api/device/"):]
            removed = self.store.remove(ip)
            self._send_json({"removed": removed}, status=200 if removed else 404)
            return
        self._send_json({"error": "not found"}, status=404)


def create_server(host: str = "127.0.0.1", port: int = 8080, store: DeviceStore | None = None) -> ThreadingHTTPServer:
    store = store or DeviceStore()
    manager = ScanManager(store)

    handler = type("BoundHandler", (Handler,), {"store": store, "manager": manager})
    httpd = ThreadingHTTPServer((host, port), handler)
    return httpd


def run(host: str = "127.0.0.1", port: int = 8080, store: DeviceStore | None = None) -> None:
    httpd = create_server(host, port, store)
    url = f"http://{host}:{port}"
    print(f"Office Network Viewer กำลังทำงานที่ {url}")
    print("กด Ctrl+C เพื่อหยุด")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nกำลังปิดเซิร์ฟเวอร์...")
    finally:
        httpd.server_close()
