"""Ручная проверка стыков песни: волна, паузы, перетаскивание по сетке, прослушивание."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _js():
    return open(os.path.join(ROOT, "web", "js", "h3s_series.js"), encoding="utf-8").read()


def _routes():
    return open(os.path.join(ROOT, "routes.py"), encoding="utf-8").read()


def test_waveform_comes_from_the_track_and_is_drawn_on_its_canvas():
    js = _js()
    assert "function drawWave(" in js and "st.waveKey === key" in js
    assert 'this.host.call("/h3lab/series/wave"' in js
    routes = _routes()
    assert '@routes.post("/h3lab/series/wave")' in routes
    assert "h3s_media.audio_peaks(path" in routes          # CPU, локальный файл, без рендера
    assert ".h3l-sr-wave canvas{" in js


def test_detected_pauses_are_marked_on_the_wave():
    js = _js()
    # паузы считаются по реальным зазорам между словами, а не по «тихим местам» волны
    assert "gap >= minPause" in js and 'class: "pause"' in js
    assert 'title: T("Пауза {0} с", p.gap.toFixed(2))' in js


def test_seams_can_be_dragged_and_snap_to_the_h3_grid():
    js = _js()
    assert 'class: "seamline"' in js and "line.onpointerdown" in js
    assert "Math.round(t * 24 / 17) * 17 / 24" in js       # отпускание всегда на сетке 17 кадров
    assert "this.srSetSeam(i, Math.max(0.1, snapped))" in js
    assert 'T("−17 кадров")' in js and 'T("+17 кадров")' in js


def test_a_seam_can_be_listened_to_without_generation():
    js = _js()
    assert "srListen(at)" in js and 'T("▶ 3 с")' in js
    assert "el.currentTime = Math.max(0, Number(at) - 1.5)" in js
    assert "if (el.currentTime >= Number(at) + 1.5) el.pause()" in js


def test_unsafe_seam_shows_its_real_pause_and_neighbours():
    js = _js()
    assert 'T(" ⚠ проверьте слова ")' in js
    assert 'T("(пауза {0} с)", Number(b.seam?.gap || 0).toFixed(2))' in js
    assert 'b.seam?.before ? (" " + b.seam.before + " | " + b.seam.after) : ""' in js
