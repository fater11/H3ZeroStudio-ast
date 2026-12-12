"""Experimental ffmpeg pipe export: frame-exact overlaps, audio and no frame spool."""
import os
import torch

from h3s import h3s_media as media
from h3s import h3s_stream_export as pipe
from test_gen import dirs, patcher, project


def test_stream_export_direct_pipe_preserves_overlap_and_audio(tmp_path):
    first = torch.zeros(16, 64, 96, 3)
    second = torch.ones(16, 64, 96, 3) * 0.3
    path_a = str(tmp_path / "a.mp4")
    path_b = str(tmp_path / "b.mp4")
    target = str(tmp_path / "stream.mp4")
    media.write_mp4(path_a, first, fps=24)
    media.write_mp4(path_b, second, fps=24)
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": path_a, "frames": 16, "overlap": 0, "link": "start", "colour_key": None},
        {"path": path_b, "frames": 16, "overlap": 4, "link": "extend", "colour_key": None},
    ], "width": 96, "height": 64, "fps": 24, "frames": 28, "studio": False}
    audio = {"waveform": torch.zeros(1, 2, 56000), "sample_rate": 48000}
    seen = []
    preview = pipe.render(plan, target, audio, encoder="cpu",
                          progress=lambda done, total: seen.append((done, total)))
    assert os.path.isfile(target)
    info = media.video_info(target)
    assert info["frames"] == 28
    assert info["has_audio"]
    assert preview.shape == (1, 64, 96, 3)
    assert seen[-1] == (28, 28)
    assert not list(tmp_path.glob(".h3zs_pipe_export_*"))
    assert not list(tmp_path.rglob("h3zs_stitch_frames_*"))


def test_studio_pipe_encodes_the_prepared_colour_cache(tmp_path):
    """С цветокоррекцией поток берёт готовый RGB8-слой отрезка, а не мастер."""
    from h3s import h3s_studio_cache as studio_cache

    master = torch.zeros(8, 64, 96, 3)
    graded = torch.zeros(8, 64, 96, 3)
    graded[..., 0] = 0.85          # warm grade: clearly different from the black master
    graded[..., 1] = 0.10
    graded[..., 2] = 0.10
    path = str(tmp_path / "master.mp4")
    media.write_mp4(path, master, fps=24)
    studio_cache.save(str(tmp_path), "colour-key", graded)
    assert studio_cache.path_for(str(tmp_path), "colour-key")
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": path, "frames": 8, "overlap": 0, "link": "start", "colour_key": "colour-key"}],
        "width": 96, "height": 64, "fps": 24, "frames": 8, "studio": True}
    target = str(tmp_path / "studio.mp4")
    preview = pipe.render(plan, target, {"waveform": torch.zeros(1, 2, 16000), "sample_rate": 48000},
                          encoder="cpu")
    assert os.path.isfile(target) and media.video_info(target)["frames"] == 8
    assert float(preview[..., 0].mean()) > 0.5      # the graded red, not the master's black
    assert float(preview[..., 1].mean()) < 0.3


def test_pipe_respects_end_marker_without_loading_later_scene(tmp_path, monkeypatch):
    first = torch.zeros(24, 64, 96, 3)
    second = torch.ones(24, 64, 96, 3)
    a, b = str(tmp_path / "head.mp4"), str(tmp_path / "tail.mp4")
    media.write_mp4(a, first, fps=24)
    media.write_mp4(b, second, fps=24)
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": a, "frames": 24, "overlap": 0, "link": "start", "colour_key": None},
        {"path": b, "frames": 24, "overlap": 0, "link": "start", "colour_key": None},
    ], "width": 96, "height": 64, "fps": 24, "frames": 18, "studio": False}

    real_read = media.read_frames
    def no_second_scene(path, *args, **kwargs):
        assert str(path) != b, "end marker should prevent opening later scenes"
        return real_read(path, *args, **kwargs)
    monkeypatch.setattr(media, "read_frames", no_second_scene)
    audio = {"waveform": torch.zeros(1, 2, 36000), "sample_rate": 48000}
    destination = str(tmp_path / "cut.mp4")
    pipe.render(plan, destination, audio)
    assert media.video_info(destination)["frames"] == 18


