import unittest
from unittest.mock import patch
import unified_v45 as v
class Test(unittest.TestCase):
    def test_context(self):
        with patch.object(v.dr,'classify_text',return_value=(3,'doctor')):
            rank=v.context_rank('https://example.org/recruit/doctor/',[{'text':'医師募集'}])
        self.assertEqual(rank('https://example.org/recruit/nephrology/','募集要項'),1450)
        self.assertEqual(rank('https://example.org/recruit/nurse/','看護師募集'),0)
    def test_no_context(self):
        with patch.object(v.dr,'classify_text',return_value=(0,'')):
            rank=v.context_rank('https://example.org/',[{'text':'診療案内'}])
        self.assertEqual(rank('https://example.org/recruit/nephrology/','募集要項'),0)
    def test_choose(self):
        rows=[dict(facility_id=f'{p}-{k}-{i}',name='fixture',address='fixture',website=f'https://{pi}-{ki}-{i}.example.org/',prefecture=p,facility_type=k) for pi,p in enumerate(v.PREFS) for ki,k in enumerate(('hospital','clinic')) for i in range(30)]
        with patch.object(v,'public_lead',return_value=True):
            a=v.choose(rows,{rows[0]['facility_id']},{v.live.host(rows[1]['website'])})
            b=v.choose(list(reversed(rows)),{rows[0]['facility_id']},{v.live.host(rows[1]['website'])})
        self.assertEqual(a,b);self.assertEqual(len(a),200)
        self.assertNotIn(rows[0]['facility_id'],{r['facility_id'] for r in a})
        self.assertNotIn(rows[1]['website'],{r['website'] for r in a})
if __name__=='__main__':unittest.main()
