"""Opt-in bounded-memory Save Video path inspired by a bounded-memory streaming export.

Use immutable take masters / prepared Studio RGB8 caches; never write a full
float32 timeline to disk. This is a Save-only, non-sampling fast path.
Unsupported projects keep the classic H3 assembly.
"""
from __future__ import annotations

import os
import time
import wave
import tempfile
import subprocess
import hashlib
import json
import threading
import shutil
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

import torch

from . import h3s_media as media
from . import h3s_store as store
from . import h3s_studio_cache as studio_cache

TAIL = 32  # enough for Studio bridge's 16 before + 28 after


@lru_cache(maxsize=4)
def _probe_encoder(epoch):
    """Automatically use a usable NVENC, never just a compiled-in codec name."""
    import imageio_ffmpeg
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    try:
        test = subprocess.run(
            [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
             "-filter_threads", "1", "-f", "lavfi",
             "-i", "color=size=256x256:rate=24", "-frames:v", "1",
             "-c:v", "h264_nvenc", "-preset", "p4", "-pix_fmt", "yuv420p",
             "-threads", "1", "-f", "null", "-"],
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=20)
        if test.returncode == 0:
            return "nvenc"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "cpu"


_nvenc_retry_after = 0.0


def mark_nvenc_failed():
    global _nvenc_retry_after
    _nvenc_retry_after = time.monotonic() + 60


def _pipe_write(process, errors, data):
    try:
        process.stdin.write(data)
    except OSError as exc:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
        errors.seek(0)
        message = errors.read().decode(errors="replace")[-2000:]
        raise RuntimeError(f"FFmpeg pipe write failed: {message or str(exc)}") from exc


