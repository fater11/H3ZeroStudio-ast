"""Director, writer and reviewer use the same reference-derived visual contract."""
import copy
import json
import pytest
from h3s import h3s_series as S
from h3s import h3s_review as R

REFS=["<Picture 1> - role=face; subject=1","<Picture 2> - role=appearance; subject=1"]
DRESS="The same adult singer with light eyes, long light-brown waves, calf-length emerald velvet dress with white fur trim, gold belt and white boots."
CONTRACT={"subjects":{"1":DRESS,"2":"An older bearded Santa in a red velvet coat and black boots."},"world":"A fixed circular stage and giant fir, four hares, two snowmen at stage right."}
STATE={"location":"Circular wooden stage","wardrobe":"Emerald velvet dress and white boots","cast":"Singer and four hares","props":"Fixed fir and DJ booth","hands":"Both empty","pose":"Front-facing mid-step","camera":"Medium-wide, moving left","movement":"Side step left","lighting":"Warm gold and emerald"}
def plan():
    return S.plan_beats("Singer dances with Santa.",16,beats=2,cut_every=2)
def director(p):
    return {"bible":"Same singer and forest stage.","beats":[{"index":i,"goal":"She advances the dance.","handoff":"She remains in motion."} for i in range(len(p["beats"]))],"visual_contract":copy.deepcopy(CONTRACT)}
def fields(**overrides):
    data={"subject":"<Subject 1>: "+DRESS,"summary":"The singer dances.","opening":"She continues a side step.","action":"She raises her right hand and performs a small side step with a smile.","ending":"She lowers her hand while continuing the step.","sound":"Natural ambience.","music":"N/A","state":dict(STATE),"opening_state":dict(STATE)}
    data.update(overrides)
    return data

def test_reference_contract_is_preserved_through_director_resume():
    p=plan();d=director(p)
    got=S.write_director(p,lambda m:json.dumps(d),refs=REFS)
    assert got["director"]["visual_contract"]==CONTRACT
    messages=S.scene_writer_messages(p,0,refs=REFS,director=got["director"])
    assert DRESS in messages[1]["content"]
    assert "IMMUTABLE DIRECTOR VISUAL CONTRACT" in messages[1]["content"]
    resume={"bible":d["bible"],"beats":[d["beats"][0]],"visual_contract":copy.deepcopy(CONTRACT)}
    def fetch(messages):
        info=json.loads(messages[1]["content"])
        assert info["established_visual_contract"]==CONTRACT
        return json.dumps({"bible":"Different dress.","beats":[d["beats"][1]],"visual_contract":{"subjects":{"1":"A short sequin dress."}}})
    got=S.write_director(p,fetch,refs=REFS,resume=resume)
    assert got["director"]["visual_contract"]==CONTRACT

def test_director_recovers_missing_contract_for_typed_references():
    p=plan();d=director(p);calls=[]
    def fetch(messages):
        body=json.loads(messages[1]["content"]);calls.append(body)
        if "required_subject_ids" in body:return json.dumps({"visual_contract":CONTRACT})
        return json.dumps({"bible":d["bible"],"beats":d["beats"]})
    got=S.write_director(p,fetch,refs=REFS)
    assert len(calls)==2 and got["director"]["visual_contract"]==CONTRACT

def test_writer_rejects_dress_drift_and_repairs_only_needed_fields():
    p=plan();d=director(p);calls=[]
    bad=fields(subject="<Subject 1>: A singer wearing a short emerald sequin dress, cape and silver boots.")
    good=fields()
    def fetch(messages):
        calls.append(messages)
        return json.dumps(bad if len(calls)==1 else {k:good[k] for k in ("subject","state","opening_state")})
    result=S.write_structured_segment(p,fetch,0,refs=REFS,director=d)
    assert result["attempts"]==2
    assert DRESS in result["written"]["segments"][0]["prompt"]
    assert "canonical description" in calls[1][-1]["content"]

def test_extend_opening_state_must_match_previous_end():
    p=plan();d=director(p);p["beats"][1]["link"]="extend"
    bad=fields(opening_state={**STATE,"wardrobe":"Sequin dress and silver boots","cast":"Singer and six hares"})
    calls=[]
    def fetch(messages):
        calls.append(messages)
        return json.dumps(bad if len(calls)==1 else fields())
    result=S.write_structured_segment(p,fetch,1,refs=REFS,director=d,state=STATE)
    assert result["attempts"]==2
    assert "wardrobe, cast" in calls[1][-1]["content"]
    assert result["written"]["segments"][0]["scene_opening"]==STATE

