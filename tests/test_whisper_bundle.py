"""CTranslate2 Whisper bundles in the optional H3ZeroStudio model downloader."""
import os
import pytest
from pathlib import Path
from h3s import h3s_models_dl as mdl

@pytest.fixture(autouse=True)
def isolated_search(monkeypatch):
    monkeypatch.setattr(mdl, "_model_index", lambda: {})


def test_whisper_catalog_optional_and_separate_files():
    for name in ("tiny", "base", "small"):
        entry = mdl.by_id("whisper_" + name)
        assert entry and entry["optional"] and entry["group"] == "speech"
        assert entry["folder"] == "whisper"
        assert {"model.bin", "config.json", "tokenizer.json"}.issubset({f["filename"] for f in entry["files"]})
        assert len({f["url"] for f in entry["files"]}) == len(entry["files"])


def test_bundle_status_requires_all_components(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_tiny", monkeypatch)
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"model")
    scan = mdl.status_scan([m])["models"][0]
    assert scan["status"] == "partial"
    (path / "config.json").write_bytes(b"{}")
    (path / "tokenizer.json").write_bytes(b"{}")
    for f in m["files"]:
        if not (path / f["filename"]).exists():
            (path / f["filename"]).write_bytes(b"ok")
    scan = mdl.status_scan([m])["models"][0]
    assert scan["status"] == "installed"
    assert mdl._bundle_installed(m) == str(path)
    from h3s import h3s_song_split as word_split
    assert word_split.local_model_dir() == str(path)


def test_bundle_mocked_download_is_local_and_complete(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_base", monkeypatch)
    data = {"model.bin": b"binary-whisper",
            "config.json": b'{"model_type":"whisper"}',
            "tokenizer.json": b'{"added_tokens":[]}'}
    data.update({f["filename"]: b"fixture" for f in m["files"] if f["filename"] not in data})
    requests = []

    class Response:
        def __init__(self, data):
            self.status = 200
            self.headers = {"Content-Length": str(len(data))}
            self.data, self.pos = data, 0

        def read(self, n):
            part = self.data[self.pos:self.pos + n]
            self.pos += len(part)
            return part

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_open(req, timeout=60):
        filename = req.full_url.rsplit("/", 1)[-1]
        requests.append(filename)
        return Response(data[filename])

    monkeypatch.setattr(mdl.urllib.request, "urlopen", fake_open)
    mdl._jobs[m["id"]] = {"state": "queued", "cancel": False,
                           "downloaded": 0, "total": m["size_bytes"],
                           "error": None, "dest": str(root / m["filename"])}
    try:
        mdl._run_bundle(m["id"], m)
        assert mdl._jobs[m["id"]]["state"] == "done"
        assert requests == [f["filename"] for f in m["files"]]
        location = Path(mdl._bundle_installed(m))
        assert all((location / key).read_bytes() == content for key, content in data.items())
        assert mdl.status_scan([m])["models"][0]["status"] == "installed"
        assert not list(location.glob("*.part"))
    finally:
        mdl._jobs.pop(m["id"], None)


def test_cancel_discard_removes_a_half_downloaded_bundle(tmp_path, monkeypatch):
    """«Отменить и удалить» не оставляет готовый model.bin рядом с недокачанным файлом."""
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_tiny", monkeypatch)
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"model")
    (path / "config.json.part").write_bytes(b"half")
    assert mdl.status_scan([m])["models"][0]["status"] == "partial"
    got = mdl.cancel("whisper_tiny", discard=True)
    assert got["ok"] and "model.bin" not in got["deleted"] and "config.json.part" in got["deleted"]
    assert (path / "model.bin").is_file()
    assert mdl.status_scan([m])["models"][0]["status"] == "partial"


def test_cancel_discard_never_deletes_an_installed_model(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_tiny", monkeypatch)
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    for name in [f["filename"] for f in m["files"]]:
        (path / name).write_bytes(b"ok")
    got = mdl.cancel("whisper_tiny", discard=True)
    assert got["ok"] and got["deleted"] == []
    assert all((path / n).is_file() for n in ("model.bin", "config.json", "tokenizer.json"))
    assert mdl.status_scan([m])["models"][0]["status"] == "installed"


def test_pause_keeps_the_part_file_for_resume(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_tiny", monkeypatch)
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin.part").write_bytes(b"half")
    got = mdl.cancel("whisper_tiny", discard=False)
    assert got["ok"] is False and (path / "model.bin.part").is_file()


def test_cancelled_bundle_can_be_installed_again(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_tiny", monkeypatch)
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"model")
    mdl.cancel("whisper_tiny", discard=True)
    path.mkdir(parents=True, exist_ok=True)        # повторная установка начинается с чистого каталога
    for name in [f["filename"] for f in m["files"]]:
        (path / name).write_bytes(b"ok")
    assert mdl.status_scan([m])["models"][0]["status"] == "installed"


def fixture_bundle(mid, monkeypatch):
    original = mdl.by_id
    m = original(mid)
    m["files"] = [dict(f, size_bytes=None, sha256=None) for f in m["files"]]
    monkeypatch.setattr(mdl, "by_id", lambda key: m if key == mid else original(key))
    return m


def test_discard_only_job_owned_components(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = fixture_bundle("whisper_tiny", monkeypatch)
    path = root / m["filename"]
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"existing")
    (path / "config.json").write_bytes(b"owned")
    (path / "tokenizer.json.part").write_bytes(b"partial")
    monkeypatch.setitem(mdl._jobs, m["id"], {"created_files": ["config.json"], "state": "paused"})
    result = mdl._bundle_discard(m)
    assert set(result["deleted"]) == {"config.json", "tokenizer.json.part"}
    assert (path / "model.bin").read_bytes() == b"existing"