def test_frozen_take_streams_from_its_frozen_copy(tmp_path, monkeypatch):
    """Мастер мог быть удалён, а frozen/seg_<key>.mp4 — сохранён: сборка берёт его, а не отказывается."""
    from h3s import h3s_core as core
    from h3s import h3s_store as store

    p = core.normalize_project(project(id="pipe_frozen"))
    items = core.plan(p)
    frames = int(items[0]["frames"])
    frozen = str(tmp_path / "seg_held.mp4")
    media.write_mp4(frozen, torch.zeros(frames, 64, 96, 3), fps=24)
    p["segments"][0]["freeze"] = {"key": "held",
                                  "video": {"filename": "seg_held.mp4",
                                            "subfolder": "h3labstudio/pipe_frozen/frozen"}}
    monkeypatch.setattr(pipe, "_frozen_path", lambda ref: frozen
                        if (ref or {}).get("filename") == "seg_held.mp4" else None)
    monkeypatch.setattr(store, "master_path", lambda d, k, w, h: str(tmp_path / "gone.mp4"))
    monkeypatch.setattr(store, "load_wave", lambda d, k: (torch.zeros(2, 48000 * 10), 48000))
    plan, reason = pipe.prepare(str(tmp_path), p, ["held"], items[:1], 96, 64, 24)
    assert plan, reason                      # зафиксированный дубль больше не блокирует поток
    assert plan["sources"][0]["path"] == frozen
    assert plan["frozen_preview"] == [0]


def test_stream_export_nvenc_on_real_gpu(tmp_path):
    first = torch.zeros(8, 360, 640, 3)
    path = str(tmp_path / "gpu_source.mp4")
    target = str(tmp_path / "gpu_pipe.mp4")
    media.write_mp4(path, first, fps=24)
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": path, "frames": 8, "overlap": 0, "link": "start", "colour_key": None},
    ], "width": 640, "height": 360, "fps": 24, "frames": 8, "studio": False}
    audio = {"waveform": torch.zeros(1, 1, 16000), "sample_rate": 48000}
    pipe.render(plan, target, audio, encoder="nvenc")
    assert media.video_info(target)["frames"] == 8


def test_pipe_preflight_rejects_complex_processing_without_losing_modules(tmp_path):
    from h3s import h3s_core as core

    for field, value in (
        ("fr", {"enabled": True}),
        ("ar", {"enabled": True}),
        ("upscale", {"method": "learned"}),
        ("source", {"denoise": 0, "file": "footage.mp4"}),
    ):
        p = core.normalize_project(project(id="pipe_preflight_" + field))
        p["segments"][0][field] = value
        items = core.plan(p)
        plan, reason = pipe.prepare(str(tmp_path), p, ["a", "b"], items, 96, 64, 24)
        assert plan is None, f"{field} must use H3's compatible assembly path"
        assert reason


def test_pipe_export_falls_back_when_take_master_is_missing(patcher, dirs, monkeypatch):
    from fakes import FakeClip, FakeVAE, FakeAudioVAE
    from pathlib import Path
    from h3s import h3s_gen as gen, h3s_store as store

    p = project(id="pipe_missing_master")
    p["run"] = {"operation": "generate"}
    _, _, _, generated = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE())
    out, _ = dirs
    project_dir = Path(out) / "h3labstudio" / p["id"]
    store_master = Path(store.master_path(str(project_dir), generated["keys"][0], 96, 64))
    assert store_master.is_file()
    store_master.unlink()  # only fixture-generated file, never a user's cache

    def no_sample(*args, **kwargs):
        raise AssertionError("A cached Save must not regenerate diffusion latents")

    monkeypatch.setattr(gen, "sample_segment", no_sample)
    p["run"] = {"operation": "assemble", "export_pipe": True}
    _, _, _, result = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE())
    assert result["full"]["export_pipe"] is True
    assert result["full"]["export_pipe_used"] is False
    ref = result["full"]["video"]
    assert (Path(out) / ref["subfolder"] / ref["filename"]).is_file()


