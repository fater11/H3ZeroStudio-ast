"""CPU-only regression tests for backend keys and editor staleness fingerprints."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest
from h3s import h3s_core as core, h3s_accel as accel, h3s_models as models


@pytest.mark.parametrize("kind,base,change,misses", [
    ("full", {}, {"context_carry": "latent"}, [1, 2]),
    ("full", {"piflow_steps":4,"piflow_reencode_overlap":True}, {"pi_context_prepare":"taper_noise"}, [1,2]),
    ("full", {"piflow_steps":4,"piflow_reencode_overlap":True}, {"pi_context_prepare":"color_anchor"}, [1,2]),
    ("full", {"piflow_steps":4,"piflow_reencode_overlap":True}, {"pi_context_prepare":"history_anchor"}, [1,2]),
    ("full", {"piflow_steps":4}, {"pi_audio_guide_only":True}, [1,2]),
    ("full", {"piflow_steps":4}, {"pi_scene_ref":True}, [1,2]),
    ("draft", {"piflow_steps":4}, {"pi_audio_guide_only":True,"pi_nondwd":True}, []),
    ("full", {"piflow_steps":4}, {"pi_nondwd":True}, [0,1,2,3]),
    ("full", {"latent_norm":"channel"}, {"latent_norm_alpha":0.5}, [1,2]),
    ("full", {"piflow_steps":4,"motion_masked_hold":True,"pi_masked_hold":True,"context_carry":"latent"}, {"pi_dynamic_mask":True}, [1,2]),
    ("draft", {"piflow_steps":4,"motion_masked_hold":True,"pi_masked_hold":True,"context_carry":"latent"}, {"pi_dynamic_mask":True}, []),
    ("full", {"piflow_steps":4,"motion_masked_hold":True,"pi_masked_hold":True}, {"pi_hold_denoise":.15}, [1, 2]),
    ("draft", {"piflow_steps":4,"motion_masked_hold":True,"pi_masked_hold":True}, {"pi_hold_denoise":.15}, []),
    ("full", {"piflow_steps":4}, {"pi_hold_denoise":.15}, []),
    ("full", {"piflow_steps":4,"motion_masked_hold":True,"pi_masked_hold":True,"pi_hold_denoise":.15}, {"pi_hold_denoise":"0.150"}, []),
    ("draft", {}, {"context_carry": "keyframe"}, [1, 2]),
    ("refine", {}, {"latent_norm": "mean"}, [1, 2]),
    ("full", {}, {"latent_norm": "full_mean_std"}, [2]),
    ("full", {"piflow_steps": 4}, {"piflow_max_t": .9}, [0, 1, 2, 3]),
    ("full", {"piflow_steps": 2}, {"piflow_final_scale": .8}, [0, 1, 2, 3]),
    ("full", {"piflow_steps": 4, "motion_masked_hold": True}, {"pi_masked_hold": True}, [1, 2]),
    ("full", {"piflow_steps": 4}, {"piflow_max_t": "0.960", "piflow_final_scale": "0.60", "pi_masked_hold": True}, []),
    ("draft", {"piflow_steps": 4, "motion_masked_hold": True}, {"piflow_max_t": .9, "pi_masked_hold": True}, []),
    ("full", {}, {"piflow_max_t": .9, "piflow_final_scale": .9, "pi_masked_hold": True}, []),
    ("full", {}, {"context_carry": "both", "latent_norm": "off", "pi_masked_hold": False}, []),
    ("full", {}, {"accel": {"sparse": True}}, [0, 1, 2, 3]),
    ("draft", {"accel": {"sparse": True}}, {"accel": {"sparse": True, "sparse_method": " SLA "}}, [0, 1, 2, 3]),
    ("refine", {"accel": {"sparse": True, "sparse_keep": 13}}, {"accel": {"sparse": True, "sparse_keep": "13"}}, []),
    ("full", {"accel": {"spark": True}}, {"accel": {"spark": True, "sparse": True, "veda": True}}, []),
    ("full", {}, {"accel": {"sparse_keep": 15, "sparse_start": .2}}, []),
    ("full", {}, {"accel": {"attention": "sage"}}, [0, 1, 2, 3]),
])
def test_cache_identity(kind, base, change, misses, tmp_path):
    projects = [dict(settings=settings, segments=[dict(id=str(i), frames=124, link=link)
                for i, link in enumerate(["cut", "extend", "extend", "cut"])])
                for settings in (base, {**base, **change})]
    py = [core.normalize_project(p) for p in projects]
    keys = [core.segment_keys(p, kind=kind) for p in py]
    assert [i for i, (a, b) in enumerate(zip(*keys)) if a != b] == misses
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js not installed (backend assertions passed)")
    js = Path(__file__).resolve().parents[1] / "web/js/h3s_core.js"
    probe = tmp_path / "probe.mjs"
    probe.write_text(f'import {{normalizeProject, segmentSigs}} from {json.dumps(js.as_uri())};\n'
                     f'const ps = {json.dumps(projects)}.map(normalizeProject);\n'
                     f'console.log(JSON.stringify(ps.map(p => [p.settings, segmentSigs(p, "{kind}")])));',
                     encoding="utf-8")
    (s1, k1), (s2, k2) = json.loads(subprocess.check_output([node, str(probe)], encoding="utf-8"))
    for key in ("context_carry", "latent_norm", "pi_masked_hold", "pi_hold_denoise", "pi_dynamic_mask", "pi_context_prepare", "pi_audio_guide_only", "pi_nondwd", "pi_scene_ref", "piflow_max_t", "piflow_final_scale", "accel"):
        assert [s1[key], s2[key]] == [p["settings"][key] for p in py]
    assert [i for i, (a, b) in enumerate(zip(k1, k2)) if a != b] == misses


def test_resolver_reuses_only_equivalent_sparse_patches(monkeypatch, capsys):
    calls = []

    class Sparse:
        @staticmethod
        def execute(model, selection, **kw):
            calls.append((selection, kw["start_percent"]))
            return (object(),)

    monkeypatch.setattr(accel, "capabilities", lambda: {"sparse": True})
    monkeypatch.setattr(accel, "_pick_attention_fn", lambda *_: (None, None))
    monkeypatch.setattr(accel, "_import_sparse", lambda: Sparse)
    project = core.normalize_project({"segments": [{"id": "a", "frames": 124}]})
    resolver = models.Resolver(project, object(), None, None, None)
    settings = project["settings"]
    dense = resolver.models(0)
    settings["accel"].update(sparse_keep=20, sparse_start=.2)
    assert resolver.models(0) is dense
    settings["accel"]["sparse"] = True
    vsa = resolver.models(0)
    assert vsa is not dense
    settings["accel"].update(sparse_keep="20", sparse_start="0.20")
    assert resolver.models(0) is vsa
    settings["accel"]["sparse_method"] = " SLA "
    sla = resolver.models(0)
    assert sla is not vsa
    settings["accel"]["sparse_keep"] = 13
    keep = resolver.models(0)
    assert keep is not sla
    settings["accel"]["sparse_start"] = .3
    assert resolver.models(0) is not keep
    assert len(calls) == 4 and calls[-1] == ({"selection": "sla", "selection.keep_percent": 13}, .3)
    assert "sparse(sla 13%" in capsys.readouterr().out
