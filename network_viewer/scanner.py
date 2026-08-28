"""เครื่องมือสแกนเครือข่าย (network discovery engine).

รองรับ:
- Ping sweep บนช่วง CIDR (ทำงานแบบขนาน)
- แปลง IP -> ชื่อโฮสต์ (reverse DNS)
- อ่าน MAC address จากตาราง ARP ของระบบ และค้นหาผู้ผลิต
- สแกนพอร์ต TCP ที่พบบ่อยเพื่อเดาบริการ/ชนิดอุปกรณ์

ใช้ standard library เท่านั้น และทำงานได้บน Linux, macOS และ Windows.
"""

from __future__ import annotations

import ipaddress
import platform
import re
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Callable, Iterable, Optional

from . import oui
from .models import COMMON_PORTS, Device

_IS_WINDOWS = platform.system().lower().startswith("win")


# ---------------------------------------------------------------------------
# การค้นหาข้อมูลเครือข่ายของเครื่องตัวเอง
# ---------------------------------------------------------------------------
def get_local_ip() -> str:
    """หา IP ของเครื่องนี้ที่ใช้ออกอินเทอร์เน็ต (ไม่ได้ส่งข้อมูลจริง)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def default_network(prefix_len: int = 24) -> str:
    """คืนช่วง CIDR ของเครือข่ายที่เครื่องนี้อยู่ (ค่าเริ่มต้น /24)."""
    ip = get_local_ip()
    try:
        net = ipaddress.ip_network(f"{ip}/{prefix_len}", strict=False)
        return str(net)
    except ValueError:
        return "192.168.1.0/24"


def iter_hosts(cidr: str) -> list[str]:
    """คืนรายการ IP ที่ใช้งานได้ในช่วง CIDR (ไม่รวม network/broadcast สำหรับ /<=30)."""
    net = ipaddress.ip_network(cidr, strict=False)
    if net.num_addresses <= 2:
        return [str(h) for h in net]
    return [str(h) for h in net.hosts()]


# ---------------------------------------------------------------------------
# Ping
# ---------------------------------------------------------------------------
def ping(ip: str, timeout: float = 1.0) -> Optional[float]:
    """ส่ง ping หนึ่งครั้ง คืนเวลาตอบกลับเป็น ms หรือ None ถ้าไม่ตอบ."""
    if _IS_WINDOWS:
        cmd = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), ip]
    else:
        # -c 1 หนึ่งครั้ง, -W timeout วินาที (Linux) / macOS ใช้ -t สำหรับ ttl แต่ -W หน่วยเป็น ms บน mac
        cmd = ["ping", "-c", "1", "-W", str(max(1, int(timeout))), ip]

    start = time.perf_counter()
    try:
        result = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout + 1.5,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None

    if result.returncode != 0:
        return None

    # พยายามอ่านค่า time= จากผลลัพธ์ ถ้าไม่ได้ใช้เวลาที่วัดเอง
    out = result.stdout.decode(errors="ignore")
    m = re.search(r"time[=<]\s*([\d.]+)\s*ms", out)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            pass
    return round((time.perf_counter() - start) * 1000, 1)


def tcp_probe(ip: str, ports: Iterable[int] = (80, 443, 22, 445, 3389), timeout: float = 0.5) -> bool:
    """เช็คว่าโฮสต์ยังมีชีวิตอยู่ไหมโดยลองต่อ TCP (สำรองกรณี ping ถูกบล็อก)."""
    for port in ports:
        if _tcp_connect(ip, port, timeout):
            return True
    return False


def is_alive(ip: str, timeout: float = 1.0) -> Optional[float]:
    """เช็คว่าโฮสต์ออนไลน์ไหม: ลอง ping ก่อน ถ้าไม่ตอบลอง TCP probe."""
    rt = ping(ip, timeout=timeout)
    if rt is not None:
        return rt
    if tcp_probe(ip, timeout=min(timeout, 0.6)):
        return 0.0  # ตอบผ่าน TCP แต่ไม่มีค่า latency จาก ping
    return None


# ---------------------------------------------------------------------------
# Reverse DNS
# ---------------------------------------------------------------------------
def resolve_hostname(ip: str) -> str:
    try:
        return socket.gethostbyaddr(ip)[0]
    except (socket.herror, socket.gaierror, OSError):
        return ""


# ---------------------------------------------------------------------------
# ARP (MAC address)
# ---------------------------------------------------------------------------
_MAC_RE = re.compile(r"([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}")


def _normalize_mac(mac: str) -> str:
    return mac.replace("-", ":").lower()


def read_arp_table() -> dict[str, str]:
    """อ่านตาราง ARP ของระบบ คืน mapping {ip: mac}."""
    table: dict[str, str] = {}

    # Linux: อ่านจาก /proc/net/arp ตรง ๆ ก่อน (เร็วและแม่นยำ)
    try:
        with open("/proc/net/arp", "r", encoding="utf-8") as fh:
            next(fh, None)  # ข้ามหัวตาราง
            for line in fh:
                parts = line.split()
                if len(parts) >= 4 and _MAC_RE.fullmatch(parts[3]):
                    if parts[3] != "00:00:00:00:00:00":
                        table[parts[0]] = _normalize_mac(parts[3])
        if table:
            return table
    except (OSError, StopIteration):
        pass

    # สำรอง: เรียกคำสั่ง arp -a
    try:
        result = subprocess.run(
            ["arp", "-a"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        out = result.stdout.decode(errors="ignore")
    except (subprocess.TimeoutExpired, OSError):
        return table

    for line in out.splitlines():
        ip_match = re.search(r"(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})", line)
        mac_match = _MAC_RE.search(line)
        if ip_match and mac_match:
            mac = _normalize_mac(mac_match.group(0))
            if mac != "00:00:00:00:00:00" and mac != "ff:ff:ff:ff:ff:ff":
                table[ip_match.group(1)] = mac
    return table


# ---------------------------------------------------------------------------
# Port scan
# ---------------------------------------------------------------------------
def _tcp_connect(ip: str, port: int, timeout: float) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except OSError:
        return False
    finally:
        s.close()


def scan_ports(
    ip: str,
    ports: Optional[Iterable[int]] = None,
    timeout: float = 0.5,
    workers: int = 20,
) -> list[int]:
    """สแกนพอร์ต TCP คืนรายการพอร์ตที่เปิดอยู่ (เรียงลำดับ)."""
    ports = list(ports) if ports is not None else list(COMMON_PORTS.keys())
    open_ports: list[int] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_tcp_connect, ip, p, timeout): p for p in ports}
        for fut in as_completed(futures):
            if fut.result():
                open_ports.append(futures[fut])
    return sorted(open_ports)


# ---------------------------------------------------------------------------
# ตัวสแกนหลัก
# ---------------------------------------------------------------------------
class NetworkScanner:
    """เครื่องมือสแกนเครือข่ายแบบครบวงจร."""

    def __init__(
        self,
        ping_timeout: float = 1.0,
        port_timeout: float = 0.5,
        max_workers: int = 64,
        scan_ports: bool = True,
    ) -> None:
        self.ping_timeout = ping_timeout
        self.port_timeout = port_timeout
        self.max_workers = max_workers
        self.do_port_scan = scan_ports

    def probe_host(self, ip: str, arp_table: Optional[dict[str, str]] = None) -> Optional[Device]:
        """ตรวจสอบโฮสต์หนึ่งเครื่อง คืน Device ถ้าออนไลน์ ไม่งั้นคืน None."""
        rt = is_alive(ip, timeout=self.ping_timeout)
        if rt is None:
            return None

        device = Device(ip=ip, response_ms=rt, is_online=True)
        device.hostname = resolve_hostname(ip)

        arp_table = arp_table if arp_table is not None else read_arp_table()
        device.mac = arp_table.get(ip, "")
        device.vendor = oui.lookup(device.mac)

        if self.do_port_scan:
            device.open_ports = scan_ports(ip, timeout=self.port_timeout)

        device.refresh_type()
        return device

    def scan(
        self,
        cidr: Optional[str] = None,
        progress: Optional[Callable[[int, int, Optional[Device]], None]] = None,
    ) -> list[Device]:
        """สแกนทั้งช่วง CIDR คืนรายการอุปกรณ์ที่พบ (ออนไลน์เท่านั้น).

        progress(done, total, device) จะถูกเรียกทุกครั้งที่ตรวจโฮสต์เสร็จ
        (device เป็น None ถ้าโฮสต์นั้นออฟไลน์).
        """
        cidr = cidr or default_network()
        hosts = iter_hosts(cidr)
        total = len(hosts)

        # อ่าน ARP ครั้งเดียวหลัง ping รอบแรกจะได้ข้อมูลครบขึ้น แต่เราอ่านซ้ำหลัง ping ด้วย
        arp_table = read_arp_table()
        devices: list[Device] = []
        done = 0

        with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
            futures = {pool.submit(self.probe_host, ip, None): ip for ip in hosts}
            for fut in as_completed(futures):
                done += 1
                device = None
                try:
                    device = fut.result()
                except Exception:  # noqa: BLE001 - อย่าให้โฮสต์เดียวทำทั้งงานล้ม
                    device = None
                if device is not None:
                    # เติม MAC จาก ARP ที่อาจเพิ่งอัปเดตหลัง ping
                    if not device.mac:
                        device.mac = arp_table.get(device.ip, "")
                        device.vendor = oui.lookup(device.mac)
                        device.refresh_type()
                    devices.append(device)
                if progress:
                    progress(done, total, device)

        devices.sort(key=lambda d: tuple(int(o) for o in d.ip.split(".")))
        return devices
