import json
import pytest
from h3s import h3s_quality as Q, h3s_library as L, h3s_llm as M

def words(text):
    return [{"word":w,"start":i*.3,"end":i*.3+.2} for i,w in enumerate(text.split())]

def test_speech_alignment():
    lines=Q.expected_dialogue('wind <d>[Russian] Всё хорошо, Настя!</d> <d>[Russian] Идём домой.</d>')
    assert lines==["Всё хорошо, Настя!","Идём домой."]
    assert Q.speech_compare(lines,words("Все хорошо Настя идем домой"))["status"]=="matched"
    r=Q.speech_compare(lines,words("Все хорошо хорошо Настя идем"))
    assert r["status"]=="review" and r["wer"]==.4
    assert {x["kind"] for x in r["issues"]}=={"possible_repeat","missing"}
    missing=next(x for x in r["issues"] if x["kind"]=="missing")
    assert missing["before"] is None and missing["after"] is not None
    assert Q.speech_compare(lines,[])["status"]=="unverified"
    assert Q.speech_compare([],words("unrelated"))["status"]=="not_applicable"
    assert Q.speech_compare(["a "*601],[])["status"]=="unverified"

def test_visual_schema():
    x={"status":"review","summary":"Проверить руль","issues":[{"frame":3,"category":"geometry","confidence":"medium","observation":"Руль справа","suggestion":"Руль слева"}]}
    assert Q.visual_parse(json.dumps(x),5)["issues"][0]["frame"]==3
    x["issues"][0]["frame"]=6
    with pytest.raises(ValueError): Q.visual_parse(json.dumps(x),5)
    x["issues"][0]["frame"]=3
    x["status"]="no_issue_observed"
    with pytest.raises(ValueError): Q.visual_parse(json.dumps(x),5)

def test_report_is_bound_to_take(tmp_path,monkeypatch):
    monkeypatch.setattr(L,"_out",lambda:str(tmp_path))
    p=tmp_path/"h3labstudio"/"qa"
    p.mkdir(parents=True)
    (p/"seg_a.mp4").write_bytes(b"preview")
    ref={"filename":"seg_a.mp4","subfolder":"h3labstudio/qa","type":"output"}
    project={"id":"qa","settings":{"prompt":"street"},"segments":[{"id":"s","prompt":"<d>Привет</d>","result":{"key":"a","video":ref}}]}
    def save(): L._write_json(str(tmp_path/"h3labstudio"/"_projects"/"qa.json"),{"project":project})
    save()
    monkeypatch.setattr(Q,"_duration",lambda path:(3.,True))
    monkeypatch.setattr(Q,"speech_audit",lambda *a:Q.speech_compare(["Привет"],words("Привет")))
    r=Q.audit("qa","s","a","<d>Привет</d>")
    assert r["speech"]["status"]=="matched"
    assert Q.get_report("qa","s","a","<d>Привет</d>")==r
    project["settings"]["prompt"]="new street";save()
    assert Q.get_report("qa","s","a","<d>Привет</d>") is None
    with pytest.raises(ValueError):Q.audit("qa","s","b","<d>Привет</d>")
    def changed(*a):
        project["settings"]["prompt"]="changed during audit";save()
        return {"status":"matched"}
    monkeypatch.setattr(Q,"speech_audit",changed)
    with pytest.raises(ValueError,match="changed during audit"):Q.audit("qa","s","a","<d>Привет</d>")
    assert len(list((p/"quality").glob("*.json")))==1
    with pytest.raises(ValueError):Q._video_path("qa",dict(ref,subfolder="../outside"))

def test_strict_visual_never_falls_back(monkeypatch):
    messages=[{"role":"user","content":"check"}]
    monkeypatch.setattr(M,"_attachment_path",lambda x:None)
    with pytest.raises(ValueError): M._with_images(messages,[{"kind":"asset"}],strict=True)
    monkeypatch.setattr(M,"_attachment_path",lambda x:"dummy.jpg")
    monkeypatch.setattr(M,"_image_data_url",lambda x:"data:image/jpeg;base64,abc")
    calls=[]
    def reject(base,key,body,timeout):
        calls.append(body["messages"])
        raise M.ApiError("no vision",422)
        yield
    monkeypatch.setattr(M,"_stream_once",reject)
    with pytest.raises(M.ApiError):
        list(M.stream_chat(messages,attachments=[{"kind":"asset"}],strict_images=True,api_model="fake"))
    assert calls and all(isinstance(m[0]["content"],list) for m in calls)

def test_visual_uses_generated_frames(tmp_path,monkeypatch):
    ref={"filename":"seg_a.mp4","subfolder":"h3labstudio/qa","type":"output"}
    got={}
    def stream(messages,**kw):
        got.update(kw)
        yield "token",json.dumps({"status":"review","summary":"geometry","issues":[{"frame":3,"category":"geometry","confidence":"medium","observation":"steering wheel","suggestion":"left side"}]})
        yield "stats",{"finish":"stop"}
    monkeypatch.setattr(M,"stream_chat",stream)
    r=Q.visual_audit("qa",{"settings":{}},{"prompt":"driver","link":"cut"},{"video":ref},None,10,{"api_model":"fake"},[])
    assert got["strict_images"] and len(got["attachments"])==5
    assert r["issues"][0]["approx_time"]==5
    assert all(x["asset"]["file"]=="seg_a.mp4" for x in got["attachments"])


def test_quality_http_routes(monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from aiohttp import web
    from server import PromptServer
    from h3s import routes
    table=web.RouteTableDef()
    busy=[True]
    queue=SimpleNamespace(get_current_queue=lambda:([1] if busy[0] else [],[]))
    monkeypatch.setattr(PromptServer,"instance",SimpleNamespace(routes=table,prompt_queue=queue),raising=False)
    assert routes.register()
    calls=[]
    def audit(*args):
        calls.append(args)
        return {"speech":{"status":"matched"}}
    monkeypatch.setattr(Q,"audit",audit)
    monkeypatch.setattr(Q,"get_report",lambda *a:None)
    class Request:
        async def json(self):
            return {"id":"p","segment":"s","key":"a","prompt":"<d>Hi</d>","mode":"speech"}
    handler=next(r.handler for r in table if r.path=="/h3lab/quality/audit")
    assert asyncio.run(handler(Request())).status==400 and not calls
    busy[0]=False
    res=asyncio.run(handler(Request()))
    assert res.status==200 and json.loads(res.body)["data"]["speech"]["status"]=="matched"
    assert calls[0][:5]==("p","s","a","<d>Hi</d>","speech")
    handler=next(r.handler for r in table if r.path=="/h3lab/quality/report")
    assert json.loads(asyncio.run(handler(Request())).body)["data"] is None
