import base64
import copy
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from party_resource_observe import observe_retention


def evidence():
    lines = []
    for kind, offset in ((29, 1000), (30, 1282)):
        raw = bytes([0]) + struct.pack('<HI', kind, 7)
        lines.append(f'+{offset} R60>P0 RX type={kind} anti=false size=7 '
                     f'B64[7]={base64.b64encode(raw).decode().rstrip("=")}')
    debug = {'after': {'state': 'ready', 'dropped': 0,
                       'started_at': '2026-12-03T00:00:00+00:00', 'report_lines': lines}}
    rows = []
    for sequence, offset in ((10, .8), (11, 1.4)):
        for command, field, value in ((12, 'hp', 728), (13, 'mp', 349)):
            rows.append({'src': 60, 'command': command, 'kind': 1, 'sequence': sequence,
                         'actor': '11015003', field: value, 'timestamp': 1796256000 + offset})
    return rows, debug


class ResourceObservationTests(unittest.TestCase):
    def test_exact_nonfull_values_and_retransmissions_establish_only_retention(self):
        rows, debug = evidence()
        rows.append(dict(rows[2], timestamp=rows[2]['timestamp'] + .5))
        result = observe_retention(rows, debug, 60, 1417, 1406)
        self.assertTrue(result['retention_observed'])
        self.assertAlmostEqual(result['transitions'][0]['loading_seconds'], .282, places=5)

    def test_reset_full_missing_pairs_wrong_actor_or_stale_data_cannot_pass(self):
        rows, debug = evidence()
        variants = [rows[:2], rows[2:], [dict(row, timestamp=row['timestamp'] - 10) for row in rows]]
        for field, value in (('hp', 1417), ('mp', 1406), ('actor', '11015103')):
            changed = copy.deepcopy(rows)
            for row in changed[2:]:
                if field in row:
                    row[field] = value
            variants.append(changed)
        full = copy.deepcopy(rows)
        for row in full:
            if 'hp' in row: row['hp'] = 1417
        variants.append(full)
        for candidate in variants:
            with self.subTest(rows=candidate):
                self.assertFalse(observe_retention(candidate, debug, 60, 1417, 1406)['retention_observed'])

    def test_wrong_uid_incomplete_dropped_mismatched_or_conflicting_evidence_is_rejected(self):
        rows, debug = evidence()
        with self.assertRaisesRegex(ValueError, 'matching real'):
            observe_retention(rows, debug, 61, 1417, 1406)
        for change in ('drop', 'missing', 'packet'):
            candidate = copy.deepcopy(debug)
            if change == 'drop': candidate['after']['dropped'] = 1
            elif change == 'missing': candidate['after']['report_lines'].pop()
            else:
                candidate['after']['report_lines'][0] = candidate['after']['report_lines'][0].replace('type=29', 'type=30')
            with self.subTest(change=change), self.assertRaises(ValueError):
                observe_retention(rows, candidate, 60, 1417, 1406)
        with self.assertRaisesRegex(ValueError, 'Conflicting'):
            observe_retention(rows + [dict(rows[0], hp=1417)], debug, 60, 1417, 1406)


if __name__ == '__main__':
    unittest.main()
