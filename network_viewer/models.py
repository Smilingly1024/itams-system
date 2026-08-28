"""โครงสร้างข้อมูลสำหรับอุปกรณ์บนเครือข่าย."""

from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from typing import Optional


# พอร์ตที่พบบ่อยและบริการที่เกี่ยวข้อง ใช้เดาชนิดของอุปกรณ์/บริการ
COMMON_PORTS: dict[int, str] = {
    21: "FTP",
    22: "SSH",
    23: "Telnet",
    25: "SMTP",
    53: "DNS",
    80: "HTTP",
    110: "POP3",
    135: "MSRPC",
    139: "NetBIOS",
    143: "IMAP",
    443: "HTTPS",
    445: "SMB",
    515: "Printer (LPD)",
    631: "Printer (IPP)",
    993: "IMAPS",
    995: "POP3S",
    1433: "MSSQL",
    1723: "PPTP",
    3306: "MySQL",
    3389: "RDP",
    5432: "PostgreSQL",
    5900: "VNC",
    8080: "HTTP-Alt",
    8443: "HTTPS-Alt",
    9100: "Printer (RAW/JetDirect)",
}


def guess_device_type(open_ports: list[int], vendor: str = "", hostname: str = "") -> str:
    """เดาชนิดของอุปกรณ์จากพอร์ตที่เปิด, ผู้ผลิต และชื่อโฮสต์."""
    ports = set(open_ports)
    text = f"{vendor} {hostname}".lower()

    # เครื่องพิมพ์
    if ports & {515, 631, 9100} or any(k in text for k in ("printer", "canon", "epson", "brother", "hp ")):
        return "Printer"
    # อุปกรณ์เครือข่าย (router/switch/AP)
    if any(k in text for k in ("cisco", "mikrotik", "ubiquiti", "tp-link", "d-link", "aruba", "netgear", "router", "switch")):
        return "Network Device"
    # เซิร์ฟเวอร์
    if ports & {3306, 5432, 1433, 25, 53} or "server" in text:
        return "Server"
    # เครื่อง Windows
    if ports & {3389, 445, 139, 135}:
        return "Windows PC"
    # อุปกรณ์ที่มี web UI (กล้อง IP, NAS ฯลฯ)
    if ports & {80, 443, 8080, 8443}:
        if any(k in text for k in ("synology", "qnap", "nas")):
            return "NAS"
        if any(k in text for k in ("camera", "hikvision", "dahua", "cam")):
            return "IP Camera"
        return "Web Device"
    # เครื่องที่เข้าถึงผ่าน SSH ได้
    if 22 in ports:
        return "Linux/Unix Host"
    return "Unknown"


@dataclass
class Device:
    """อุปกรณ์หนึ่งเครื่องที่ถูกค้นพบบนเครือข่าย."""

    ip: str
    mac: str = ""
    hostname: str = ""
    vendor: str = ""
    device_type: str = "Unknown"
    open_ports: list[int] = field(default_factory=list)
    services: dict[str, str] = field(default_factory=dict)
    response_ms: Optional[float] = None
    is_online: bool = True
    first_seen: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)

    def refresh_type(self) -> None:
        """คำนวณชนิดอุปกรณ์ใหม่จากข้อมูลปัจจุบัน."""
        self.device_type = guess_device_type(self.open_ports, self.vendor, self.hostname)
        self.services = {str(p): COMMON_PORTS.get(p, "Unknown") for p in sorted(self.open_ports)}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Device":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})

    def merge(self, other: "Device") -> None:
        """อัปเดตข้อมูลจากผลสแกนครั้งใหม่ โดยคงค่า first_seen เดิมไว้."""
        self.mac = other.mac or self.mac
        self.hostname = other.hostname or self.hostname
        self.vendor = other.vendor or self.vendor
        self.open_ports = other.open_ports or self.open_ports
        self.response_ms = other.response_ms
        self.is_online = other.is_online
        self.last_seen = other.last_seen
        self.refresh_type()