def test_frozen_assembly_uses_pipe_after_cache_clear(patcher, dirs, monkeypatch):
    from fakes import FakeClip, FakeVAE, FakeAudioVAE
    from h3s import h3s_gen as gen, h3s_store as store
    p = project(id="pipe_frozen_clear")
    p["run"] = {"operation": "generate"}
    _, _, _, generated = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE())
    d = str(dirs[0] / "h3labstudio" / p["id"])
    for seg, key in zip(p["segments"], generated["keys"]):
        seg["freeze"] = gen.freeze_segment(p["id"], key)
    store.clear(d, takes=True)
    for key in generated["keys"]:
        assert os.path.isfile(store.readable_master_path(d, key, 96, 64))
        assert store.load_wave(d, key) is not None
    def forbidden(*args, **kwargs):
        raise AssertionError("Frozen export must not sample or decode VAE")
    monkeypatch.setattr(gen, "sample_segment", forbidden)
    monkeypatch.setattr(gen, "decode_video", forbidden)
    monkeypatch.setattr(gen, "decode_audio", forbidden)
    monkeypatch.setattr(pipe, "select_encoder", lambda: "cpu")
    p["run"] = {"operation": "assemble", "export_pipe": True}
    _, _, _, result = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE())
    assert result["full"]["export_pipe_used"] is True
    ref = result["full"]["video"]
    assert media.video_info(str(dirs[0] / ref["subfolder"] / ref["filename"]))["has_audio"]
    monkeypatch.setattr(pipe, "render", forbidden)
    _, _, _, again = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE())
    assert again["full"]["export_pipe_used"] is True
    assert again["full"]["key"] == result["full"]["key"]


def test_smart_export_reuses_unchanged_clips(tmp_path, monkeypatch):
    a, b = str(tmp_path / "smart_a.mp4"), str(tmp_path / "smart_b.mp4")
    media.write_mp4(a, torch.zeros(16, 64, 96, 3), fps=24)
    media.write_mp4(b, torch.ones(16, 64, 96, 3) * 0.6, fps=24)
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": a, "frames": 16, "overlap": 0, "link": "start", "colour_key": None},
        {"path": b, "frames": 16, "overlap": 4, "link": "extend", "colour_key": None}],
        "width": 96, "height": 64, "fps": 24, "frames": 28, "studio": False}
    audio = {"waveform": torch.zeros(1, 2, 56000), "sample_rate": 48000}
    dest = str(tmp_path / "smart_first.mp4")
    pipe.smart_render(plan, dest, audio)
    assert media.video_info(dest)["frames"] == 28
    assert media.video_info(dest)["has_audio"]
    decoded = media.read_frames(dest)
    assert float(decoded[:16].mean()) < .1
    assert float(decoded[16:].mean()) > .4
    original = pipe._export_clip
    seen = []
    def tracked(*args, **kwargs):
        result = original(*args, **kwargs)
        seen.append(result[1])
        return result
    monkeypatch.setattr(pipe, "_export_clip", tracked)
    pipe.smart_render(plan, str(tmp_path / "smart_second.mp4"), audio)
    assert seen == [True, True]
    media.write_mp4(b, torch.ones(16, 64, 96, 3) * 0.8, fps=24)
    seen.clear()
    pipe.smart_render(plan, str(tmp_path / "smart_third.mp4"), audio)
    assert seen == [True, False]


