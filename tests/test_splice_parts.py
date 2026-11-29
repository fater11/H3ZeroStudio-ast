"""Сборка: шот, разбитый по бюджету токенов, доезжает до AI TV всеми частями одного шота."""
import os

import numpy as np
import pytest

folder_paths = pytest.importorskip("folder_paths")

from h3s import h3s_media as media
from h3s import h3s_splice as sp
from h3s import h3s_tv as tv

W, H = 160, 64
LONG = """стиль: A realistic live-action scene, real-time speed, no slow motion.
сцена: A wide shot of a wooden floor.
персонаж: <Subject 1> is the dancer in the grey coat.
движение 0.0-6.0
переход 1.5: он опускается на одно колено, потом встаёт
движение 6.0-8.0
звук: A quiet room.
музыка: N/A
"""


def _source(tmp_path, seconds=8.0):
    frames = []
    for k in range(int(seconds * 24)):
        a = np.zeros((H, W, 3), dtype="float32")
        x = int(4 + (k % 40) * 3)
        a[H // 3:2 * H // 3, x:x + 20] = 1.0
        frames.append(a)
    import torch
    path = str(tmp_path / "src.mp4")
    media.write_mp4(path, torch.from_numpy(np.stack(frames)), fps=24)
    return path


@pytest.fixture()
def brand():
    made = tv.brand_save({"name": "splice parts", "render": {"model": "m.safetensors",
                                                            "clip": "c.safetensors", "vae": "v.safetensors",
                                                            "width": W, "height": H}})
    yield made
    tv.brand_delete(made["id"])


def _plan_and_ref(tmp_path):
    """Склеенный референс и план, в котором первый шот обязан разбиться на части (бюджет вдвое меньше)."""
    src = _source(tmp_path)
    script = sp.parse_script(LONG)
    out = sp.write_splice(LONG, src, str(tmp_path), name="parts", w=W, h=H)
    ref = out["reference"]["path"]
    timeline = sp.build_timeline(script, src_dur=8.0)
    wide = sp.plan_shots(script, timeline, "parts", ref, w=W, h=H)
    shot = max(wide["segments"], key=lambda s: s["frames"])
    tight = max(1, int(shot["tokens"]) // 2)
    plan = sp.plan_shots(script, timeline, "parts", ref, w=W, h=H, budget=tight)
    return plan, ref


def test_a_shot_over_budget_is_tiled_exactly_by_its_parts(tmp_path):
    plan, _ = _plan_and_ref(tmp_path)
    seg = next(s for s in plan["segments"] if s.get("parts"))
    parts = seg["parts"]
    assert len(parts) >= 2
    tail = sum(p.get("tail") or 0 for p in parts)
    assert sum(p["new"] for p in parts) - tail == seg["frames"]   # ни пропущенных, ни лишних видимых кадров
    assert parts[0]["start"] == 0 and parts[0]["overlap"] == 0
    for prev, cur in zip(parts, parts[1:]):
        assert cur["start"] == prev["start"] + prev["frames"] - cur["overlap"], "части стыкуются без дыр"
        assert cur["overlap"] > 0 and cur["frames"] > cur["overlap"]
    assert all((p["frames"] - 5) % 17 == 0 for p in parts)                   # длина части — на сетке H3 (5+17k)


def test_to_order_carries_every_part_with_its_own_reference_and_prompt(tmp_path, brand):
    plan, ref = _plan_and_ref(tmp_path)
    seg = next(s for s in plan["segments"] if s.get("parts"))
    order = sp.to_order(plan, ref, "parts", brand["id"])
    scene = next(s for s in order["scenes"] if s.get("parts"))
    assert len(scene["parts"]) == len(seg["parts"]) and scene["source_frames"] == seg["frames"]
    inp = os.path.abspath(folder_paths.get_input_directory())
    seen = set()
    for part, src in zip(scene["parts"], seg["parts"]):
        assert part["frames"] == src["frames"] and part["overlap"] == src["overlap"]
        assert part["prompt"] and part["prompt"] == src["prompt"]
        video = [rid for rid in part["refs"] if any(a["id"] == rid and a["category"] == "video"
                                                    for a in order["assets"])]
        assert len(video) == 1 and video[0] not in seen
        seen.add(video[0])
        asset = next(a for a in order["assets"] if a["id"] == video[0])
        info = media.video_info(os.path.join(inp, asset["file"]))
        assert info["frames"] >= part["frames"] - 2, "кусок референса покрывает всю часть"
    assert scene["parts"][0]["prompt"] != scene["parts"][-1]["prompt"], "у части свой промт после retime"


def test_parts_become_continuations_inside_one_project(tmp_path, brand):
    plan, ref = _plan_and_ref(tmp_path)
    order = sp.to_order(plan, ref, "parts", brand["id"])
    scene = next(s for s in order["scenes"] if s.get("parts"))
    project = tv._project_for_scene(order, tv.brand_get(brand["id"]), scene)
    segs = project["segments"]
    assert len(segs) == len(scene["parts"])
    assert segs[0]["link"] == "cut" and all(s["link"] == "extend" for s in segs[1:])
    assert all(s.get("overlap_blocks") == 1 for s in segs[1:])
    assert [s["frames"] for s in segs] == [p["frames"] for p in scene["parts"]]
    visible = sum(int(p["new"] or 0) for p in scene["parts"])
    tail = sum(int(p.get("tail") or 0) for p in scene["parts"])
    assert visible - tail == scene["source_frames"]
    # сетка длиннее шота ровно на хвост последней части: этот хвост срежет маркер конца проекта
    assert project["end_mode"] == "fixed" and project["end"] == scene["source_frames"]
    assert sum(s["frames"] for s in project["segments"]) >= project["end"]


def test_order_announces_the_number_of_gpu_jobs(tmp_path, brand):
    plan, ref = _plan_and_ref(tmp_path)
    order = sp.to_order(plan, ref, "parts", brand["id"])
    want = sum(len(s.get("parts") or [1]) for s in order["scenes"])
    assert order["jobs"] == want > len(order["scenes"])          # часть шота = отдельное задание


def test_a_shot_inside_budget_stays_one_scene_one_job(tmp_path, brand):
    src = _source(tmp_path, seconds=3.0)
    out = sp.write_splice(LONG.replace("0.0-6.0", "0.0-1.0").replace("6.0-8.0", "1.0-2.0"), src,
                          str(tmp_path), name="short", w=W, h=H)
    order = sp.to_order(out["plan"], out["reference"]["path"], "short", brand["id"])
    assert all(not s.get("parts") for s in order["scenes"])
    assert order["jobs"] == len(order["scenes"])


def test_frame_invariants_balance_between_timeline_and_plan(tmp_path):
    plan, _ = _plan_and_ref(tmp_path)
    script = sp.parse_script(LONG)
    timeline = sp.build_timeline(script, src_dur=8.0)
    inv = sp.frame_invariants(plan, timeline)
    assert inv["planned_frames"] == inv["shot_frames"]                 # ни одно движение не потеряно
    assert inv["plan_visible"] == inv["timeline_visible"]              # перекрытия вычтены одинаково
    assert inv["parts_new_visible"] == inv["parts_shot_frames"]        # части шота не дублируют кадры
    # хвост сетки у частей существует, но в программу он не попадает: его срезает trim_tail сцены,
    # поэтому у сцены файл длиннее шота ровно на этот хвост
    if inv["parts_tail"]:
        assert inv["parts_tail"] > 0


def test_final_order_length_matches_the_visible_plan(tmp_path, brand):
    plan, ref = _plan_and_ref(tmp_path)
    script = sp.parse_script(LONG)
    timeline = sp.build_timeline(script, src_dur=8.0)
    inv = sp.frame_invariants(plan, timeline)
    order = sp.to_order(plan, ref, "parts", brand["id"])
    # длина программы считается без служебных кадров: перекрытия шотов и хвоста сетки вычтены
    assert order["visible_frames"] == inv["plan_visible"]
    # разница — ровно перекрытия шотов: они существуют в файлах сцен, но в программе повторяются один раз
    assert order["frames_total"] - order["visible_frames"] == inv["plan_overlap"]
    assert sum(int(s.get("trim_tail") or 0) for s in order["scenes"]) == inv["parts_tail"]


def test_parts_never_shift_the_next_shot(tmp_path):
    """Шот с частями не сдвигает следующие: сумма видимых кадров частей равна длине шота."""
    plan, ref = _plan_and_ref(tmp_path)
    seg = next(s for s in plan["segments"] if s.get("parts"))
    visible = sum(p["new"] for p in seg["parts"]) - sum(p.get("tail") or 0 for p in seg["parts"])
    assert visible == seg["frames"]
    after = [s for s in plan["segments"] if s["src_start"] > seg["src_start"]]
    if after:
        assert after[0]["src_start"] == seg["src_start"] + seg["frames"] - seg["overlap"]


def test_a_broken_split_is_refused_before_the_queue(tmp_path, brand):
    """Если разбиение не покрывает шот, заказ не создаётся: лучше ошибка, чем потерянные кадры."""
    plan, ref = _plan_and_ref(tmp_path)
    seg = next(s for s in plan["segments"] if s.get("parts"))
    seg["parts"] = seg["parts"][:1]                      # половина частей «потерялась»
    with pytest.raises(ValueError) as err:
        sp.to_order(plan, ref, "parts", brand["id"])
    assert "покрывает" in str(err.value)