def select_encoder():
    # Re-probe occasionally: an unavailable encoder is not a permanent verdict.
    if time.monotonic() < _nvenc_retry_after:
        return "cpu"
    return _probe_encoder(int(time.monotonic() // 60))


def _colour_device():
    """Only use an available CUDA device with ample headroom; never unload models."""
    try:
        if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] >= 4 * 1024**3:
            return torch.device("cuda", torch.cuda.current_device())
    except Exception:
        pass
    return None


def _colour_call(fn, *args, **kwargs):
    device = _colour_device()
    if device is not None:
        try:
            return fn(*args, device=device, **kwargs)
        except (RuntimeError, MemoryError) as exc:
            print(f"[H3ZS] GPU colour fallback: {exc}")
    return fn(*args, **kwargs)


def prune_export_cache(project_dir, max_bytes=8*1024**3, reserve_bytes=4*1024**3):
    """LRU of regenerable export files only. Never follow symlinks or touch originals."""
    root = os.path.realpath(os.path.join(project_dir, "cache"))
    entries = []
    for folder, suffix in (("export_segments", ".mp4"), ("export_audio", ".pt"), ("studio_rgb8", ".zip")):
        directory = os.path.join(root, folder)
        if os.path.islink(directory) or not os.path.isdir(directory):
            continue
        for item in os.scandir(directory):
            if not item.is_file(follow_symlinks=False) or not re.fullmatch(r"[0-9a-f]{24,32}" + re.escape(suffix), item.name):
                continue
            try:
                stat = item.stat(follow_symlinks=False)
                entries.append((stat.st_mtime_ns, stat.st_size, item.path))
            except OSError:
                pass
    size = sum(e[1] for e in entries)
    free = shutil.disk_usage(root).free if os.path.isdir(root) else reserve_bytes
    removed = 0
    for _, n, path in sorted(entries):
        if size <= max_bytes and free >= reserve_bytes:
            break
        try:
            os.remove(path)
            size -= n
            free += n
            removed += 1
        except OSError:
            pass
    if removed:
        print(f"[H3ZS] Export cache: removed {removed} unused copies")
    return removed


def _touch_export(path):
    try:
        os.utime(path, None)
    except OSError:
        pass


def _file_stamp(path):
    try:
        st = os.stat(path)
        return (st.st_size, st.st_mtime_ns)
    except OSError:
        return None


def valid_final(path, plan):
    try:
        m = media.video_info(path, plan["fps"])
        return (m["frames"] == plan["frames"] and m["width"] == plan["width"]
                and m["height"] == plan["height"] and m["has_audio"]
                and abs(m["src_fps"] - plan["fps"]) <= .01)
    except Exception:
        return False


def _frozen_path(ref):
    """Absolute path of a frozen preview (`frozen/seg_<key>.mp4`) or None."""
    try:
        import folder_paths
        name = os.path.basename(str((ref or {}).get("filename") or ""))
        sub = str((ref or {}).get("subfolder") or "")
        if not name or not sub:
            return None
        root = os.path.realpath(folder_paths.get_output_directory())
        path = os.path.realpath(os.path.join(root, sub, name))
        if os.path.commonpath([root, path]) != root or not os.path.isfile(path):
            return None
        return path
    except Exception:
        return None


def prepare(project_dir, project, keys, items, width, height, fps, studio_mode=False, repair=None, audio_seam=None, level_lock_frames=0):
    """Return (plan, reason). Never touch incomplete / visually modified takes."""
    if not items or len(keys) != len(items):
        return None, "неполная цепочка отрезков"
    if any(int(it.get("gap") or 0) for it in items):
        return None, "на таймлайне есть пустые интервалы"
    from . import h3s_core as core
    # Locked music uses precisely the same skip mask as classic assembly:
    # never crossfade or loudness-match the overlaps covered by the locked track.
    if core.lock_clips(project):
        skip = (audio_seam or {}).get("skip")
        if not isinstance(skip, (list, tuple)) or len(skip) != len(items):
            return None, "не рассчитано покрытие заблокированной звуковой дорожки"
    audio_seam = dict(audio_seam if audio_seam is not None else core.audio_seam_params(project))
    sources, waves, rate, prev_studio, no_colour = [], [], None, None, []
    audio_stamps = []
    for i, it in enumerate(items):
        key = keys[i]
        segment = project["segments"][it["index"]]
        if (core.is_footage(segment) or segment.get("upscale")
                or segment.get("fr") or segment.get("ar")):
            return None, f"отрезок {i + 1} имеет дополнительную обработку"
        if segment.get("freeze"):
            store.protect_frozen_media(project_dir, key)
        filename = store.readable_master_path(project_dir, key, width, height)
        frozen_copy = None
        if not os.path.isfile(filename) and segment.get("freeze"):
            # «Зафиксировать» keeps the latent and the editor MP4 under frozen/, out of reach of
            # «Очистить кэш», while takes/<key>/ may have been pruned since. That copy holds the
            # same scene at the same size, so a streamed assembly can still use it — it is the
            # proxy encode rather than the 4:4:4 master, and the only copy left.
            frozen_copy = _frozen_path((segment.get("freeze") or {}).get("video"))
            filename = frozen_copy or filename
        def valid_master(path):
            try:
                m = media.video_info(path, fps)
                return (m["frames"] == int(it["frames"]) and m["width"] == int(width)
                        and m["height"] == int(height) and abs(m["src_fps"] - fps) <= .01)
            except Exception:
                return False
        video_ok = valid_master(filename)
        wav = store.load_wave(project_dir, key)
        if repair is not None and (not video_ok or wav is None):
            repair(i, key, not video_ok, wav is None)
            if not video_ok:
                filename = store.readable_master_path(project_dir, key, width, height)
                frozen_copy = None
                video_ok = valid_master(filename)
            if wav is None:
                wav = store.load_wave(project_dir, key)
        if not video_ok:
            return None, f"??? ??????-????? ??????? {i + 1} ??? ????????????? ??????"
        if wav is None:
            return None, f"??? ????????? ??????? {i + 1}"
        if rate is None:
            rate = int(wav[1])
        if int(wav[1]) != rate:
            return None, f"частота звука отрезка {i + 1} отличается"
        waves.append(wav[0])
        audio_stamps.append(_file_stamp(store.readable_wave_path(project_dir, key)))
        colour_key = None
        if studio_mode:
            colour_key = studio_cache.identity(key, keys[0], prev_studio, it, width, height, fps, source_stamp=_file_stamp(filename))
            if not os.path.isfile(studio_cache.path_for(project_dir, colour_key)):
                no_colour.append(i)
            prev_studio = colour_key
        sources.append({"path": filename, "overlap": int(it.get("overlap") or 0) if i else 0,
                        "link": it.get("link", "start"), "frames": int(it["frames"]),
                        "colour_key": colour_key, "frozen_preview": bool(frozen_copy)})
    total = sum(s["frames"] - s["overlap"] for s in sources)
    end = int(project.get("end") or 0)
    if 0 < end < total:
        total = end
    if total <= 0:
        return None, "пустое видео после обрезки"
    level_n = 0 if studio_mode else int(level_lock_frames or 0)
    if not level_lock_eligible(sources, total, level_n):
        return None, "Level Lock: invalid frame window or timeline"
    tag = hashlib.sha256(json.dumps(
        {"keys": keys, "fps": fps, "frames": total, "studio": prev_studio,
         "sources": [(s["frames"], s["overlap"], s["link"], s["colour_key"],
                      s["frozen_preview"], os.stat(s["path"]).st_size,
                      os.stat(s["path"]).st_mtime_ns) for s in sources],
         "audio_stamps": audio_stamps,
         "version": "ffmpeg-pipe-v7"}, sort_keys=True).encode()).hexdigest()[:16]
    if level_n:
        tag=hashlib.sha256((tag+f"|level-lock-pipe-v2:{level_n}").encode()).hexdigest()[:16]
    from . import h3s_grain
    grain=h3s_grain.normalize((project.get("run") or {}).get("export_film_grain"))
    if grain:tag=hashlib.sha256((tag+h3s_grain.tag(grain)).encode()).hexdigest()[:16]
    return {"export_film_grain":grain,"sources": sources, "waves": waves, "rate": rate, "frames": total, "fps": fps,
            "width": width, "height": height, "studio": bool(studio_mode), "level_lock_frames": level_n, "tag": tag,
            "project_dir": project_dir, "no_colour": no_colour,
            "audio_stamps": audio_stamps, "keys": keys, "audio_seam": audio_seam,
            "frozen_preview": [i for i, s in enumerate(sources) if s.get("frozen_preview")]}, ""


def mixed_audio(plan, project, stitch_audio, normalize_level):
    """Use the existing H3 overlap, declick and loudness rules, not FFmpeg concat audio."""
    from . import h3s_core as core
    items = core.plan(project)
    seam = plan.get("audio_seam", core.audio_seam_params(project))
    if len(plan["waves"]) > 1:
        sound, _gains = stitch_audio(plan["waves"], plan["rate"], items, plan["fps"],
                                    seam["xfade"], seam["match"], skip=seam.get("skip"),
                                    declick=seam.get("declick", True))
    else:
        sound = plan["waves"][0]
    result = normalize_level(sound[None])
    wanted = round(plan["frames"] / plan["fps"] * plan["rate"])
    if result.shape[-1] < wanted:
        result = torch.nn.functional.pad(result, (0, wanted - result.shape[-1]))
    else:
        result = result[..., :wanted]
    return {"waveform": result, "sample_rate": plan["rate"]}


def _write_audio(path, waveform, sample_rate):
    """Small, exact-length stereo/mono PCM16 input, removed with the stage directory."""
    samples = waveform.detach().float().cpu().clamp(-1, 1)
    if samples.ndim == 1:
        samples = samples[None]
    samples = samples[:2]
    with wave.open(path, "wb") as output:
        output.setnchannels(int(samples.shape[0]))
        output.setsampwidth(2)
        output.setframerate(int(sample_rate))
        for start in range(0, int(samples.shape[-1]), 65536):
            block = (samples[:, start:start + 65536].T.contiguous().numpy() * 32767).astype("<i2")
            output.writeframes(block.tobytes())


def cached_audio(plan, seam, norm_tag, make):
    """Cache exact post-processing output, independently of video encoder/colour."""
    stamps = plan.get("audio_stamps")
    if not stamps or any(x is None for x in stamps):
        return make()
    tag = hashlib.sha256(json.dumps({
        "version": 1, "keys": plan["keys"], "stamps": stamps,
        "fps": plan["fps"], "frames": plan["frames"], "rate": plan["rate"],
        "timeline": [(e["frames"], e["overlap"], e["link"]) for e in plan["sources"]],
        "seam": seam, "normalization": norm_tag,
    }, sort_keys=True).encode()).hexdigest()[:24]
    folder = os.path.join(plan["project_dir"], "cache", "export_audio")
    path = os.path.join(folder, tag + ".pt")
    try:
        result = torch.load(path, map_location="cpu", weights_only=True)
        wf = result["waveform"]
        if (isinstance(wf, torch.Tensor) and wf.ndim == 3
                and wf.shape[-1] == round(plan["frames"] / plan["fps"] * plan["rate"])
                and int(result["sample_rate"]) == plan["rate"]):
            _touch_export(path)
            return result
    except Exception:
        pass
    result = make()
    temp = path + f".{os.getpid()}.{threading.get_ident()}.part"
    try:
        os.makedirs(folder, exist_ok=True)
        torch.save(result, temp)
        os.replace(temp, path)
    except OSError:
        pass
    finally:
        if os.path.isfile(temp):
            os.remove(temp)
    return result


def _nvdec_eligible(path, encoder):
    # Ampere H.264 NVDEC cannot decode our usual 4:4:4 masters.
    if encoder != "nvenc":
        return False
    try:
        import av
        with av.open(path) as c:
            ctx = c.streams.video[0].codec_context
            return ctx.name == "h264" and ctx.pix_fmt == "yuv420p"
    except Exception:
        return False


def _run_clip_encoder(command, path, temp, count, encoder, valid):
    if _nvdec_eligible(path, encoder):
        gpu_cmd = command[:command.index("-i")] + ["-hwaccel", "cuda"] + command[command.index("-i"):]
        try:
            result = subprocess.run(gpu_cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                    timeout=max(120, count*2))
            if not result.returncode and valid(temp):
                return result
        except (OSError, subprocess.TimeoutExpired):
            pass
        print("[H3ZS] NVDEC unavailable for this source; retrying software decode")
        if os.path.isfile(temp):
            os.remove(temp)
    return subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                          timeout=max(120, count*2))


