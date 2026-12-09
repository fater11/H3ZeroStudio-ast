"""Independent reviewer, surgical repair, and bounded verification."""
import json
import pytest
from h3s import h3s_review as R
from h3s import h3s_series as S


def fixture(n=3):
    plan=S.plan_beats("A singer finds her keys and dances.",n*8,beats=n,cut_every=1)
    rows=[]
    for i,b in enumerate(plan["beats"]):
        p=S.compile_scene_fields({
            "subject":"<Subject 1> Woman in red shoes.",
            "summary":f"She dances at location {i+1}.",
            "opening":"She stands near a window.",
            "action":f"She takes step number {i+1} and lifts the keys.",
            "ending":"She smiles at the camera.",
            "sound":"Room tone.",
            "music":"N/A"},plan,i)
        rows.append({"index":i,"prompt":p,"scene_state":{"hands":"keys"},"story_event":{"event":"dance"}})
    return plan,{"segments":rows},[[] for _ in rows]


def answer(messages, issues=()):
    data=json.loads(messages[1]["content"])
    return json.dumps({"checked":data["requested_indices"],"issues":list(issues)})


def issue(i,find,replacement,manual=False):
    return {"index":i,"severity":"critical","category":"props","message":"Keys should remain visible.",
            "find":find,"replace":replacement,"manual":manual}


def test_review_corrects_only_target_and_rechecks_neighbors():
    plan,w,refs=fixture(12)
    calls=[]
    def fetch(messages):
        indices=json.loads(messages[1]["content"])["requested_indices"]
        calls.append(indices)
        issues=[issue(3,"lifts the keys","keeps the keys in her right hand")] if len(calls)==1 else []
        return answer(messages,issues)
    result=R.review(plan,w,refs,fetch)
    report=result["review"]
    assert report["status"]=="passed" and report["cycles"]==1
    assert report["changed_indices"]==[3]
    assert calls==[list(range(8)),list(range(8,12)),[2,3,4]]
    assert result["written"]["segments"][0]==w["segments"][0]
    assert "scene_state" not in result["written"]["segments"][3]
    assert "lifts the keys" in w["segments"][3]["prompt"]
    assert report["changes"][0]["before"]==w["segments"][3]["prompt"]
    assert report["input_hash"]!=report["output_hash"]


def test_two_cycles_and_final_verification_even_if_model_keeps_suggesting():
    plan,w,refs=fixture()
    calls=[]
    def fetch(messages):
        calls.append(1)
        old=["lifts the keys","holds the keys","raises the keys"][len(calls)-1]
        new=["holds the keys","raises the keys","shows the keys"][len(calls)-1]
        return answer(messages,[issue(1,old,new)])
    result=R.review(plan,w,refs,fetch,max_cycles=99)
    assert len(calls)==3 and result["review"]["cycles"]==2
    assert result["review"]["status"]=="issues"
    assert "raises the keys" in result["written"]["segments"][1]["prompt"]


def test_disabled_auto_fix_and_manual_issue():
    plan,w,refs=fixture()
    def fetch(messages):return answer(messages,[issue(1,"lifts the keys","holds the keys")])
    r=R.review(plan,w,refs,fetch,auto_fix=False)
    assert r["review"]["cycles"]==0 and r["written"]["segments"]==w["segments"]
    def manual(messages):return answer(messages,[issue(1,"","",True)])
    r=R.review(plan,w,refs,manual)
    assert r["review"]["critical"]==1 and not r["review"]["changes"]


def test_locked_dialogue_timing_and_unknown_refs_rejected():
    plan,w,refs=fixture()
    p=w["segments"][1]["prompt"]
    p=p.replace("She smiles at the camera.",'At 1.000s: [singing] <d>[English] Hello</d>.\nShe smiles at the camera.')
    w["segments"][1]["prompt"]=p
    def fetch(messages):
        return answer(messages,[issue(1,"Hello","Goodbye"),issue(1,"1.000s","2.000s"),issue(1,"lifts the keys","lifts <Picture 99>")])
    r=R.review(plan,w,refs,fetch)
    assert r["written"]["segments"]==w["segments"]
    assert len(r["review"]["rejected"])==3


def test_failed_reverification_rolls_back():
    plan,w,refs=fixture()
    calls=[]
    def fetch(messages):
        calls.append(1)
        if len(calls)>=2:raise RuntimeError("offline")
        return answer(messages,[issue(1,"lifts the keys","holds the keys")])
    r=R.review(plan,w,refs,fetch)
    assert r["review"]["status"]=="incomplete" and r["review"]["rolled_back"]
    assert not r["review"]["complete"] and not r["review"]["changed_indices"]
    assert r["written"]["segments"]==w["segments"]


