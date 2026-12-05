import os, sys, tempfile, torch
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from h3s_disk_chain import DiskTensorList
with tempfile.TemporaryDirectory() as d:
    x = DiskTensorList(d, 'test')
    x.append(torch.arange(6))
    x.append(None)
    x.append(torch.arange(3))
    assert len(x) == 3
    assert x.shape(0) == (6,) and x.shape(1) is None
    assert torch.equal(x[0], torch.arange(6))
    assert x[1] is None
    assert torch.equal(x[-1], torch.arange(3))
    assert len(x[:]) == 3
    x[0] = None
    assert x[0] is None and x.shape(0) is None
    x.close()
print('DISK_CHAIN_OK')


def test_rgb8_decoded_frame_scratch_is_quarter_size():
    """Compressed scratch keeps 8-bit MP4 fidelity and cleans its private files."""
    with tempfile.TemporaryDirectory() as directory:
        frames = torch.rand(19, 64, 96, 3)
        frames[0, :, :, :] = 0
        frames[-1, :, :, :] = 1
        chain = DiskTensorList(directory, "decoded_frames_test", codec="rgb8")
        private_dir = chain._tmp.name
        chain.append(frames)
        assert chain.shape(0) == tuple(frames.shape)
        assert os.path.getsize(chain._paths[0]) < frames.numel() * 2
        restored = chain[0]
        assert restored.dtype == torch.float32
        assert restored.shape == frames.shape
        assert (restored - frames).abs().max().item() <= 0.5 / 255 + 1e-5
        chain.close()
        assert not os.path.exists(private_dir)


def test_decoded_frame_scratch_rejects_non_images():
    with tempfile.TemporaryDirectory() as directory:
        chain = DiskTensorList(directory, "invalid_frames", codec="rgb8")
        try:
            try:
                chain.append(torch.ones(3, 4))
            except ValueError:
                pass
            else:
                raise AssertionError("rgb8 scratch accepted a non-image tensor")
        finally:
            chain.close()


def test_scratch_scope_cleans_after_error(tmp_path):
    from h3s_disk_chain import scratch_scope
    import pytest
    with pytest.raises(RuntimeError, match="cancel"):
        with scratch_scope():
            chain = DiskTensorList(str(tmp_path), "stitch_frames")
            chain.append(torch.zeros(5))
            assert os.path.isdir(chain._tmp.name)
            raise RuntimeError("cancel")
    assert not os.path.exists(chain._tmp.name)


def test_scavenger_preserves_live_legacy_and_foreign_files(tmp_path, monkeypatch):
    import json
    import h3s_disk_chain as dc
    cache = tmp_path / "cache"
    cache.mkdir()
    live = dc.DiskTensorList(str(cache), "decoded_frames")
    live.append(torch.zeros(5))
    stale = cache / "h3zs_stitch_frames_abcdefgh"
    stale.mkdir()
    (stale / dc._OWNER).write_text(json.dumps({"version":1,"pid":123,"created":1}))
    (stale / "000000.pt").write_bytes(b"old")
    legacy = cache / "h3zs_stitch_frames_ijklmnop"
    legacy.mkdir()
    (legacy / "000000.pt").write_bytes(b"legacy")
    foreign = cache / "h3zs_stitch_frames_qrstuvwx"
    foreign.mkdir()
    (foreign / dc._OWNER).write_text("{}")
    (foreign / "important.json").write_text("keep")
    actual = dc._dead_owner
    monkeypatch.setattr(dc, "_dead_owner", lambda p: str(p)==str(stale) or str(p)==str(foreign) or actual(p))
    result = dc.sweep_orphan_chains(str(cache), min_age=0)
    assert result == {"removed":1,"freed":3}
    assert not stale.exists() and legacy.exists() and foreign.exists()
    assert os.path.exists(live._paths[0])
    usage = dc.cache_usage(str(tmp_path))
    assert usage["temporary"] > 0 and usage["legacy"] == 6
    live.close()


def test_owner_check_handles_pid_reuse(tmp_path):
    import json
    import h3s_disk_chain as dc
    marker=tmp_path/dc._OWNER
    owner=dc._owner()
    marker.write_text(json.dumps(owner))
    assert not dc._dead_owner(str(tmp_path))
    owner["created"] -= 3600
    marker.write_text(json.dumps(owner))
    assert dc._dead_owner(str(tmp_path))

def test_locked_cleanup_preserves_owner_for_retry(tmp_path, monkeypatch):
    import h3s_disk_chain as dc
    chain = dc.DiskTensorList(str(tmp_path), "stitch_frames")
    chain.append(torch.zeros(5))
    marker = os.path.join(chain._tmp.name, dc._OWNER)
    locked = chain._paths[0]
    unlink = dc.os.unlink
    def busy(path, *args, **kwargs):
        if str(path) == locked:
            raise PermissionError("locked by another process")
        return unlink(path, *args, **kwargs)
    with monkeypatch.context() as m:
        m.setattr(dc.os, "unlink", busy)
        chain.close()
        assert os.path.isfile(marker) and os.path.isfile(locked)
    chain.close()
    assert not os.path.exists(chain._tmp.name)
