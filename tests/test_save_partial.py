"""«Сохранить видео» умеет спасать готовое: незавершённые отрезки в конце больше не блокируют экспорт."""
import json
import os
import shutil
import subprocess
import textwrap

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NODE = shutil.which("node")
need_node = pytest.mark.skipif(NODE is None, reason="node.js не найден")


@need_node
def test_ready_prefix_stops_at_the_first_unfinished_segment(tmp_path):
    drv = tmp_path / "prefix.mjs"
    js = "file://" + os.path.join(ROOT, "web", "js").replace("\\", "/")
    drv.write_text(textwrap.dedent(f"""
        import * as C from "{js}/h3s_core.js";
        import {{ installMenus }} from "{js}/h3s_menus.js";
        import {{ H3Editor }} from "{js}/h3s_editor.js";
        class E extends H3Editor {{}}
        installMenus(E, {{ C, h: () => null, ICON: {{}} }});
        const p = C.normalizeProject({{ id: "partial", settings: {{ seed: 1 }}, segments: [
          {{ id: "s1", frames: 39, prompt: "one" }},
          {{ id: "s2", frames: 39, prompt: "two" }},
          {{ id: "s3", frames: 39, prompt: "three" }}] }});
        const e = Object.create(E.prototype);
        e.p = p;
        const out = {{}};
        p.segments[0].result = {{ video: {{ filename: "s1.mp4" }} }};
        e.isStale = (i) => i === 1;
        out.firstStale = e.saveReadyPrefix();                 // второй отрезок помечен изменённым
        e.isStale = () => false;
        out.allStaleFalse = e.saveReadyPrefix();              // готов только первый, остальных файлов нет
        p.segments[1].result = {{ video: {{ filename: "s2.mp4" }} }};
        out.twoReady = e.saveReadyPrefix();                   // третий не снят — хвост не мешает
        out.total = p.segments.length;
        console.log(JSON.stringify(out));
    """), encoding="utf-8")
    r = subprocess.run([NODE, str(drv)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    assert got["firstStale"] == 1 and got["allStaleFalse"] == 1
    assert got["twoReady"] == 2 and got["total"] == 3


def test_save_dialog_saves_the_ready_prefix_instead_of_demanding_everything():
    menus = open(os.path.join(ROOT, "web", "js", "h3s_menus.js"), encoding="utf-8").read()
    assert "saveReadyPrefix()" in menus
    assert "const doneN = this.saveReadyPrefix();" in menus
    # весь ролик и фрагмент больше не требуют готовности всех отрезков
    assert "if (!tl && !allReady())" not in menus
    assert "if (!tl && !doneN) return { why: T(\"Ни один отрезок ещё не готов" in menus
    assert "frames: tl?.frames || prefixEnd, upto: doneN - 1 }" in menus
    assert "const b = Math.min(Math.round(Number(fOut.value) * C.FPS), limit);" in menus
    # фрагмент по умолчанию заканчивается на готовом, а не на всей длине
    assert "const rangeEnd = doneN && doneN < this.p.segments.length ? prefixEnd : vEnd;" in menus
    # подпись честная: не «весь ролик», если хвост не снят
    assert 'const allLabel = allReady() ? T("Весь ролик") : T("Готовые отрезки");' in menus
    assert "в фильм войдут первые {0} из {1} отрезков" in menus
    # совместимая сборка тоже уважает границу: только первые doneN отрезков, без отказа вовсе
    assert "if (legacy && doneN < this.p.segments.length) {" not in menus
    assert "поэтому пойдёт совместимая сборка первых {0} из {1} отрезков" in menus
    # граница доходит до ядра именно через run.upto (h3s_core.run_items)
    core = open(os.path.join(ROOT, "h3s_core.py"), encoding="utf-8").read()
    assert "def run_items(project, items=None):" in core and "return items if u < 0 or u >= len(items) - 1 else items[:u + 1]" in core
