"""Isolated real GPU music / resume benchmark. Requires an idle ComfyUI.
Source project is read only. Never interrupts or clears another queue.
Each request generates only the next clip; final assemble is explicit.
"""
import argparse,copy,json,time,uuid,urllib.request,urllib.parse
from pathlib import Path

API="http://127.0.0.1:8188"
OUT=Path(__file__).with_name("series_gpu_resume_bench_result.json")

def api(path,data=None):
    req=urllib.request.Request(API+path,data=None if data is None else json.dumps(data,ensure_ascii=False).encode("utf8"),
        headers={"Content-Type":"application/json"} if data is not None else {})
    with urllib.request.urlopen(req,timeout=20) as r:return json.load(r)

def idle():
    q=api("/queue")
    return not (q.get("queue_running") or q.get("queue_pending"))

def save(report):
    tmp=OUT.with_suffix(".tmp");tmp.write_text(json.dumps(report,indent=2,ensure_ascii=True),encoding="utf8");tmp.replace(OUT)

def execute(project,operation,index=None):
    if not idle():raise RuntimeError("ComfyUI busy; no test submitted")
    p=copy.deepcopy(project)
    p["run"]={"operation":operation,"kind":"full"}
    if index is not None:p["run"].update(only=index,upto=index)
    else:p["run"].update(export_full=True)
    job=api("/prompt",{"prompt":{"88":{"class_type":"ZL_H3ZeroStudioLab","inputs":{"project":json.dumps(p,ensure_ascii=False)}}},
        "client_id":"h3lab-isolated-gpu-"+uuid.uuid4().hex})
    pid=job["prompt_id"];started=time.monotonic()
    print("QUEUED",operation,index,pid,flush=True)
    while time.monotonic()-started<7200:
        time.sleep(8)
        row=api("/history/"+pid).get(pid)
        if not row:continue
        status=row.get("status",{}).get("status_str")
        if status not in ("success","error"):continue
        events=row.get("status",{}).get("messages") or []
        begin=next((x[1].get("timestamp") for x in events if x[0]=="execution_start"),None)
        end=next((x[1].get("timestamp") for x in reversed(events) if x[0] in ("execution_success","execution_error")),None)
        error=next((x[1].get("exception_message") for x in reversed(events) if x[0]=="execution_error"),None)
        return {"operation":operation,"index":index,"prompt_id":pid,"status":status,
                "runtime_s":round((end-begin)/1000,2) if begin is not None and end is not None else round(time.monotonic()-started,2),
                "error":str(error or "")[:600],"outputs":len(row.get("outputs") or {})}
    return {"operation":operation,"index":index,"prompt_id":pid,"status":"timeout"}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--project",required=True)
    args=parser.parse_args()
    if not idle():print("BLOCKED_BUSY_GPU",flush=True);return 2
    source=api("/h3lab/project?id="+urllib.parse.quote(args.project))["data"]
    if not (source.get("audio") or {}).get("clips"):raise ValueError("Source must have a real music track")
    if any(not s.get("prompt","").strip() for s in source["segments"]):raise ValueError("Source has incomplete prompts")
    p=copy.deepcopy(source)
    p["id"]="h3bench_music_"+uuid.uuid4().hex[:12];p["name"]="Isolated GPU music and resume benchmark"
    for key in ("assistant","result","stats","run"):p.pop(key,None)
    p["settings"].update(cache=True,quality="final",preview_suppress=True)
    for s in p["segments"]:
        for key in ("result","takes","active_take","pin","freeze","approved","ar","fr"):s.pop(key,None)
    report={"project":p["id"],"source":args.project,"rows":[]};save(report)
    for i,seg in enumerate(p["segments"]):
        if not idle():report["blocked"]="Another queue became active";save(report);return 2
        row=execute(p,"generate",i);row["frames"]=seg["frames"]
        report["rows"].append(row);save(report);print("DONE",row,flush=True)
        if row["status"]!="success":return 1
    row=execute(p,"assemble");report["rows"].append(row);save(report);print("DONE",row,flush=True)
    return 0 if row["status"]=="success" else 1

if __name__=="__main__":raise SystemExit(main())
