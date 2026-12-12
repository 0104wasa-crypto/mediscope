import csv,json,tempfile,unittest
from pathlib import Path
from filter_enrichment_v50 import load_stations,load_entities

class EnrichmentTests(unittest.TestCase):
    def test_station_groups(self):
        def f(code,group,name,lon):
            return {"type":"Feature","properties":{"N02_005c":code,"N02_005g":group,"N02_005":name,"N02_003":"路線"+code,"N02_004":"事業者"},"geometry":{"type":"LineString","coordinates":[[lon,35.5],[lon+.001,35.5]]}}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"Station.geojson"
            p.write_text(json.dumps({"type":"FeatureCollection","features":[f("1","1","同名駅",139),f("2","1","同名駅",139.001),f("3","3","同名駅",140),f("4","4","範囲外",130)]}),encoding="utf-8")
            rows=load_stations(p)
            self.assertEqual(len(rows),2)
            self.assertEqual(rows[0]["lines"],["路線1","路線2"])
            self.assertAlmostEqual(rows[0]["lon"],139.0005)
    def test_entity_matching_and_ambiguity(self):
        facilities=[dict(facility_id=str(i),prefecture="東京都",name="診療所"+str(i),address="東京都１－２") for i in range(4)]
        url="https://kouseikyoku.mhlw.go.jp/kantoshinetsu/chousa/shitei.html"
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"entities.csv"
            with p.open("w",encoding="utf-8",newline="") as f:
                w=csv.writer(f);w.writerow(["prefecture","facility_name","address","entity_name","entity_type","source_url","source_date"])
                for i,name,kind in [(0,"医療法人A","legal_entity"),(1,"個人の氏名","individual"),(2,"医療法人B","legal_entity"),(2,"医療法人C","legal_entity")]:
                    w.writerow(["東京都","診療所"+str(i),"東京都1-2",name,kind,url,"2026-08-01"])
            self.assertEqual(load_entities(p,facilities),2)
            self.assertEqual(facilities[0]["entity_name"],"医療法人A")
            self.assertEqual(facilities[1]["entity_name"],"")
            self.assertEqual(facilities[2]["entity_status"],"ambiguous")
            self.assertEqual(facilities[3]["entity_status"],"unknown")
