"""Self-voice reference unit tests; no model loading or GPU execution."""
import json

import torch
from h3s import h3s_core as core
from h3s import h3s_voice as voice


def _project(enabled=False, mode="luna"):
    return core.normalize_project({
        "settings": {"self_anchor_voice": enabled, "final_mode": mode,
                     "res_mode": "custom", "width": 96, "height": 64,
                     "steps": 8},
        "segments": [{"id": "a", "frames": 124, "prompt": "Speaker talks"},
                     {"id": "b", "frames": 124, "link": "extend", "prompt": "Same speaker continues"},
                     {"id": "c", "frames": 124, "link": "extend", "prompt": "Same speaker again"}],
    })


def test_setting_is_off_by_default_and_strict_boolean():
    assert core.normalize_project({})["settings"]["self_anchor_voice"] is False
    assert _project(True)["settings"]["self_anchor_voice"] is True
    assert _project("true")["settings"]["self_anchor_voice"] is False
    assert core.global_settings({"self_anchor_voice": True}) == {"self_anchor_voice": True}


def test_cache_changes_only_for_following_full_pass():
    normal = _project(False)
    anchored = _project(True)
    a = core.segment_keys(normal, kind="full")
    b = core.segment_keys(anchored, kind="full")
    assert a[0] == b[0]  # first voice is rendered normally
    assert a[1] != b[1] and a[2] != b[2]
    assert core.segment_keys(normal, kind="draft") == core.segment_keys(anchored, kind="draft")
    assert core.segment_keys(normal, kind="refine") != []


def test_carries_first_voice_bounded_and_resets_after_cut():
    original = torch.arange(32 * 2 * 800).float().reshape(1, 32, 2, 800)
    later = torch.zeros_like(original) + 1
    pinned = voice.carry_voice_anchor(None, original, "extend")
    assert pinned.shape == (1, 32, 2, 600)  # at most 15 sec at 40 Hz
    assert pinned.device.type == "cpu"
    assert not pinned.requires_grad
    original.zero_()  # the reference must not alias live sampling latents
    assert pinned[0, 0, 0, 7] == 7
    same = voice.carry_voice_anchor({"a": later, "voice_anchor": pinned}, later, "extend")
    assert torch.equal(same, pinned)
    new = voice.carry_voice_anchor({"a": later, "voice_anchor": pinned}, later, "cut")
    assert not torch.equal(new, pinned)


def test_structured_h3_prompt_stays_json_and_plain_text_is_safe():
    src = json.dumps({"integrated_multimodal_description": "[Shot 1] A woman speaks in Russian.",
                      "overall_soundscape": "Wind on a terrace.",
                      "non_diegetic_music": "N/A"}, ensure_ascii=False)
    out = json.loads(voice.reference_prompt(src))
    assert "<Audio 1>" in out["integrated_multimodal_description"]
    assert "Russian" in out["integrated_multimodal_description"]
    assert out["overall_soundscape"] == "Wind on a terrace."
    plain = voice.reference_prompt("A character speaks.")
    assert plain.startswith("A character speaks.") and "<Audio 1>" in plain


def test_invalid_and_already_pinned_sources():
    assert voice.first_voice_latent(None) is None
    assert voice.first_voice_latent({"a": torch.zeros(1, 32, 3, 50)}) is None
    assert voice.first_voice_latent({"a": torch.zeros(1, 32, 2, 0)}) is None


def test_voice_scene_start_resets_at_each_new_scene():
    items=[{"link":"cut"},{"link":"extend"},{"link":"extend"},{"link":"cut"},{"link":"extend"}]
    assert [voice.scene_voice_start(items,i) for i in range(len(items))]==[0,0,0,3,3]


def test_independent_voice_bindings_follow_audio_asset_order_and_cache():
    p=core.normalize_project({"assets":[{"id":"a","category":"audio","file":"a.wav"},{"id":"b","category":"audio","file":"b.wav"}],
        "segments":[{"id":"s","frames":124,"refs":["a","b"],"voice_bindings":{"a":"Anna","b":"Boris"},
                     "prompt":"Anna and Boris speak in turn."}]})
    seg=p["segments"][0]
    before=core.segment_keys(p)
    text=core.compose_prompt(p,0)
    assert '<Audio 1> is the voice reference exclusively for the speaker "Anna"' in text
    assert '<Audio 2> is the voice reference exclusively for the speaker "Boris"' in text
    seg["refs"].reverse()
    text=core.compose_prompt(p,0)
    assert '<Audio 1> is the voice reference exclusively for the speaker "Boris"' in text
    assert core.segment_keys(p)!=before
    assert seg["prompt"]=="Anna and Boris speak in turn."
    assert core.normalize_voice_bindings({"a":"<Audio 9>","b":"  Boris  ","c":"Stale"},["a","b"])=={"b":"Boris"}

def test_named_voice_slots_refuse_missing_first_reference():
    from h3s import h3s_gen as gen
    import pytest
    p=core.normalize_project({"assets":[{"id":"a","category":"audio","file":"a.wav"},{"id":"b","category":"audio","file":"b.wav"}],
        "segments":[{"refs":["a","b"],"voice_bindings":{"b":"Boris"}}]})
    with pytest.raises(ValueError,match="refusing to shift"):
        gen.ref_audio_latents(object(),p,p["segments"][0],{})


def test_named_audio_references_are_independently_encoded_in_slot_order(monkeypatch):
    from h3s import h3s_gen as gen
    p=core.normalize_project({"assets":[{"id":"a","category":"audio","file":"a.wav"},{"id":"b","category":"audio","file":"b.wav"}],
        "segments":[{"refs":["a","b"],"voice_bindings":{"a":"Anna","b":"Boris"}}]})
    src={"a":{"waveform":torch.full((1,2,800),1.),"sample_rate":8000},
         "b":{"waveform":torch.full((1,2,800),2.),"sample_rate":8000}}
    monkeypatch.setattr(gen,"encode_audio",lambda vae,a:torch.full((1,32,2,10),float(a["waveform"].mean())))
    first,second=gen.ref_audio_latents(object(),p,p["segments"][0],src)
    assert torch.all(first==1) and torch.all(second==2)
    assert first.data_ptr()!=second.data_ptr()
    p["segments"][0]["refs"].reverse()
    first,second=gen.ref_audio_latents(object(),p,p["segments"][0],src)
    assert torch.all(first==2) and torch.all(second==1)
