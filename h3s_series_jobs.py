"""Short-lived, idempotent jobs for slow Series prompt requests."""
import re
import copy
import threading
import time
from concurrent.futures import ThreadPoolExecutor

_LOCK=threading.Lock()
_JOBS={}
_POOL=ThreadPoolExecutor(max_workers=1,thread_name_prefix="h3-series-writer")
_TTL=3600
_MAX_PENDING=8
_MAX_DONE=128

def _prune(now):
    done=sorted(((k,v) for k,v in _JOBS.items() if v["state"] in ("done","error","cancelled")),
                key=lambda row:row[1]["finished"],reverse=True)
    for i,(k,v) in enumerate(done):
        if i>=_MAX_DONE or now-v["finished"]>_TTL:
            _JOBS.pop(k,None)

def _snapshot(job):
    result={k:v for k,v in job.items() if k not in ("finished","started","request_started")}
    now=time.monotonic()
    if "started" in job:result["elapsed_seconds"]=round((job.get("finished") or now)-job["started"],1)
    if "request_started" in job and "progress" in job:
        result["progress"]=dict(job["progress"],request_seconds=round(now-job["request_started"],1))
    return result

def status(job_id):
    with _LOCK:
        _prune(time.monotonic())
        job=_JOBS.get(job_id)
        return _snapshot(job) if job else {"job_id":job_id,"state":"unknown"}

def start(job_id,work):
    if not isinstance(job_id,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,100}",job_id):
        raise ValueError("Invalid Series request ID")
    with _LOCK:
        _prune(time.monotonic())
        if job_id in _JOBS:
            return _snapshot(_JOBS[job_id])
        if sum(v["state"] in ("queued","running","cancelling") for v in _JOBS.values())>=_MAX_PENDING:
            raise RuntimeError("Series writer queue is full")
        _JOBS[job_id]={"job_id":job_id,"state":"queued"}
    def run():
        with _LOCK:
            if _JOBS.get(job_id,{}).get("state")!="queued":return
            _JOBS[job_id].update(state="running",started=time.monotonic())
        try:
            result=work()
            with _LOCK:
                if _JOBS[job_id]["state"]=="cancelling":
                    _JOBS[job_id].update(state="cancelled",finished=time.monotonic())
                else:_JOBS[job_id].update(state="done",result=result,finished=time.monotonic())
        except Exception as exc:
            with _LOCK:
                if _JOBS[job_id]["state"]=="cancelling":
                    _JOBS[job_id].update(state="cancelled",finished=time.monotonic())
                else:_JOBS[job_id].update(state="error",error=str(exc),finished=time.monotonic())
    try:_POOL.submit(run)
    except Exception:
        with _LOCK:_JOBS.pop(job_id,None)
        raise
    return status(job_id)


def update_progress(job_id, progress):
    if not job_id:return
    with _LOCK:
        job=_JOBS.get(job_id)
        if not job or job["state"] not in ("running","cancelling"):return
        if progress.get("phase") in ("request","bible") or (progress.get("phase")=="review" and progress.get("indices") and not progress.get("reason")):job["request_started"]=time.monotonic()
        job["progress"]=copy.deepcopy(progress)


def cancelled(job_id):
    with _LOCK:
        return _JOBS.get(job_id,{}).get("state") in ("cancelling","cancelled")

def cancel(job_id):
    with _LOCK:
        job=_JOBS.get(job_id)
        if job is None:return {"job_id":job_id,"state":"unknown"}
        if job["state"]=="queued":job.update(state="cancelled",finished=time.monotonic())
        elif job["state"]=="running":job["state"]="cancelling"
        return _snapshot(job)
