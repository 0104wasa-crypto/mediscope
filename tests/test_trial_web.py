import base64,gzip,json,unittest
from unittest.mock import patch
from pathlib import Path
import trial_web as t

class TrialTests(unittest.TestCase):
    def test_chunks_round_trip(self):
        data={"facilities":[{"facility_id":"f"+str(i),"name":"医療機関"} for i in range(1001)]}
        chunks=t.make_chunks(data,"id",500)
        self.assertEqual([c["part"] for c in chunks],[0,1,2])
        self.assertEqual([f for c in chunks for f in json.loads(gzip.decompress(base64.b64decode(c["payload"])))],data["facilities"])
    def test_shell_no_private_data(self):
        h=t.shell((t.ROOT/"map_ui/index.html").read_text(encoding="utf-8"))
        self.assertIn('<body class="locked">',h)
        self.assertIn('<script id="data" type="application/json">{}</script>',h)
        self.assertIn("trial_auth.js",h)
        self.assertIn('id="loginId" type="text"',h)
        self.assertIn("ログインID",h)
        self.assertNotIn('id="loginEmail"',h)
        self.assertNotIn('type="email"',h)
        self.assertNotIn('<script src="app.js">',h)
        self.assertNotIn("__MEDISCOPE_DATA__",h)
        self.assertIn("connect-src "+t.BASE,h)
        self.assertIn("https://tiles.openfreemap.org",h)
        self.assertIn("worker-src blob:",h)
        self.assertIn('src="simple_map.js"',h)
        self.assertIn('src="maplibre-gl.js"',h)
        self.assertIn("1.2</span>",h)
    def test_publish_pointer_after_verified_parts(self):
        chunks={}; manifest=[]; events=[]
        def api(table,p,body=None):
            if table==t.CHUNKS:
                if body:
                    for x in body: chunks[x["part"]]=x
                    events.append("write")
                else:
                    c=chunks[int(p["part"].split(".")[1])]
                    events.append("read")
                    return [{"part":c["part"],"payload":c["payload"]}]
            elif table==t.MANIFEST:
                if body: manifest.extend(body);events.append("manifest")
                else:return [{"snapshot_id":manifest[0]["snapshot_id"],"total_parts":manifest[0]["total_parts"]}]
        with patch.object(t.m,"collect",return_value={"meta":{"facilities":1},"facilities":[{"facility_id":"x"}]}):
            t.publish(api)
        self.assertEqual(events,["write","read","manifest"])
    def test_failed_roundtrip_does_not_publish(self):
        writes=[]
        def api(table,p,body=None):
            if body:writes.append(table)
            else:return [{"part":0,"payload":"corrupt"}]
        with patch.object(t.m,"collect",return_value={"meta":{"facilities":1},"facilities":[{"facility_id":"x"}]}):
            with self.assertRaises(RuntimeError):t.publish(api)
        self.assertNotIn(t.MANIFEST,writes)