def _copy_shared_clip(plan, entry, count, destination):
    """Only copy our own closed-GOP 4:2:0 files at a verified keyframe boundary."""
    import av
    import imageio_ffmpeg
    source = entry["path"]
    start = int(entry["overlap"])
    fps = int(plan["fps"])
    try:
        with open(source + ".json", encoding="utf8") as f:
            meta = json.load(f)
        if (meta.get("shared420") != 1 or meta.get("fps") != fps
                or start not in (0, meta.get("overlap"))
                or not 0 < count <= int(entry["frames"]) - start):
            return False
        # Strict packet sequence: no B frames, no gaps and keyframe at the trim.
        def packets(path, expected, boundary):
            with av.open(path) as c:
                v = c.streams.video[0]
                if v.codec_context.name != "h264" or v.codec_context.pix_fmt != "yuv420p":
                    return False
                n = 0
                for pk in c.demux(v):
                    if not pk.size:
                        continue
                    if pk.pts is None or pk.dts != pk.pts or abs(float(pk.pts * pk.time_base) * fps - n) > .01:
                        return False
                    if n == boundary and not pk.is_keyframe:
                        return False
                    n += 1
                return n == expected
        if not packets(source, int(entry["frames"]), start):
            return False
        cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-nostdin", "-loglevel", "error",
               "-ss", f"{start/fps:.9f}", "-i", source, "-map", "0:v:0", "-an",
               "-c:v", "copy", "-frames:v", str(count), "-avoid_negative_ts", "make_zero",
               "-video_track_timescale", str(fps*1000), destination]
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        return not r.returncode and packets(destination, count, 0)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError):
        return False


