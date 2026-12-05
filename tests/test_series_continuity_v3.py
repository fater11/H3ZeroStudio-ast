"""Regression coverage for director and structured writer continuity."""
import json

import pytest

from h3s import h3s_series as S


def scene(**kwargs):
    return dict({
        "subject": "<Subject 1> A woman with a turquoise jacket.",
        "summary": "She notices the keys.",
        "opening": "She looks at her right hand.",
        "action": "She lifts the keys and smiles.",
        "ending": "She pockets the keys and faces the door.",
        "sound": "Quiet room ambience.",
        "music": "N/A",
    }, **kwargs)


def test_known_bare_slots_are_canonicalized_and_unknown_slots_rejected():
    plan = S.plan_beats("Woman with a face reference.", 8)
    refs = ["<Picture 1> - appearance", "<Picture 2> - face"]
    p = S.compile_scene_fields(scene(subject="<Subject 1> The woman from Picture 1 and Picture 2."), plan, 0, refs=refs)
    subject = S._section_body(p, "subject_definitions:")
    assert "<Picture 1>" in subject and "<Picture 2>" in subject
    with pytest.raises(S.SceneFieldError, match="exact connected reference"):
        S.compile_scene_fields(scene(subject="<Subject 1> The woman from Picture 9."), plan, 0, refs=refs)
    assert S.normalize_scene_slots("<d>[English] Picture 1</d>", {"<Picture 1>"}) == "<d>[English] Picture 1</d>"


def test_separate_subject_roles_and_partial_repair():
    plan = S.plan_beats("Woman with cashier and guard.", 8)
    merged = "<Subject 1> The woman.\n<Subject 2> The cashier behind the register; the security guard in uniform."
    separate = "<Subject 1> The woman.\n<Subject 2> The cashier behind the register.\n<Subject 3> The security guard in uniform."
    with pytest.raises(S.SceneFieldError, match="Separate recurring people"):
        S.compile_scene_fields(scene(subject=merged), plan, 0)
    with pytest.raises(S.SceneFieldError, match="own line"):
        S.compile_scene_fields(scene(subject="<Subject 1> A woman. <Subject 2> A man."), plan, 0)
    calls = []
    def fetch(messages):
        calls.append(messages)
        return json.dumps(scene(subject=merged) if len(calls) == 1 else {"subject": separate})
    result = S.write_series(plan, fetch=fetch, only=0, structured=True, allow_fallback=False)
    assert result["attempts"] == 2
    assert "corrected fields: subject" in calls[1][-1]["content"]
    assert "<Subject 3>" in result["written"]["segments"][0]["prompt"]


def test_director_and_writer_respect_actual_delivery_limit():
    plan = S.plan_beats("Dance finale.", 16, beats=2, exact_frames=384)
    plan["film_frames"] = 300
    i = len(plan["beats"]) - 1
    expected = S.delivered_shot_seconds(plan, i)
    assert 0 < expected < plan["beats"][i]["frames"] / 24
    messages = S.director_messages(plan)
    row = json.loads(messages[1]["content"])["segments"][i]
    assert row["delivered_seconds"] == pytest.approx(expected, abs=.001)
    assert "never teleport" in messages[0]["content"]
    assert "Repeated musical motifs" in messages[0]["content"]
    assert f"Delivered clip-local limit: {expected:.3f}s" in S.scene_writer_messages(plan, i)[1]["content"]


def test_location_change_on_extend_warns_and_state_reaches_history():
    plan = S.plan_beats("Woman walks to a doorway.", 16, beats=2)
    plan["beats"][1]["link"] = "extend"
    history = [{"index": 0, "location": "apartment", "wardrobe": "sneakers on", "props": "keys in right pocket"}]
    fields = scene(state={"location": "moving taxi", "wardrobe": "sneakers on", "props": "keys in right pocket"})
    assert any("Location description changed on Extend" in x for x in S.story_quality_warnings(fields, history, 1, plan))
    plan["beats"][1]["link"] = "cut"
    assert not any("Location description changed" in x for x in S.story_quality_warnings(fields, history, 1, plan))
    result = S.write_series(plan, fetch=lambda m:json.dumps(fields), only=1, structured=True, scene_history=history, allow_fallback=False)
    record = result["written"]["segments"][0]
    assert record["scene_state"]["wardrobe"] == "sneakers on"
    assert record["story_event"]["props"] == "keys in right pocket"
    assert record["story_event"]["location"] == "moving taxi"
    context = S.scene_history_context(history, 1)
    assert context[0]["props"] == "keys in right pocket"
