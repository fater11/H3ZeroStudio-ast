"""CTranslate2 Whisper bundles in the optional H3ZeroStudio model downloader."""
import os
from pathlib import Path
from h3s import h3s_models_dl as mdl


def test_whisper_catalog_optional_and_separate_files():
    for name in ("tiny", "base", "small"):
        entry = mdl.by_id("whisper_" + name)
        assert entry and entry["optional"] and entry["group"] == "speech"
        assert entry["folder"] == "whisper"
        assert [f["filename"] for f in entry["files"]] == [
            "model.bin", "config.json", "tokenizer.json"]
        assert len({f["url"] for f in entry["files"]}) == 3


def test_bundle_status_requires_all_components(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = mdl.by_id("whisper_tiny")
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"model")
    scan = mdl.status_scan([m])["models"][0]
    assert scan["status"] == "partial"
    (path / "config.json").write_bytes(b"{}")
    (path / "tokenizer.json").write_bytes(b"{}")
    scan = mdl.status_scan([m])["models"][0]
    assert scan["status"] == "installed"
    assert mdl._bundle_installed(m) == str(path)
    from h3s import h3s_song_split as word_split
    assert word_split.local_model_dir() == str(path)


def test_bundle_mocked_download_is_local_and_complete(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = mdl.by_id("whisper_base")
    data = {"model.bin": b"binary-whisper",
            "config.json": b'{"model_type":"whisper"}',
            "tokenizer.json": b'{"added_tokens":[]}'}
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
        assert requests == ["model.bin", "config.json", "tokenizer.json"]
        location = Path(mdl._bundle_installed(m))
        assert all((location / key).read_bytes() == content for key, content in data.items())
        assert mdl.status_scan([m])["models"][0]["status"] == "installed"
        assert not list(location.glob("*.part"))
    finally:
        mdl._jobs.pop(m["id"], None)
