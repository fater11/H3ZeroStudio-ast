"""AI TV Studio: script planning on the H3 grid, brand storage, duplicate hashing, overlay command."""
import json
import os
import shutil
import subprocess

import pytest

from h3s import h3s_tv as tv


def test_plan_keeps_h3_grid_and_exact_total(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    for minutes in (3, 5, 10):
        scenes = tv.plan(minutes, "medium", "")
        frames = [s["frames"] for s in scenes]
        want = minutes * 60 * tv.FPS
        assert sum(tv.exported_frames(scenes, want)) == want   # the tail scene is cut at the frame budget
        assert sum(frames) >= want and sum(frames) - want < tv.TRAINED[0]
        assert all((f - 5) % tv.GRID == 0 for f in frames), frames
        assert all(tv.TRAINED[0] <= f <= tv.TRAINED[1] for f in frames), frames
        assert scenes[0]["link"] == "cut" and all(s["link"] == "extend" for s in scenes[1:])


def test_plan_inserts_cta_slots_and_pace_bounds(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    scenes = tv.plan(3, "calm", "Заходите к нам")
    assert any(s["kind"] == "cta" for s in scenes)
    assert all(s["text"] == "Заходите к нам" for s in scenes if s["kind"] == "cta")
    calm = tv.plan(3, "calm", "")
    fast = tv.plan(3, "fast", "")
    assert min(s["frames"] for s in fast) <= min(s["frames"] for s in calm)
    assert len(fast) >= len(calm)   # faster pace = more, shorter scenes


def test_brand_roundtrip_and_normalization(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    saved = tv.brand_save({"name": "Кофейня на углу", "accent": "#ff8800", "cta_seconds": 999,
                           "logo_pos": "xx", "render": {"model": "m.safetensors", "piflow_steps": 7}})
    assert saved["id"] == "kofeinya-na-uglu"   # ids stay ASCII: they travel in URLs and folder names
    assert saved["logo_pos"] == "br" and saved["cta_seconds"] == 60.0
    assert saved["render"]["piflow_steps"] == 0 and saved["render"]["no_audio"] is False
    assert [b["id"] for b in tv.brands()] == [saved["id"]]
    assert tv.brand_get(saved["id"])["name"] == "Кофейня на углу"
    tv.brand_delete(saved["id"])
    assert tv.brands() == []
    with pytest.raises(ValueError):
        tv.brand_save({"name": "  "})


def test_order_create_uses_brand_and_writes_scene_projects(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    tv.brand_save({"name": "Bar", "cta_text": "Скидка", "style_prefix": "тёплый свет,",
                   "render": {"model": "video\\H3\\x.safetensors", "clip": "clip.safetensors",
                              "width": 1344, "height": 768, "piflow_steps": 2, "no_audio": True}})
    order = tv.order_create("Вечер", "bar", 3, "medium", ["cast-a"])
    assert order["minutes"] == 3 and order["status"] == "draft"
    assert tv.order_get(order["id"])["scenes"][0]["cast"] == ["cast-a"]
    brand = tv.brand_get("bar")
    project = tv._project_for_scene(order, brand, order["scenes"][0])
    assert project["run"]["no_audio"] is True and project["audio"]["video_volume"] == 0.0
    assert project["settings"]["piflow_steps"] == 2
    assert project["settings"]["width"] == 1344 and project["settings"]["height"] == 768
    assert project["id"] == tv.scene_project_id(order["id"], 0)
    assert project["model_presets"]["tv"]["model"].endswith("x.safetensors")
    assert not tv.status(order)["scenes"][0]["ready"]


def test_order_run_rejects_incomplete_brand(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    tv.brand_save({"name": "NoRender"})
    order = tv.order_create("Пустой", "norender", 3)
    with pytest.raises(ValueError):
        tv.order_run(order["id"])


def test_hamming_and_dupes_grouping():
    a, b = "0" * 64, "0" * 64
    assert tv.hamming(a, b) == 0
    assert tv.hamming(a, "1" * 64) == 64


def _clip(path, color="red", size="320x240", seconds=2.0, fps=24, audio=False, src=None):
    """Синтетический клип: без GPU и без системного ffmpeg — только бинарь из пакета."""
    cmd = [tv.ffmpeg(), "-v", "error", "-y"]
    cmd += ["-f", "lavfi", "-i", src or f"color=c={color}:s={size}:d={seconds}:r={fps}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}", "-c:a", "aac", "-shortest"]
    cmd += ["-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)
    return str(path)


def test_dhash_separates_different_clips(tmp_path, monkeypatch):
    def clip(name, color):
        return _clip(tmp_path / name, color=color, size="160x96", seconds=1.0, fps=12)
    bright, bright2, dark = clip("a.mp4", "white"), clip("b.mp4", "yellow"), clip("c.mp4", "black")
    ha, hb, hc = tv.dhash(bright), tv.dhash(bright2), tv.dhash(dark)
    assert len(ha) == 72 and tv.hamming(ha, hb) < tv.hamming(ha, hc)
    assert not tv.dupes([bright, dark], threshold=6)["groups"]
    assert tv.dupes([bright, bright], threshold=6)["groups"]


def test_overlay_cmd_places_logo_and_text(tmp_path):
    cmd = tv.overlay_cmd("in.mp4", tmp_path / "out.mp4",
                         {"name": "B", "logo_pos": "tl", "logo_margin": 20, "logo_opacity": 0.5,
                          "cta_text": "Скидка 10%", "cta_seconds": 6}, logo=None, seconds=(1, 4))
    joined = " ".join(cmd)
    assert "drawtext" in joined and "between(t,1.000,4.000)" in joined
    assert str(tmp_path / "out.mp4") in cmd


def test_scene_project_has_no_audio_flag_in_export(tmp_path, monkeypatch):
    """run.no_audio travels into the project so the pack can skip the audio track."""
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    tv.brand_save({"name": "Mute", "render": {"model": "m", "clip": "c", "no_audio": True}})
    order = tv.order_create("Тихий", "mute", 3)
    project = tv._project_for_scene(order, tv.brand_get("mute"), order["scenes"][0])
    assert project["run"]["no_audio"] is True
    assert project["audio"]["video_volume"] == 0.0
    assert project["settings"]["cache"] is True
    json.dumps(project)   # must stay serialisable for the node's project widget
    assert os.path.isdir(str(tmp_path))


def test_ffmpeg_is_found_without_a_system_path(monkeypatch):
    """Экспорт не должен зависеть от PATH: бинарь берётся из окружения ComfyUI."""
    monkeypatch.delenv("PATH", raising=False)
    monkeypatch.delenv("H3LAB_FFMPEG", raising=False)
    tv._FFMPEG = None
    try:
        exe = tv.ffmpeg()
        assert os.path.isfile(exe)
    finally:
        tv._FFMPEG = None


def test_loop_joins_the_end_to_the_start(tmp_path, monkeypatch):
    """Конец ролика переходит в начало, а не в самого себя: длина D−c и первый кадр ≈ последний."""
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    src = _clip(tmp_path / "in.mp4", seconds=2.0, size="160x120", src="testsrc=size=160x120:rate=24:duration=2")
    out = tmp_path / "loop.mp4"
    got = tv.loop_export(src, out, crossfade=0.4)
    assert os.path.isfile(str(out))
    assert got["seconds"] == pytest.approx(1.6, abs=0.12)         # 2.0 − кроссфейд, а не 2.0 и не 1.2

    import av
    with av.open(str(out)) as c:
        frames = [f for f in c.decode(video=0)]
    assert len(frames) > 10
    first, last = frames[0].to_ndarray().astype("float32"), frames[-1].to_ndarray().astype("float32")
    same = abs(first.mean() - last.mean())
    assert same < 12, f"петля стыкует конец с концом: средний кадр разошёлся на {same:.1f}"


def test_playlist_normalizes_mismatched_clips(tmp_path, monkeypatch):
    """Плейлист из файлов с разными размерами, fps и без звука собирается в один кадр."""
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    a = _clip(tmp_path / "a.mp4", color="red", size="320x240", seconds=1.5, fps=24, audio=True)
    b = _clip(tmp_path / "b.mp4", color="blue", size="640x360", seconds=1.0, fps=30, audio=False)
    out = tmp_path / "playlist.mp4"
    got = tv.playlist_export([a, b], out)
    assert got["canvas"] == [320, 240] and got["clips"] == 2
    assert got["seconds"] == pytest.approx(2.5, abs=0.3)
    assert "b.mp4" in got["normalized"]
    info = tv.probe(out)
    assert (info["width"], info["height"]) == (320, 240) and info["has_audio"]


def test_failed_export_leaves_no_file_under_the_final_name(tmp_path, monkeypatch):
    """Сбой сборки не оставляет под готовым именем недописанного видео."""
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    out = tmp_path / "never.mp4"
    with pytest.raises(FileNotFoundError):
        tv.loop_export(str(tmp_path / "missing.mp4"), out)
    assert not out.exists() and not (tmp_path / "never.mp4.part.mp4").exists()


def test_overlay_checks_duration_before_marking_done(tmp_path, monkeypatch):
    monkeypatch.setattr(tv, "root", lambda: str(tmp_path))
    src = _clip(tmp_path / "in.mp4", seconds=1.5, size="160x120")
    out = tmp_path / "o.mp4"
    got = tv.overlay_export(src, out, {"name": "B", "logo_pos": "tl", "cta_text": "Скидка"}, None, None)
    assert os.path.isfile(str(out)) and got["seconds"] == pytest.approx(1.5, abs=0.2)
    assert got["source_seconds"] == pytest.approx(1.5, abs=0.1)
