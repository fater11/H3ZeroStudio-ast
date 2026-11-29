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


def test_cancel_discard_removes_a_half_downloaded_bundle(tmp_path, monkeypatch):
    """«Отменить и удалить» не оставляет готовый model.bin рядом с недокачанным файлом."""
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = mdl.by_id("whisper_tiny")
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"model")
    (path / "config.json.part").write_bytes(b"half")
    assert mdl.status_scan([m])["models"][0]["status"] == "partial"
    got = mdl.cancel("whisper_tiny", discard=True)
    assert got["ok"] and "model.bin" in got["deleted"] and "config.json.part" in got["deleted"]
    assert not path.exists(), "пустой каталог недокачанной модели тоже убираем"
    assert mdl.status_scan([m])["models"][0]["status"] == "missing"


def test_cancel_discard_never_deletes_an_installed_model(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = mdl.by_id("whisper_tiny")
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    for name in ("model.bin", "config.json", "tokenizer.json"):
        (path / name).write_bytes(b"ok")
    got = mdl.cancel("whisper_tiny", discard=True)
    assert got["ok"] and got["deleted"] == []
    assert all((path / n).is_file() for n in ("model.bin", "config.json", "tokenizer.json"))
    assert mdl.status_scan([m])["models"][0]["status"] == "installed"


def test_pause_keeps_the_part_file_for_resume(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = mdl.by_id("whisper_tiny")
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin.part").write_bytes(b"half")
    got = mdl.cancel("whisper_tiny", discard=False)
    assert got["ok"] is False and (path / "model.bin.part").is_file()


def test_cancelled_bundle_can_be_installed_again(tmp_path, monkeypatch):
    root = tmp_path / "whisper"
    monkeypatch.setattr(mdl, "_folder_roots", lambda kind: [str(root)])
    m = mdl.by_id("whisper_tiny")
    path = Path(mdl.safe_target_path("whisper", m["filename"]))
    path.mkdir(parents=True)
    (path / "model.bin").write_bytes(b"model")
    mdl.cancel("whisper_tiny", discard=True)
    path.mkdir(parents=True)                       # повторная установка начинается с чистого каталога
    for name in ("model.bin", "config.json", "tokenizer.json"):
        (path / name).write_bytes(b"ok")
    assert mdl.status_scan([m])["models"][0]["status"] == "installed"
