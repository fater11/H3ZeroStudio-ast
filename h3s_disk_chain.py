"""Bounded-memory, disk-backed scene tensor sequence for long H3 projects."""
import os
import tempfile
import contextvars
import contextlib
import json
import re
import weakref
import stat
import time
import torch

_OWNER = ".h3zs_owner.json"
_PREFIXES = ("video", "audio", "decoded_frames", "upscaled_video", "stitch_frames",
             "stitch_video_latents", "stitch_audio_latents")
_SCRATCH = re.compile(r"h3zs_(?:" + "|".join(_PREFIXES) + r")_[a-z0-9_]{8}")
_SCOPE = contextvars.ContextVar("h3zs_disk_chains", default=None)


def _ordinary(path, directory=False):
    """Do not follow symlinks or Windows junctions."""
    try:
        s = os.lstat(path)
        return (not stat.S_ISLNK(s.st_mode)
                and not (getattr(s, "st_file_attributes", 0) & 0x400)
                and (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode)))
    except OSError:
        return False


def _owner():
    import psutil
    return {"version": 1, "pid": os.getpid(),
            "created": psutil.Process().create_time()}


def _dead_owner(path):
    """Unknown, inaccessible, malformed or live owner is never reclaimed."""
    try:
        import psutil
        marker = os.path.join(path, _OWNER)
        if not _ordinary(marker) or os.path.getsize(marker) > 1024:
            return False
        with open(marker, encoding="utf-8") as f:
            owner = json.load(f)
        pid, created = int(owner["pid"]), float(owner["created"])
        if owner.get("version") != 1 or pid <= 0 or not 0 < created <= time.time():
            return False
        try:
            return abs(psutil.Process(pid).create_time() - created) > 0.01
        except psutil.NoSuchProcess:
            return True
        except psutil.AccessDenied:
            return False
    except (OSError, ValueError, TypeError, KeyError, ImportError):
        return False


def _scratch_dirs(cache):
    if not _ordinary(os.path.dirname(cache), directory=True) or not _ordinary(cache, directory=True):
        return
    try:
        for entry in os.scandir(cache):
            if _SCRATCH.fullmatch(entry.name) and _ordinary(entry.path, directory=True):
                yield entry.path
    except OSError:
        return


def sweep_orphan_chains(cache, min_age=0):
    """Only marked dead-owner scratch, with a known flat file layout."""
    removed = freed = 0
    for path in _scratch_dirs(cache):
        try:
            if time.time() - os.stat(path).st_mtime < min_age or not _dead_owner(path):
                continue
            entries = list(os.scandir(path))
            if any(not _ordinary(e.path) or not (e.name == _OWNER or re.fullmatch(r"\d{6}\.pt", e.name))
                   for e in entries):
                continue
            # Keep the owner marker until all data is gone, so locked files can
            # be retried on a later run instead of becoming unmarked legacy files.
            for e in entries:
                if e.name == _OWNER:
                    continue
                try:
                    size = e.stat(follow_symlinks=False).st_size
                    os.unlink(e.path)
                    freed += size
                except OSError:
                    pass
            if all(e.name == _OWNER for e in os.scandir(path)):
                os.unlink(os.path.join(path, _OWNER))
                os.rmdir(path)
                removed += 1
        except OSError:
            continue
    return {"removed": removed, "freed": freed}


def sweep_projects(root):
    total = {"removed": 0, "freed": 0}
    if not _ordinary(root, directory=True):
        return total
    for entry in os.scandir(root):
        if not entry.name.startswith("_") and _ordinary(entry.path, directory=True):
            result = sweep_orphan_chains(os.path.join(entry.path, "cache"))
            for k in total:
                total[k] += result[k]
    return total


def _tree_bytes(path):
    if _ordinary(path):
        try:
            return os.stat(path).st_size
        except OSError:
            return 0
    if not _ordinary(path, directory=True):
        return 0
    try:
        return sum(_tree_bytes(e.path) for e in os.scandir(path))
    except OSError:
        return 0


def cache_usage(project_dir):
    """Logical file sizes; hard-linked cache/takes may share physical bytes."""
    cache = os.path.join(project_dir, "cache")
    valid = _ordinary(project_dir, directory=True)
    result = {"temporary": 0, "reusable": 0, "takes": _tree_bytes(os.path.join(project_dir, "takes")) if valid else 0,
              "frozen": _tree_bytes(os.path.join(project_dir, "frozen")) if valid else 0, "legacy": 0}
    if _ordinary(project_dir, directory=True) and _ordinary(cache, directory=True):
        for e in os.scandir(cache):
            n = _tree_bytes(e.path)
            if _SCRATCH.fullmatch(e.name) and _ordinary(e.path, directory=True):
                result["temporary"] += n
                if not _ordinary(os.path.join(e.path, _OWNER)):
                    result["legacy"] += n
            else:
                result["reusable"] += n
    return result


@contextlib.contextmanager
def scratch_scope():
    chains = []
    token = _SCOPE.set(chains)
    try:
        yield
    finally:
        for chain in reversed(chains):
            try:
                chain.close()
            except OSError:
                pass  # do not mask cancellation / generation error
        _SCOPE.reset(token)


def _cleanup_owned(path):
    """Delete data first, owner last. A Windows-locked data file retains its marker."""
    if not _ordinary(path, directory=True):
        return
    try:
        entries = list(os.scandir(path))
        if any(not _ordinary(e.path) or not (e.name == _OWNER or re.fullmatch(r"\d{6}\.pt", e.name))
               for e in entries):
            return
        for e in entries:
            if e.name != _OWNER:
                try:
                    os.unlink(e.path)
                except OSError:
                    pass
        if all(e.name == _OWNER for e in os.scandir(path)):
            marker = os.path.join(path, _OWNER)
            if _ordinary(marker):
                os.unlink(marker)
            os.rmdir(path)
    except OSError:
        pass


