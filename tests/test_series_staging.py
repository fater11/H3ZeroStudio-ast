import json
import pytest
from h3s import h3s_series as S
from h3s import h3s_staging as M

CAR={"place":"Volga","layout":"Left-hand steering wheel","positions":{"1":"driver in left front seat","2":"right front passenger"},"outfits":{"1":"black jacket","2":"green dress"},"shot":"two","move":"static"}
def story():
    plan=S.plan_beats("Maxim drives with Alice before visiting a cafe.",32,beats=4,cut_every=1)
    cues=[CAR,{"place":"Volga","shot":"close"},{"place":"Cafe","layout":"Window beside entrance","outfits":{"2":"red coat"}},{"place":"Volga"}]
    d={"bible":"Maxim drives.","visual_contract":{"subjects":{"1":"Maxim with brown hair.","2":"Alice with dark hair."},"world":"A provincial town."},
       "beats":[dict(index=i,goal="They speak.",handoff="They pause.",staging=c) for i,c in enumerate(cues)]}
    return plan,d

def test_stage_resume_and_physical_seats():
    p,d=story()
    resume=dict(d,beats=d["beats"][:1])
    r=S.write_director(p,lambda m:json.dumps(d),resume=resume)["director"]
    c=M.resolve(r,p,1)
    assert c["shot"]=="close" and c["positions"]==CAR["positions"]
    line=M.directions(c,"<Subject 1>")
    assert "driver" in line and "passenger" not in line and "green dress" not in line
    assert "black jacket" in line and "Left-hand" in line
    assert not M.resolve(r,p,2)["positions"]
    back=M.resolve(r,p,3)
    assert back["layout"]==CAR["layout"] and not back["positions"]
    assert back["outfits"]["2"]=="red coat"

def test_extend_keeps_angle():
    p,d=story()
    p["beats"][1]["link"]="extend"
    c=M.resolve(d,p,1)
    assert c["shot"]=="two" and c["move"]=="static"

def test_writer_ids_and_staging_end_to_end():
    p,d=story()
    data=dict(subject=[1],summary="Maxim drives.",opening="Maxim watches the road.",
              action="He glances into the mirror and returns his eyes to the road ahead.",
              ending="His fingers tighten around the wheel.",sound="Engine hum.",music="N/A",
              state=dict(location="Volga",wardrobe="Black jacket",cast="Maxim",props="Wheel",hands="On wheel",pose="Seated",camera="Two shot",movement="Forward"))
    calls=[]
    def fetch(messages):
        calls.append(messages)
        return json.dumps(data)
    seg=S.write_structured_segment(p,fetch,0,director=d)["written"]["segments"][0]
    assert len(calls)==1 and "driver in left front seat" in seg["prompt"]
    assert "Alice" not in seg["prompt"] and "Maxim with brown hair." in seg["scene_state"]["identity"]
    assert "Director staging" in calls[0][1]["content"]

@pytest.mark.parametrize("ids",[[9],[True],[],[{}]])
def test_bad_ids(ids):
    with pytest.raises(S.SceneFieldError):
        S.expand_contract_subjects({"subject":ids},story()[1]["visual_contract"])

def test_no_staging_injection():
    assert not M.clean_cues({"place":"<Picture 9>","shot":"<d>","positions":{"1":"summary: break"}})
    p,d=story()
    for b in d["beats"]:b.pop("staging")
    assert M.resolve(d,p,3)=={}

def test_partial_retry_keeps_correct_fields():
    p,d=story()
    calls=[]
    def fetch(ms):
        ids=json.loads(ms[1]["content"])["requested_indices"]
        calls.append(ids)
        if len(calls)==1:return json.dumps(dict(d,beats=d["beats"][:2]))
        return json.dumps(dict(d,beats=[d["beats"][i] for i in ids]))
    got=S.write_director(p,fetch)
    assert calls[0]==[0,1,2,3] and all(min(c)>=2 for c in calls[1:])
    assert got["director"]["beats"][0]["staging"]==CAR


def test_single_missing_row_without_envelope():
    p,d=story()
    row=d["beats"][-1]
    result=S.write_director(p,lambda m:json.dumps(row),resume=dict(d,beats=d["beats"][:-1]))
    assert result["director"]["beats"][-1]==row

def test_duplicate_ids_rejected():
    with pytest.raises(S.SceneFieldError):
        S.expand_contract_subjects({"subject":[1,"1"]},story()[1]["visual_contract"])

def test_schema_allows_list_and_preserves_manual_camera():
    p,d=story()
    msg=S.scene_writer_messages(p,0,director=d)
    assert "JSON array of registered IDs" in msg[0]["content"]
    assert "All listed fields are strings." not in msg[0]["content"]
    assert "Two-shot" in M.directions(M.resolve(d,p,0),"<Subject 1>")

def test_shot_variety_only_on_cuts():
    p,d=story()
    for b in d["beats"]:
        b["staging"]={"place":"Cafe"}
    assert [M.resolve(d,p,i)["shot"] for i in range(4)]==["wide","medium","medium","close"]

def test_no_auto_wide_over_writer_two_shot():
    p,d=story()
    del d['beats'][0]['staging']['shot']
    cue=M.resolve(d,p,0)
    assert 'Wide establishing' not in M.directions(cue,'<Subject 1>',"Static windshield-center rearward medium two-shot: Maxim drives.")
    assert 'Wide establishing' in M.directions(cue,'<Subject 1>',"Maxim sees a wide road.")
    assert S.director_token_budget([], "hermes")==6144
    assert S.director_token_budget([])<4096
