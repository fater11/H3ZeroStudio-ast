"""Vocal-pause Series split: frame grid, pause selection, transcript text and warnings."""
import pytest
from h3s import h3s_series as S, h3s_song_split as W
from h3s import h3s_core as core


def test_transcript_lines_are_timed_and_parseable():
    words = W.clean_words([
        {"start": 1.2, "end": 1.5, "word": "Мне"},
        {"start": 1.6, "end": 2.05, "word": "можно."},
        {"start": 3.01, "end": 3.4, "word": "Теперь"},
        {"start": 3.5, "end": 3.85, "word": "всё"},
    ], duration=6)
    lyrics = W.lyrics_from_words(words)
    assert "[0:01.20] Мне можно." in lyrics
    assert "[0:03.01] Теперь всё" in lyrics
    parsed = S.parse_lyrics(lyrics, 6)
    assert [round(row[0], 2) for row in parsed] == [1.2, 3.01]


def test_clean_words_rejects_invalid_timing():
    words = W.clean_words([
        {"start": -0.1, "end": 0.3, "word": "Да"},
        {"start": 8, "end": 9, "word": "Нет"},
        {"start": 1, "end": 0.8, "word": "ошибка"},
        {"start": "NaN", "end": 1, "word": "ложное"},
        {"start": 2.0, "end": 2.8, "word": "!"}
    ], duration=3.0)
    assert [w["word"] for w in words] == ["Да", "!"]


def test_gap_is_safe_only_between_words_with_enough_pause():
    words = W.clean_words([
        {"start": 0, "end": 5, "word": "Одна"},
        {"start": 6, "end": 7, "word": "Вторая"},
    ], duration=9)
    assert W.gap_at(words, 5.5, 0.35)["safe"]
    assert not W.gap_at(words, 4.8, 0.35)["safe"]
    assert not W.gap_at(words, 5.5, 1.2)["safe"]


def test_optimizer_prefers_safe_word_gap_and_keeps_exact_length():
    words = W.clean_words([
        {"start": 0.1, "end": 6.8, "word": "Фраза"},
        {"start": 8.0, "end": 17.2, "word": "Другая"},
        {"start": 18.1, "end": 24.8, "word": "Третья"},
        {"start": 26.3, "end": 29.0, "word": "Финал"},
    ], duration=30)
    lengths = W.choose_blocks(42, 3, 18, 4, words, min_pause=0.35)
    assert sum(lengths) == 42
    assert all(4 <= x <= 18 for x in lengths)
    boundaries = [lengths[0] * 17 / 24, sum(lengths[:2]) * 17 / 24]
    assert all(W.gap_at(words, t, 0.35)["safe"] for t in boundaries)


def test_manual_seams_are_snapped_to_grid_and_invalid_edits_rejected():
    assert W.choose_blocks(42, 3, 18, 4, [], manual=[10 * 17 / 24, 26 * 17 / 24]) == [10, 16, 16]
    with pytest.raises(ValueError, match="ручные"):
        W.choose_blocks(42, 3, 18, 4, [], manual=[10 * 17 / 24, 12 * 17 / 24])
    with pytest.raises(ValueError, match="ручных границ"):
        W.choose_blocks(42, 3, 18, 4, [], manual=[10])


def test_vocal_plan_respects_budget_grid_and_original_duration():
    existing = S.plan_beats("Девушка поёт", 30, w=960, h=544, beats=3, budget=200000)
    words = W.clean_words([
        {"start": .2, "end": 6.5, "word": "Начало"},
        {"start": 8.5, "end": 16.5, "word": "Куплет"},
        {"start": 18.2, "end": 25.5, "word": "Припев"},
        {"start": 27, "end": 29.2, "word": "Конец"},
    ], 30)
    plan = S.plan_song("Девушка поёт", 30, w=960, h=544, beats=3, budget=200000,
                       split_mode="vocal", word_timestamps=words, min_pause=0.35,
                       link_mode="mixed", lyrics="[0:01] Начало\n[0:19] Припев")
    grid = sum(b["new_frames"] for b in plan["beats"])
    # сетка H3 не короче песни и выступает не больше чем на один блок: лишние кадры срежет маркер конца
    assert plan["film_frames"] == 720 and plan["timeline_frames"] == grid
    assert plan["film_frames"] <= grid < plan["film_frames"] + 17
    assert abs(plan["seconds"] - 30.0) < 0.01
    assert not plan["over_budget"]
    assert len(plan["beats"]) == 3
    assert all((b["frames"] - 5) % 17 == 0 and
               b["frames"] <= core.TRAINED_MAX_FRAMES for b in plan["beats"])
    assert all(b["tokens"] <= plan["budget"] for b in plan["beats"])
    assert plan["song"]["split_mode"] == "vocal"
    assert "words" not in plan["song"]