class _OwnedScratch:
    """Private scratch directory with best-effort finalization, not recursive rmtree."""
    def __init__(self, directory, prefix):
        self.name = tempfile.mkdtemp(prefix=prefix, dir=directory)
        self._finalize = weakref.finalize(self, _cleanup_owned, self.name)

    def cleanup(self):
        _cleanup_owned(self.name)
        if not os.path.exists(self.name):
            self._finalize.detach()


class DiskTensorList:
    def __init__(self, directory, prefix, codec="raw"):
        os.makedirs(directory, exist_ok=True)
        if codec not in ("raw", "rgb8"):
            raise ValueError(f"Unsupported temporary frame codec: {codec}")
        self._codec = codec
        self._tmp = _OwnedScratch(directory, "h3zs_" + prefix + "_")
        self._paths = []
        self._shapes = []
        # Never publish an owner marker for a directory before it exists.
        try:
            owner = _owner()
            with open(os.path.join(self._tmp.name, _OWNER), "x", encoding="utf-8") as f:
                json.dump(owner, f)
        except (OSError, ImportError):
            pass  # unmarked scratch is not automatically reclaimed
        chains = _SCOPE.get()
        if chains is not None:
            chains.append(self)

    def append(self, tensor):
        path = os.path.join(self._tmp.name, f"{len(self._paths):06d}.pt")
        if tensor is None:
            self._paths.append(None)
            self._shapes.append(None)
            return
        cpu = tensor.detach().to("cpu")
        original_shape = tuple(cpu.shape)
        if self._codec == "rgb8":
            # Temporary decoded frames go to a normal 8-bit H.264 MP4.
            # A 4K float32 segment can occupy multiple GB on disk; keeping
            # RGB8 here cuts that by 75%, while changing pixels by <=0.5/255.
            if cpu.ndim != 4 or cpu.shape[-1] != 3 or not cpu.is_floating_point():
                raise ValueError("rgb8 disk chain expects IMAGE [F,H,W,3] float tensor")
            packed = torch.empty(original_shape, dtype=torch.uint8)
            frame_bytes = max(1, int(cpu.shape[1]) * int(cpu.shape[2]) * 3 * 4)
            batch = max(1, (64 * 1024 * 1024) // frame_bytes)
            for i in range(0, original_shape[0], batch):
                # Convert only a small block: never allocate whole-video float copies.
                block = cpu[i:i + batch].clamp(0, 1)
                block.mul_(255).add_(0.5)
                packed[i:i + batch] = block.to(torch.uint8)
            cpu = packed
        torch.save(cpu, path)
        self._paths.append(path)
        self._shapes.append(original_shape)

    def __len__(self):
        return len(self._paths)

    def _index(self, index):
        index = int(index)
        if index < 0:
            index += len(self)
        if index < 0 or index >= len(self):
            raise IndexError(index)
        return index

    def shape(self, index):
        return self._shapes[self._index(index)]

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        path = self._paths[self._index(index)]
        if path is None:
            return None
        data = torch.load(path, map_location="cpu", weights_only=True)
        return data.float().div_(255.0) if self._codec == "rgb8" else data

    def __setitem__(self, index, value):
        index = self._index(index)
        if value is not None:
            raise TypeError("Only releasing an entry (None) is supported")
        path = self._paths[index]
        self._paths[index] = None
        self._shapes[index] = None
        if path is not None:
            try:
                os.unlink(path)
            except FileNotFoundError:
                pass

    def __iter__(self):
        for i in range(len(self)):
            yield self[i]

    def close(self):
        self._tmp.cleanup()

def require_frame_ram(bytes_needed, purpose):
    """No implicit raw RGB disk spill. Reserve RAM for Windows and ComfyUI."""
    import psutil
    available = int(psutil.virtual_memory().available)
    reserve = 2 * 1024**3
    if int(bytes_needed) + reserve > available:
        raise RuntimeError(f"Insufficient RAM for {purpose}: need {bytes_needed / 2**30:.2f} GiB "
                           f"plus 2 GiB reserve; available {available / 2**30:.2f} GiB. "
                           "Raw frame SSD spill is disabled; shorten the timeline or use compatible pipe export.")


class MemoryFrameList:
    """RAM-only RGB8 scratch with the same round-trip as the former RGB8 disk chain."""
    def __init__(self):
        self._data = []
        chains = _SCOPE.get()
        if chains is not None:
            chains.append(self)

    def append(self, frames):
        if frames is None:
            self._data.append(None)
            return
        if frames.ndim != 4 or frames.shape[-1] != 3 or not frames.is_floating_point():
            raise ValueError("RGB8 frame scratch expects IMAGE [F,H,W,3]")
        require_frame_ram(frames.numel() + frames.shape[1]*frames.shape[2]*3*4*8, "decoded RGB scratch")
        packed = torch.empty(tuple(frames.shape), dtype=torch.uint8, device="cpu")
        for i in range(0, len(frames), 8):
            block = frames[i:i+8].detach().to("cpu").clamp(0, 1)
            packed[i:i+8] = block.mul_(255).add_(0.5).to(torch.uint8)
        self._data.append(packed)

    def __len__(self):
        return len(self._data)

    def shape(self, index):
        x = self._data[index]
        return tuple(x.shape) if x is not None else None

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(len(self)))]
        x = self._data[index]
        if x is None:
            return None
        require_frame_ram(x.numel() * 4, "decoded frame window")
        return x.float().div_(255)

    def __setitem__(self, index, value):
        if value is not None:
            raise TypeError("Only releasing an entry (None) is supported")
        self._data[index] = None

    def close(self):
        self._data.clear()
