import unittest, copy, tempfile
from pathlib import Path
from test_pdf_review_v34 import F,EDGE,source,pdf
from pdf_review_v34 import parse_pdf,review_document
from review_v34 import validate_document,review
class Proof(unittest.TestCase):
 def fixture(self):
  body=pdf([['内科医師（常勤）募集中']]);d=review_document(F,EDGE,'2026-12-10T02:10:00Z',body,parse_pdf(body));o={'facility':F,'pages':[source()],'pdf_documents':[d]};return o,d
 def test_literal(self):o,d=self.fixture();validate_document(o,d)
 def test_wrong_source(self):o,d=self.fixture();d['source_link']['from_url']='https://elsewhere.org/';self.assertRaises(ValueError,validate_document,o,d)
 def test_quote_drift(self):o,d=self.fixture();d['candidates'][0]['quote']='偽の原文';self.assertRaises(ValueError,validate_document,o,d)
 def test_scope_promotion(self):o,d=self.fixture();d['candidates'][0]['scope']='verified';self.assertRaises(ValueError,validate_document,o,d)
 def test_publish_promotion(self):o,d=self.fixture();d['candidates'][0]['auto_publish']=True;self.assertRaises(ValueError,validate_document,o,d)
 def test_bad_hash(self):o,d=self.fixture();d['candidates'][0]['pdf_sha256']='x';self.assertRaises(ValueError,validate_document,o,d)
 def test_no_observed_edge(self):o,d=self.fixture();o['pages'][0]['pdf_links']=[];self.assertRaises(ValueError,validate_document,o,d)
 def test_page_index(self):o,d=self.fixture();d['pages'][0]['page']=2;self.assertRaises(ValueError,validate_document,o,d)
if __name__=='__main__':unittest.main()
