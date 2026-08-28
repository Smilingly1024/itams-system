"""เก็บและติดตามอุปกรณ์ที่ค้นพบข้ามการสแกนหลายครั้ง (บันทึกเป็นไฟล์ JSON)."""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Optional

from .models import Device


class DeviceStore:
    """คลังข้อมูลอุปกรณ์ที่ปลอดภัยต่อการใช้งานหลายเธรด (thread-safe)."""

    def __init__(self, path: Optional[str] = None) -> None:
        base = os.path.dirname(os.path.abspath(__file__))
        self.path = path or os.path.join(base, "data", "devices.json")
        self._lock = threading.Lock()
        self._devices: dict[str, Device] = {}
        self.last_scan: Optional[float] = None
        self.last_cidr: Optional[str] = None
        self._load()

    # ------------------------------------------------------------------
    def _load(self) -> None:
        if not os.path.isfile(self.path):
            return
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, json.JSONDecodeError):
            return
        self.last_scan = data.get("last_scan")
        self.last_cidr = data.get("last_cidr")
        for d in data.get("devices", []):
            dev = Device.from_dict(d)
            self._devices[dev.ip] = dev

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        payload = {
            "last_scan": self.last_scan,
            "last_cidr": self.last_cidr,
            "devices": [d.to_dict() for d in self._devices.values()],
        }
        tmp = f"{self.path}.tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    # ------------------------------------------------------------------
    def update_from_scan(self, devices: list[Device], cidr: Optional[str] = None) -> None:
        """รวมผลสแกนใหม่เข้ากับข้อมูลเดิม อุปกรณ์ที่ไม่พบจะถูกทำเครื่องหมายออฟไลน์."""
        now = time.time()
        with self._lock:
            found_ips = {d.ip for d in devices}
            for dev in devices:
                if dev.ip in self._devices:
                    self._devices[dev.ip].merge(dev)
                else:
                    dev.refresh_type()
                    self._devices[dev.ip] = dev
            # อุปกรณ์เดิมที่ไม่พบในรอบนี้ = ออฟไลน์
            for ip, dev in self._devices.items():
                if ip not in found_ips:
                    dev.is_online = False
                    dev.response_ms = None
            self.last_scan = now
            if cidr:
                self.last_cidr = cidr
            self._save()

    def all(self) -> list[Device]:
        with self._lock:
            return sorted(
                self._devices.values(),
                key=lambda d: tuple(int(o) for o in d.ip.split(".")),
            )

    def get(self, ip: str) -> Optional[Device]:
        with self._lock:
            return self._devices.get(ip)

    def remove(self, ip: str) -> bool:
        with self._lock:
            if ip in self._devices:
                del self._devices[ip]
                self._save()
                return True
            return False

    def clear(self) -> None:
        with self._lock:
            self._devices.clear()
            self.last_scan = None
            self._save()

    def stats(self) -> dict:
        with self._lock:
            devices = list(self._devices.values())
        online = [d for d in devices if d.is_online]
        by_type: dict[str, int] = {}
        for d in devices:
            by_type[d.device_type] = by_type.get(d.device_type, 0) + 1
        return {
            "total": len(devices),
            "online": len(online),
            "offline": len(devices) - len(online),
            "by_type": by_type,
            "last_scan": self.last_scan,
            "last_cidr": self.last_cidr,
        }
