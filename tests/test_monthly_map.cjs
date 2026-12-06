/* Runs without browser dependencies: node --test tests/test_monthly_map.cjs */
const fs=require('fs'), vm=require('vm'), assert=require('node:assert/strict');
const {test}=require('node:test');
const src=fs.readFileSync(require.resolve('../map_ui/app.js'),'utf8');
const start=src.indexOf('const now='), end=src.indexOf('const date=',start);
assert(start>=0&&end>start);
function logic(now){
 return vm.runInNewContext(src.slice(start,end)+'\n;({state,jobState,previousPositiveDate,isRecentPositive})',{
    Date:{now:()=>Date.parse(now),parse:Date.parse},
    states:{needs_review:{},no_evidence_in_scope:{},unknown_or_unavailable:{}}
 });
}
const job=(evidence_state,observed_at,last_observation_positive)=>({evidence_state,observed_at,last_observation_positive});
test('legacy candidate stays visible after seven days, but not in the recent filter',()=>{
 const j=job('recent_positive_candidate','2026-12-28T03:17:00+09:00');
 const facility={map_evidence_state:'recent_positive_candidate',jobs:[j]};
 for(const [day,recent] of [['02',true],['05',false]]){
   const l=logic('2027-01-'+day+'T04:47:00+09:00');
   assert.equal(l.state(facility),'previous_positive_candidate');
   assert.equal(l.isRecentPositive(j),recent);
 }
});
test('positive older than seven days at publication uses its own observation date',()=>{
 const l=logic('2027-01-02T04:47:00+09:00');
 const j=job('stale_candidate','2026-12-20T10:00:00+09:00',true);
 const facility={map_evidence_state:'needs_review',last_checked_at:'2027-01-01',jobs:[j]};
 assert.equal(l.state(facility),'previous_positive_candidate');
 assert.equal(l.previousPositiveDate(facility),Date.parse(j.observed_at));
 assert.equal(l.isRecentPositive(j),false);
});
test('closed, unverified, missing-date and future evidence never becomes positive',()=>{
 const l=logic('2027-01-02T04:47:00+09:00'), iso='2026-12-28T03:17:00+09:00';
 for(const j of [job('historical_or_closed',iso,true),job('stale_candidate',iso,false),job('needs_review',iso),job('recent_positive_candidate','bad'),job('recent_positive_candidate','2028-01-01')]){
   assert.equal(l.state({map_evidence_state:'needs_review',jobs:[j]}),'needs_review');
   assert.notEqual(l.jobState(j),'previous_positive_candidate');
   assert.equal(l.isRecentPositive(j),false);
 }
});
