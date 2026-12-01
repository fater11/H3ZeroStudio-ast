"""A/B/C matrix for the DENO tiled high-res mode (H3ZeroStudio Lab).

Never interrupts another run: before every submit it waits for an idle ComfyUI
(/queue empty and no running project in /h3lab/runs) and checks the model file
header before queueing. Dry-run by default — nothing is submitted without --commit.

Cases (per HANDOFF 2026-12-01):
  A  split  4+4, 1 MP   baseline Low/High from the pack
  B  clean  4+4, 1 MP   ordinary sampler finishing the same x0 to sigma 0
  C  tiled  4+4, 1 MP   DENO tiled sampler, same Low schedule and High sigmas as B
  D  tiled  8+3, 2 MP   longer Low, fewer High steps
  E  clean  8+3, 2 MP   isolation control for D
Models are the three confirmed local Ref2VA checkpoints.

Usage:
  python dev/experiments/deno_high_matrix.py --list
  python dev/experiments/deno_high_matrix.py --model hybrid_turbo --cases A,B --seconds 6
  python dev/experiments/deno_high_matrix.py --model hybrid_turbo --cases A,B --seconds 6 --commit
"""
import argparse
import json
import os
import struct
import sys
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

API = os.environ.get("H3LAB_API", "http://127.0.0.1:8188")
BASE = Path(os.environ.get("COMFYUI_PATH", r"H:\ComfyUI-Easy-Install\ComfyUI"))
from pathlib import Path as _P0
import os as _o0
REPORT = _P0(_o0.environ.get("COMFYUI_PATH") or r"H:/ComfyUI-Easy-Install/ComfyUI") / "output" / "h3labstudio" / "_exp" / "deno_high_matrix_status.json"
REPORT.parent.mkdir(parents=True, exist_ok=True)

MODELS = {
    "hybrid_turbo": r"video\H3\minimax_h3_hybrid_Turbo V3.0_RefGate_Pruned_INT8.safetensors",
    "refgate": r"video\H3\RefGate_Pruned_INT8_convrot.safetensors",
    "10eros": r"video\H3\10Eros_Max_8stepTurbo_v1.0_ref2va_orthfix_int8.safetensors",
}

# 6 s on the H3 grid: 5 + 17*8 = 141 frames. 10 s: 5 + 17*14 = 243.
FRAMES = {6: 141, 10: 243}

def _prompt():
    """Same authored Ref2VA prompt as the pi matrix: Russian speech, movement, visible text."""
    sys.path.insert(0, str(Path(__file__).parent))
    from pi_ref2va_matrix import PROMPTS  # type: ignore
    return PROMPTS[10]


CASES = {
    "A": dict(high_mode="split", total=8, low=4, mp=1.0),
    "B": dict(high_mode="clean", total=8, low=4, mp=1.0),
    "C": dict(high_mode="tiled", total=8, low=4, mp=1.0),
    "D": dict(high_mode="tiled", total=11, low=8, mp=2.0),
    "E": dict(high_mode="clean", total=11, low=8, mp=2.0),
}


def api(path, data=None, timeout=25):
    payload = None if data is None else json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = Request(API + path, data=payload,
                  headers={"Content-Type": "application/json"} if data is not None else {})
    with urlopen(req, timeout=timeout) as response:
        return json.load(response)


def model_header(which):
    """Reads only the safetensors header: name, dtype of adaln, block count, size on disk."""
    file = BASE / "models" / "diffusion_models" / MODELS[which]
    with file.open("rb") as f:
        size = struct.unpack("<Q", f.read(8))[0]
        if not 0 < size < 16_000_000:
            raise ValueError("invalid safetensors header: " + str(file))
        header = json.loads(f.read(size))
    keys = list(header)
    blocks = sorted(int(k.split(".")[1]) for k in keys
                    if k.startswith("blocks.") and k.split(".")[1].isdigit())
    adaln = next((k for k in keys if "adaln_proj" in k and k.endswith("weight")), None)
    return {
        "path": str(file.relative_to(BASE)),
        "bytes": file.stat().st_size,
        "blocks": (max(blocks) + 1) if blocks else 0,
        "adaln_shape": (header.get(adaln) or {}).get("shape") if adaln else None,
        "dtype": (header.get(adaln) or {}).get("dtype") if adaln else None,
    }


