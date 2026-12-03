from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from party_relay_observe import checksum, decode_capture, frame_bodies, motion_fields, reassemble


class RelayObservationTests(unittest.TestCase):
    def test_real_run_body_and_reliable_length_prefix(self):
        # Original Linux client, 2026-12-03: own actor, run state 14.
        state = bytes.fromhex('02050078ee04836f7fd07f707e7e7eda')
        plain = bytes(value ^ 0x7e for value in state[7:])
        self.assertEqual(plain.hex(), '1101ae010e000000a4')
        self.assertEqual(checksum(plain)[0], state[3])
        records = struct.pack('<H', len(state)) + state
        frame = b'\x01' + struct.pack('<IHBB', 5256, len(records), 0, 0) + records
        self.assertEqual(list(frame_bodies(frame)), [(1, 5256, state)])
        for broken in (frame[:-1], frame[:9] + b'\x00\x00' + state):
            with self.assertRaises(ValueError):
                list(frame_bodies(broken))

    def test_reassembly_retains_overlap_and_rejects_gaps_or_conflicts(self):
        stream, stamps = reassemble({100: (1.0, b'abcd'), 102: (2.0, b'cdef')})
        self.assertEqual(stream, b'abcdef')
        self.assertEqual(stamps, [(0, 1.0), (4, 2.0)])
        for parts in ({100: (1, b'ab'), 103: (2, b'd')},
                      {100: (1, b'abcd'), 102: (2, b'XXef')}):
            with self.assertRaises(ValueError):
                reassemble(parts)

    def test_absent_data_and_incomplete_motion_cannot_establish_observation(self):
        empty_pcap = bytes.fromhex('d4c3b2a1') + struct.pack('<HHIIII', 2, 4, 0, 0, 65535, 276)
        with self.assertRaisesRegex(ValueError, 'No validated'):
            decode_capture(empty_pcap)
        for incomplete in (b'', b'\x00', b'\x01' + b'\x00' * 13,
                           b'\x01' + b'\x00' * 14):
            with self.assertRaises(ValueError):
                motion_fields(incomplete)

    def test_bad_state_crc_is_rejected_in_actual_packet_shape(self):
        state = bytes.fromhex('02050078ee04836f7fd07f707e7e7eda')
        def packet(body):
            frame = b'\x02' + struct.pack('<IHBB', 1, len(body), 0, 0) + body
            relay = struct.pack('<HHII', 1, len(frame) + 12, 17000015, 17000060) + frame
            tcp = struct.pack('!HHII', 51818, 7200, 100, 0) + b'\x50\x18' + b'\x00' * 6 + relay
            ip = b'\x45\x00' + struct.pack('!H', len(tcp) + 20) + b'\x00' * 4 + b'\x40\x06\x00\x00' + bytes([172, 26, 176, 1, 172, 26, 185, 175]) + tcp
            raw = b'\x00' * 20 + ip
            return (bytes.fromhex('d4c3b2a1') + struct.pack('<HHIIII', 2, 4, 0, 0, 65535, 276)
                    + struct.pack('<IIII', 1, 0, len(raw), len(raw)) + raw)
        result = decode_capture(packet(state))
        self.assertEqual(result['rows'][0]['state'], 14)
        with self.assertRaisesRegex(ValueError, 'checksum'):
            decode_capture(packet(state[:3] + bytes([state[3] ^ 1]) + state[4:]))


if __name__ == '__main__':
    unittest.main()
