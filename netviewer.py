#!/usr/bin/env python3
"""จุดเริ่มต้น (entry point) สำหรับ Office Network Viewer.

ตัวอย่างการใช้งาน:
    python3 netviewer.py scan                     # สแกนเครือข่ายของเครื่องนี้
    python3 netviewer.py scan 192.168.1.0/24      # สแกนช่วงที่ระบุ
    python3 netviewer.py list --online            # แสดงอุปกรณ์ที่บันทึกไว้
    python3 netviewer.py serve                     # เปิดเว็บ dashboard ที่ :8080
"""

import sys

from network_viewer.cli import main

if __name__ == "__main__":
    sys.exit(main())
