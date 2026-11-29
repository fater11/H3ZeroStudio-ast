

def test_stamp_lyrics_puts_whisper_times_before_the_lines():
    """Whisper дал метки слов — строки получают время в начале, сам текст не меняется."""
    from h3s import h3s_series as sr

    words = [{"word": "ой", "start": 0.2, "end": 0.5}, {"word": "ну", "start": 0.6, "end": 0.9},
             {"word": "и", "start": 1.0, "end": 1.1}, {"word": "что", "start": 1.2, "end": 1.6},
             {"word": "опоздала", "start": 9.3, "end": 9.9}, {"word": "на", "start": 10.0, "end": 10.2},
             {"word": "работу", "start": 10.3, "end": 10.9}]
    got = sr.stamp_lyrics("Ой, ну и что?\n\nОпоздала на работу", 30, words)
    assert got["stamped"] >= 1
    assert got["text"].startswith("[0:00.20] Ой, ну и что?")
    assert "Опоздала на работу" in got["text"]
    assert all("[" not in ln or "]" in ln for ln in got["text"].splitlines() if ln.strip())


def test_stamp_lyrics_keeps_sections_and_unmatched_lines():
    from h3s import h3s_series as sr

    text = "[Припев]\nСтрока без слов\n[1:05] Строка с меткой"
    got = sr.stamp_lyrics(text, 120, [])
    assert "[Припев]" in got["text"] and "[1:05] Строка с меткой" in got["text"]
    assert "Строка без слов" in got["text"] and got["stamped"] == 0
