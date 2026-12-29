"""Two-pass preset regression tests, no external server or GPU required."""
import pytest
import torch
import folder_paths
from h3s import h3s_core as core, h3s_gen as gen, h3s_kinetix as kx
from test_presets_e2e import tiny_files, _preset


def project():
    return dict(id="duel_test", settings=dict(model_preset="tiny", final_mode="refine", quality="final",
                width=192, height=128, res_mode="custom", draft_scale=0.65, steps=2, draft_steps=2,
                refine_steps=1, cfg=1, sampler="euler", scheduler="simple", seed=44),
                model_presets={"tiny": _preset(0.65)}, segments=[dict(id="s1", frames=39, prompt="sparring")])


def test_keys_and_triggers():
    p = core.normalize_project(project())
    pr = core.segment_preset(p, 0)
    row = pr["loras"][0]
    assert "sm2" not in row and "kinetix_alpha" not in pr
    row.update(auto_trigger=True, trigger_words="rise")
    key = lambda mode: core.segment_keys(p, kind=mode)[0]
    before = [key(v) for v in ("draft","refine","full")]
    row.update(sm2=0.65, sc2=0)
    assert before == [key(v) for v in ("draft","refine","full")]
    row.update(sm2=0, sc2=0)
    assert key("draft")==before[0] and key("refine")!=before[1] and key("full")==before[2]
    assert core.lora_trigger_words(p,0)==["rise"] and core.lora_trigger_words(p,0,True)==[]
    pr.update(kinetix_alpha=0.12)
    assert key("draft")!=before[0]
    assert core.normalize_project(p)["model_presets"]["tiny"] == pr


def test_second_pass_real_patcher(tiny_files, tmp_path, monkeypatch):
    folder_paths.set_output_directory(str(tmp_path))
    p = project()
    p["model_presets"]["tiny"]["loras"][0].update(sm2=0.25, sc2=0)
    seen = []
    orig = gen.sample_segment
    def spy(model, *args, **kw):
        seen.append((kw.get("kind"), [entry[0] for group in model.patches.values() for entry in group]))
        return orig(model, *args, **kw)
    monkeypatch.setattr(gen, "sample_segment", spy)
    first = gen.run_project(None,None,None,p)[3]
    assert len(seen)==2 and 0.65 in seen[0][1] and 0.25 in seen[1][1], seen
    assert first["segments"][0]["models"]["refine_loras"]==[["tiny_style.safetensors",0.25,0]]
    seen.clear()
    p["model_presets"]["tiny"]["loras"][0]["sm2"]=0
    second = gen.run_project(None,None,None,p)[3]
    assert first["keys"]!=second["keys"] and seen==[("refine",[])], seen
    seen.clear()
    third = gen.run_project(None,None,None,p)[3]
    assert third["keys"]==second["keys"] and seen==[]


@pytest.fixture
def full_text_dim(monkeypatch):
    import fakes
    monkeypatch.setattr(fakes, "TEXT_DIM", 5120)


def test_combined_refine_and_resume(full_text_dim, tiny_files, tmp_path, monkeypatch):
    if not kx.weights_path().is_file():
        pytest.skip("optional v1.1 weights not installed")
    folder_paths.set_output_directory(str(tmp_path))
    p = project()
    preset = p["model_presets"]["tiny"]
    preset["kinetix_alpha"] = 0.12
    preset["loras"][0].update(sm2=0.25, sc2=0)
    logs = []
    monkeypatch.setattr(gen, "log", logs.append)
    def run():
        logs.clear()
        info = gen.run_project(None,None,None,p)[3]
        return info["keys"], sum("KinetiX Bridge v1.1 CPU" in line for line in logs)
    a, count = run()
    assert count == 2, logs
    preset["loras"][0]["sm2"] = 0.15
    b, count = run()
    assert a != b and count == 1, logs
    assert run() == (b, 0)
    preset["kinetix_alpha"] = 0.1
    c, count = run()
    assert c != b and count == 2, logs


def test_kinetix_disabled_or_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(kx,"weights_path",lambda: tmp_path/"missing.safetensors")
    v = [[torch.zeros(1,8,5120),{}]]
    assert kx.apply(v,0) is v
    with pytest.raises(FileNotFoundError):
        kx.apply(v,0.12)


def test_bridge_real_weights_when_installed():
    if not kx.weights_path().is_file():
        pytest.skip("optional v1.1 weights not installed")
    x = torch.randn(1,520,5120,dtype=torch.float16)
    old = x.clone()
    refs = [{"latent":torch.ones(1)}]
    meta = {"minimax_refs":refs}
    y, aux = kx.apply([[x,meta]],0.12)[0]
    assert y.dtype==x.dtype and y.shape==x.shape and torch.isfinite(y).all()
    assert torch.equal(x,old) and torch.equal(y[:,:260],old[:,:260])
    assert not torch.equal(y[:,260:],old[:,260:])
    assert aux is not meta and aux["minimax_refs"] is refs
    with pytest.raises(ValueError,match="5120"):
        kx.apply([[torch.zeros(1,20,256),{}]],0.12)
