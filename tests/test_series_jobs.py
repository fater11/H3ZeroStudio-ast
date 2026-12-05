import threading
import time
from h3s import h3s_series_jobs as J

def wait(jid):
    for _ in range(200):
        result=J.status(jid)
        if result["state"] in ("done","error"):return result
        time.sleep(.005)
    raise AssertionError("job timeout")

def test_idempotent_writer():
    calls=[]
    release=threading.Event()
    def work():
        calls.append(1)
        release.wait(2)
        return {"written":{"segments":[]}}
    jid="test-job-idempotent-0001"
    J.start(jid,work)
    J.start(jid,work)
    release.set()
    assert wait(jid)["result"]=={"written":{"segments":[]}}
    assert calls==[1]

def test_writer_error():
    def work():raise ValueError("provider rejected request")
    jid="test-job-error-0000001"
    J.start(jid,work)
    result=wait(jid)
    assert result["state"]=="error"
    assert result["error"]=="provider rejected request"
    assert J.status("not-found")["state"]=="unknown"


def test_cancel_running_job_discards_result():
    entered=threading.Event()
    release=threading.Event()
    def work():
        entered.set()
        release.wait(2)
        return {"written":"discard"}
    jid="test-job-cancel-running-001"
    J.start(jid,work)
    assert entered.wait(1)
    assert J.cancel(jid)["state"]=="cancelling"
    assert J.cancelled(jid)
    release.set()
    for _ in range(200):
        if J.status(jid)["state"]=="cancelled":break
        time.sleep(.005)
    assert J.status(jid)["state"]=="cancelled"
    assert "result" not in J.status(jid)


def test_progress_checkpoint_survives_error():
    jid="test-director-progress-001"
    def work():
        J.update_progress(jid,{"phase":"request","accepted":1,"total":3,"checkpoint":{"beats":[{"index":0}]}})
        raise RuntimeError("offline")
    J.start(jid,work)
    r=wait(jid)
    assert r["state"]=="error"
    assert r["progress"]["accepted"]==1
    assert r["progress"]["checkpoint"]["beats"]==[{"index":0}]
    assert r["progress"]["request_seconds"]>=0