def idle():
    q = api("/queue")
    if q.get("queue_running") or q.get("queue_pending"):
        return False
    runs = api("/h3lab/runs")
    current = (runs.get("data") or {}).get("current") or {}
    return current.get("status") != "running"


def build(which, case, seconds):
    spec = CASES[case]
    name = MODELS[which]
    frames = FRAMES.get(seconds) or (5 + 17 * round((seconds * 24 - 5) / 17))
    project_id = f"deno_{case}_{which}_{seconds}s_{uuid.uuid4().hex[:9]}"
    settings = {
        "res_mode": "mp", "megapixels": spec["mp"], "aspect": "16:9",
        # high_mode живёт только в режиме «Low Res → High Res» (luna): в full его ветка не выполняется
        "quality": "final", "final_mode": "luna", "denoise": 1.0, "high_sigma_schedule": "default",
        "steps": spec["total"], "piflow_steps": 0,
        "cfg": 1, "sampler": "euler", "scheduler": "simple",
        "shift_video": 12, "shift_audio": 3, "seed": 424242,
        "cache": True, "preview_suppress": True,
        "lowhigh_low_steps": spec["low"], "lowhigh_scale": 0.60, "lowhigh_denoise": 0.65,
        "high_mode": spec["high_mode"],
        "model_preset": "main",                       # иначе отрезку неоткуда взять model/clip/vae
        "tile_width": (spec.get("tile") or (896, 704, 256, 320))[0],
        "tile_height": (spec.get("tile") or (896, 704, 256, 320))[1],
        "tile_overlap_x": (spec.get("tile") or (896, 704, 256, 320))[2],
        "tile_overlap_y": (spec.get("tile") or (896, 704, 256, 320))[3],
        "unload_text_encoder": False,
        "accel": {"attention": "kitchen", "veda": False, "teacache": False, "compile": False},
    }
    preset = {
        "name": f"{which} deno {case}", "base": "unet", "model": name, "dtype": "default",
        "clip": "Minimaxh3QPFixed_comfyQuants_int8.safetensors",
        "vae": "minimax_h3_video_vae_fp16.safetensors",
        "audio_vae": "minimax_h3_audio_vae_fp32.safetensors", "loras": [],
    }
    project = {
        "id": project_id, "name": f"DENO {case} {which} {seconds}s",
        "run": {"only": 0, "upto": 0, "kind": "full", "operation": "generate"},
        "settings": settings, "model_presets": {"main": preset},
        "assets": [{"id": "refwoman", "name": "Reference woman", "file": "hunter_ref.png",
                    "type": "input", "subfolder": "", "category": "character"}],
        "segments": [{"id": "seg01", "link": "cut", "frames": frames,
                      "prompt": _prompt(), "refs": ["refwoman"]}],
    }
    return {"prompt": {"88": {"class_type": "ZL_H3ZeroStudioLab",
                              "inputs": {"project": json.dumps(project, ensure_ascii=False)}}},
            "client_id": "h3lab-deno-matrix-" + uuid.uuid4().hex}


