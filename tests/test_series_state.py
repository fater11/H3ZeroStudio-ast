"""Механизм обновления «Серии»: только прогресс, состояние живёт между вкладками, без повторных запусков."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _js():
    return open(os.path.join(ROOT, "web", "js", "h3s_series.js"), encoding="utf-8").read()


def test_progress_updates_without_rebuilding_the_panel():
    js = _js()
    assert "srTick()" in js and "ref.bar.style.width" in js
    # внутри ожидания распознавания панель не перерисовывается целиком
    loop = js[js.index("for (let i = 0; i < 400"):js.index("Распознавание идёт слишком долго")]
    assert "this.srTick()" in loop and "this.srRender()" not in loop


def test_state_survives_switching_tabs():
    js = _js()
    assert "this.srSaved = this.srState" in js          # закрытие панели запоминает состояние
    assert "kept ? this.srSaved" in js                  # возврат на вкладку восстанавливает его
    assert "this.srSavedFor === (this.p?.id || \"\")" in js  # другой проект — новое состояние


def test_recognition_is_not_started_twice():
    js = _js()
    assert "Распознавание уже идёт" in js
    body = js[js.index("async srAnalyzeWords()"):js.index("const apply = (result)")]
    assert "if (st.wordBusy)" in body


def test_ui_returns_to_work_after_whisper():
    js = _js()
    assert "st._prog = null" in js                      # полоска убирается в finally
    assert "st.stampMsg = \"\"" in js                   # старое сообщение не переезжает в новый прогон


def test_render_failure_keeps_the_working_area():
    js = _js()
    assert "try { this.srBuild(page); }" in js          # сборка в отдельную функцию
    assert "page.replaceChildren(head, body)" in js     # подмена только после успешной сборки
    assert "if (!page.isConnected && this.root)" in js  # панель возвращается после перестройки окна


def test_manual_seams_add_segments_to_the_plan():
    """Ручные стыки реально добавляют отрезки: 3 стыка → 4 отрезка в плане песни."""
    from h3s import h3s_series as sr

    plan = sr.plan_song("идея", 30, split_mode="time", beats=4, manual_breaks=[7.5, 15.0, 22.5])
    assert len(plan["beats"]) == 4
    starts = [b["sec"] if "sec" in b else b["seconds"] for b in plan["beats"]]
    assert all(b > 0 for b in starts)


def test_too_few_boundaries_for_the_segment_count_is_refused():
    import pytest
    from h3s import h3s_series as sr

    with pytest.raises(ValueError):
        sr.plan_song("идея", 30, split_mode="time", beats=2, manual_breaks=[15.0])


def test_series_ui_offers_split_and_merge():
    js = _js()
    assert "srSplitBeat(" in js and "srInsertSeam(" in js and "srDropSeam(" in js
    assert "＋ стык" in js and "✕ стык" in js
    assert "st.beats = list.length + 1" in js      # число отрезков едет вместе с ручными границами
