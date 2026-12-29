import json
import shutil
import subprocess
from pathlib import Path
import pytest
from h3s import h3s_core as C,h3s_visual_memory as M,h3s_quality as Q,h3s_library as L,h3s_projfiles as P

def test_capture_real_video(tmp_path,monkeypatch):
    import av
    import numpy as np
    from PIL import Image
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    monkeypatch.setattr(P,"_out",lambda:str(tmp_path))
    root=tmp_path/"h3labstudio"/"qa"
    root.mkdir(parents=True)
    path=root/"preview.mp4"
    with av.open(str(path),"w") as c:
        st=c.add_stream("mpeg4",rate=24);st.width=64;st.height=64;st.pix_fmt="yuv420p"
        for i in range(24):
            frame=av.VideoFrame.from_ndarray(np.full((64,64,3),i*10,dtype=np.uint8),format="rgb24")
            for packet in st.encode(frame):c.mux(packet)
        for packet in st.encode():c.mux(packet)
    project={"id":"qa","segments":[{"id":"s","prompt":"test","result":{"key":"k","video":{"filename":"preview.mp4","subfolder":"h3labstudio/qa","type":"output"}}}]}
    L._write_json(str(tmp_path/"h3labstudio"/"_projects"/"qa.json"),{"project":project})
    a=M.capture("qa","s","k","test",.5,"wardrobe","coat")
    assert a["memory"]["time"]==.5
    with Image.open(tmp_path/a["subfolder"]/a["file"]) as im:
        assert im.size==(64,64) and 110<=np.array(im).mean()<=125
    with pytest.raises(ValueError):M.capture("qa","s","wrong","test",.5,"wardrobe")
    with pytest.raises(ValueError):M.capture("qa","s","k","test",2,"wardrobe")

def test_memory_python_js_parity(tmp_path):
    p={"id":"mem","story_bible":{"text":"Story","states":{"s":"Coat"}},"assets":[{"id":"a","file":"a.png","category":"character"},{"id":"m","file":"m.png","category":"other","memory":{"role":"wardrobe","note":"Coat <tag>","segment":"earlier","key":"k","time":1.5}}],"segments":[{"id":"s","frames":124,"refs":["a","m"],"prompt":"<Picture 1>"}]}
    py=C.normalize_project(p)
    assert "Visual memory <Picture 2>: retain wardrobe only (Coat tag)" in C.compose_prompt(py,0)
    assert py["story_bible"]["states"]["s"]=="Coat"
    node=shutil.which("node")
    if not node:pytest.skip("node unavailable")
    uri=(Path(__file__).resolve().parents[1]/"web/js/h3s_core.js").as_uri()
    script=tmp_path/"parity.mjs"
    script.write_text("import * as C from "+json.dumps(uri)+";\nconst p=C.normalizeProject("+json.dumps(p)+");console.log(JSON.stringify([p.story_bible,p.assets,C.composePrompt(p,0),C.segmentSigs(p)]));",encoding="utf-8")
    r=subprocess.run([node,str(script)],capture_output=True,text=True,encoding="utf-8",timeout=20)
    assert r.returncode==0,r.stderr
    b,a,prompt,sigs=json.loads(r.stdout)
    assert b==py["story_bible"] and a==py["assets"] and prompt==C.compose_prompt(py,0)
    assert len(sigs)==1
    old=C.segment_keys(py)
    py["assets"][1]["memory"]["note"]="Changed coat"
    assert C.segment_keys(py)!=old


def test_face_similarity():
    from h3s import h3s_face_quality as F
    assert F.compare([1,0],[[0,1],[1,0],[-1,0],[0,0],[1,2,3]])==[1.,0.,-1.]
    with pytest.raises(ValueError):F.compare([0,0],[[1,0]])

def test_face_qa_dispatch(tmp_path,monkeypatch):
    from h3s import h3s_face_quality as F
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    root=tmp_path/"h3labstudio"/"qa";root.mkdir(parents=True)
    (root/"preview.mp4").write_bytes(b"test")
    p={"id":"qa","segments":[{"id":"s","prompt":"test","result":{"key":"k","video":{"filename":"preview.mp4","subfolder":"h3labstudio/qa","type":"output"}}}]}
    L._write_json(str(tmp_path/"h3labstudio"/"_projects"/"qa.json"),{"project":p})
    monkeypatch.setattr(Q,"_duration",lambda path:(3,False))
    monkeypatch.setattr(F,"audit",lambda path,p,s,duration,asset_id:{"status":"measured","reference_id":asset_id})
    r=Q.audit("qa","s","k","test","face",{"asset_id":"hero"})
    assert r["face"]["reference_id"]=="hero"
    assert Q.get_report("qa","s","k","test")==r


def test_continuation_dialogue_music_advisory():
    from h3s import h3s_series as S
    previous="detailed_description:\n<d>[Russian] Мы уже были в этом доме.</d>\nnon_diegetic_music:\nQuiet strings continue."
    current="detailed_description:\n<d>[Russian] Мы уже были в этом доме!</d>\nnon_diegetic_music:\nMusic starts with quiet strings."
    assert len(S.continuation_prompt_warnings(previous,current,True))==2
    assert S.continuation_prompt_warnings(previous,current,False)==[]
    assert S.continuation_prompt_warnings(previous,current,True,song={"lyrics":"repeat"})==[]
    assert S.continuation_prompt_warnings(previous,"<d>Да.</d>\nnon_diegetic_music:\nQuiet strings continue.",True)==[]