def save(rows):
    draft = REPORT.with_suffix(".json.tmp")
    draft.write_text(json.dumps(rows, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(draft, REPORT)


def wait_until_idle(timeout_s=3600):
    started = time.time()
    while time.time() - started < timeout_s:
        try:
            if idle():
                return True
        except Exception as error:                     # noqa: BLE001 — the server may be restarting
            print("WAIT_SERVER", str(error)[:160], flush=True)
        time.sleep(15)
    return False


def run_case(which, case, seconds, rows):
    wait_until_idle()
    row = {"model": which, "case": case, "seconds": seconds, **CASES[case]}
    print("START", which, case, seconds, "s", flush=True)
    try:
        prompt_id = api("/prompt", build(which, case, seconds))["prompt_id"]
    except Exception as error:                          # noqa: BLE001
        row["status"] = "submit_error"
        row["error"] = str(error)[:800]
        rows.append(row)
        save(rows)
        print("SUBMIT_FAILED", row["error"], flush=True)
        return
    row.update(prompt_id=prompt_id, status="running", started=time.time())
    rows.append(row)
    save(rows)
    print("QUEUED", prompt_id, flush=True)
    for _ in range(540):                                # 3 h max per case
        time.sleep(20)
        try:
            history = api("/history/" + prompt_id).get(prompt_id)
        except Exception:                               # noqa: BLE001
            continue
        if not history:
            continue
        status = (history.get("status") or {}).get("status_str")
        if status not in ("success", "error"):
            continue
        events = (history.get("status") or {}).get("messages") or []
        begin = next((e[1].get("timestamp") for e in events if e[0] == "execution_start"), None)
        end = next((e[1].get("timestamp") for e in reversed(events)
                    if e[0] in ("execution_success", "execution_error")), None)
        row["status"] = status
        row["runtime_s"] = round((end - begin) / 1000, 2) if begin and end else None
        bad = next((e[1] for e in reversed(events) if e[0] == "execution_error"), None)
        if bad:
            row["error"] = str(bad.get("exception_message") or "")[:800]
            row["error_node"] = bad.get("node_id")
        outputs = history.get("outputs") or {}
        files = []
        for node in outputs.values():
            for item in (node.get("images") or []) + (node.get("videos") or []) + (node.get("gifs") or []):
                files.append("/".join(x for x in (item.get("subfolder"), item.get("filename")) if x))
        row["outputs"] = files
        save(rows)
        print(f"DONE {which} {case} {seconds}s status={status} runtime={row['runtime_s']}s", flush=True)
        return
    row["status"] = "timeout"
    save(rows)
    print("TIMEOUT", which, case, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=sorted(MODELS), action="append")
    parser.add_argument("--cases", default="A,B")
    parser.add_argument("--seconds", type=int, default=6)
    parser.add_argument("--tile", default="", help="переопределить тайлы: WxH/OXxOY, например 512x512/128x128")
    parser.add_argument("--commit", action="store_true", help="really submit; without it only prints the plan")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()

    if args.list or not args.model:
        for key in MODELS:
            print(key, json.dumps(model_header(key), ensure_ascii=False))
        print("cases:", ", ".join("{}={} {}+{} {}MP".format(k, v["high_mode"], v["low"],
                                                            int(v["total"]) - int(v["low"]), v["mp"])
                                  for k, v in CASES.items()))
        return

    if args.tile:
        tw, th = (int(x) for x in args.tile.split("/")[0].lower().split("x"))
        ox, oy = (int(x) for x in (args.tile.split("/")[1] if "/" in args.tile else "128x128").lower().split("x"))
        for spec in CASES.values():
            spec["tile"] = (tw, th, ox, oy)
    cases = [c.strip().upper() for c in args.cases.split(",") if c.strip()]
    if args.seconds not in FRAMES:
        print("note: unknown duration, frames are snapped to the H3 grid", flush=True)
    rows = []
    for which in args.model:
        for case in cases:
            spec = build(which, case, args.seconds)         # fails early on a bad project
            if not args.commit:
                project = json.loads(spec["prompt"]["88"]["inputs"]["project"])
                print("PLAN", which, case, args.seconds, "s",
                      json.dumps(project["settings"], ensure_ascii=False)[:220], flush=True)
                continue
            run_case(which, case, args.seconds, rows)
    if args.commit:
        print("MATRIX_DONE", str(REPORT), flush=True)


if __name__ == "__main__":
    main()
