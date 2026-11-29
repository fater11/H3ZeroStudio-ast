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
