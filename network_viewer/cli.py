"""อินเทอร์เฟซบรรทัดคำสั่ง (CLI) สำหรับ Office Network Viewer."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__, scanner
from .store import DeviceStore


def _print_table(devices) -> None:
    if not devices:
        print("ไม่พบอุปกรณ์ที่ออนไลน์")
        return

    headers = ["IP", "Hostname", "MAC", "Vendor", "Type", "Ports", "RTT"]
    rows = []
    for d in devices:
        rt = "-" if d.response_ms is None else ("TCP" if d.response_ms == 0 else f"{d.response_ms}ms")
        ports = ",".join(str(p) for p in d.open_ports) or "-"
        rows.append([
            d.ip,
            (d.hostname or "-")[:28],
            d.mac or "-",
            (d.vendor or "-")[:16],
            d.device_type,
            ports[:30],
            rt,
        ])

    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))

    def fmt(row):
        return "  ".join(str(c).ljust(widths[i]) for i, c in enumerate(row))

    print(fmt(headers))
    print("  ".join("-" * w for w in widths))
    for row in rows:
        print(fmt(row))
    print(f"\nพบอุปกรณ์ออนไลน์ {len(devices)} เครื่อง")


def cmd_scan(args) -> int:
    cidr = args.cidr or scanner.default_network()
    print(f"กำลังสแกน {cidr} ... (อาจใช้เวลาสักครู่)", file=sys.stderr)

    sc = scanner.NetworkScanner(scan_ports=not args.no_ports)
    last = [0]

    def progress(done, total, _device):
        if done - last[0] >= max(1, total // 20) or done == total:
            last[0] = done
            pct = int(done / total * 100) if total else 100
            print(f"\r  ตรวจแล้ว {done}/{total} ({pct}%)", end="", file=sys.stderr, flush=True)

    devices = sc.scan(cidr, progress=progress)
    print("", file=sys.stderr)

    if not args.no_save:
        store = DeviceStore()
        store.update_from_scan(devices, cidr=cidr)

    if args.json:
        print(json.dumps([d.to_dict() for d in devices], ensure_ascii=False, indent=2))
    else:
        _print_table(devices)
    return 0


def cmd_list(args) -> int:
    store = DeviceStore()
    devices = store.all()
    if args.online:
        devices = [d for d in devices if d.is_online]
    if args.json:
        print(json.dumps([d.to_dict() for d in devices], ensure_ascii=False, indent=2))
    else:
        _print_table(devices)
        s = store.stats()
        print(f"รวม: {s['total']} | ออนไลน์: {s['online']} | ออฟไลน์: {s['offline']}")
    return 0


def cmd_serve(args) -> int:
    from . import server
    server.run(host=args.host, port=args.port)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="netviewer",
        description="Office Network Viewer - โปรแกรมดูเครือข่ายสำนักงาน (ITAMS)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    p_scan = sub.add_parser("scan", help="สแกนเครือข่ายและแสดงอุปกรณ์ที่พบ")
    p_scan.add_argument("cidr", nargs="?", help="ช่วงเครือข่าย เช่น 192.168.1.0/24 (ค่าเริ่มต้น: เครือข่ายของเครื่องนี้)")
    p_scan.add_argument("--no-ports", action="store_true", help="ไม่สแกนพอร์ต (เร็วขึ้น)")
    p_scan.add_argument("--no-save", action="store_true", help="ไม่บันทึกผลลงคลังข้อมูล")
    p_scan.add_argument("--json", action="store_true", help="แสดงผลเป็น JSON")
    p_scan.set_defaults(func=cmd_scan)

    p_list = sub.add_parser("list", help="แสดงอุปกรณ์ที่บันทึกไว้ในคลังข้อมูล")
    p_list.add_argument("--online", action="store_true", help="แสดงเฉพาะที่ออนไลน์")
    p_list.add_argument("--json", action="store_true", help="แสดงผลเป็น JSON")
    p_list.set_defaults(func=cmd_list)

    p_serve = sub.add_parser("serve", help="เปิดเว็บ dashboard")
    p_serve.add_argument("--host", default="127.0.0.1", help="host ที่จะ bind (ค่าเริ่มต้น 127.0.0.1)")
    p_serve.add_argument("--port", type=int, default=8080, help="พอร์ต (ค่าเริ่มต้น 8080)")
    p_serve.set_defaults(func=cmd_serve)

    return parser


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 1
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\nยกเลิกแล้ว", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
