import unittest,json
import map_export as m

class MapExportTests(unittest.TestCase):
    def test_json_script_escape(self):
        data={"x":"</script><script>alert(1)</script>&\u2028"}
        raw=m.json_script(data)
        self.assertNotIn("<",raw);self.assertNotIn(">",raw);self.assertNotIn("&",raw)
        self.assertEqual(json.loads(raw),data)
    def test_url_guard(self):
        for u in ["javascript:alert(1)","data:text/html,x","https://u:p@example.org","https://example.org:1234/","https://example.org/a\\b","https://example.org/a\nb",None]:
            self.assertIsNone(m.safe_url(u))
        self.assertEqual(m.safe_url("https://example.org/recruit?a=1"),"https://example.org/recruit?a=1")
    def test_page_iteration(self):
        calls=[]
        def api(t,p):
            calls.append(p["offset"]);return [{"i":i} for i in range(p["offset"],min(5,p["offset"]+p["limit"]))]
        self.assertEqual([x["i"] for x in m.read_all(api,"x","i","i",2)],list(range(5)))
        self.assertEqual(calls,[0,2,4])
