"""ค้นหาผู้ผลิตจาก MAC address (OUI prefix).

ใช้ตารางในตัวสำหรับผู้ผลิตที่พบบ่อย และรองรับการโหลดไฟล์ OUI เพิ่มเติม
(รูปแบบ "AABBCC<tab>Vendor Name" ต่อบรรทัด) ผ่านตัวแปรแวดล้อม
NETVIEWER_OUI_FILE หากมี.
"""

from __future__ import annotations

import os
import re

# ตาราง OUI พื้นฐาน (prefix 6 หลักฐานสิบหก -> ชื่อผู้ผลิต)
_BUILTIN_OUI: dict[str, str] = {
    "000C29": "VMware",
    "005056": "VMware",
    "080027": "VirtualBox",
    "525400": "QEMU/KVM",
    "00155D": "Microsoft (Hyper-V)",
    "F0DEF1": "Wistron (Laptop)",
    "3C5AB4": "Google",
    "DCA632": "Raspberry Pi",
    "B827EB": "Raspberry Pi",
    "E45F01": "Raspberry Pi",
    "001B63": "Apple",
    "A45E60": "Apple",
    "F0189E": "Apple",
    "AC87A3": "Apple",
    "001A11": "Google",
    "001132": "Synology",
    "0011D8": "ASUSTek",
    "001C42": "Parallels",
    "0050BA": "D-Link",
    "1C7EE5": "D-Link",
    "F81A67": "TP-Link",
    "50C7BF": "TP-Link",
    "D8150D": "TP-Link",
    "0018E7": "Cameo/Netgear",
    "00095B": "Netgear",
    "2CB05D": "Netgear",
    "0019E0": "TP-Link",
    "4C5E0C": "TP-Link",
    "DC9FDB": "Ubiquiti",
    "24A43C": "Ubiquiti",
    "687251": "Ubiquiti",
    "0018FE": "HP",
    "3C4A92": "HP",
    "9457A5": "HP",
    "001321": "Cisco",
    "00000C": "Cisco",
    "0007EB": "Cisco",
    "E4C722": "Cisco",
    "4C5262": "Cisco",
    "6C3B6B": "MikroTik",
    "4C5E0C_2": "MikroTik",
    "CC2DE0": "MikroTik",
    "000EA6": "ASUSTek",
    "001517": "Intel",
    "3CA82A": "Intel",
    "A0A8CD": "Intel",
    "001E58": "Canon",
    "F4A99C": "Canon",
    "0000AA": "Xerox",
    "0080770": "Brother",
    "001BA9": "Brother",
    "008077": "Brother",
    "00204F": "Epson",
    "44D884": "Epson",
    "AC18261": "Google (Nest)",
    "18B430": "Nest Labs",
    "F4F5D8": "Google",
    "001788": "Philips (Hue)",
    "001132_2": "Synology",
    "0011322": "QNAP",
    "245EBE": "QNAP",
    "00E04C": "Realtek",
    "52540": "QEMU",
}

_OUI: dict[str, str] = {}


def _normalize(prefix: str) -> str:
    return re.sub(r"[^0-9A-Fa-f]", "", prefix).upper()[:6]


def _load() -> None:
    """โหลดตาราง OUI (ครั้งเดียว)."""
    if _OUI:
        return
    for k, v in _BUILTIN_OUI.items():
        norm = _normalize(k)
        if len(norm) == 6:
            _OUI.setdefault(norm, v)

    path = os.environ.get("NETVIEWER_OUI_FILE")
    if path and os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    line = line.strip()
                    if not line or line.startswith("#"):
                        continue
                    parts = re.split(r"[\t ]+", line, maxsplit=1)
                    if len(parts) == 2:
                        norm = _normalize(parts[0])
                        if len(norm) == 6:
                            _OUI[norm] = parts[1].strip()
        except OSError:
            pass


def lookup(mac: str) -> str:
    """คืนชื่อผู้ผลิตจาก MAC address หรือสตริงว่างถ้าไม่พบ."""
    if not mac:
        return ""
    _load()
    prefix = _normalize(mac)
    if len(prefix) < 6:
        return ""
    return _OUI.get(prefix, "")
