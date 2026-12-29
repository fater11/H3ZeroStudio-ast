"""Best-effort per-run measurements. Never persist prompts, keys or media."""
import gc
import json
import statistics
import time
from pathlib import Path
from urllib.parse import urlsplit


def remote_model(cfg):
    if cfg.get("unload_endpoint"):
        return False
    try:
        return urlsplit(str(cfg.get("api_base") or "")).hostname == "openrouter.ai"
    except ValueError:
        return False


class Performance:
    def __init__(self, directory, log, torch, mm):
        self.log, self.torch, self.mm = log, torch, mm
        self.path = Path(directory) / "performance" / f"steps_{time.time_ns()}.jsonl"
        self.history = {}
        self.disabled = False

    def begin(self, index, frames, phase):
        self.index, self.frames = index + 1, frames
        self.warned = set()
        self.record("start", phase=phase)

    def memory(self):
        try:
            device = self.mm.get_torch_device()
            if device.type != "cuda":
                return {}
            cuda = self.torch.cuda
            free, total = cuda.mem_get_info(device)
            return {k: round(v / 1048576) for k,v in dict(
                free_mib=free, total_mib=total, allocated_mib=cuda.memory_allocated(device),
                reserved_mib=cuda.memory_reserved(device)).items()}
        except Exception:
            return {}

    def record(self, event, **values):
        mem = self.memory()
        if not self.disabled:
            try:
                self.path.parent.mkdir(exist_ok=True)
                with self.path.open("a", encoding="utf8") as stream:
                    row = dict(time=time.time(), segment=self.index, frames=self.frames,
                               event=event, **mem, **values)
                    print(json.dumps(row), file=stream)
            except (OSError, TypeError, ValueError) as exc:
                self.disabled = True
                self.log(f"Step statistics unavailable: {exc}")
        return mem

    def prepare(self):
        before = self.record("before_refine")
        if not before or before["free_mib"] >= 2048:
            return
        self.mm.throw_exception_if_processing_interrupted()
        gc.collect()
        self.mm.soft_empty_cache()
        after = self.record("after_cache_release")
        if after and after["free_mib"] < 2048:
            self.mm.free_memory(2048 * 1048576, self.mm.get_torch_device())
            after = self.record("after_model_release")
        self.log(f"Refine VRAM guard: {before['free_mib']} -> {after.get('free_mib')} MiB free")

    def step(self, phase, number, ms):
        history = self.history.setdefault((phase, self.frames), [])
        median = statistics.median(history) if len(history) >= 3 else None
        slow = bool(ms and ms > max(300000, 2.5 * (median or 0)))
        mem = self.record("step", phase=phase, step=number, ms=ms, baseline_ms=median, slow=slow)
        if ms and not slow:
            history.append(ms)
            del history[:-24]
        if slow and phase not in self.warned:
            self.warned.add(phase)
            msg = (f"Slow step: segment {self.index}, {phase} #{number}, {ms/1000:.1f}s, "
                   f"free VRAM {mem.get('free_mib', 'unknown')} MiB")
            self.log(msg)
            return msg