def test_studio_smart_warm_cache_skips_rgb(tmp_path, monkeypatch):
    from h3s import h3s_studio_cache as sc
    a, b = str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")
    x = torch.linspace(.15, .5, 80).view(80,1,1,1).expand(80,64,96,3).clone()
    y = torch.linspace(.4, .7, 84).view(84,1,1,1).expand(84,64,96,3).clone()
    media.write_mp4(a, x, fps=24)
    media.write_mp4(b, y, fps=24)
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": a, "frames": 80, "overlap": 0, "link": "start", "colour_key": "studio-a"},
        {"path": b, "frames": 84, "overlap": 16, "link": "extend", "colour_key": "studio-b"}],
        "width": 96, "height": 64, "fps": 24, "frames": 148, "studio": True}
    audio = {"waveform": torch.zeros(1,2,296000), "sample_rate": 48000}
    first = str(tmp_path / "first.mp4")
    assert pipe.smart_render(plan, first, audio) is not None
    assert media.video_info(first)["frames"] == 148
    assert media.video_info(first)["has_audio"]
    expected = media.read_frames(first)
    original = media.read_frames
    def forbidden(*args, **kwargs):
        raise AssertionError("warm Studio export must not decode source RGB or encode again")
    monkeypatch.setattr(media, "read_frames", forbidden)
    monkeypatch.setattr(sc, "load", forbidden)
    monkeypatch.setattr(pipe, "_encode_studio_clip", forbidden)
    second = str(tmp_path / "second.mp4")
    assert pipe.smart_render(plan, second, audio) is not None
    assert torch.equal(expected, original(second))


def test_nvdec_failure_retries_software(monkeypatch, tmp_path):
    from types import SimpleNamespace
    calls = []
    monkeypatch.setattr(pipe, "_nvdec_eligible", lambda *a: True)
    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=1 if len(calls)==1 else 0, stderr=b"")
    monkeypatch.setattr(pipe.subprocess, "run", run)
    command = ["ffmpeg", "-i", "input.mp4", "out.mp4"]
    result = pipe._run_clip_encoder(command, "input.mp4", str(tmp_path/"out.mp4"),
                                    24, "nvenc", lambda p: True)
    assert result.returncode == 0
    assert calls[0][1:3] == ["-hwaccel", "cuda"]
    assert calls[1] == command


def test_node_has_no_latent_output(monkeypatch):
    from h3s import nodes, h3s_gen as gen
    seen = {}
    def run(*args, **kwargs):
        seen.update(kwargs)
        return torch.zeros(1, 8, 8, 3), {"sample_rate": 48000}, None, {}
    monkeypatch.setattr(gen, "run_project", run)
    node = nodes.ZL_H3ZeroStudioLab()
    assert node.RETURN_TYPES == ("IMAGE", "AUDIO")
    assert len(node.run("{}")["result"]) == 2
    assert seen["return_latent"] is False


def test_export_cache_prune_never_touches_originals(tmp_path):
    cache = tmp_path / "cache"
    clips = cache / "export_segments"
    clips.mkdir(parents=True)
    oldest = clips / ("a"*32 + ".mp4")
    newest = clips / ("b"*32 + ".mp4")
    original = cache / "seg_original.pt"
    frozen = tmp_path / "frozen" / "master.mp4"
    frozen.parent.mkdir()
    for p in (oldest, newest, original, frozen):
        p.write_bytes(b"x"*100)
    os.utime(oldest,(1,1))
    os.utime(newest,(2,2))
    assert pipe.prune_export_cache(str(tmp_path), max_bytes=100, reserve_bytes=0) == 1
    assert not oldest.exists() and newest.exists() and original.exists() and frozen.exists()


def test_colour_gpu_failure_falls_back(monkeypatch):
    monkeypatch.setattr(pipe, "_colour_device", lambda: "cuda")
    seen = []
    def compute(device=None):
        seen.append(device)
        if device:
            raise RuntimeError("simulated CUDA OOM")
        return 42
    assert pipe._colour_call(compute) == 42
    assert seen == ["cuda", None]