def test_static_only_never_claims_full_review_and_report_save(tmp_path,monkeypatch):
    from h3s import h3s_library as L
    plan,w,refs=fixture()
    r=R.review(plan,w,refs,None)
    assert r["review"]["status"]=="static_only" and not r["review"]["complete"]
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    relative=R.save_report(r["review"])
    saved=json.loads((tmp_path/L.ROOT/relative).read_text(encoding="utf-8"))
    assert saved["id"]==r["review"]["id"] and saved["file"]==relative
    assert "api_key" not in saved


def test_report_persists_with_built_project():
    plan,w,refs=fixture()
    r=R.review(plan,w,refs,lambda m:answer(m))
    project=S.build_project(plan,r["written"])
    assert project["stats"]["series"]["review"]["id"]==r["review"]["id"]


def test_missing_prompt_and_incomplete_model_response():
    plan,w,refs=fixture()
    with pytest.raises(ValueError,match="every prompt"):
        R.review(plan,{"segments":[]},refs)
    r=R.review(plan,w,refs,lambda m:'{"checked":[],"issues":[]}')
    assert r["review"]["status"]=="incomplete"

def test_adaptive_partial_coverage_twenty_segments():
    plan,w,refs=fixture(20)
    requests=[]
    def fetch(m):
        ids=json.loads(m[1]["content"])["requested_indices"]
        requests.append(ids)
        if len(requests)==1:
            return json.dumps({"checked":ids[:3][::-1],"issues":[]})
        return json.dumps({"checked":ids[::-1],"issues":[]})
    r=R.review(plan,w,refs,fetch)
    report=r["review"]
    assert report["complete"] and report["checked_indices"]==list(range(20))
    assert not report["unverified_indices"] and report["retries"]==1
    assert [i for batch in requests[1:] for i in batch]==list(range(3,20))
    assert report["cycles"]==0 and r["written"]["segments"]==w["segments"]


def test_adaptive_invalid_response_splits_without_accepting_bad_indices():
    plan,w,refs=fixture(20)
    requests=[]
    def fetch(m):
        ids=json.loads(m[1]["content"])["requested_indices"]
        requests.append(ids)
        if len(ids)>2:
            return json.dumps({"checked":ids+[999],"issues":[]})
        return answer(m)
    r=R.review(plan,w,refs,fetch)
    assert r["review"]["complete"] and r["review"]["retries"]==2
    assert [len(x) for x in requests[:3]]==[8,4,2]
    assert r["review"]["checked_indices"]==list(range(20))


def test_adaptive_incomplete_keeps_audit_and_real_progress():
    plan,w,refs=fixture(20)
    progress=[]
    def fetch(m):
        ids=json.loads(m[1]["content"])["requested_indices"]
        if ids[0]<8:return answer(m)
        return '{"checked":[],"issues":[]}'
    r=R.review(plan,w,refs,fetch,progress=progress.append)
    report=r["review"]
    assert report["status"]=="incomplete" and not report["rolled_back_indices"]
    assert report["checked_indices"]==list(range(8))
    assert report["unverified_indices"]==list(range(8,20))
    assert progress[-1]["phase"]=="incomplete" and progress[-1]["checked"]==8
    assert r["written"]["segments"]==w["segments"]


def test_reviewer_rejects_duplicate_indices_and_unchecked_issues():
    with pytest.raises(ValueError):
        R._parse('{"checked":[0,0],"issues":[]}',[0,1],allow_partial=True)
    with pytest.raises(ValueError):
        R._parse(json.dumps({"checked":[0],"issues":[issue(1,"a","b")]}),[0,1],allow_partial=True)


def test_speed_budget_compact_neighbors_and_exact_cache():
    plan,w,refs=fixture(12)
    prompts=[s["prompt"] for s in w["segments"]]
    standard=R._messages(plan,prompts,refs,[3],None,{},"","",[],mode="standard")
    deep=R._messages(plan,prompts,refs,[3],None,{},"","",[],mode="deep")
    assert len(standard[-1]["content"])<len(deep[-1]["content"])
    assert R.token_budget(standard)==768
    calls=[]
    checkpoints=[]
    def fetch(m):
        calls.append(m)
        return answer(m)
    scope=["test_speed_budget_unique","model"]
    r=R.review(plan,w,refs,fetch,cache_scope=scope,checkpoint=lambda x:checkpoints.append((x["status"],x["checks"])))
    assert r["review"]["complete"] and len(calls)==2
    assert checkpoints[-1][0]=="passed" and any(n>0 and s=="running" for s,n in checkpoints)
    r=R.review(plan,w,refs,fetch,cache_scope=scope)
    assert r["review"]["cache_hits"]==2 and r["review"]["requests"]==0 and len(calls)==2
    w["segments"][0]["prompt"]+="\nExtra description."
    R.review(plan,w,refs,fetch,cache_scope=scope)
    assert len(calls)>2