def test_missing_transcript_marks_unverified_seams_and_preserves_cut_policy():
    plan = S.plan_song("Клип", 35, w=960, h=544, budget=200000, beats=4,
                       split_mode="vocal", word_timestamps=[], cut_every=2)
    assert plan["song"]["warnings"]
    assert plan["beats"][2]["link"] == "cut"
    assert not plan["beats"][1]["seam"]["safe"]


def test_local_lyrics_time_is_relative_to_segment_with_overlap():
    beat = {"start_frame": 170, "overlap": 22}
    assert W.local_time(10.0, beat) == pytest.approx(10.0 - 170 / 24 + 22 / 24, abs=.001)


def test_manual_grid_time_cannot_break_project_length():
    base = S.plan_song("Клип", 30, w=960, h=544, budget=200000,
                       beats=3, split_mode="vocal", word_timestamps=[])
    seams = [b["start_frame"] / 24 for b in base["beats"][1:]]
    edited = S.plan_song("Клип", 30, w=960, h=544, budget=200000,
                         beats=3, split_mode="vocal", word_timestamps=[],
                         manual_breaks=seams)
    assert [b["new_frames"] for b in edited["beats"]] == [b["new_frames"] for b in base["beats"]]


def _word_rows(pairs):
    return [{"start": a, "end": b, "word": w} for w, a, b in pairs]


def test_user_lines_take_their_times_from_the_audio_not_from_equal_division():
    """Критерий ТЗ: строка остаётся текстом пользователя, но получает реальные границы из слов Whisper."""
    words = _word_rows([("Мы", 0.2, 0.5), ("идём", 0.55, 0.9), ("по", 1.0, 1.1), ("улице", 1.2, 1.8),
                        ("И", 7.0, 7.1), ("свет", 7.2, 7.6), ("горит", 7.7, 8.2)])
    text = "Мы идём по улице\nИ свет горит"          # без меток времени
    meta = []
    rows = S.parse_lyrics(text, 10.0, words=words, meta=meta)
    assert [r[2] for r in rows] == ["Мы идём по улице", "И свет горит"]     # орфография пользователя цела
    assert rows[0][0] == pytest.approx(0.2, abs=0.05)
    assert rows[1][0] == pytest.approx(7.0, abs=0.05)                       # а не 5.0 от равного деления
    assert meta[0]["end"] == pytest.approx(1.8, abs=0.05)                   # конец строки тоже из аудио


def test_case_punctuation_and_yo_do_not_break_the_match():
    words = _word_rows([("всё", 2.0, 2.3), ("ещё", 2.4, 2.7), ("впереди", 2.8, 3.3)])
    rows = S.parse_lyrics("ВСЁ, ещё впереди!", 5.0, words=words)
    assert rows[0][0] == pytest.approx(2.0, abs=0.05)


def test_unknown_lines_are_flagged_instead_of_invented():
    words = _word_rows([("Совсем", 0.5, 1.0), ("другие", 1.1, 1.6), ("слова", 1.7, 2.2)])
    meta = []
    rows = S.parse_lyrics("Строка, которой нет в записи", 6.0, words=words, meta=meta)
    assert rows and rows[0][2] == "Строка, которой нет в записи"            # текст не подменён
    assert meta[0]["ambiguous"] is True and meta[0]["confidence"] < 0.5


def test_repeated_chorus_goes_to_the_next_occurrence():
    words = _word_rows([("припев", 0.5, 1.0), ("куплет", 3.0, 3.6),
                        ("припев", 6.0, 6.5), ("снова", 6.6, 7.0)])
    rows = S.parse_lyrics("припев\nкуплет\nприпев", 9.0, words=words)
    starts = [round(r[0], 2) for r in rows]
    assert starts == [pytest.approx(0.5, abs=0.05), pytest.approx(3.0, abs=0.05),
                      pytest.approx(6.0, abs=0.05)]


def test_explicit_stamps_win_and_sections_survive():
    words = _word_rows([("слово", 0.5, 1.0)])
    rows = S.parse_lyrics("[Куплет]\n[0:04] слово", 6.0, words=words)
    assert rows[0][0] == pytest.approx(4.0, abs=0.01) and rows[0][3] == "Куплет"


