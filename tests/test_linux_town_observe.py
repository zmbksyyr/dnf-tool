from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from linux_town_observe import WORLD_POINTER, town_users


class OriginalTownObserverTests(unittest.TestCase):
    def memory(self):
        data={}
        def put(address,value):
            data.update({address+i:b for i,b in enumerate(value)})
        world,node,user,charac=0x10000,0x20000,0x30000,0x40000
        put(WORLD_POINTER,struct.pack('<I',world))
        put(world+0x138,struct.pack('<IIIII',0,node,node,node,1))
        put(node,struct.pack('<IIIIHHI',0,0,0,0,7,0,user))
        put(user+0x704ac,struct.pack('<I',101))
        put(user+0x704a8,struct.pack('<H',7))
        put(user+0x10,struct.pack('<I',charac))
        put(charac,struct.pack('<I',201))
        put(charac+0x22,b'\x01')
        put(user+0x8cfbc,struct.pack('<I',0))
        put(user+0x8cfc0,struct.pack('<I',9))  # before_area is not the current area.
        put(user+0x8cfc4,struct.pack('<I',3))
        put(user+0x8cffc,struct.pack('<HHB',123,234,6))
        def read(address,size):
            return bytes(data[address+i] for i in range(size))
        return put,read,world,node,user

    def test_current_area_identity_and_position_use_verified_layout(self):
        _,read,_,_,_=self.memory()
        result=town_users(read,{101})
        self.assertEqual([(r['uid'],r['cid'],r['area'],r['x'],r['y'],r['movement']) for r in result],[(101,201,0,123,234,6)])
        self.assertEqual(town_users(read,{999}),[])

    def test_stale_identity_cycle_and_unbounded_map_are_rejected(self):
        for change in ('identity','cycle','count'):
            put,read,world,node,user=self.memory()
            if change=='identity':put(user+0x704a8,struct.pack('<H',8))
            elif change=='cycle':put(node+8,struct.pack('<I',node))
            else:put(world+0x148,struct.pack('<I',1001))
            with self.assertRaises(ValueError):town_users(read,{101})

    def test_concurrent_map_change_cannot_be_returned_as_a_valid_sample(self):
        put,read,world,_,_=self.memory()
        count=0
        def changed(address,size):
            nonlocal count
            if address==world+0x138:
                count+=1
                if count==2:put(world+0x148,struct.pack('<I',0))
            return read(address,size)
        with self.assertRaises(ValueError):town_users(changed,{101})


if __name__=='__main__':unittest.main()