def test_standard_second_cycle_critical_only():
    plan,w,refs=fixture()
    calls=[]
    def fetch(m):
        calls.append(m)
        x=issue(1,"lifts the keys" if len(calls)==1 else "holds the keys","holds the keys" if len(calls)==1 else "shows the keys")
        x["severity"]="warning"
        return answer(m,[x])
    r=R.review(plan,w,refs,fetch,max_cycles=2)
    assert r["review"]["cycles"]==1 and len(calls)==2


def test_reference_role_reversal_detected():
    refs=["<Picture 1> role=appearance; subject=1","<Picture 2> role=face; subject=1"]
    specs=S.reference_specs(refs)
    assert S.role_conflict("the exact facial identity from <Picture 1>",specs)
    assert S.role_conflict("blue dress and white boots shown in <Picture 2>",specs)
    assert not S.role_conflict("the exact facial identity from <Picture 2> and blue dress shown in <Picture 1>.",specs)


def test_review_deadline_preserves_partial(monkeypatch):
    plan,w,refs=fixture(12)
    ticks=[0]
    monkeypatch.setattr(R.time,"monotonic",lambda:float(ticks[0]))
    def fetch(m):
        ticks[0]+=700
        return answer(m)
    report=R.review(plan,w,refs,fetch)["review"]
    assert report["status"]=="incomplete" and report["checked_indices"]==list(range(8))
    assert "time budget" in report["error"]


def test_partial_findings_survive_and_resume_only_missing():
    plan,w,refs=fixture(17)
    calls=[]
    def fetch(m):
        ids=json.loads(m[1]["content"])["requested_indices"]
        calls.append(ids)
        if ids==[16]:return '{"checked":[],"issues":[]}'
        return answer(m,[issue(3,"lifts the keys","holds the keys")] if 3 in ids else [])
    scope=["local","partial_test"]
    r=R.review(plan,w,refs,fetch,auto_fix=False,cache_scope=scope)
    assert r["review"]["checked_indices"]==list(range(16))
    assert r["review"]["critical"]==1
    assert r["review"]["unverified_indices"]==[16]
    assert not r["review"]["complete"]
    next_calls=[]
    def finish(m):
        next_calls.append(json.loads(m[1]["content"])["requested_indices"])
        return answer(m)
    result=R.review(plan,r["written"],refs,finish,auto_fix=False,cache_scope=scope,resume=r["review"])
    assert next_calls==[[16]]
    assert result["review"]["complete"] and result["review"]["critical"]==1
    assert result["review"]["resumed_indices"]==list(range(16))


def test_keep_independent_verified_repair_when_other_group_fails():
    plan,w,refs=fixture(12)
    calls=[]
    def fetch(m):
        ids=json.loads(m[1]["content"])["requested_indices"];calls.append(ids)
        if len(calls)<=2:return answer(m,[issue(i,"lifts the keys","holds the keys") for i in (1,9) if i in ids])
        if 9 in ids:return '{"checked":[],"issues":[]}'
        return answer(m)
    r=R.review(plan,w,refs,fetch)
    assert r["review"]["status"]=="incomplete"
    assert r["review"]["changed_indices"]==[1]
    assert r["review"]["rolled_back_indices"]==[9]
    assert "holds the keys" in r["written"]["segments"][1]["prompt"]
    assert "lifts the keys" in r["written"]["segments"][9]["prompt"]
    assert any(x["index"]==9 for x in r["review"]["issues"])


def test_resume_invalidated_when_script_or_model_changes():
    plan,w,refs=fixture(3)
    r=R.review(plan,w,refs,lambda m:answer(m),cache_scope=["local","m1"])
    calls=[]
    def fetch(m):
        calls.append(json.loads(m[1]["content"])["requested_indices"])
        return answer(m)
    R.review(plan,w,refs,fetch,cache_scope=["local","m2"],resume=r["review"])
    assert calls==[[0,1,2]]
    w["segments"][0]["prompt"]+=" Extra movement."
    R.review(plan,w,refs,fetch,cache_scope=["local","m1"],resume=r["review"])
    assert len(calls)==2
