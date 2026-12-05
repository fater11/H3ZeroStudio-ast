"""Фоновое распознавание слов в «Серии»: кнопка обязана давать видимый результат, а не висеть."""
import json
import time

import pytest

from h3s import h3s_models_dl as md
from h3s import h3s_song_split as ss


def test_whisper_entries_carry_the_vocabulary_file():
    """Без vocabulary.txt faster-whisper падает «Cannot load the vocabulary»: файл обязан быть в манифесте."""
    rows = {m["id"]: m for m in md.MANIFEST}
    for mid in ("whisper_tiny", "whisper_base", "whisper_small"):
        files = {f["filename"]: f["url"] for f in rows[mid]["files"]}
        assert "vocabulary.txt" in files, (mid, sorted(files))
        assert files["vocabulary.txt"].endswith("/vocabulary.txt")


def test_words_job_returns_words_when_the_worker_finishes(monkeypatch):
    monkeypatch.setattr(ss, "transcribe_words", lambda path, language="ru", on_progress=None, device=None: [
        {"word": "привет", "start": 0.2, "end": 0.6},
        {"word": "мир", "start": 0.9, "end": 1.2},
    ])
    monkeypatch.setattr(ss, "clean_words", lambda words, seconds: list(words))
    import h3s.h3s_gen as gen
    monkeypatch.setattr(gen, "asset_path", lambda song: "dummy.mp3", raising=False)
    job = ss.start_words_job({"file": "song.mp3", "asset": "a1", "seconds": 60}, "ru")
    assert job["status"] == "running" and job["job_id"]
    for _ in range(100):
        got = ss.words_job_state(job["job_id"])
        if got["status"] != "running":
            break
        time.sleep(0.05)
    assert got["status"] == "done", got
    assert [w["word"] for w in got["words"]] == ["привет", "мир"]
    assert got["lyrics"]


def test_words_job_keeps_the_reason_of_a_failure(monkeypatch):
    def boom(path, language="ru", on_progress=None, device=None):
        raise FileNotFoundError("нет модели Whisper")
    monkeypatch.setattr(ss, "transcribe_words", boom)
    import h3s.h3s_gen as gen
    monkeypatch.setattr(gen, "asset_path", lambda song: "dummy.mp3", raising=False)
    job = ss.start_words_job({"file": "song.mp3", "asset": "a1", "seconds": 60}, "ru")
    for _ in range(100):
        got = ss.words_job_state(job["job_id"])
        if got["status"] != "running":
            break
        time.sleep(0.05)
    assert got["status"] == "error" and "модели Whisper" in got["error"]


def test_unknown_job_is_reported_not_silent():
    got = ss.words_job_state("nope")
    assert got["status"] == "unknown" and got["error"]


def test_words_job_reports_progress_and_the_model(monkeypatch):
    def fake(path, language="ru", on_progress=None, device=None):
        for p in (0.25, 0.5, 1.0):
            if on_progress:
                on_progress(p)
        return [{"word": "раз", "start": 0.1, "end": 0.4}]
    monkeypatch.setattr(ss, "transcribe_words", fake)
    monkeypatch.setattr(ss, "clean_words", lambda words, seconds: list(words))
    import h3s.h3s_gen as gen
    monkeypatch.setattr(gen, "asset_path", lambda song: "dummy.mp3", raising=False)
    job = ss.start_words_job({"file": "song.mp3", "asset": "a1", "seconds": 60}, "ru")
    assert job["model"] and job["device"]
    for _ in range(100):
        got = ss.words_job_state(job["job_id"])
        if got["status"] != "running":
            break
        time.sleep(0.05)
    assert got["status"] == "done" and got["progress"] == 1.0
    assert got["model"] and got["device"] and got["words"]


def test_series_legacy_options_cannot_enable_gpu_or_optional_models():
    assert ss.series_cpu_options({"mode":"music","device":"cuda:1","batch":True,"force":True})=={"mode":"fast","device":"cpu","batch":False,"force":True}
    assert ss.series_cpu_options(None)=={"mode":"fast","device":"cpu","batch":False,"force":False}

def test_removed_model_bundles_not_offered():
    assert md.by_id("whisperx_ru") is None
    assert md.by_id("bs_roformer_1297") is None
    assert md.by_id("whisper_small") is not None
