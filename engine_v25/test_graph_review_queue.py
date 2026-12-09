import copy,unittest
from graph_review_queue import overlap
class QueueTests(unittest.TestCase):
 def setUp(self):
  self.a={'kind':'connected_identity_review','path':['P01','P02'],'job':{'status':'open_wording','scope_claim':'contextual_target','role_refs':['S01:E01'],'status_refs':['S01:E02'],'conflict_refs':[]}}
 def test_matching_refs(self):self.assertTrue(overlap(self.a,copy.deepcopy(self.a)))
 def test_different_status(self):
  b=copy.deepcopy(self.a);b['job']['status']='closed';self.assertFalse(overlap(self.a,b))
 def test_conflict(self):
  b=copy.deepcopy(self.a);b['job']['conflict_refs']=['S01:E03'];self.assertFalse(overlap(self.a,b))
 def test_different_status_ref(self):
  b=copy.deepcopy(self.a);b['job']['status_refs']=['S01:E03'];self.assertFalse(overlap(self.a,b))
 def test_different_role_ref(self):
  b=copy.deepcopy(self.a);b['job']['role_refs']=['S01:E03'];self.assertFalse(overlap(self.a,b))
 def test_different_path(self):
  b=copy.deepcopy(self.a);b['path']=['P01','P03'];self.assertFalse(overlap(self.a,b))
 def test_different_scope(self):
  b=copy.deepcopy(self.a);b['job']['scope_claim']='explicit_option';self.assertFalse(overlap(self.a,b))
if __name__=='__main__':unittest.main()