def test_plan_reports_alignment_confidence_to_the_ui():
    words = _word_rows([("Мы", 0.2, 0.5), ("идём", 0.55, 0.9)])
    plan = S.plan_song("клип", 10.0, lyrics="Мы идём", split_mode="vocal", word_timestamps=words,
                       w=1344, h=768)
    align = plan["song"]["lines_alignment"]
    assert align and align[0]["confidence"] == pytest.approx(1.0)
    assert plan["song"]["alignment_weak"] == []


def test_song_longer_than_the_h3_grid_keeps_its_full_length():
    """Критерий ТЗ: 30 с песни → план не короче 720 кадров, сегменты остаются на сетке H3."""
    plan = S.plan_song("клип", 30.0, lyrics="", split_mode="time", w=1344, h=768, budget=134_000)
    assert plan["film_frames"] == 720
    assert sum(b["frames"] for b in plan["beats"]) >= 720
    assert all(b["blocks"] * 17 >= 51 for b in plan["beats"])
    assert all(b["blocks"] <= S.MAX_BLOCKS for b in plan["beats"])


def test_built_project_cuts_the_film_exactly_to_the_song():
    plan = S.plan_song("клип", 30.0, lyrics="", split_mode="time", w=1344, h=768, budget=134_000)
    written = S.write_series(plan, fetch=None)
    proj = S.build_project(plan, written, name="song_length")
    assert proj["end"] == 720 and proj["end_mode"] == "fixed"
    assert sum(int(s["frames"]) for s in proj["segments"]) >= 720


def test_overlapping_word_cannot_create_false_pause():
    words = _word_rows([("long", 0, 5), ("short", 1, 2), ("next", 6, 7)])
    assert not W.gap_at(words, 3, .35)["safe"]
    assert W.gap_at(words, 5.5, .35)["safe"]
    assert W.gap_at(words, 5.5, .35)["gap"] == 1.0


def test_complete_model_priority_and_vocabulary(tmp_path, monkeypatch):
    from h3s import h3s_models_dl
    monkeypatch.setattr(h3s_models_dl, "_folder_roots", lambda kind: [str(tmp_path)])
    monkeypatch.setattr(W.os.path, "expanduser", lambda _: str(tmp_path))
    small = tmp_path / "faster-whisper-small"
    turbo = tmp_path / "nested" / "faster-whisper-large-v3-turbo"
    for d in (small, turbo):
        d.mkdir(parents=True)
        for n in ("model.bin","config.json","tokenizer.json"):
            (d/n).write_bytes(b"x")
    (small/"vocabulary.txt").write_bytes(b"x")
    assert W.local_model_dir() == str(small)
    (turbo/"vocabulary.json").write_bytes(b"x")
    assert W.local_model_dir() == str(turbo)


def test_cpu_model_cache_reuses_and_invalidates(tmp_path, monkeypatch):
    import faster_whisper
    calls = []
    monkeypatch.setattr(faster_whisper, "WhisperModel", lambda *a, **k: calls.append(k) or object())
    monkeypatch.setattr(W, "_CPU_MODEL", None)
    monkeypatch.setattr(W, "_CPU_MODEL_KEY", None)
    monkeypatch.setattr(W, "_cpu_threads", lambda: 4)
    for n in ("model.bin","config.json","tokenizer.json","vocabulary.json"):
        (tmp_path/n).write_bytes(b"x")
    first = W._load_whisper(str(tmp_path),"cpu","int8")
    assert W._load_whisper(str(tmp_path),"cpu","int8") is first
    assert len(calls) == 1 and calls[0]["cpu_threads"] == 4
    (tmp_path/"model.bin").write_bytes(b"xx")
    assert W._load_whisper(str(tmp_path),"cpu","int8") is not first
    assert len(calls) == 2


def test_legacy_gpu_and_batch_settings_cannot_enable_cuda(monkeypatch):
    from types import SimpleNamespace as NS
    monkeypatch.setattr(W,"local_model_dir",lambda:"mock")
    class Model:
        def transcribe(self,*a,**kw):
            return iter([NS(words=[NS(start=0,end=1,word="a")],end=1)]),NS(duration=1)
    def load(path,dev,compute):
        assert dev=="cpu" and compute=="int8"
        return Model()
    monkeypatch.setattr(W,"_load_whisper",load)
    assert W.transcribe_words("mock.wav",device="cuda:0",batch=True)
    assert W._LAST_RUN["device"]=="cpu"

