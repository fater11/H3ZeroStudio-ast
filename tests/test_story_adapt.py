"""Take-aware Story proposal: CPU-only, no external model or generation."""
import copy
import json
import pytest
from h3s import h3s_story_adapt as story
from h3s import h3s_llm as llm

SOURCE="""subject_definitions:
<Subject 1> is the man in <Picture 1>.
summary:
A short scene continues.
retention_analysis:
<Picture 1> appearance.
detailed_description:
[Shot 1] At 00:01.000 the man walks. <d>[English] Hello.</d>
overall_soundscape:
Quiet room.
non_diegetic_music:
N/A"""
PROPOSED=SOURCE.replace("the man walks", "the man lowers his raised hand, then walks")
OBS={k:"unknown" for k in story._FIELDS}

def test_story_protected_fields_and_locked_beat():
    assert story.validate_candidate(SOURCE,PROPOSED)==PROPOSED
    for bad in [PROPOSED.replace("Hello.","Goodbye."),PROPOSED.replace("<Picture 1>","<Picture 2>"),
                PROPOSED.replace("00:01.000","00:02.000"),PROPOSED.replace("Quiet room.","Loud music."),
                PROPOSED.replace("N/A","Score"),PROPOSED.replace("the man in","a woman in")]:
        with pytest.raises(ValueError):story.validate_candidate(SOURCE,bad)
    msg=story.make_messages(SOURCE,"A fixed beat",{})
    assert json.loads(msg[-1]["content"])["locked_beat"]=="A fixed beat"

def test_story_route_logic_uses_two_actual_tail_frames(tmp_path,monkeypatch):
    previous={"id":"s1"}
    target={"id":"s2","prompt":SOURCE,"link":"extend"}
    project={"id":"p","settings":{},"segments":[previous,target]}
    result={"key":"k","video":{"filename":"old.mp4","subfolder":"h3labstudio/p"}}
    monkeypatch.setattr(story.qa,"_snapshot",lambda *a:(project,previous,result,tmp_path/"old.mp4",None,"fp"))
    monkeypatch.setattr(story.qa,"_duration",lambda path:(10.0,True))
    monkeypatch.setattr(story.lib,"project_root",lambda pid:str(tmp_path))
    def save(path,obj):
        from pathlib import Path
        f=Path(path);f.parent.mkdir(exist_ok=True);f.write_text(json.dumps(obj),encoding="utf-8")
    monkeypatch.setattr(story.lib,"_write_json",save)
    def fetch(messages,**kw):
        assert kw["strict_images"] is True
        assert [x["token"] for x in kw["attachments"]]==["PRECEDING_TAIL_1","PRECEDING_TAIL_2"]
        assert [x["t"] for x in kw["attachments"]]==[9.45,9.92]
        assert all(x["asset"]["file"]=="old.mp4" for x in kw["attachments"])
        assert json.loads(messages[-1]["content"])["locked_beat"]=="Keep walking"
        return json.dumps({"status":"review","observed":OBS,"candidate":PROPOSED,"warnings":[]})
    monkeypatch.setattr(llm,"collect_chat",fetch)
    original=copy.deepcopy(project)
    result=story.propose("p","s1","k","previous","s2",SOURCE,"Keep walking",{"api_model":"mock"})
    assert result["candidate"]==PROPOSED and result["locked_beat"]=="Keep walking"
    assert project==original
    assert (tmp_path/"quality"/("story_"+result["report_id"]+".json")).is_file()

def test_story_refuses_locked_and_stale_target(tmp_path,monkeypatch):
    previous={"id":"s1"}
    target={"id":"s2","prompt":SOURCE,"link":"extend","locked":True}
    project={"id":"p","segments":[previous,target]}
    result={"key":"k","video":{"filename":"old.mp4","subfolder":"h3labstudio/p"}}
    monkeypatch.setattr(story.qa,"_snapshot",lambda *a:(project,previous,result,tmp_path/"old.mp4",None,"fp"))
    with pytest.raises(ValueError,match="unlocked"):
        story.propose("p","s1","k","previous","s2",SOURCE,cfg={"api_model":"mock"})
    target["locked"]=False
    monkeypatch.setattr(story.qa,"_duration",lambda path:(10.0,True))
    def changed(*a,**kw):
        target["prompt"]="changed by user"
        return json.dumps({"status":"review","observed":OBS,"candidate":PROPOSED,"warnings":[]})
    monkeypatch.setattr(llm,"collect_chat",changed)
    with pytest.raises(ValueError,match="changed"):
        story.propose("p","s1","k","previous","s2",SOURCE,cfg={"api_model":"mock"})
    assert not (tmp_path/"quality").exists()

def test_locked_director_rows_are_not_rewritten():
    from h3s import h3s_series as series
    plan=series.plan_beats("A man walks",20,beats=3,cut_every=0)
    locked={"index":1,"goal":"Keep a locked event.","handoff":"Preserve this exact end."}
    asked=[]
    def fetch(messages):
        info=json.loads(messages[1]["content"])
        ids=info["requested_indices"];asked.extend(ids)
        assert locked in info["approved_plan"]
        return json.dumps({"bible":"One man walks.","beats":[{"index":i,"goal":"Visible event "+str(i),"handoff":"Next state."} for i in ids]})
    answer=series.write_director(plan,fetch,locked_beats=[locked])
    assert 1 not in asked
    assert answer["director"]["beats"][1]["goal"]==locked["goal"]
    assert answer["director"]["beats"][1]["handoff"]==locked["handoff"]
