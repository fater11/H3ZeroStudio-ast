import copy,json
from pathlib import Path
import pytest
from h3s import h3s_queue_results as Q,h3s_library as L,h3s_core as C

def test_persist_queue_result_and_prevent_old_autosave(tmp_path,monkeypatch):
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    p=C.normalize_project({"id":"queue-test","segments":[{"id":"s1","prompt":"one","frames":124},{"id":"s2","prompt":"two","frames":124}]})
    saved=copy.deepcopy(p)
    L.project_save(saved,{"done":0})
    p["run"]["client_token"]="pqtest"
    p["queue_sigs"]={"full":["sig1","sig2"]}
    root=Path(L.project_root("queue-test"))
    root.mkdir(exist_ok=True,parents=True)
    for i in range(2):
        f=root/f"seg_{i}.mp4";f.write_bytes(b"video")
        res={"index":i,"kind":"full","key":f"test{i}","seg_key":f"test{i}","video":{"filename":f.name,"type":"output","subfolder":"h3labstudio/queue-test"}}
        Q.record(json.dumps(p),"h3lab-project-pqtest",res)
        assert L.project_find("queue-test")["meta"]["done"]==i+1
    assert len(Q.receipts("queue-test")[0]["results"])==2
    stale=copy.deepcopy(saved)
    L.project_save(stale,{"done":0})
    assert L.project_find("queue-test")["meta"]["done"]==2
    assert L.project_get("queue-test")["segments"][0]["result"]["sig"]=="sig1"
    edited=copy.deepcopy(saved);edited["segments"][0]["prompt"]="new prompt"
    L.project_save(edited,{"done":0})
    assert L.project_get("queue-test")["segments"][0]["prompt"]=="new prompt"
    assert not L.project_get("queue-test")["segments"][0].get("result")
    (root/"seg_0.mp4").unlink()
    assert len(Q.receipts("queue-test")[0]["results"])==1
