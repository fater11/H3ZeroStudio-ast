"""Переставить в очередь уже подготовленные задания после рестарта ComfyUI.

Не запускается автоматически; проекты задаются флагами, чтобы скрипт не был привязан
к конкретным (и уже удалённым) id:

  python dev/experiments/restore_10eros_veda_queue.py \
      --job <id>:<шаги>:<отрезков> [--job …] [--model <файл>]
"""
import argparse
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

API = os.environ.get("H3LAB_API", "http://127.0.0.1:8188")
RECORD = Path(__file__).with_name("restore_10eros_veda_queue_status.json")


def parse_jobs(values, model):
    """[«ID:STEPS:SEGMENTS», …] -> ([(id, steps, segments)], model)."""
    out = []
    for v in values:
        parts = str(v).split(":")
        if len(parts) != 3 or not all(parts):
            raise SystemExit("--job ждёт ID:STEPS:SEGMENTS, получено " + repr(v))
        out.append((parts[0], int(parts[1]), int(parts[2])))
    return out, model

def api(path, data=None):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    req = Request(API + path, data=raw, headers={"Content-Type": "application/json"} if raw else {})
    with urlopen(req, timeout=30) as resp:
        return json.load(resp)

def pending_ids():
    q = api("/queue")
    return {str(item[1]) for item in q.get("queue_running", []) + q.get("queue_pending", [])}

def save(record):
    RECORD.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")

def main():
    global RECORD
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--job", action="append", required=True, metavar="ID:STEPS:SEGMENTS",
                    help="какое задание переставить, с его шагами и ожидаемым числом отрезков")
    ap.add_argument("--model", required=True, help="файл модели в preset'е проекта, напр. video/H3/<файл>.safetensors")
    ap.add_argument("--record", default=str(RECORD), help="файл записи о поставленных заданиях")
    args = ap.parse_args()
    jobs, MODEL = parse_jobs(args.job, str(args.model))
    RECORD = Path(args.record)
    record = json.loads(RECORD.read_text("utf-8")) if RECORD.exists() else {}
    active = pending_ids()
    print("EXISTING_QUEUE", len(active), flush=True)
    for id_, steps, n in jobs:
        p = api("/h3lab/project?id=" + id_)["data"]
        s = p["settings"]
        main_preset = s["model_preset"]
        assert len(p["segments"]) == n and s["steps"] == steps and s["piflow_steps"] == steps
        assert s["accel"]["veda"] is True
        assert p["model_presets"][main_preset]["model"] == MODEL
        assert len(p["model_presets"]) == 1
        assert all(not seg.get("model_preset") or seg["model_preset"] == main_preset
                   for seg in p["segments"])
        previous = record.get(id_, {}).get("prompt_id")
        if previous and (previous in active or api("/history/" + previous).get(previous)):
            print("ALREADY_PRESENT", id_, previous, flush=True)
            continue
        payload = {"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                  "inputs": {"project": json.dumps(p, ensure_ascii=False)}}},
                  "client_id": "h3lab-restore-10eros-veda"}
        result = api("/prompt", payload)
        prompt_id = result.get("prompt_id")
        if not prompt_id:
            raise RuntimeError("Submit rejected: " + id_ + " " + str(result)[:500])
        record[id_] = {"prompt_id": prompt_id, "segments": n, "steps": steps, "veda": True}
        save(record)
        active.add(prompt_id)
        print("ENQUEUED", id_, prompt_id, flush=True)
    q = api("/queue")
    print("QUEUE_NOW", "running", len(q.get("queue_running", [])),
          "pending", len(q.get("queue_pending", [])), flush=True)

if __name__ == "__main__":
    main()
