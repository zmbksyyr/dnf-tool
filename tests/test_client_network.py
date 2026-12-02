from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from linux_client_network import client_facing_config


class ClientNetworkTests(unittest.TestCase):
    def test_routing_change_preserves_other_configuration_bytes(self):
        before = (b"# preserve\r\nstun_ip = 127.0.0.1 # one\r\n"
                  b"\tstun_ip\t=\t127.0.0.1\r\nstun_ip=127.0.0.1\r\n"
                  b"relay_ip = 127.0.0.1\r\ndb_ip = 127.0.0.1\r\n")
        after = client_facing_config(before, "172.26.185.175")
        expected = before.replace(b"127.0.0.1", b"172.26.185.175", 4)
        self.assertEqual(after, expected)

    def test_four_replacements_do_not_prove_required_service_layout(self):
        for stun_count, relay_count in ((4, 0), (2, 2), (3, 0), (3, 2)):
            with self.subTest(stun=stun_count, relay=relay_count):
                before = b"stun_ip=127.0.0.1\n" * stun_count + b"relay_ip=127.0.0.1\n" * relay_count
                with self.assertRaises(ValueError):
                    client_facing_config(before, "172.26.185.175")

    def test_invalid_address_or_no_change_cannot_create_new_fixture(self):
        before = b"stun_ip=127.0.0.1\n" * 3 + b"relay_ip=127.0.0.1\n"
        for address in ("127.0.0.1", "0.0.0.0", "224.0.0.1", "::1"):
            with self.subTest(address=address), self.assertRaises(ValueError):
                client_facing_config(before, address)
        after = client_facing_config(before, "172.26.185.175")
        with self.assertRaises(ValueError):
            client_facing_config(after, "172.26.185.175")