def _export_clip(plan, entry, count, encoder, *, force_encode=False):
    """Independent GOP, exact delivered frame interval, no audio or Python RGB tensors."""
    import imageio_ffmpeg
    start = int(entry["overlap"])
    identity = {"version": 2, "source": _file_stamp(entry["path"]),
                "path": os.path.basename(entry["path"]), "start": start, "count": count,
                "fps": plan["fps"], "width": plan["width"], "height": plan["height"],
                "encoder": encoder}
    if force_encode:
        identity["encoding_policy"] = "uniform-high-v1"
    key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()[:32]
    folder = os.path.join(plan["project_dir"], "cache", "export_segments")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, key + ".mp4")
    def valid(p):
        try:
            info = media.video_info(p, plan["fps"])
            sig = media.h264_signature(p)
            return (sig[0] == "h264" and sig[1] == "yuv420p" and bool(sig[-1])
                    and info["frames"] == count and info["width"] == plan["width"]
                    and info["height"] == plan["height"] and not info["has_audio"]
                    and abs(info["src_fps"] - plan["fps"]) < .01)
        except Exception:
            return False
    if valid(path):
        _touch_export(path)
        return path, True
    temp = path + f".{os.getpid()}.{threading.get_ident()}.part.mp4"
    fps = int(plan["fps"])
    if not force_encode and _copy_shared_clip(plan, entry, count, temp) and valid(temp):
        media.replace_file(temp, path)
        return path, False
    if os.path.isfile(temp):
        os.remove(temp)
    command = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-nostdin", "-hide_banner",
               "-loglevel", "error", "-i", entry["path"], "-map", "0:v:0", "-an",
               "-vf", f"trim=start_frame={start}:end_frame={start+count},setpts=N/({fps}*TB),format=rgb24,scale=out_color_matrix=bt709:out_range=tv",
               "-r", str(fps), "-fps_mode", "cfr", "-frames:v", str(count)]
    if encoder == "nvenc":
        command += ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "16", "-b:v", "0", "-forced-idr", "1"]
    else:
        command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-x264-params", "open-gop=0"]
    command += ["-profile:v", "high", "-bf", "0", "-g", str(fps*2), "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                "-video_track_timescale", str(fps*1000), temp]
    try:
        r = _run_clip_encoder(command, entry["path"], temp, count, encoder, valid)
        if r.returncode or not valid(temp) or media.decoded_frame_count(temp) != count:
            raise RuntimeError("Export segment failed: " + r.stderr.decode(errors="replace")[-1000:])
        media.replace_file(temp, path)
        return path, False
    finally:
        if os.path.isfile(temp):
            os.remove(temp)


def prewarm_take(project_dir, path, frames, overlap, width, height, fps, encoder=None):
    """Prepare the ungraded export copy once the immutable master is committed."""
    if not os.path.isfile(path) or int(frames) <= int(overlap):
        return False
    plan = {"project_dir": project_dir, "width": width, "height": height, "fps": fps}
    entry = {"path": path, "frames": frames, "overlap": overlap}
    _export_clip(plan, entry, int(frames)-int(overlap), encoder or select_encoder())
    return True


def _studio_export_path(plan, identity, count, encoder):
    key = hashlib.sha256(json.dumps({
        "version": "studio-smart-v2", "identity": identity, "count": count,
        "width": plan["width"], "height": plan["height"], "fps": plan["fps"],
        "encoder": encoder,
    }, sort_keys=True).encode()).hexdigest()[:32]
    folder = os.path.join(plan["project_dir"], "cache", "export_segments")
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, key + ".mp4")


def _valid_export_clip(path, plan, count):
    try:
        meta = media.video_info(path, plan["fps"])
        sig = media.h264_signature(path)
        return (sig[0] == "h264" and sig[1] == "yuv420p" and bool(sig[-1])
                and meta["frames"] == count and not meta["has_audio"]
                and meta["width"] == plan["width"] and meta["height"] == plan["height"]
                and abs(meta["src_fps"] - plan["fps"]) < .01)
    except Exception:
        return False


def _encode_studio_clip(plan, path, frames, encoder):
    import imageio_ffmpeg
    fps = int(plan["fps"])
    count = len(frames)
    temp = path + f".{os.getpid()}.{threading.get_ident()}.part.mp4"
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-nostdin", "-hide_banner",
           "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s:v", f"{plan['width']}x{plan['height']}", "-r", str(fps),
           "-i", "pipe:0", "-an", "-vf", "scale=out_color_matrix=bt709:out_range=tv"]
    if encoder == "nvenc":
        cmd += ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "16", "-b:v", "0", "-forced-idr", "1"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16", "-x264-params", "open-gop=0"]
    cmd += ["-profile:v", "high", "-bf", "0", "-g", str(fps*2), "-pix_fmt", "yuv420p", "-colorspace", "bt709",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
            "-video_track_timescale", str(fps*1000), temp]
    process = None
    try:
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=errors)
            for at in range(0, count, 8):
                try:
                    import comfy.model_management as mm
                    mm.throw_exception_if_processing_interrupted()
                except ImportError:
                    pass
                _pipe_write(process, errors, media.to_uint8(frames[at:at+8]).tobytes())
            process.stdin.close()
            if process.wait(timeout=max(120, count*2)) or not _valid_export_clip(temp, plan, count):
                errors.seek(0)
                raise RuntimeError("Studio segment encode failed: " + errors.read().decode(errors="replace")[-1000:])
        media.replace_file(temp, path)
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait()
        if process is not None and process.stdin is not None and not process.stdin.closed:
            try:
                process.stdin.close()
            except OSError:
                pass
        if os.path.isfile(temp):
            os.remove(temp)


