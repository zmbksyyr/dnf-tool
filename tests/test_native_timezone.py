import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from native_timezone import ARCHES, ZONES, timezone_passed


class TimezoneReceiptTests(unittest.TestCase):
    def setUp(self):
        self.hosts={arch:arch+'-sha' for arch in ARCHES}
        samples=['SAMPLE '+str(index)+' value' for index in range(10)]
        self.rows=[{'arch':arch,'zone':zone,'host_sha256':self.hosts[arch],
                    'passed':True,'fixture_sha256':'fixture','now':'NOW value',
                    'tz':'TZ=value','samples':samples[:]} for arch in ARCHES for zone in ZONES]
        self.receipt={'passed':True,'results':self.rows}
        self.reference={'passed':True,'results':[{'zone':zone,'tz':'TZ=value','samples':samples[:]} for zone in ZONES]}

    def test_both_hosts_and_all_five_zones_must_match_linux(self):
        self.assertTrue(timezone_passed(self.receipt,self.hosts,self.reference,2026))
        broken=copy.deepcopy(self.reference)
        broken['results'][0]['samples'][0]='different'
        self.assertFalse(timezone_passed(self.receipt,self.hosts,broken,2026))
        broken=copy.deepcopy(self.reference)
        broken['results'][-1]=copy.deepcopy(broken['results'][0])
        self.assertFalse(timezone_passed(self.receipt,self.hosts,broken,2026))

    def test_missing_failed_duplicated_or_stale_host_rows_cannot_pass(self):
        for mutation in ('missing','failed','duplicate','stale','partial-samples'):
            broken=copy.deepcopy(self.receipt)
            if mutation=='missing': broken['results'].pop()
            if mutation=='failed': broken['results'][0]['passed']=False
            if mutation=='duplicate': broken['results'][-1]=copy.deepcopy(broken['results'][0])
            if mutation=='stale': broken['results'][0]['host_sha256']='old'
            if mutation=='partial-samples': broken['results'][0]['samples'].pop()
            with self.subTest(mutation=mutation):
                self.assertFalse(timezone_passed(broken,self.hosts,self.reference,2026))


if __name__=='__main__':
    unittest.main()