def test_export_repairs_only_missing_take(patcher, dirs, monkeypatch):
    from fakes import FakeClip, FakeVAE, FakeAudioVAE
    from h3s import h3s_gen as gen, h3s_store as store
    p = project(id="pipe_repair")
    p["run"] = {"operation": "generate"}
    _, _, _, made = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE())
    d = str(dirs[0] / "h3labstudio" / p["id"])
    key = made["keys"][1]
    os.remove(store.readable_master_path(d,key,96,64))
    os.remove(store.readable_wave_path(d,key))
    calls = []
    orig = gen.decode_video
    def decode(*args, **kwargs):
        calls.append(1)
        return orig(*args, **kwargs)
    def forbidden(*args, **kwargs):
        raise AssertionError("export must not sample")
    monkeypatch.setattr(gen, "decode_video", decode)
    monkeypatch.setattr(gen, "sample_segment", forbidden)
    monkeypatch.setattr(pipe, "select_encoder", lambda: "cpu")
    p["run"] = {"operation": "assemble", "export_pipe": True}
    _, _, latent, result = gen.run_project(patcher, FakeClip(), FakeVAE(), p, FakeAudioVAE(), return_latent=False)
    assert latent is None and result["full"]["export_pipe_used"]
    assert len(calls) == 1
    assert os.path.isfile(store.readable_master_path(d,key,96,64))
    assert store.load_wave(d,key) is not None


def test_export_prewarm_reuses_cache(tmp_path, monkeypatch):
    path = str(tmp_path / "master.mp4")
    media.write_mp4(path, torch.zeros(16,64,96,3), fps=24)
    assert pipe.prewarm_take(str(tmp_path),path,16,4,96,64,24,"cpu")
    plan = {"project_dir": str(tmp_path), "width": 96, "height": 64, "fps": 24}
    entry = {"path": path, "frames":16, "overlap":4}
    def forbidden(*a, **kw):
        raise AssertionError("prewarmed segment must not be encoded again")
    monkeypatch.setattr(pipe, "_run_clip_encoder", forbidden)
    _, hit = pipe._export_clip(plan,entry,12,"cpu")
    assert hit


def test_long_music_timeline_19_segments_frame_and_audio_exact(tmp_path):
    """Long synthetic masters: real MP4 encoding, overlap and exact audio length."""
    import av
    frames=243
    fps=24
    rate=48000
    path=str(tmp_path/"master.mp4")
    media.write_mp4(path,torch.zeros(frames,32,48,3),fps=fps)
    sources=[{"path":path,"frames":frames,"overlap":22 if i%3 else 0,
              "link":"extend" if i%3 else "start","colour_key":None}
             for i in range(19)]
    total=sum(s["frames"]-s["overlap"] for s in sources)
    samples=round(total/fps*rate)
    audio={"waveform":torch.zeros(1,2,samples),"sample_rate":rate}
    target=str(tmp_path/"long_song.mp4")
    plan={"project_dir":str(tmp_path),"sources":sources,"width":48,"height":32,
          "fps":fps,"frames":total,"studio":False}
    seen=[]
    pipe.render(plan,target,audio,encoder="cpu",progress=lambda done,n:seen.append((done,n)))
    info=media.video_info(target)
    assert info["frames"]==total and info["has_audio"]
    assert seen[-1]==(total,total)
    with av.open(target) as c:
        a=c.streams.audio[0]
        assert abs(float(a.duration*a.time_base)-samples/rate)<=1/fps
    assert not list(tmp_path.glob(".h3zs_pipe_export_*"))