def test_one_part_cannot_exceed_limit():
    with pytest.raises(ValueError):
        W.choose_blocks(20,1,10,3,[])

def test_adaptive_can_reduce_requested_count():
    words=_word_rows([("a",0,4.9),("b",6.1,10.5)])
    fixed=S.plan_song("test",11,w=960,h=544,budget=200000,beats=3,split_mode="vocal",word_timestamps=words)
    auto=S.plan_song("test",11,w=960,h=544,budget=200000,beats=3,split_mode="vocal",word_timestamps=words,adaptive=True)
    assert len(auto["beats"])<len(fixed["beats"])
    assert auto["film_frames"]==fixed["film_frames"]
    assert not auto["over_budget"]

def test_rhythm_never_overrides_safe_pause():
    words=_word_rows([("a",0,3),("b",4,9)])
    blocks=W.choose_blocks(13,2,10,3,words,rhythm={"beats":[5.666,6.375]})
    assert W.gap_at(words,blocks[0]*17/24)["safe"]


def test_auto_language_passes_none_and_reports_detection(monkeypatch):
    from types import SimpleNamespace as NS
    monkeypatch.setattr(W,"local_model_dir",lambda:"mock")
    class Model:
        def transcribe(self,*a,**kw):
            assert kw["language"] is None
            return iter([NS(words=[NS(start=0,end=1,word="hello")],end=1)]),NS(duration=1,language="en",language_probability=.95)
    monkeypatch.setattr(W,"_load_whisper",lambda *a:Model())
    assert W.transcribe_words("mock.wav",language="auto",device="cpu")
    assert W._LAST_RUN["language"]=="en"
    assert W._LAST_RUN["language_probability"]==.95


def test_long_unverified_recognition_gap_is_not_safe():
    words=[{"word":"a","start":0,"end":1},{"word":"b","start":20,"end":21}]
    assert not W.gap_at(words,10,.35)["safe"]


def test_whisper_pyav19_compatibility_uses_ndarray_only_on_exact_error(tmp_path):
    import wave
    import numpy as np
    from h3s import h3s_whisper_audio as A
    wav=tmp_path/"test.wav"
    with wave.open(str(wav),"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
        w.writeframes(np.full(8000,1000,dtype=np.int16).tobytes())
    class Model:
        def transcribe(self,audio,**kw):
            if isinstance(audio,str):raise TypeError("open() got an unexpected keyword argument 'metadata_errors'")
            assert audio.dtype==np.float32 and audio.ndim==1
            assert 15990<=len(audio)<=16010
            return audio,kw
    audio,kw=A.transcribe(Model(),str(wav),word_timestamps=True)
    assert kw["word_timestamps"]
    class OtherError:
        def transcribe(self,*a,**kw):raise TypeError("unrelated error")
    import pytest
    with pytest.raises(TypeError,match="unrelated error"):
        A.transcribe(OtherError(),str(wav))

@pytest.mark.parametrize("manual", [None, [14*17/24, 28*17/24]])
def test_zero_cut_every_keeps_continuous_scene_even_in_long_vocal_gaps(manual):
    words=[{"start":0.2,"end":8.5,"word":"first"},
           {"start":11.5,"end":18.5,"word":"second"},
           {"start":21.5,"end":28.0,"word":"third"}]
    kwargs=dict(w=960,h=544,beats=3,budget=200000,overlap_blocks=1,
                split_mode="vocal",word_timestamps=words,min_pause=.35,
                manual_breaks=manual,link_mode="mixed")
    before=S.plan_song("song",30,cut_every=3,**kwargs)
    assert any(b.get("new_scene") for b in before["beats"][1:])
    plan=S.plan_song("song",30,cut_every=0,**kwargs)
    assert plan["film_frames"]==720
    assert [b["link"] for b in plan["beats"]]==["cut","extend","extend"]
    assert not any(b["new_scene"] for b in plan["beats"])
    assert all(b["overlap"]==core.overlap_frames(1) for b in plan["beats"][1:])
    assert any(b["seam"]["safe"] and b["seam"]["gap"]>=1.2 for b in plan["beats"][1:])
    assert [b["start_frame"] for b in plan["beats"]]==[b["start_frame"] for b in before["beats"]]
    explicit=S.plan_song("song",30,cut_every=0,**{**kwargs,"link_mode":"cut"})
    assert all(b["link"]=="cut" for b in explicit["beats"])
