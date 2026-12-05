#!/usr/bin/env python3
"""Счётчик тестов в README: считает набор и правит строку бейджа, чтобы число не устаревало руками.

    python tools/tests_badge.py            # показать число
    python tools/tests_badge.py --write    # переписать README (бейдж + строка в разделе тестов)
    python tools/tests_badge.py --check    # exit 1, если README расходится с набором (для CI)
    python tools/tests_badge.py --pytest   # вместо функций показать `pytest --collect-only` (с раскрытой параметризацией)

Счёт — по функциям `test_*` через AST: одинаковый и локально, и в CI без torch/ComfyUI.
Реальное число прогона выше, потому что параметризация раскрывается в отдельные тесты.
"""
from __future__ import annotations

import argparse
import ast
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
TESTS = ROOT / "tests"
README = ROOT / "README.md"
BADGE = re.compile(r"tests-\d+%20(collected|functions)-")
LINE = re.compile(r"^В наборе \*\*\d+\*\*.*$", re.M)


def ast_count() -> int:
    """Функции test_* в файлах набора: воспроизводимо без установки torch/ComfyUI."""
    n = 0
    for path in sorted(TESTS.rglob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        n += sum(1 for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"))
    return n


def pytest_count() -> tuple[int, str] | None:
    """(число, «collected») из настоящего прогона коллекции; None, если pytest недоступен."""
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:warnings", "-p", "no:cacheprovider",
                            "-q", "--collect-only", str(TESTS)],
                           capture_output=True, text=True, encoding="utf-8", timeout=600, cwd=ROOT)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode not in (0, 5):                       # 5 = ничего не собралось
        return None
    m = re.search(r"(\d+) tests? collected", r.stdout)
    if m:
        return int(m.group(1)), "collected"
    # pytest -q --collect-only по папке печатает таблицу «файл: N», а не общее число
    per_file = [int(n) for n in re.findall(r"^.*: (\d+)\s*$", r.stdout, re.M)]
    return (sum(per_file), "collected") if per_file else None


def current(readme: str) -> str | None:
    m = BADGE.search(readme)
    return m.group(0) if m else None


def main() -> int:
    # Windows terminals and redirected subprocesses can use a legacy code page.
    # Keep diagnostic output representable instead of crashing on arrows or emoji.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write", action="store_true", help="переписать README")
    ap.add_argument("--check", action="store_true", help="только проверить и выйти с кодом 1 при расхождении")
    ap.add_argument("--ast-only", action="store_true",
                    help="считать по AST — режим по умолчанию; флаг оставлен для CI-воркфлоу")
    ap.add_argument("--pytest", action="store_true",
                    help="взять число из `pytest --collect-only` (нужны torch и ComfyUI; в CI не используется)")
    args = ap.parse_args()

    found = pytest_count() if args.pytest else None
    count, kind = found if found else (ast_count(), "functions")

    readme = README.read_text(encoding="utf-8")
    badge = f"tests-{count}%20{kind}-"
    line = (f"В наборе **{count}** тестовых функций (параметризация раскрывается при запуске, поэтому pytest "
            f"насчитывает больше) — число считает `tools/tests_badge.py`, руками его не правим." if kind == "functions"
            else f"В наборе **{count}** тестов (`pytest --collect-only`) — число считает `tools/tests_badge.py`.")
    old = current(readme)
    stale = old != badge or not LINE.search(readme)

    if args.check:
        if stale:
            print(f"README устарел: {old or 'нет бейджа'} → {badge}; запустите tools/tests_badge.py --write")
        return 1 if stale else 0
    if not args.write:
        print(f"{count} ({kind}); {'README обновить' if stale else 'README актуален'}")
        return 0
    if not stale:
        print(f"{count} ({kind}); README уже актуален")
        return 0

    if old:
        readme = readme.replace(old, badge)
    else:                                                # бейджа нет — ставим его над первой ссылкой
        readme = re.sub(r"(!\[)", f"[![Tests](https://img.shields.io/badge/{badge}2ea44f.svg)](#-тесты)\n\n\\1",
                        readme, count=1)
    if LINE.search(readme):
        readme = LINE.sub(line, readme)
    elif "## 🧪 Тесты" in readme:                       # счётчик живёт в разделе тестов, под заголовком
        readme = readme.replace("## 🧪 Тесты\n", "## 🧪 Тесты\n\n" + line + "\n", 1)
    else:
        readme = readme.replace("### ", line + "\n\n### ", 1)
    README.write_text(readme, encoding="utf-8")
    print(f"README: {badge}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())