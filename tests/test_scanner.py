"""ทดสอบส่วนที่ไม่ต้องพึ่งเครือข่ายจริง."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from network_viewer import oui, scanner  # noqa: E402
from network_viewer.models import Device, guess_device_type  # noqa: E402
from network_viewer.store import DeviceStore  # noqa: E402


class TestModels(unittest.TestCase):
    def test_guess_printer(self):
        self.assertEqual(guess_device_type([9100, 80]), "Printer")
        self.assertEqual(guess_device_type([631]), "Printer")

    def test_guess_windows(self):
        self.assertEqual(guess_device_type([3389, 445]), "Windows PC")

    def test_guess_server(self):
        self.assertEqual(guess_device_type([3306, 22]), "Server")

    def test_guess_network_device_by_vendor(self):
        self.assertEqual(guess_device_type([80], vendor="Cisco Systems"), "Network Device")

    def test_guess_unknown(self):
        self.assertEqual(guess_device_type([]), "Unknown")

    def test_device_roundtrip(self):
        d = Device(ip="10.0.0.5", mac="aa:bb:cc:dd:ee:ff", open_ports=[22, 80])
        d.refresh_type()
        data = d.to_dict()
        d2 = Device.from_dict(data)
        self.assertEqual(d2.ip, d.ip)
        self.assertEqual(d2.open_ports, [22, 80])
        self.assertEqual(d2.services["80"], "HTTP")

    def test_device_merge_keeps_first_seen(self):
        d1 = Device(ip="10.0.0.1", first_seen=100.0)
        d2 = Device(ip="10.0.0.1", hostname="pc-01", open_ports=[3389], first_seen=200.0)
        d1.merge(d2)
        self.assertEqual(d1.first_seen, 100.0)
        self.assertEqual(d1.hostname, "pc-01")
        self.assertEqual(d1.device_type, "Windows PC")


class TestOui(unittest.TestCase):
    def test_lookup_known(self):
        self.assertEqual(oui.lookup("00:0c:29:11:22:33"), "VMware")
        self.assertEqual(oui.lookup("b8:27:eb:aa:bb:cc"), "Raspberry Pi")

    def test_lookup_unknown(self):
        self.assertEqual(oui.lookup("de:ad:be:ef:00:01"), "")

    def test_lookup_empty(self):
        self.assertEqual(oui.lookup(""), "")


class TestScannerHelpers(unittest.TestCase):
    def test_iter_hosts_24(self):
        hosts = scanner.iter_hosts("192.168.1.0/24")
        self.assertEqual(len(hosts), 254)
        self.assertIn("192.168.1.1", hosts)
        self.assertNotIn("192.168.1.0", hosts)
        self.assertNotIn("192.168.1.255", hosts)

    def test_iter_hosts_31(self):
        hosts = scanner.iter_hosts("10.0.0.0/31")
        self.assertEqual(len(hosts), 2)

    def test_default_network_format(self):
        net = scanner.default_network()
        self.assertIn("/", net)

    def test_normalize_mac(self):
        self.assertEqual(scanner._normalize_mac("AA-BB-CC-DD-EE-FF"), "aa:bb:cc:dd:ee:ff")


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False)
        self.tmp.close()
        self.store = DeviceStore(path=self.tmp.name)

    def tearDown(self):
        if os.path.exists(self.tmp.name):
            os.unlink(self.tmp.name)

    def test_update_and_persist(self):
        devs = [Device(ip="10.0.0.1", open_ports=[80]), Device(ip="10.0.0.2", open_ports=[22])]
        self.store.update_from_scan(devs, cidr="10.0.0.0/24")
        self.assertEqual(len(self.store.all()), 2)

        # โหลดใหม่จากดิสก์
        store2 = DeviceStore(path=self.tmp.name)
        self.assertEqual(len(store2.all()), 2)
        self.assertEqual(store2.last_cidr, "10.0.0.0/24")

    def test_offline_marking(self):
        self.store.update_from_scan([Device(ip="10.0.0.1"), Device(ip="10.0.0.2")])
        # รอบต่อไปพบแค่ .1 -> .2 ต้องกลายเป็นออฟไลน์
        self.store.update_from_scan([Device(ip="10.0.0.1")])
        d2 = self.store.get("10.0.0.2")
        self.assertFalse(d2.is_online)
        self.assertTrue(self.store.get("10.0.0.1").is_online)

    def test_stats(self):
        self.store.update_from_scan([
            Device(ip="10.0.0.1", open_ports=[9100]),
            Device(ip="10.0.0.2", open_ports=[3389]),
        ])
        s = self.store.stats()
        self.assertEqual(s["total"], 2)
        self.assertEqual(s["online"], 2)
        self.assertIn("Printer", s["by_type"])

    def test_remove(self):
        self.store.update_from_scan([Device(ip="10.0.0.1")])
        self.assertTrue(self.store.remove("10.0.0.1"))
        self.assertFalse(self.store.remove("10.0.0.99"))


if __name__ == "__main__":
    unittest.main()
