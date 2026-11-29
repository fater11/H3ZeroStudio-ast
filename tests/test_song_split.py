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
    assert sum(b["new_frames"] for b in plan["beats"]) == existing["frames"]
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