def test_locked_audio_series_uses_fast_save_with_classic_sound(patcher, dirs, monkeypatch):
    from fakes import FakeClip, FakeVAE, FakeAudioVAE
    from h3s import h3s_gen as gen, h3s_core as core
    from h3s.h3s_disk_chain import DiskTensorList
    p = project(id="locked_song_stream", audio={"mode": "locked"}, end=60)
    p["settings"]["level_lock"] = False
    sr = 8000
    audio = {"waveform": (0.15 * torch.sin(torch.arange(sr * 5).float() * 0.13))[None, None].repeat(1,2,1),
             "sample_rate": sr}
    clip, vae, avae = FakeClip(), FakeVAE(), FakeAudioVAE()
    p["run"] = {"operation": "generate"}
    gen.run_project(patcher, clip, vae, p, avae, audio)
    p["run"] = {"operation": "assemble", "export_stream": False, "export_colour": False}
    _, classic_audio, _, classic = gen.run_project(patcher, clip, vae, p, avae, audio)
    calls = []
    real_stitch = gen.stitch_audio
    def stitch(*args, **kwargs):
        calls.append(kwargs.get("skip"))
        return real_stitch(*args, **kwargs)
    def forbidden(*args, **kwargs):
        raise AssertionError("Fast save must not sample or build a full decoded disk chain")
    monkeypatch.setattr(gen, "stitch_audio", stitch)
    monkeypatch.setattr(gen, "sample_segment", forbidden)
    monkeypatch.setattr(DiskTensorList, "append", forbidden)
    monkeypatch.setattr(pipe, "select_encoder", lambda: "cpu")
    p["run"] = {"operation": "assemble", "export_stream": True, "export_colour": False}
    frame, fast_audio, _, fast = gen.run_project(patcher, clip, vae, p, avae, audio, return_latent=False)
    assert fast["full"]["export_pipe_used"] is True
    assert frame.shape[0] == 1
    assert calls == [[False, True]]
    assert fast["full"]["frames"] == classic["full"]["frames"] == 60
    assert fast_audio["sample_rate"] == classic_audio["sample_rate"]
    assert torch.allclose(fast_audio["waveform"], classic_audio["waveform"], atol=1e-6)
    ref = fast["full"]["video"]
    info = media.video_info(os.path.join(str(dirs[0]), ref["subfolder"], ref["filename"]))
    assert info["frames"] == 60 and info["has_audio"]
    calls.clear()
    _, _, _, again = gen.run_project(patcher, clip, vae, p, avae, audio, return_latent=False)
    assert again["full"]["key"] == fast["full"]["key"]
    assert not calls


def test_locked_audio_partial_coverage_and_no_lock_share_policy():
    from h3s import h3s_gen as gen, h3s_core as core
    p = core.normalize_project({"segments": [{"frames": 56}, {"frames": 56}, {"frames": 56}]})
    items = core.plan(p)
    cov = torch.zeros(core.audio_len(items[-1]["end"]))
    second = items[1]
    lo = round(second["start"] / 24 * core.AUDIO_LATENT_FPS)
    hi = round((second["start"] + second["overlap"]) / 24 * core.AUDIO_LATENT_FPS)
    assert hi > lo
    cov[lo:hi] = 1
    assert gen.assembly_audio_seam(p, items, 24, cov, locked=True)["skip"] == [False, True, False]
    assert "skip" not in gen.assembly_audio_seam(p, items, 24, cov, locked=False)

def test_level_lock_pipe_matches_classic_windows():
    from h3s import h3s_seams
    g = torch.Generator().manual_seed(7)
    for n in (2, 12, 32, 48):
        a = torch.rand(55, 16, 24, 3, generator=g) * .35
        b = torch.rand(61, 16, 24, 3, generator=g) * .55 + .3
        expected = torch.cat((a, b))
        h3s_seams.level_lock(expected, len(a), n)
        pipe.level_lock_pair(a, b, n)
        assert torch.equal(torch.cat((a,b)), expected)


