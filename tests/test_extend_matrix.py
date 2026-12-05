"""CPU-only experiment runner regression, no ComfyUI API or GPU submission."""
import importlib.util
from pathlib import Path
import pytest


@pytest.fixture
def runner(tmp_path, monkeypatch):
    monkeypatch.setenv("COMFYUI_PATH", str(tmp_path))
    path = Path(__file__).resolve().parents[1] / "dev/experiments/extend_modes_matrix.py"
    spec = importlib.util.spec_from_file_location("extend_matrix_regression", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_segment_count_and_result_classification(runner, tmp_path):
    p = tmp_path / "output/h3labstudio/p1"
    p.mkdir(parents=True)
    (p / "seg_1234567890abcdef_uncorrected.mp4").write_bytes(b"video")
    (p / "seg_1234567890abcdef.mp4").write_bytes(b"duplicate")
    (p / "seg_1234567890abcdee.mp4").touch()
    (p / "seg_preview.mp4").write_bytes(b"preview")
    assert runner.segment_count("p1") == 1
    row = {"status": "success"}
    runner.record_segment_count(row, "p1", 2)
    assert row["status"] == "partial" and row["segments_on_disk"] == 1
    row = {"status": "success"}
    runner.record_segment_count(row, "p1", 1)
    assert row["status"] == "success"
    row = {"status": "timeout"}
    runner.record_segment_count(row, "p1", 2)
    assert row["status"] == "timeout_partial"
    row = {"status": "timeout"}
    runner.record_segment_count(row, "absent", 2)
    assert row["status"] == "timeout_no_output"


def test_soft_hold_guard(runner):
    base = dict(continuation_method="h3studio", lock_overlap=True, piflow_steps=4,
                context_carry="latent", motion_masked_hold=True, pi_masked_hold=True,
                pi_hold_denoise=.15)
    assert runner.check_effective(base)["pi_hold_denoise"] == .15
    with pytest.raises(SystemExit):
        runner.check_effective(dict(base, pi_masked_hold=False))
    with pytest.raises(SystemExit):
        runner.check_effective(dict(base, context_carry="keyframe"))


def test_dynamic_guard(runner):
    base=dict(continuation_method="h3studio", lock_overlap=True,piflow_steps=4,
              final_mode="full",context_carry="latent",motion_masked_hold=True,
              pi_masked_hold=True,pi_dynamic_mask=True,latent_norm="off")
    assert runner.check_effective(base)["pi_dynamic_mask"] is True
    for change in (dict(pi_hold_denoise=.1),dict(video_ramp_frames=8),dict(context_carry="both"),
                   dict(pi_masked_hold=False),dict(latent_norm="channel")):
        with pytest.raises(SystemExit):
            runner.check_effective(dict(base,**change))