def test_reviewer_sees_passport_and_planned_event_and_rejects_drift():
    p=plan();d=director(p)
    prompts=[S.compile_scene_fields(fields(),p,i,REFS,visual_contract=CONTRACT) for i in range(2)]
    prompts[1]=prompts[1].replace(DRESS,"A short emerald sequin dress and silver boots.")
    issues=R.static_issues(p,prompts,[REFS,REFS],None,d)
    assert any(x["index"]==1 and x["category"]=="identity" and x["severity"]=="critical" for x in issues)
    context=json.loads(R._messages(p,prompts,[REFS,REFS],[1],None,d,"","",issues)[1]["content"])
    assert context["director"]["visual_contract"]==CONTRACT
    assert context["segments"][-1]["director_event"]["goal"]==d["beats"][1]["goal"]
    with pytest.raises(ValueError,match="placeholder"):
        R._parse(json.dumps({"checked":[1],"issues":[{"index":1,"severity":"critical","category":"identity","message":"Explain concrete defect in Russian","manual":True}]}),[1])

def test_recorded_lyrics_exact_timestamps_and_occurrences():
    p=plan();b=p["beats"][0];b["timed_lyrics"]=[{"text":"Hello winter","t":1.25,"verified":True},{"text":"Hello winter","t":3.5,"verified":True}]
    song={"lang":"English"}
    prompt=S.compile_scene_fields(fields(),p,0,REFS,song,visual_contract=CONTRACT)
    assert not S.exact_song_cue_issues(prompt,b)
    for wrong in (prompt.replace("At 1.250s","At 1.350s"),prompt.replace("At 3.500s: [singing] <d>[English] Hello winter</d>.",""),prompt.replace("overall_soundscape:","At 5.000s: [singing] <d>[English] Extra words</d>.\noverall_soundscape:")):
        assert S.exact_song_cue_issues(wrong,b)

def test_invalid_contract_cannot_inject_shot_local_reference():
    with pytest.raises(ValueError,match="shot-local"):
        S.normalize_visual_contract({"subjects":{"1":"Woman from <Picture 1>."}})


def test_director_required_contract_supports_characterless_film():
    p=S.plan_beats("Snow falls on a forest clearing.",8,beats=1)
    d={"bible":"Snowy forest.","beats":[{"index":0,"goal":"Snow drifts through the trees.","handoff":"The lantern glows."}]}
    world={"subjects":{},"world":"Fixed snowy clearing, amber lantern and blue evening light."}
    calls=[]
    def fetch(messages):
        calls.append(messages)
        return json.dumps(d if len(calls)==1 else {"visual_contract":world})
    got=S.write_director(p,fetch,require_visual_contract=True)
    assert got["director"]["visual_contract"]==world and len(calls)==2

def test_missing_required_contract_is_not_accepted():
    p=plan()
    d={"bible":"Singer.","beats":director(p)["beats"]}
    with pytest.raises(ValueError,match="incomplete visual contract"):
        S.write_director(p,lambda m:json.dumps(d),require_visual_contract=True)

def test_missing_image_is_not_described_as_visual_evidence(monkeypatch):
    from h3s import h3s_llm as L
    monkeypatch.setattr(L,"_attachment_path",lambda item:None)
    m=[{"role":"system","content":"Return visual_contract"},{"role":"user","content":"Describe the singer."}]
    out=L._with_images(m,[{"kind":"asset","token":"<Picture 1>","asset":{"file":"missing.png"}}])
    assert "actual image payloads available for none" in out[-1]["content"]
    assert "could not be loaded" in out[-1]["content"]
    assert m[-1]["content"]=="Describe the singer."

def test_subject_renumbering_rejected():
    assert S.contract_subject_issues("<Subject 7>: "+DRESS,CONTRACT)

def test_writer_expands_canonical_marker_without_llm_copy_or_retry():
    p=plan();d=director(p);calls=[]
    def fetch(messages):
        calls.append(messages)
        return json.dumps(fields(subject="<Subject 1>"))
    result=S.write_structured_segment(p,fetch,0,refs=REFS,director=d)
    seg=result["written"]["segments"][0]
    assert len(calls)==result["attempts"]==1
    assert "<Subject 1>: "+DRESS in seg["prompt"]
    assert seg["scene_state"]["identity"]=="<Subject 1>: "+DRESS
    assert "<Subject 2>:" not in seg["prompt"]

def test_unknown_bare_canonical_marker_is_not_invented():
    with pytest.raises(ValueError,match="Unknown canonical Subject ID"):
        S.compile_scene_fields(fields(subject="<Subject 9>"),plan(),0,REFS,visual_contract=CONTRACT)