def _load_studio_source(plan, e, i, total):
    loaded = (studio_cache.load(plan["project_dir"], e["colour_key"], e["frames"])
              if e.get("colour_key") else None)
    if loaded is not None and plan["studio"] and i == 0 and loaded[1] is None and total > 1:
        loaded = None
    return loaded, loaded[0] if loaded is not None else media.read_frames(e["path"])


def _prefetched_sources(plan, entries):
    """One look-ahead, never read beyond the requested end; bounded extra RAM."""
    # Peak decoder allocation may include both uint8 and float32 representations.
    limit = 256 * 1024**2
    try:
        import psutil
        limit = min(limit, int(psutil.virtual_memory().available // 16))
    except ImportError:
        pass
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="h3-export-read") as pool:
        pending = None
        for i, e in enumerate(entries):
            loaded, frames = pending.result() if pending is not None else _load_studio_source(plan, e, i, len(entries))
            pending = None
            if i+1 < len(entries):
                nxt = entries[i+1]
                if nxt["frames"] * plan["width"] * plan["height"] * 18 <= limit:
                    pending = pool.submit(_load_studio_source, plan, nxt, i+1, len(entries))
            yield i, e, loaded, frames


def _studio_parts(plan, encoder, progress):
    """Conservative neighbour-aware cache: fully rendered clips including both bridges.
    A warm cache skips colour processing, RGB decoding and video encoding entirely.
    Cold/mixed runs retain just two neighbouring clips, not the whole movie.
    """
    from . import h3s_studio_color as studio
    # A short clip can have overlapping bridge windows from both neighbours.
    # Keep the exact established pipe path for such timelines.
    entries = []
    remaining = int(plan["frames"])
    chain = ""
    for e in plan["sources"]:
        n = min(remaining, e["frames"] - e["overlap"])
        if n <= 0:
            continue
        if not e.get("colour_key"):
            return None
        # Source identity is included even when the underlying take key is unchanged.
        chain = hashlib.sha256(json.dumps([chain, e["colour_key"], _file_stamp(e["path"]),
                                          e["overlap"], e["link"]]).encode()).hexdigest()
        entries.append((e, n, chain))
        remaining -= n
        if remaining == 0:
            break
    if remaining or not entries:
        return None
    # Avoid approximating overlapping transitions or end-marker bridge semantics.
    if any(n < 64 or n != e["frames"] - e["overlap"] for e,n,_ in entries):
        return None
    specs = []
    for i,(e,n,identity) in enumerate(entries):
        left = i > 0 and e["link"] == "extend" and e["overlap"] > 0
        right = i+1 < len(entries) and entries[i+1][0]["link"] == "extend" and entries[i+1][0]["overlap"] > 0
        head, end = (32 if left else 0), (n-32 if right else n)
        parts = []
        if head:
            parts.append((0, head, ["head", entries[i-1][2], identity]))
        if end > head:
            parts.append((head, end, ["body", identity, head, end]))
        if end < n:
            parts.append((end, n, ["tail", identity, entries[i+1][2]]))
        specs.append([(a,b,_studio_export_path(plan,k,b-a,encoder)) for a,b,k in parts])
    paths = [p for group in specs for _,_,p in group]
    valid = {p:_valid_export_clip(p,plan,b-a) for group in specs for a,b,p in group}
    for path, hit in valid.items():
        if hit:
            _touch_export(path)
    if all(valid.values()):
        print(f"[H3ZS] Studio smart export: {len(paths)}/{len(paths)} cached body/seam parts")
        if progress:
            progress(plan["frames"], plan["frames"])
        return paths
    reference = None
    tail = None
    previous = None
    done = 0
    tail_size = max(1, max(e["overlap"] for e,_,_ in entries))
    def finish(i, frames):
        nonlocal done
        for a,b,path in specs[i]:
            if not valid[path]:
                _encode_studio_clip(plan, path, frames[a:b], encoder)
        done += len(frames)
        if progress:
            progress(done, plan["frames"])
    for i,e,loaded,frames in _prefetched_sources(plan, [e for e,_,_ in entries]):
        n = entries[i][1]
        if loaded is not None:
            if i == 0:
                reference = torch.tensor(loaded[1], dtype=torch.float32)
        else:
            if reference is None:
                reference = _colour_call(studio.stats, frames, window=36)
                if reference is not None and len(frames) > 48:
                    frames = _colour_call(studio.pull, frames, reference, 36, i+1)
            else:
                if e["link"] == "extend" and e["overlap"] and tail is not None:
                    frames = studio.tone_shift(tail, frames, e["overlap"], i+1)
                frames = _colour_call(studio.pull, frames, reference, e["overlap"] if e["link"] == "extend" else 0, i+1)
            studio_cache.save(plan["project_dir"], e["colour_key"], frames, reference if i == 0 else None)
            frames = studio_cache.quantize(frames)
        if len(frames) != e["frames"]:
            raise RuntimeError("Studio cached frame count mismatch")
        tail = frames[-tail_size:].clone()
        current = frames[e["overlap"]:e["overlap"]+n]
        if previous is not None:
            if e["link"] == "extend" and e["overlap"]:
                studio.bridge_pair(previous, current)
            finish(i-1, previous)
        previous = current
    finish(len(entries)-1, previous)
    print(f"[H3ZeroStudio] Studio smart export: {sum(valid.values())}/{len(paths)} cached body/seam parts")
    return paths


def level_lock_eligible(sources, total, n):
    if not n:
        return True
    counts = [int(e["frames"]) - int(e["overlap"]) for e in sources]
    return 2 <= n <= 48 and bool(counts) and all(c > 0 for c in counts) and 0 < total <= sum(counts)


def _level_lock_simple(sources, total, n):
    counts = [e["frames"] - e["overlap"] for e in sources]
    return total == sum(counts) and all(c >= n for c in counts)


def level_lock_stream(blocks, joins, total, n):
    """Apply classic joins in timeline order, holding only the unresolved window.
    The input blocks are already overlap-trimmed. Future joins may reach back
    across short takes; never emit frames that such a join can still modify.
    """
    from . import h3s_seams
    joins = iter(sorted(set(j for j in joins if 0 < j < total)))
    at = next(joins, None)
    base = 0
    buffer = None
    for block in blocks:
        if not len(block):
            continue
        buffer = block.clone() if buffer is None else torch.cat((buffer, block), dim=0)
        while len(buffer):
            loaded = base + len(buffer)
            safe = min(loaded, max(base, at - n)) if at is not None else loaded
            if safe > base:
                count = safe - base
                yield buffer[:count]
                buffer = buffer[count:].clone()
                base = safe
                if not len(buffer):
                    buffer = None
                    break
            if at is None or loaded < min(total, at + n):
                break
            # At this point buffer includes the exact classic left and right
            # windows, even when either side spans several short takes.
            lo, hi = max(0, at - n), min(total, at + n)
            assert lo >= base
            h3s_seams.level_lock(buffer[lo-base:hi-base], at-lo, n)
            at = next(joins, None)
    if buffer is not None and len(buffer):
        raise RuntimeError("Incomplete Level Lock streaming window")
    if base != total or at is not None:
        raise RuntimeError(f"Level Lock timeline incomplete: {base}/{total}")


def _level_lock_blocks(plan):
    """Read each master once; keep only one decoded take plus seam windows."""
    left = int(plan["frames"])
    for entry in plan["sources"]:
        if left <= 0:
            break
        frames = media.read_frames(entry["path"])
        if len(frames) != entry["frames"]:
            raise RuntimeError("Segment frame count changed during export")
        current = frames[entry["overlap"]:entry["overlap"]+left]
        for offset in range(0, len(current), 8):
            yield current[offset:offset+8]
        left -= len(current)
        del current, frames
    if left:
        raise RuntimeError("Level Lock source frames missing")


def level_lock_pair(left, right, n):
    """Apply the classic correction to the bounded windows around a join."""
    from . import h3s_seams
    nb, na = min(n, len(left)), min(n, len(right))
    if min(nb, na) < 2:
        return
    window = torch.cat((left[-nb:], right[:na]), dim=0)
    h3s_seams.level_lock(window, nb, n)
    left[-nb:].copy_(window[:nb])
    right[:na].copy_(window[nb:])


def _compatible_export_parts(plan, paths, entries, encoder):
    """Keep the largest compatible cohort. Repair only divergent parts first.

    Prefer lossless packet-copy of a known closed-GOP master (including end trims).
    If no exact compatible replacement is possible, prepare a homogeneous encoded
    cohort from original sources. Never concatenate unequal decoder configurations.
    """
    from collections import Counter
    signatures = [media.h264_signature(p) for p in paths]
    if len(set(signatures)) <= 1:
        return paths
    target, frequency = Counter(signatures).most_common(1)[0]
    repaired = list(paths)
    fixes = 0
    for i, ((entry, count), path, sig) in enumerate(zip(entries, paths, signatures)):
        if sig == target:
            continue
        try:
            import comfy.model_management as mm
            mm.throw_exception_if_processing_interrupted()
        except ImportError:
            pass
        temp = path + f".{os.getpid()}.{threading.get_ident()}.repair.mp4"
        try:
            if (media.h264_signature(entry["path"]) == target
                    and _copy_shared_clip(plan, entry, count, temp)
                    and _valid_export_clip(temp, plan, count)
                    and media.h264_signature(temp) == target):
                media.replace_file(temp, path)
                fixes += 1
                continue
        finally:
            if os.path.isfile(temp):
                os.remove(temp)
        candidate, _ = _export_clip(plan, entry, count, encoder, force_encode=True)
        if media.h264_signature(candidate) == target:
            repaired[i] = candidate
            fixes += 1
    if all(media.h264_signature(p) == target for p in repaired):
        print(f"[H3ZS] Smart export compatibility: repaired {fixes}/{len(paths)} divergent parts; kept {frequency} compatible parts")
        return repaired
    # Mixed source encoders can have incompatible SPS/PPS even with High profile.
    # Reuse normalized cached variants, and encode originals only as needed.
    print(f"[H3ZS] Smart export: {len(paths)-frequency-fixes} remaining incompatible parts; preparing uniform H.264 cohort")
    uniform = []
    for entry, count in entries:
        try:
            import comfy.model_management as mm
            mm.throw_exception_if_processing_interrupted()
        except ImportError:
            pass
        candidate, _ = _export_clip(plan, entry, count, encoder, force_encode=True)
        uniform.append(candidate)
    if len({media.h264_signature(p) for p in uniform}) != 1:
        raise RuntimeError("Smart export: normalized H.264 decoder configurations still differ")
    return uniform


def smart_render(plan, destination, out_audio, encoder="cpu", progress=None):
    """Exact trims and validated stream-copy, including eligible Studio clips."""
    import numpy as np
    if plan.get("export_film_grain") or plan.get("level_lock_frames"):return None
    paths = _studio_parts(plan, encoder, progress) if plan.get("studio") else []
    if paths is None:
        return None
    remaining = 0 if paths else int(plan["frames"])
    hits = 0
    done = 0
    entries = []
    for entry in ([] if paths else plan["sources"]):
        count = min(remaining, entry["frames"] - entry["overlap"])
        if count <= 0:
            continue
        try:
            import comfy.model_management as mm
            mm.throw_exception_if_processing_interrupted()
        except ImportError:
            pass
        path, hit = _export_clip(plan, entry, count, encoder)
        paths.append(path)
        entries.append((entry, count))
        hits += int(hit)
        remaining -= count
        done += count
        if progress:
            progress(done, plan["frames"])
        if remaining == 0:
            break
    if remaining or not paths:
        raise RuntimeError("Smart export timeline incomplete")
    if entries:
        paths = _compatible_export_parts(plan, paths, entries, encoder)
    media.ffmpeg_concat_masters(paths, destination, plan["fps"], plan["frames"],
                                out_audio["waveform"][0], out_audio["sample_rate"],
                                encoder="cpu")
    info = media.video_info(destination, plan["fps"])
    if not info["has_audio"] or info["frames"] != plan["frames"]:
        os.remove(destination)
        raise RuntimeError("Smart export output invalid")
    if not plan.get("studio"):
        print(f"[H3ZeroStudio] Smart export: {hits}/{len(paths)} cached segments, stream-copy mux")
    first = media.sample_video_frames(destination, [0], plan["width"], plan["height"])
    return torch.from_numpy(np.array(first, copy=True)).float().div_(255.0)


def render(plan, destination, out_audio, encoder="cpu", progress=None):
    """Encode one prepared take at a time, keeping only a 32-frame seam tail.

    The one temporary MP4 and PCM WAV live in the same removable staging folder.
    No decoded-frame .pt list, stitched float32 tensor or full-video mmap exists.
    """
    import imageio_ffmpeg
    from . import h3s_studio_color as studio

    total = int(plan["frames"])
    rate = int(plan["fps"])
    level_n = 0 if plan.get("studio") else int(plan.get("level_lock_frames") or 0)
    if not level_lock_eligible(plan["sources"], total, level_n):
        raise ValueError("Invalid Level Lock timeline")
    tail_frames = max(TAIL, level_n)
    if encoder not in ("cpu", "nvenc"):
        raise ValueError("Unsupported pipe export encoder")
    started = time.perf_counter()
    reported = started
    from . import h3s_grain
    grain_processor=h3s_grain.Processor(plan.get("export_film_grain"))
    os.makedirs(os.path.dirname(os.path.abspath(destination)), exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".h3zs_pipe_export_", dir=os.path.dirname(os.path.abspath(destination))) as directory:
        output = os.path.join(directory, "film.mp4")
        audio_file = os.path.join(directory, "sound.wav")
        error_file = os.path.join(directory, "ffmpeg.log")
        _write_audio(audio_file, out_audio["waveform"][0], int(out_audio["sample_rate"]))
        command = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-y", "-hide_banner",
                   "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s:v", f"{plan['width']}x{plan['height']}", "-r", str(rate), "-i", "pipe:0",
                   "-i", audio_file, "-map", "0:v:0", "-map", "1:a:0",
                   "-vf", "scale=out_color_matrix=bt709:out_range=tv",
                   "-colorspace", "bt709", "-color_primaries", "bt709",
                   "-color_trc", "bt709", "-color_range", "tv"]
        if encoder == "nvenc":
            command += ["-c:v", "h264_nvenc", "-preset", "p4",
                        "-rc", "vbr", "-cq", "16", "-b:v", "0"]
        else:
            command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "16"]
        command += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                    "-t", f"{total / rate:.9f}", "-movflags", "+faststart", output]
        process = None
        done = 0
        held = None
        preview = None
        studio_ref = None
        studio_tail = None
        tail_size = max(1, max((e["overlap"] for e in plan["sources"]), default=0))
        with open(error_file, "w+b") as errors:
            try:
                process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                           stdout=subprocess.DEVNULL, stderr=errors)

                def write_frames(frames):
                    nonlocal done, reported
                    if not len(frames):
                        return
                    for at in range(0, int(frames.shape[0]), 8):
                        try:
                            import comfy.model_management as mm
                            mm.throw_exception_if_processing_interrupted()
                        except ImportError:
                            pass  # standalone tests do not import ComfyUI
                        block_frames=frames[at:at+8]
                        if plan.get("edits"):
                            from .h3s_native_edit import overlay
                            block_frames = overlay(block_frames,done,plan["edits"])
                        if plan.get("export_film_grain"):
                            block_frames=grain_processor.apply(block_frames,done)
                        block = media.to_uint8(block_frames)
                        _pipe_write(process, errors, block.tobytes())
                        done += int(block.shape[0])
                        now = time.perf_counter()
                        if progress and (now - reported > 0.7 or done == total):
                            try:
                                progress(done, total)
                            except Exception:
                                pass
                            reported = now

                if level_n and not _level_lock_simple(plan["sources"], total, level_n):
                    joins = []
                    cursor = 0
                    for entry in plan["sources"]:
                        if cursor and entry["link"] == "extend" and entry["overlap"]:
                            joins.append(cursor)
                        cursor += entry["frames"] - entry["overlap"]
                    for block in level_lock_stream(_level_lock_blocks(plan), joins, total, level_n):
                        if preview is None:
                            preview = block[:1].clone()
                        write_frames(block)
                    print(f"[H3ZS] Level Lock bounded-window export: {done}/{total} frames")
                for no, entry in enumerate([] if done == total else plan["sources"]):
                    if done >= total:
                        break
                    if held is not None and done + len(held) >= total:
                        # The video end marker falls inside the deferred tail:
                        # do not load or bridge a later scene after the cut.
                        write_frames(held[:total - done])
                        held = None
                        break
                    loaded = (studio_cache.load(plan["project_dir"], entry["colour_key"], entry["frames"])
                              if entry["colour_key"] else None)
                    if loaded is not None and plan["studio"] and no == 0 and loaded[1] is None:
                        # Older standalone caches may lack the original Lab anchor.
                        # A one-scene export can still use those pixels as-is.
                        if len(plan["sources"]) > 1:
                            loaded = None
                    frames = loaded[0] if loaded is not None else media.read_frames(entry["path"])
                    if int(frames.shape[0]) != entry["frames"]:
                        raise RuntimeError(f"Segment {no + 1} frames changed during export")
                    if plan["studio"]:
                        if loaded is not None:
                            if studio_ref is None and loaded[1] is not None:
                                studio_ref = torch.tensor(loaded[1], dtype=torch.float32)
                        else:
                            if studio_ref is None:
                                studio_ref = _colour_call(studio.stats, frames, window=36)
                                if studio_ref is not None and len(frames) > 48:
                                    frames = _colour_call(studio.pull, frames, studio_ref, 36, no + 1)
                            else:
                                if entry["link"] == "extend" and entry["overlap"] and studio_tail is not None:
                                    frames = studio.tone_shift(studio_tail, frames, entry["overlap"], no + 1)
                                frames = _colour_call(studio.pull, frames, studio_ref,
                                                     entry["overlap"] if entry["link"] == "extend" else 0, no + 1)
                            if entry["colour_key"]:
                                studio_cache.save(plan["project_dir"], entry["colour_key"], frames,
                                                  studio_ref if no == 0 else None)
                                frames = studio_cache.quantize(frames)
                        studio_tail = frames[-tail_size:].clone()
                    current = frames[entry["overlap"]:]
                    if held is not None:
                        if plan["studio"] and entry["link"] == "extend" and entry["overlap"]:
                            studio.bridge_pair(held, current)
                        elif level_n and entry["link"] == "extend" and entry["overlap"]:
                            level_lock_pair(held, current, level_n)
                        write_frames(held)
                        held = None
                    if done + len(current) > total:
                        current = current[:total - done]
                    if preview is None and len(current):
                        preview = current[:1].clone()
                    if len(current) > tail_frames:
                        write_frames(current[:-tail_frames])
                        held = current[-tail_frames:].clone()
                    elif len(current):
                        held = current.clone()
                    del current, frames
                if held is not None:
                    write_frames(held)
                    del held
                process.stdin.close()
                code = process.wait(timeout=max(180, int(total / rate * 15) + 120))
                if code:
                    errors.flush()
                    errors.seek(0)
                    raise RuntimeError("FFmpeg pipe encoder failed: " + errors.read().decode(errors="replace")[-2000:])
            finally:
                if process is not None:
                    if process.poll() is None:
                        process.kill()
                        process.wait()
                    if process.stdin is not None and not process.stdin.closed:
                        try:
                            process.stdin.close()
                        except (OSError, ValueError):
                            pass
        if done != total:
            raise RuntimeError(f"Pipe export emitted {done} instead of {total} frames")
        info = media.video_info(output, rate)
        if info["frames"] != total or not info["has_audio"]:
            raise RuntimeError(f"Pipe MP4 validation failed: {info['frames']} frames, audio={info['has_audio']}")
        media.replace_file(output, destination)
        if progress:
            progress(total, total)
        return preview if preview is not None else torch.zeros(1, plan["height"], plan["width"], 3)
