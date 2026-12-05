"""Zero-Groq checkpoint integration test, split across fresh GitHub runners."""
import argparse, json
from pathlib import Path
from groq_audit import run_audit, request_body
from audit_state import load_state, restore_state, fingerprint

ITEMS=[{"facility_id":str(i),"facility_name":"テスト病院"+str(i),"baseline_decision":"needs_review","pages":[{"url":"https://example.org/recruit","text":"医師募集"}]} for i in range(6)]
NOW=1760000000
def mock_request(body,key):
    return None,"100","100000"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["produce","consume","inspect"])
    p.add_argument("--restored",default="restored")
    p.add_argument("--queue")
    a=p.parse_args()
    path=Path("checkpoint/audit_state.json")
    if a.mode=="produce":
        result=run_audit(ITEMS,"fake",3,mock_request,lambda n:None,load_state(path),path,lambda:NOW)
        assert result["calls"]==3 and result["cache_hits"]==0
        Path("ai_audit.json").write_text(json.dumps(result),encoding="utf-8")
        print("Produced 3 mock entries")
    elif a.mode=="consume":
        state=restore_state(a.restored,path)
        assert len(state["entries"])==3 and len(state["usage"])==3
        charge=sum(x["charge"] for x in state["usage"])
        assert all(fingerprint(x,request_body(x)) in state["entries"] for x in ITEMS[:3])
        result=run_audit(ITEMS,"fake",3,mock_request,lambda n:None,state,path,lambda:NOW+600)
        assert result["cache_hits"]==3 and result["calls"]==3 and result["remaining_unprocessed"]==0
        assert len(state["entries"])==6 and len(state["usage"])==6
        assert sum(x["charge"] for x in state["usage"])==charge+result["estimated_budget_used"]
        print(json.dumps({"mock_cache_hits":3,"new_mock_calls":3,"cumulative_calls":6,"previous_estimated_tokens":charge,"cumulative_estimated_tokens":sum(x["charge"] for x in state["usage"]),"groq_calls":0}))
    else:
        state=restore_state(a.restored,path)
        items=json.loads(Path(a.queue).read_text(encoding="utf-8"))
        hits=sum(fingerprint(x,request_body(x)) in state["entries"] for x in items)
        print(json.dumps({"real_saved_entries":len(state["entries"]),"real_hash_matches":hits,"real_usage_records":len(state["usage"]),"real_estimated_tokens":sum(x["charge"] for x in state["usage"]),"groq_calls":0}))
        assert hits==3 and len(state["usage"])==3 and sum(x["charge"] for x in state["usage"])==19505
if __name__=="__main__": main()