def test_level_lock_direct_pipe(tmp_path, monkeypatch):
    from h3s import h3s_seams
    a = torch.ones(36, 64, 96, 3) * .25
    b = torch.ones(36, 64, 96, 3) * .55
    pa, pb = str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")
    media.write_mp4(pa, a, fps=24)
    media.write_mp4(pb, b, fps=24)
    plan = {"project_dir": str(tmp_path), "sources": [
        {"path": pa, "frames":36, "overlap":0, "link":"start", "colour_key":None},
        {"path": pb, "frames":36, "overlap":4, "link":"extend", "colour_key":None},
    ], "width":96, "height":64, "fps":24, "frames":68, "studio":False, "level_lock_frames":12}
    audio = {"waveform":torch.zeros(1,2,136000), "sample_rate":48000}
    assert pipe.smart_render(plan, str(tmp_path / "smart.mp4"), audio) is None
    target = str(tmp_path / "level.mp4")
    calls = []
    original = pipe.level_lock_pair
    def track(left, right, n):
        calls.append((len(left),n))
        return original(left,right,n)
    monkeypatch.setattr(pipe,"level_lock_pair",track)
    pipe.render(plan,target,audio)
    assert calls == [(32,12)]
    assert media.video_info(target)["frames"] == 68
    assert media.video_info(target)["has_audio"]
    assert not list(tmp_path.rglob("*.frames"))
    assert not list(tmp_path.glob(".h3zs_pipe_export_*"))
    assert pipe.level_lock_eligible(plan["sources"], 50,12)
    assert pipe.level_lock_eligible(plan["sources"],68,48)


def test_ram_rgb_scratch_has_no_files_and_refuses_low_memory(monkeypatch, tmp_path):
    import psutil
    from types import SimpleNamespace
    from h3s import h3s_disk_chain as dc
    monkeypatch.setattr(psutil,"virtual_memory",lambda:SimpleNamespace(available=8*1024**3))
    frames=torch.rand(9,16,24,3)
    chain=dc.MemoryFrameList()
    chain.append(frames)
    assert chain.shape(0)==tuple(frames.shape)
    assert (chain[0]-frames).abs().max()<=.5/255+1e-6
    chain[0]=None
    assert chain[0] is None
    chain.close()
    monkeypatch.setattr(psutil,"virtual_memory",lambda:SimpleNamespace(available=1))
    import pytest
    with pytest.raises(RuntimeError,match="SSD spill is disabled"):
        dc.require_frame_ram(1024,"test")
    assert not list(tmp_path.iterdir())

def test_level_lock_bounded_windows_exact():
    from h3s import h3s_seams
    g = torch.Generator().manual_seed(91)
    for total, joins, n in [(37,[3,7,9,24,35],12),(37,[4,5,12,30,36],48),(37,[15,35],2),(37,[],12)]:
        raw = torch.rand(total, 12, 16, 3, generator=g)
        expected = raw.clone()
        for at in joins:
            h3s_seams.level_lock(expected, at, n)
        actual = torch.cat(list(pipe.level_lock_stream((raw[i:i+3] for i in range(0,total,3)), joins,total,n)))
        assert torch.equal(actual,expected)


def test_level_lock_pipe_trim_and_short_segments(tmp_path):
    sizes = [15,8,19]
    entries = []
    for i, size in enumerate(sizes):
        path = str(tmp_path / f"part{i}.mp4")
        media.write_mp4(path, torch.ones(size,64,96,3)*(0.2+i*.2),fps=24)
        entries.append({"path":path,"frames":size,"overlap":0 if i==0 else 4,"link":"start" if i==0 else "extend","colour_key":None})
    plan = {"project_dir":str(tmp_path),"sources":entries,"width":96,"height":64,"fps":24,"frames":30,"studio":False,"level_lock_frames":12}
    target = str(tmp_path/"trim.mp4")
    pipe.render(plan,target,{"waveform":torch.zeros(1,2,60000),"sample_rate":48000})
    info = media.video_info(target)
    assert info["frames"]==30 and info["has_audio"]
