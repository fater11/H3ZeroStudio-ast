"""Measure real Series writer acceptance, without GPU generation.

Run from the repository with embedded Python. Defaults to the configured assistant.
Optional --model values compare models on the same configured endpoint.
Reports counts, attempts and latency; never prints connection credentials.
"""
import argparse
import json
import sys
import time
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tests"))
import conftest
from h3s import h3s_series as S,h3s_llm as L

def benchmark(cfg,model,count):
    scenarios=[
        ("A woman leaves a cafe. She opens a yellow umbrella. She crosses a sunlit square. "
         "She catches a falling scarf. She returns it to its owner. They exchange a smile. "
         "She notices a street musician. She taps her feet. She walks past a fountain. "
         "She reaches a garden gate and waves goodbye.",False,"film"),
        ("A cheerful singer walks into a bright city square. She dances near a flower stall. "
         "She catches her hat in the wind. She passes a colorful shop. She waves at a friend. "
         "She moves beside a fountain. She turns away and skips along the street. "
         "She walks under a striped awning. She dances in the sunlight. She smiles and continues walking.",True,"music"),
    ]
    result={"model":model,"first":0,"passed":0,"total":0,"director_ok":0,"seconds":0.0,"attempts":0,"errors":[]}
    for idea,song,profile in scenarios:
        n=count//2 if not song else count-count//2
        duration=n*8
        lyrics="\n".join(f"[{(i*8+1)//60}:{(i*8+1)%60:02d}] La la, sunshine {word}"
                         for i,word in enumerate(("today","bright","again","away","hello","around","together","near","home","smile")[:n]))
        plan=S.plan_song(idea,duration,lyrics=lyrics,beats=n,w=960,h=544) if song else S.plan_beats(idea,duration,beats=n,w=960,h=544)
        options={"lang":"English"} if song else None
        def fetch(messages):
            result["attempts"]+=1
            return L.collect_chat(messages,api_base_url=cfg.get("api_base",""),api_key=cfg.get("api_key",""),
                api_model=model,temperature=.35,max_tokens=4096,max_output_chars=24000,thinking=False,stream_timeout=120)
        director=None
        try:
            director=S.write_director(plan,fetch,profile=profile,song=options)["director"]
            result["director_ok"]+=1
        except Exception as e:
            result["errors"].append("Director: "+type(e).__name__)
        print("DIRECTOR",profile,bool(director),flush=True)
        previous=""; state=None; history=[]
        for b in plan["beats"]:
            i=b["index"]; result["total"]+=1; started=time.monotonic()
            try:
                r=S.write_series(plan,fetch=fetch,only=i,structured=True,allow_fallback=False,
                    song=options,refs=["<Picture 1> - main character appearance"],language="English",
                    director=director,state=state if b.get("link")=="extend" else None,
                    profile=profile,previous_prompt=previous if b.get("link")=="extend" else "",
                    hints=S.adaptive_writer_hints(history))
                seg=r["written"]["segments"][0]
                assert not S.check_prompt_rules(seg["prompt"],continuation=bool(b.get("overlap")))
                if song:assert not S.missing_song_lines(seg["prompt"],b)
                result["passed"]+=1;result["first"]+=r["attempts"]==1
                previous=seg["prompt"];state=seg.get("scene_state")
                history.append(seg["writer_metrics"])
                print("SEGMENT",result["total"],profile,"PASS",r["attempts"],round(time.monotonic()-started,2),flush=True)
            except Exception as e:
                result["errors"].append(type(e).__name__)
                print("SEGMENT",result["total"],profile,"FAIL",type(e).__name__,flush=True)
                previous="";state=None
            result["seconds"]+=round(time.monotonic()-started,2)
    print("RESULT",json.dumps(result,ensure_ascii=True),flush=True)
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--segments",type=int,default=20,choices=range(2,31))
    p.add_argument("--model",action="append")
    args=p.parse_args([x for x in sys.argv[1:] if x!="--cpu"])
    with urllib.request.urlopen("http://127.0.0.1:8188/h3lab/assist/defaults",timeout=10) as r:
        cfg=json.load(r).get("values",{})
    models=args.model or [cfg.get("api_model")]
    if not all(models):raise SystemExit("Configure the assistant model first.")
    results=[benchmark(cfg,m,args.segments) for m in models]
    print("COMPARISON",json.dumps(results,ensure_ascii=True),flush=True)
if __name__=="__main__":main()
