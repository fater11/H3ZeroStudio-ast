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
        if len(calls)==2:raise RuntimeError("offline")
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
