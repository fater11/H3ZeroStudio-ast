"""Read-only project writer benchmark and controlled model comparison.
No project or GPU changes. Results are saved incrementally, without credentials or prompts.
"""
import argparse,json,sys,time,urllib.request,urllib.parse
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tests"))
import conftest
from h3s import h3s_series as S,h3s_llm as L,h3s_core as C

def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8188"+path,timeout=10) as r:
        return json.load(r)

def real_plan(project):
    p=C.normalize_project(project)
    items=C.plan(p)
    beats=[]; summaries=[]
    for i,(seg,it) in enumerate(zip(p["segments"],items)):
        original=seg.get("prompt") or ""
        summary=S._section_body(original,"summary:") or original[:700]
        # Strip previous slot numbers: current refs are authoritative.
        import re
        summary=re.sub(r"<(?:Picture|Video|Audio) \d+>","reference",summary)
        summaries.append(summary[:600])
        frames=int(it["frames"]);overlap=int(it.get("overlap",0))
        beats.append({"index":i,"frames":frames,"overlap":overlap,"new_frames":frames-overlap,
          "start_frame":int(it["start"])+overlap,"link":it["link"],"new_scene":it["link"]=="cut",
          "seconds":round((frames-overlap)/C.FPS,3),"role":seg.get("name") or "Story beat",
          "lyrics":[]})
    total=sum(b["new_frames"] for b in beats)
    plan={"idea":str(p.get("name") or "Film")+"\n"+"\n".join(f"{i+1}. {x}" for i,x in enumerate(summaries)),
          "beats":beats,"seconds":total/C.FPS,"frames":total,
          "width":p["settings"]["width"],"height":p["settings"]["height"]}
    return p,plan

def reference_notes(p,i):
    seg=p["segments"][i]; refs=[]
    for kind,assets in (("Picture",C.ordered_refs(p,seg)),("Video",C.video_refs(p,seg)[:C.MAX_REF_VIDEOS]),
                        ("Audio",C.audio_refs(p,seg)[:C.MAX_REF_AUDIOS])):
        for j,a in enumerate(assets,1):refs.append(f"<{kind} {j}> - "+str(a.get("name") or a.get("category") or "reference")[:200])
        if kind=="Picture" and C.continuity_picture(p,i):refs.append(f"<Picture {len(assets)+1}> - previous segment's final frame, continuity only")
    for row in C.card_labels(p,seg,i):
        for kind,key in (("Picture","image"),("Video","video"),("Audio","audio")):
            for j in row[key]:refs.append(f"<{kind} {j}> - "+str(row["snap"].get("subject_name") or row["snap"].get("name") or "character")[:200])
    return refs

def run(cfg,model,plan,notes,report,name,extra_for=lambda i:"",song=None):
    rows=[];calls=0;started=time.monotonic();history=[];events=[]
    def fetch(messages):
        nonlocal calls
        calls+=1
        return L.collect_chat(messages,api_base_url=cfg.get("api_base",""),api_key=cfg.get("api_key",""),
            api_model=model,temperature=.35,max_tokens=4096,thinking=False,max_output_chars=24000,stream_timeout=90)
    result={"name":name,"model":model,"requested":len(plan["beats"]),"director_ok":False,"rows":rows}
    report["runs"].append(result)
    def save():
        result.update(calls=calls,elapsed=round(time.monotonic()-started,2),passed=sum(x["ok"] for x in rows),
                      first=sum(x["ok"] and x["attempts"]==1 for x in rows))
        tmp=OUT.with_suffix(".tmp");tmp.write_text(json.dumps(report,ensure_ascii=True,indent=2),encoding="utf8");tmp.replace(OUT)
    try:
        d=S.write_director(plan,fetch,profile="music" if song else "film",song=song)
        director=d["director"];result["director_ok"]=True;result["director_attempts"]=d["attempts"]
    except Exception as e:
        director=None;result["director_error"]=type(e).__name__
    print("DIRECTOR",name,model,result["director_ok"],flush=True);save()
    previous="";state=None
    for b in plan["beats"]:
        i=b["index"];t=time.monotonic()
        try:
            r=S.write_series(plan,fetch=fetch,only=i,structured=True,allow_fallback=False,
                refs=notes(i),song=song,language="Russian",profile="music" if song else "film",director=director,
                state=state if b["link"]=="extend" else None,previous_prompt=previous if b["link"]=="extend" else "",
                extra=extra_for(i),scene_history=events,hints=S.adaptive_writer_hints(history))
            seg=r["written"]["segments"][0];p=seg["prompt"]
            assert not S.check_prompt_rules(p,continuation=bool(b["overlap"]))
            assert not S.check_local_times(p,b)
            if song:assert not S.missing_song_lines(p,b)
            rows.append({"index":i,"ok":True,"attempts":r["attempts"],"seconds":round(time.monotonic()-t,2),
                         "warnings":len(seg["writer_metrics"]["warnings"])})
            history.append(seg["writer_metrics"]);events.append({"index":i,**seg["story_event"]})
            previous=p;state=seg["scene_state"]
        except Exception as e:
            rows.append({"index":i,"ok":False,"attempts":0,"seconds":round(time.monotonic()-t,2),"error":type(e).__name__})
            previous="";state=None
        save();print("CLIP",name,model,rows[-1],flush=True)
    print("RESULT",name,model,result["passed"],result["first"],result["requested"],result["elapsed"],flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--project",required=True)
    parser.add_argument("--compare",action="append",default=[])
    args=parser.parse_args([x for x in sys.argv[1:] if x!="--cpu"])
    cfg=get("/h3lab/assist/defaults").get("values",{})
    OUT=Path(__file__).with_name("series_writer_project_bench_result.json")
    report={"runs":[]}
    p,plan=real_plan(get("/h3lab/project?id="+urllib.parse.quote(args.project))["data"])
    print("REAL_PROJECT",p["id"],len(plan["beats"]),flush=True)
    run(cfg,cfg["api_model"],plan,lambda i:reference_notes(p,i),report,"real_project",
        extra_for=lambda i:"Keep this existing scene's event and original dialogue as source material, not its formatting: "+p["segments"][i]["prompt"][:3500])
    lyrics="[Verse]\n[0:01] Я иду домой\n[0:09] Свет горит\n[Chorus]\n[0:17] Мы вместе\n[0:25] Снова танцую\n[0:33] Город спит\n[0:41] Новый день"
    song={"lang":"Russian"}
    plan=S.plan_song("A singer in a yellow coat travels across a sunny city square, waves to a friend, dances at a fountain and returns home.",48,lyrics=lyrics,beats=6,w=960,h=544)
    for model in dict.fromkeys([cfg["api_model"],*args.compare]):
        run(cfg,model,plan,lambda i:["<Picture 1> - singer in a yellow coat"],report,"controlled_ru_music",song=song)
