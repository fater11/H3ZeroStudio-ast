"""A series from one idea: the split by token budget, the writer contract and the assembled project."""
import json

import pytest

from h3s import h3s_core as core
from h3s import h3s_series as S


def good_prompt(action_en="She winds the old clock while dust drifts in the light."):
    """Промт, который соблюдает правила H3: им пользуются тесты писателя и проверки правил."""
    return ("subject_definitions:\n<Subject 1> is the woman of the scene: the same face, hair, build and "
            "wardrobe as in every part of the film.\nsummary:\n[reference generation] A 5.17-second shot of one "
            "continuous film: " + action_en + "\ndetailed_description:\n[Shot 1] The camera holds exactly the "
            "position, height and distance it already has, the person is already in progress, mid-motion, and "
            "nothing new enters the frame. " + action_en + "\noverall_soundscape:\nQuiet room tone with small "
            "metal sounds.\nnon_diegetic_music:\nN/A")


def test_plan_tiles_the_whole_time_and_stays_legal():
    plan = S.plan_beats("Реставрация заброшенного отеля: рабочие находят старую вывеску", 40, w=1344, h=768,
                        budget=180_000)
    beats = plan["beats"]
    assert plan["seconds"] == pytest.approx(40, abs=0.4)
    assert sum(b["new_frames"] for b in beats) == plan["frames"]
    assert abs(plan["frames"] - 40 * 24) <= 9
    for b in beats:
        assert (b["frames"] - 5) % 17 == 0 and b["frames"] <= core.TRAINED_MAX_FRAMES
        assert b["new_frames"] == 17 * b["blocks"] and b["new_frames"] > 0
    assert [b["index"] for b in beats] == list(range(len(beats)))
    # каждый N-й отрезок — новая сцена (по умолчанию 3), остальные тянут продолжение
    assert [b["link"] for b in beats] == ["cut" if not b["index"] or b["new_scene"] else "extend" for b in beats]
    assert beats[0]["link"] == "cut" and all(b["seconds"] <= 13.0 for b in beats)
    assert [b["start_frame"] for b in beats] == sorted(b["start_frame"] for b in beats)


def test_a_tighter_budget_makes_more_beats():
    wide = S.plan_beats("идея", 60, w=1344, h=768, budget=200_000)
    tight = S.plan_beats("идея", 60, w=1344, h=768, budget=60_000)
    assert len(tight["beats"]) > len(wide["beats"])
    assert all(b["tokens"] <= tight["budget"] for b in tight["beats"])
    assert not tight["over_budget"]


def test_beats_can_be_asked_for_explicitly_and_are_even():
    plan = S.plan_beats("идея", 30, w=960, h=544, budget=200_000, beats=4)
    blocks = [b["blocks"] for b in plan["beats"]]
    assert len(plan["beats"]) == 4
    assert max(blocks) - min(blocks) <= 1
    assert sum(b["new_frames"] for b in plan["beats"]) == plan["frames"]


def test_overlap_is_carried_between_beats():
    plan = S.plan_beats("идея", 30, w=960, h=544, budget=200_000, beats=3, overlap_blocks=2)
    first, cont = plan["beats"][0], plan["beats"][1]
    assert first["overlap"] == 0 and first["overlap_blocks"] == 0
    assert cont["overlap"] == core.overlap_frames(2) and cont["overlap_blocks"] == 2
    assert cont["frames"] == cont["new_frames"] + cont["overlap"]


def test_a_tiny_series_is_one_beat():
    plan = S.plan_beats("короткая идея", 4, w=1344, h=768, budget=200_000)
    assert len(plan["beats"]) == 1 and plan["beats"][0]["link"] == "cut"
    assert plan["beats"][0]["frames"] == 17 * plan["beats"][0]["blocks"] + 5


def test_impossible_budget_is_refused_clearly():
    with pytest.raises(ValueError, match="не влезают в бюджет"):
        S.plan_beats("идея", 20, w=1344, h=768, budget=1_000)
    with pytest.raises(ValueError, match="больше нуля"):
        S.plan_beats("идея", 0)


def test_writer_messages_carry_the_idea_the_beats_and_the_contract():
    plan = S.plan_beats("Женщина чинит старый радиоприёмник в мастерской", 24, w=960, h=544, budget=200_000, beats=3)
    msgs = S.writer_messages("Женщина чинит старый радиоприёмник", plan, style="Warm documentary look.",
                             refs=["photo of the woman"], language="ru", extra="Тишина, без музыки")
    assert [m["role"] for m in msgs] == ["system", "user"]
    sys_text, user = msgs[0]["content"], msgs[1]["content"]
    assert '"segments"' in sys_text and "Exactly 3 items" in sys_text
    assert "[Shot 1]" in sys_text and "non_diegetic_music" in sys_text
    assert "part 1 of" not in sys_text and "part 2 of" not in sys_text      # без служебной нумерации частей
    assert "радиоприёмник" in user and "Warm documentary look." in user and "photo of the woman" in user
    assert user.count("с (") == 3 and "роль:" in user and "связь:" in user


def test_parse_answer_tolerates_fences_and_rejects_wrong_shapes():
    plan = S.plan_beats("идея", 20, w=960, h=544, budget=200_000, beats=2)
    good = {"title": "Мастерская", "logline": "Она чинит радио",
            "segments": [{"prompt": good_prompt("She picks up the screwdriver."), "note": "начало"},
                         {"prompt": good_prompt("She switches the radio on."), "note": "финал"}]}
    for text in (json.dumps(good, ensure_ascii=False),
                 "Вот результат:\n```json\n" + json.dumps(good, ensure_ascii=False) + "\n```\nГотово."):
        got = S.parse_answer(text, plan)
        assert got["title"] == "Мастерская" and len(got["segments"]) == 2
        assert "She switches the radio on." in got["segments"][1]["prompt"]
    with pytest.raises(ValueError, match="вместо 2"):
        S.parse_answer(json.dumps({"segments": [{"prompt": "один"}]}, ensure_ascii=False), plan)
    with pytest.raises(ValueError, match="без промта"):
        S.parse_answer(json.dumps({"segments": [{"prompt": "x"}, {"prompt": "  "}]}, ensure_ascii=False), plan)
    with pytest.raises(ValueError, match="не JSON"):
        S.parse_answer("извините, не могу", plan)


def test_fallback_writer_makes_one_prompt_per_beat():
    plan = S.plan_beats("A man walks through a night market", 30, w=960, h=544, budget=200_000, beats=3)
    written = S.fallback_prompts(plan, style="Neon night look.", sound="Distant crowd.")
    assert len(written["segments"]) == len(plan["beats"])
    first, second, last = (s["prompt"] for s in written["segments"])
    for prompt in (first, second, last):
        assert "[Shot 1]" in prompt and prompt.rstrip().endswith("N/A")
        assert "Neon night look." in prompt and "Distant crowd." in prompt
        assert "subject_definitions:" in prompt and "summary:" in prompt
        assert "[reference generation]" in prompt and "detailed_description:" in prompt
    assert "The action begins in a clearly established place" in first
    assert "The action is already underway" in second
    assert "The movement continues naturally toward its next phase" in second
    assert "The action comes to a natural, unhurried finish" in last
    assert written["segments"][0]["note"].startswith("шаблон")          # the template says it is a draft


def test_the_template_gives_every_beat_its_own_part_of_the_idea():
    """Одно действие в двух отрезках = один и тот же кадр дважды: у каждого отрезка своя часть идеи."""
    plan = S.plan_beats("The first thought. The second thought!", 20, w=960, h=544, budget=200_000, beats=2)
    segs = S.fallback_prompts(plan)["segments"]
    assert "The first thought." in segs[0]["prompt"] and "The second thought!" not in segs[0]["prompt"]
    assert "The second thought!" in segs[1]["prompt"] and "The first thought." not in segs[1]["prompt"]
    # и предложения не склеиваются чужой строкой посередине
    assert "The first thought. The movement continues naturally" in segs[0]["prompt"]


def test_the_template_does_not_claim_references_it_does_not_have():
    """Без референсов строка retention_analysis врала бы о несуществующей картинке."""
    plan = S.plan_beats("женщина и часы", 20, w=960, h=544, budget=200_000, beats=2)
    plain = S.fallback_prompts(plan)["segments"][0]["prompt"]
    assert "retention_analysis" not in plain
    with_refs = S.fallback_prompts(plan, refs=("кадр женщины",))["segments"][0]["prompt"]
    assert "retention_analysis:" in with_refs and "fully_preserved" in with_refs


def test_write_series_uses_the_writer_and_falls_back_on_a_bad_answer():
    plan = S.plan_beats("Мальчик запускает воздушного змея", 24, w=960, h=544, budget=200_000, beats=2)
    answer = "```json\n" + json.dumps({"title": "Змей", "segments": [
        {"prompt": good_prompt("He unwinds the string.")},
        {"prompt": good_prompt("The kite climbs into the sky.")}]}, ensure_ascii=False) + "\n```"
    calls = []

    def fetch(messages):
        calls.append(messages)
        return answer

    got = S.write_series(plan, fetch=fetch, style="Sunny field.")
    assert got["used"] == "llm" and got["written"]["title"] == "Змей"
    assert calls and calls[0][1]["content"].count("Змей") == 0            # the idea text goes to the writer
    assert "unwinds the string" in got["written"]["segments"][0]["prompt"]

    def broken(_messages):
        return "не могу помочь"

    fell = S.write_series(plan, fetch=broken, style="Sunny field.")
    assert fell["used"] == "template" and fell["error"] and len(fell["written"]["segments"]) == 2
    assert "The action begins in a clearly established place" in fell["written"]["segments"][0]["prompt"]
    assert "The action is already underway" in fell["written"]["segments"][1]["prompt"]
    with pytest.raises(ValueError):
        S.write_series(plan, fetch=broken, allow_fallback=False)
    offline = S.write_series(plan)
    assert offline["used"] == "template" and len(offline["written"]["segments"]) == 2


def test_writing_one_segment_at_a_time():
    """Клиент пишет по отрезку за запрос: длинная серия не зависит от одного длинного ответа."""
    plan = S.plan_beats("A restorer rebuilds an old globe", 40, w=960, h=544, budget=200_000, beats=3)
    n = len(plan["beats"])                      # длиннее 13 с отрезок не делаем, поэтому просим по факту
    assert n >= 3
    asked = []

    def fetch(messages):
        asked.append(messages[1]["content"])
        return json.dumps({"segments": [{"prompt": good_prompt("He lifts a layer of paint.")}]},
                          ensure_ascii=False)

    for k in range(n):
        got = S.write_series(plan, fetch=fetch, only=k)
        assert got["used"] == "llm" and len(got["written"]["segments"]) == 1
        assert got["written"]["segments"][0]["index"] == k
        assert f"This is segment {k + 1} of {n}." in asked[-1]              # the writer is told which one
        assert f"Write SEGMENT {k + 1} of {n} ONLY" in got["messages"][0]["content"]
    assert len(asked) == n and len(set(asked)) == n

    def broken(_messages):
        raise RuntimeError("Fetch timeout")

    fell = S.write_series(plan, fetch=broken, only=1)
    assert fell["used"] == "template" and fell["error"] == "Fetch timeout"
    assert [s["index"] for s in fell["written"]["segments"]] == [1]     # the template fills just this beat
    assert "The action is already underway" in fell["written"]["segments"][0]["prompt"]
    with pytest.raises(ValueError):
        S.write_series(plan, fetch=lambda m: json.dumps({"segments": [{"prompt": "a"}, {"prompt": "b"}]}),
                       only=0, allow_fallback=False)


def test_the_last_json_object_wins_when_the_model_reasoned_first():
    """Thinking-модель пишет черновики по пути: готовый ответ берём последним, а не первым."""
    plan = S.plan_beats("Двое настраивают лодку", 12, w=960, h=544, budget=200_000, beats=1)
    assert len(plan["beats"]) == 1          # 12 с влезают в один отрезок короче 13-секундного потолка
    text = ('Сначала прикину: {"segments": [{"prompt": "черновик"}]} — нет, нужен формат H3.\n'
            'Теперь по правилам: ' + json.dumps({"title": "Лодка", "segments": [{"prompt": good_prompt("They push the boat off the pier.")}]}, ensure_ascii=False))
    got = S.parse_answer(text, plan)
    assert "They push the boat off the pier." in got["segments"][0]["prompt"] and got["title"] == "Лодка"
    # и braces внутри строк не ломают разбор
    tricky = json.dumps({"segments": [{"prompt": good_prompt("She says {quietly} and leaves.")}]},
                        ensure_ascii=False)
    assert "{quietly}" in S.parse_answer(tricky, plan)["segments"][0]["prompt"]


def test_build_project_gives_a_normal_pack_project():
    plan = S.plan_beats("Двое настраивают лодку у причала", 30, w=960, h=544, budget=200_000, beats=3,
                        overlap_blocks=1)
    written = S.fallback_prompts(plan)
    project = S.build_project(plan, written, settings={"steps": 4, "model_preset": "pi4"}, name="Лодка")
    core.normalize_project(project)                     # must survive the pack's normalizer
    segs = project["segments"]
    assert len(segs) == 3 and project["name"] == "Лодка"
    assert [s["link"] for s in segs] == ["cut", "extend", "extend"]
    assert [s["frames"] for s in segs] == [b["frames"] for b in plan["beats"]]
    assert all(s["prompt"].startswith("subject_definitions:") for s in segs)
    assert project["settings"]["width"] == 960 and project["settings"]["height"] == 544
    assert project["settings"]["overlap_blocks"] == 1 and project["settings"]["continuity_ref"] is True
    assert project["settings"]["continuation_method"] == "overlap"
    assert S.total_new_frames(project) == plan["frames"]


def test_build_project_keeps_a_hard_cut_series_cut():
    plan = S.plan_beats("идея", 20, w=960, h=544, budget=200_000, beats=2, overlap_blocks=0)
    project = S.build_project(plan, S.fallback_prompts(plan), name="Стык")
    assert project["settings"]["overlap_blocks"] == 0 and project["settings"]["continuity_ref"] is False
    assert project["settings"]["continuation_method"] == "h3studio"
    assert project["settings"]["overlap_blocks"] == 0
    assert not project["settings"]["continuity_ref"]
    core.normalize_project(project)
    assert project["settings"]["continuation_method"] == "h3studio"
    assert all(not core.continuity_picture(project,i) for i in range(len(project["segments"])))


def test_a_chatty_answer_is_not_mistaken_for_a_prompt():
    """Дешёвая модель отвечает рассуждением (в т.ч. на другом языке) — это не промт."""
    reasoning = ("- 用俄语回答（因为提示是俄语，且系统指令是俄语）\n- 只回答一行。\n"
                 "- 描述画面：女人，修理，老式收音机\n构思一行俄语提示词")
    assert S.clean_prompt_line(reasoning) == ""
    assert S.clean_prompt_line("") == ""
    assert S.clean_prompt_line("- Промпт: что-то про часы\n") == ""
    good = "Женщина заводит настенные часы в мастерской, пыль искрится в луче света из окна."
    assert S.clean_prompt_line(good) == good
    assert S.clean_prompt_line("Думаю так:\n- вариант\n" + good) == good


def _chatty_then_json(plan):
    calls = {"n": 0}

    def fetch(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            return "分词思考：应当描述 мастерская 和 часы."      # рассуждение вместо JSON
        assert "ТОЛЬКО готовым H3-промптом" in messages[-1]["content"]  # повтор без JSON и рассуждений
        return json.dumps({"title": "Часы", "logline": "", "segments": [
            {"prompt": good_prompt("She winds the wall clock; light from the window falls on the gears."),
             "note": ""}]}, ensure_ascii=False)

    return fetch, calls


def test_a_reasoning_answer_triggers_one_strict_retry():
    plan = S.plan_beats("женщина и часы", 12, w=960, h=544, beats=2)
    fetch, calls = _chatty_then_json(plan)
    got = S.write_series(plan, fetch=fetch, only=1)
    assert got["used"] == "llm" and got["attempts"] == 2 and calls["n"] == 2
    assert "winds the wall clock" in got["written"]["segments"][0]["prompt"]


def test_a_hopeless_writer_falls_back_after_two_attempts():
    plan = S.plan_beats("женщина и часы", 12, w=960, h=544, beats=2)
    calls = {"n": 0}

    def fetch(messages):
        calls["n"] += 1
        return ""

    got = S.write_series(plan, fetch=fetch, only=1)
    assert got["used"] == "template" and got["attempts"] == 2
    assert calls["n"] == 2 and got["written"]["segments"][0]["prompt"].startswith("subject_definitions")


def test_a_replan_does_not_overwrite_a_written_prompt_with_the_draft():
    """Перепланирование серии не должно молча затирать написанный моделью промт рыбой из шаблона."""
    plan = S.plan_beats("женщина и часы", 20, w=960, h=544, budget=200_000, beats=2)
    good = {"title": "", "logline": "", "segments": [
        {"index": 0, "prompt": good_prompt("A hand picks up the tweezers."), "note": ""},
        {"index": 1, "prompt": good_prompt("The gear clicks into place."), "note": ""}]}
    first = S.build_project(plan, good, name="Часы")
    draft = S.fallback_prompts(plan)
    again = S.build_project(plan, draft, name="Часы", existing=first)
    assert "picks up the tweezers" in again["segments"][0]["prompt"]      # написанное осталось
    assert "clicks into place" in again["segments"][1]["prompt"]
    # а когда раскладка другая, новый шаблон берётся целиком
    other = S.plan_beats("женщина и часы", 40, w=960, h=544, budget=200_000, beats=3)
    three = S.build_project(other, S.fallback_prompts(other), name="Часы", existing=first)
    assert len(three["segments"]) == len(other["beats"]) > 2
    assert "picks up the tweezers" not in three["segments"][0]["prompt"]


def test_a_one_sentence_idea_is_split_between_the_beats():
    """Длинная идея одним предложением не должна целиком повторяться в каждом отрезке."""
    plan = S.plan_beats("She takes the clock off the wall; she cleans the movement with a brush; she sets it "
                        "back and winds it.", 30, w=960, h=544, budget=200_000, beats=3)
    segs = S.fallback_prompts(plan)["segments"]
    texts = [s["prompt"].split("[Shot 1]")[1].lower() for s in segs]
    assert "takes the clock" in texts[0] and "takes the clock" not in texts[1]
    assert "cleans the movement" in texts[1] and "sets it back" in texts[2]
    assert "cleans the movement" not in texts[0] and "sets it back" not in texts[1]   # у каждого свой кусок


def test_split_clauses_keep_their_punctuation():
    """Разбор идеи на части не должен склеивать слова соседних действий."""
    plan = S.plan_beats("The master takes the clock off the wall, cleans the movement with a brush and winds it.",
                        20, w=960, h=544, budget=200_000, beats=2)
    segs = S.fallback_prompts(plan)["segments"]
    for seg in segs:
        body = seg["prompt"].split("[Shot 1]")[1]
        for bad in ("wall, cleans", "brushIt"):
            assert bad not in body
    assert "brush and winds" not in segs[0]["prompt"]                 # это кусок второго отрезка
    assert "The master takes the clock off the wall." in segs[0]["prompt"]


def test_the_template_follows_the_h3_prompt_rules():
    """Шаблон и сам обязан соблюдать правила: английский, секции по порядку, [Shot 1], тип задачи."""
    plan = S.plan_beats("Мастер реставрирует старые настенные часы в тесной мастерской", 20,
                        w=960, h=544, budget=200_000, beats=2)
    for variant in (S.fallback_prompts(plan), S.fallback_prompts(plan, style="Neon look.", sound="Rain."),
                    S.fallback_prompts(plan, refs=("кадр мастера",))):
        for seg in variant["segments"]:
            assert S.check_prompt_rules(seg["prompt"]) == [], (seg["prompt"], S.check_prompt_rules(seg["prompt"]))


def test_a_russian_idea_never_leaks_into_the_prompt():
    """Идея по-русски: шаблон не переводит, поэтому в промте место под перевод, а русский текст — в пометке."""
    plan = S.plan_beats("Мастер чинит часы", 12, w=960, h=544, budget=200_000, beats=2)
    seg = S.fallback_prompts(plan)["segments"][0]
    assert "Мастер чинит часы" not in seg["prompt"] and "Мастер чинит часы" in seg["note"]
    assert "The central action unfolds through small" in seg["prompt"]
    assert "Replace this line" not in seg["prompt"]
    assert S.check_prompt_rules(seg["prompt"]) == []


def test_the_writer_must_follow_the_rules():
    """Писатель, который подмешал русский или забыл секции, ответ не принимается."""
    plan = S.plan_beats("женщина и часы", 12, w=960, h=544, beats=2)
    russian = ("subject_definitions:\n<Subject 1> is the woman.\nsummary:\n[reference generation] она "
               "заводит часы.\ndetailed_description:\n[Shot 1] она заводит часы.\nnon_diegetic_music:\nN/A")
    bad = S.check_prompt_rules(russian)
    assert any("английск" in b for b in bad)
    bare = "detailed_description:\n[Shot 1] она заводит часы"
    bad = S.check_prompt_rules(bare)
    assert any("subject_definitions" in b for b in bad) and any("summary" in b for b in bad)
    meta = ("subject_definitions:\n<Subject 1> is the woman.\nsummary:\n[reference generation] The target video "
            "presents a 12-second shot, part 1 of 2.\ndetailed_description:\n[Shot 1] The shot opens.\n"
            "non_diegetic_music:\nN/A")
    assert any("служебная" in b for b in S.check_prompt_rules(meta))
    assert S.check_prompt_rules("") == ["промт пустой"]

    calls = {"n": 0}

    def fetch(messages):
        calls["n"] += 1
        if calls["n"] == 1:
            return json.dumps({"segments": [{"prompt": russian}]}, ensure_ascii=False)
        return json.dumps({"segments": [{"prompt": "subject_definitions:\n<Subject 1> is the woman with the "
                                                  "same wardrobe.\nsummary:\n[reference generation] A 5.17-second "
                                                  "shot: she winds the old clock.\ndetailed_description:\n[Shot 1] "
                                                  "The shot opens on the workshop. She winds the clock.\n"
                                                  "non_diegetic_music:\nN/A"}]}, ensure_ascii=False)

    got = S.write_series(plan, fetch=fetch, only=0)
    assert got["used"] == "llm" and got["attempts"] == 2 and calls["n"] == 2
    assert "она заводит" not in got["written"]["segments"][0]["prompt"]


def test_the_writer_brief_carries_the_chain_rules():
    """Контракт писателя — из скилла Long Take: продолжение отрезка, стык на скучном месте, +0.92 с, без слова cut."""
    plan = S.plan_beats("A restorer rebuilds an old clock", 30, w=960, h=544, budget=200_000, beats=2)
    contract = S.CONTRACT
    assert "continuation block" in contract and "actual carried overlap duration" in contract
    assert "cut" in contract and "join" in contract.lower()
    assert "2-3 beats per 10 seconds" in contract and "[Shot 1]" in contract
    assert "English" in contract
    msgs = S.writer_messages("Anything", plan, only=1)
    assert f"Write SEGMENT 2 of {len(plan['beats'])} ONLY" in msgs[0]["content"]


def test_writer_develops_the_idea_without_technical_prose_or_false_openings():
    plan = S.plan_beats("A woman repairs a bicycle.", 50, w=960, h=544,
                        budget=200_000, beats=5, cut_every=3)
    creative = S.writer_messages(plan["idea"], plan, only=1, previous_prompt=good_prompt("She lifts the wheel."))
    system, user = creative[0]["content"], creative[1]["content"]
    assert "WHO does WHAT" in system and "Do not narrate the writing process" in system
    assert "plausible NEXT phase" in user
    assert "She lifts the wheel." in user and "FOR CONTINUITY ONLY" in user
    assert "OPENING segment" not in user
    without_previous = S.writer_messages(plan["idea"], plan, only=2)[1]["content"]
    assert "CONTINUATION segment" in without_previous
    assert "OPENING segment" not in without_previous
    new_scene = S.writer_messages(plan["idea"], plan, only=3,
                                  previous_prompt=good_prompt("She lifts the wheel."))[1]["content"]
    assert "NEW SCENE" in new_scene
    assert "She lifts the wheel." not in new_scene


def test_technical_metadata_is_rejected_and_the_writer_retries_with_real_action():
    plan = S.plan_beats("A woman repairs a bicycle.", 12, w=960, h=544, budget=200_000)
    technical = good_prompt("This segment uses a token budget and 24 FPS for the model.")
    assert any("служебная" in e for e in S.check_prompt_rules(technical))
    assert any("технические" in e for e in S.check_prompt_rules(technical))
    tries = []

    def fetch(messages):
        tries.append(messages)
        return technical if len(tries) == 1 else good_prompt(
            "She tightens the front wheel, tests its rotation, then wipes grease from her fingertips.")

    result = S.write_series(plan, fetch=fetch, only=0, allow_fallback=False)
    assert result["used"] == "llm" and result["attempts"] == 2
    assert "She tightens the front wheel" in result["written"]["segments"][0]["prompt"]
    assert "ТОЛЬКО готовым H3-промптом" in tries[1][-1]["content"]


def test_a_continuation_prompt_needs_the_continuation_block():
    """Продолжающий отрезок без блока продолжения — нарушение: модель склеит новый кадр вместо продолжения."""
    plan = S.plan_beats("A restorer rebuilds an old clock", 30, w=960, h=544, budget=200_000, beats=2)
    fresh = ("subject_definitions:\n<Subject 1> is the woman of the scene.\nsummary:\n[reference generation] A "
             "5.17-second shot: she lifts the movement out of the case.\ndetailed_description:\n[Shot 1] The shot "
             "opens the film: the camera is already settled on the scene and she lifts the movement out of the "
             "case (a fresh opening, not a continuation).\noverall_soundscape:\nQuiet room tone.\n"
             "non_diegetic_music:\nN/A")
    bad = S.check_prompt_rules(fresh, continuation=True)
    # якорь — номер правила: он ASCII, и сравнение не зависит от невидимых символов в тексте
    assert any("(правило 11)" in b for b in bad), bad
    good = ("subject_definitions:\n<Subject 1> is the woman of the scene.\nsummary:\n[reference generation] A "
            "10.83-second shot of one continuous film: she keeps working.\ndetailed_description:\n[Shot 1] The "
            "video opens already in progress, mid-motion. The camera holds exactly the position, height and "
            "distance it already has, and she keeps moving at exactly the same pace.\noverall_soundscape:\nQuiet "
            "room tone.\nnon_diegetic_music:\nN/A")
    assert S.check_prompt_rules(good, continuation=True) == []
    with_cut = good.replace("Quiet room tone", "Quiet room tone, no cut away from her")
    assert any("(правило 8)" in b for b in S.check_prompt_rules(with_cut, continuation=True))


def test_one_segment_can_come_as_plain_text_with_the_previous_prompt():
    """Один отрезок пишется текстом (JSON тут ломает дешёвые модели), и видит промт предыдущего отрезка."""
    plan = S.plan_beats("A restorer rebuilds an old clock; she hangs it back and winds it.", 30,
                        w=960, h=544, budget=200_000, beats=2)
    seen = {}

    def fetch(messages):
        seen["user"] = messages[1]["content"]
        return good_prompt("She finishes brushing the movement and closes the case.")

    got = S.write_series(plan, fetch=fetch, only=1, previous_prompt=good_prompt("She starts brushing."))
    assert got["used"] == "llm" and "She finishes brushing" in got["written"]["segments"][0]["prompt"]
    assert "FINISHED PROMPT ONLY" in got["messages"][0]["content"]
    assert "She starts brushing." in seen["user"] and "FOR CONTINUITY ONLY" in seen["user"]   # контекст продолжения
    assert "hangs it back" in seen["user"] or "rebuilds an old clock" in seen["user"]   # своя часть идеи
    # ответ текстом соблюдает правила — принимается; на русском — нет
    russian = S.write_series(plan, fetch=lambda m: "она заканчивает чистить механизм", only=1)
    assert russian["used"] == "template"


def test_the_brief_asks_for_a_slice_not_the_whole_idea():
    """Часть идеи отрезка идёт писателю как его задание: вся идея — только для контекста."""
    plan = S.plan_beats("One. Two. Three.", 30, w=960, h=544, budget=200_000, beats=3)
    msg = S.writer_messages("One. Two. Three.", plan, only=2)["1"] if False else S.writer_messages(
        "One. Two. Three.", plan, only=2)[1]["content"]
    assert "Your part of the idea (this one only): Three." in msg
    assert msg.index("Your part of the idea") < msg.index("Whole series for context only")


def test_a_thinking_answer_is_unwrapped():
    """Приём Native: thinking-модель отдаёт ответ в <think…>, и он не должен теряться."""
    plan = S.plan_beats("A restorer rebuilds an old clock; she hangs it back and winds it.", 30,
                        w=960, h=544, budget=200_000, beats=2)
    wrapped = ("<think" + ">" + "Надо взять промт прошлого отрезка и продолжить." + "</think" + ">" + "\n\n"
               + good_prompt("She closes the case and winds the clock."))
    assert S.strip_thinking(wrapped).startswith("subject_definitions:")
    got = S.write_series(plan, fetch=lambda m: wrapped, only=1,
                         previous_prompt=good_prompt("She starts brushing."))
    assert got["used"] == "llm" and "winds the clock" in got["written"]["segments"][0]["prompt"]
    assert "Надо взять" not in got["written"]["segments"][0]["prompt"]


def test_the_brief_asks_for_the_next_beat_handoff():
    """Следующая часть идеи идёт в задание, чтобы отрезок передал ей эстафету, а не закрыл сюжет."""
    plan = S.plan_beats("One. Two. Three.", 30, w=960, h=544, budget=200_000, beats=3)
    msg = S.writer_messages("One. Two. Three.", plan, only=1)[1]["content"]
    assert "Next part of the idea" in msg and "Two." in msg
    first = S.writer_messages("One. Two. Three.", plan, only=0)[1]["content"]
    assert "OPENING segment" in first and "Next part of the idea" in first
    last = S.writer_messages("One. Two. Three.", plan, only=2)[1]["content"]
    assert "Next part of the idea" not in last


def test_references_reach_the_writer_and_every_segment():
    """Референсы серии: метки идут в задание писателю, а id ассетов — во все отрезки проекта."""
    plan = S.plan_beats("Woman restores an old clock", 20, w=960, h=544, budget=200_000, beats=2)
    msg = S.writer_messages("Woman restores an old clock", plan,
                            refs=["<Picture 1> — героиня", "<Video 1> — движение рук"])[1]["content"]
    assert "<Picture 1>" in msg and "<Video 1>" in msg

    written = {"segments": [{"index": 0, "prompt": good_prompt()}, {"index": 1, "prompt": good_prompt()}]}
    project = S.build_project(plan, written,
                              refs=["asset-photo", "asset-clip"],
                              assets=[{"id": "asset-photo", "name": "героиня", "file": "hero.jpg",
                                       "subfolder": "", "type": "input", "category": "image"},
                                      {"id": "asset-clip", "name": "руки", "file": "hands.mp4",
                                       "subfolder": "", "type": "input", "category": "video"},
                                      {"id": "unused", "name": "лишний", "file": "x.png",
                                       "subfolder": "", "type": "input", "category": "image"}])
    assert all(seg["refs"] == ["asset-photo", "asset-clip"] for seg in project["segments"])
    # ассеты, на которые ссылаются отрезки, копируются в новый проект (иначе метки не разрешатся)
    assert {a["id"] for a in project["assets"]} == {"asset-photo", "asset-clip"}
    # без референсов серия остаётся без них
    plain = S.build_project(plan, written)
    assert all(seg["refs"] == [] for seg in plain["segments"])

def test_character_cards_reach_the_project_and_every_segment():
    """Карточки персонажей: ссылки на все отрезки, снимки — в проект, без снимка карточка не остаётся."""
    plan = S.plan_beats("Woman restores an old clock", 20, w=960, h=544, budget=200_000, beats=2)
    written = {"segments": [{"index": 0, "prompt": good_prompt()}, {"index": 1, "prompt": good_prompt()}]}
    snaps = {"c1": {"name": "Мира", "concept": "human", "vkind": "image", "appearance": "тёмные волосы"},
             "c2": {"name": "Голос", "concept": "generic", "audio": True}}
    project = S.build_project(plan, written, cards=["c1", {"id": "c2", "w": 1}], card_snaps=snaps)
    assert all([c["id"] for c in seg["cards"]] == ["c1", "c2"] for seg in project["segments"])
    assert set(project["cards"]) == {"c1", "c2"}
    assert project["cards"]["c1"]["name"] == "Мира"
    # карточка без снимка (нет в библиотеке) не попадает на отрезки: иначе метка не разрешится
    lonely = S.build_project(plan, written, cards=["c1", "gone"], card_snaps=snaps)
    assert all([c["id"] for c in seg["cards"]] == ["c1"] for seg in lonely["segments"])

# ---------------------------------------------------------------- клип под песню

def test_song_plan_takes_its_length_from_the_track():
    """План по песне: сумма отрезков равна длительности трека, планы кадра чередуются."""
    plan = S.plan_song("Певица на крыше на рассвете", 180, lyrics="", w=768, h=1344, budget=200_000)
    assert abs(plan["seconds"] - 180) < 0.2
    shots = [b["shot"] for b in plan["beats"]]
    assert len(shots) == len(plan["beats"]) > 5
    assert set(shots) <= set(S.SHOTS)
    assert all(a != b for a, b in zip(shots, shots[1:])), f"два одинаковых плана подряд: {shots}"
    assert all(b["lyrics"] == [] for b in plan["beats"])          # без текста — по звуку


def test_lyrics_are_placed_on_the_timeline():
    """Строки с метками времени встают на своё время, раздел [Припев] даёт крупный план."""
    text = "[0:00] Первый куплет пою\nвторой строкой\n[1:05] Припев начинается\n[Припев]\nГромче пою"
    lines = S.parse_lyrics(text, 120)
    assert [ln[2] for ln in lines] == ["Первый куплет пою", "второй строкой", "Припев начинается", "Громче пою"]
    assert abs(lines[0][0] - 0) < 1e-9 and abs(lines[2][0] - 65) < 1e-6
    assert lines[3][3] == "Припев"                                   # раздел подхватился со следующей строки
    # без меток время делится ровно
    even = S.parse_lyrics("раз\nдва\nтри\nчетыре", 40)
    assert [round(ln[0], 3) for ln in even] == [0.0, 10.0, 20.0, 30.0]

    plan = S.plan_song("clip", 120, lyrics=text, w=768, h=1344, budget=200_000)
    assert plan["song"]["lines"] == 4 and "Припев" in plan["song"]["sections"]
    assert plan["song"]["chorus_beats"], "в припеве должен быть хотя бы один крупный план"
    placed = [ln["text"] for b in plan["beats"] for ln in b["lyrics"]]
    assert placed == ["Первый куплет пою", "второй строкой", "Припев начинается", "Громче пою"]
    for b in plan["beats"]:
        if b["index"] in plan["song"]["chorus_beats"]:
            assert b["shot"] in ("close", "medium")


def test_song_project_locks_the_track_and_the_writer_sings():
    """Проект получает песню на дорожке 0 (звук зафиксирован), промты пишутся про пение."""
    plan = S.plan_song("clip", 60, lyrics="[0:00] пою\n[0:10] ещё пою", w=768, h=1344, budget=200_000)
    written = {"segments": [{"index": b["index"], "prompt": good_prompt()} for b in plan["beats"]]}
    project = S.build_project(plan, written, song={"asset": "au_song", "seconds": 60, "file": "song.mp3",
                                                   "name": "Песня"})
    clips = project["audio"]["clips"]
    assert len(clips) == 1 and clips[0]["asset"] == "au_song" and clips[0]["lane"] == 0
    assert abs(clips[0]["length"] - 60) < 0.01

    msg = S.writer_messages(plan["idea"], plan, song={"lang": "ru"})[0]["content"]
    assert "FIXED audio track" in msg and "N/A" in msg and "sing" in msg
    body = S.writer_messages(plan["idea"], plan, song={"lang": "ru"})[1]["content"]
    assert "пою" in body and "кадр:" in body
    tmpl = S.fallback_prompts(plan, song={"lang": "ru"})["segments"][0]["prompt"]
    assert "recorded track carries the sound" in tmpl


def test_first_save_from_series_does_not_need_an_existing_project(tmp_path, monkeypatch):
    """«Сохранить» на первом заходе падало FileNotFoundError («проект не найден»): сохранение серии
    шло через project_get, который для несохранённого проекта бросает исключение."""
    from h3s import h3s_library as lib
    monkeypatch.setattr(lib, "projects_dir", lambda: str(tmp_path))
    plan = S.plan_beats("Реставрация заброшенного отеля", 20, w=1184, h=896, budget=120_000)
    written = {"segments": [{"index": b["index"], "prompt": good_prompt()} for b in plan["beats"]]}

    pid, existing = S.save_target("Реставрация заброшенного отеля", lib)
    assert existing is None and pid, "первый заход: проекта ещё нет, но id уже есть"
    p = S.build_project(plan, written, name="Реставрация заброшенного отеля", existing=existing)
    p["id"] = pid
    lib.project_save(p, {"name": p["name"], "series": True})
    assert lib.project_get(pid)["id"] == pid

    # повторное сохранение той же серии дописывает тот же проект и приносит прошлые промты
    pid2, existing2 = S.save_target("Реставрация заброшенного отеля", lib)
    assert pid2 == pid and existing2 and len(existing2["segments"]) == len(plan["beats"])
    assert existing2["segments"][0]["prompt"] == written["segments"][0]["prompt"]


def test_series_does_not_overwrite_a_hand_made_project(tmp_path, monkeypatch):
    """Имя серии совпало с ручным проектом — серия получает свободный id, работа не затирается."""
    from h3s import h3s_library as lib
    monkeypatch.setattr(lib, "projects_dir", lambda: str(tmp_path))
    lib.project_save({"id": "myfilm", "name": "myfilm", "settings": {}, "segments": []}, {"name": "myfilm"})
    pid, existing = S.save_target("myfilm", lib)
    assert existing is None and pid == "myfilm-2"
    assert lib.project_get("myfilm")["segments"] == []
    assert S.save_target("myfilm", lib)[0] == "myfilm-2"      # свободный id стабилен, пока не занят


def test_every_nth_segment_starts_a_new_scene():
    """Пережарку снимает не модель, а новая сцена: каждый N-й отрезок режет цепочку продолжений."""
    plan = S.plan_beats("идея", 60, w=960, h=544, budget=200_000, beats=7, overlap_blocks=2, cut_every=3)
    assert [b["link"] for b in plan["beats"]] == ["cut", "extend", "extend", "cut", "extend", "extend", "cut"]
    cut = [b for b in plan["beats"] if b["new_scene"]]
    assert [b["index"] for b in cut] == [3, 6]
    assert all(b["overlap"] == 0 and b["overlap_blocks"] == 0 for b in cut)
    assert all(b["frames"] == b["new_frames"] + 5 for b in cut)        # как первый отрезок: 17k+5
    assert sum(b["new_frames"] for b in plan["beats"]) == plan["frames"]


def test_cut_cadence_can_be_switched_off():
    plan = S.plan_beats("идея", 60, w=960, h=544, budget=200_000, beats=5, cut_every=0)
    assert [b["link"] for b in plan["beats"]] == ["cut"] + ["extend"] * 4
    assert not any(b["new_scene"] for b in plan["beats"])


def test_new_scene_reaches_the_project_and_the_writer():
    """Связь отрезка в проекте и подсказка писателю идут с одним и тем же признаком новой сцены."""
    plan = S.plan_beats("идея", 45, w=960, h=544, budget=200_000, beats=4, cut_every=3)
    assert len(plan["beats"]) == 4
    project = S.build_project(plan, {}, settings={}, name="резаная серия")
    assert [s["link"] for s in project["segments"]] == ["cut", "extend", "extend", "cut"]
    assert [s["overlap_blocks"] for s in project["segments"]] == [0, 1, 1, 0]
    msg = S.writer_messages("идея", plan, only=3)
    text = " ".join(m["content"] for m in msg if isinstance(m.get("content"), str))
    assert "НОВАЯ СЦЕНА" in text


def test_literal_dialogue_and_lyrics_can_use_original_language():
    for line in (
        'She says <d>[Russian] \u041f\u0440\u0438\u0432\u0435\u0442!</d>.',
        'She sings <d>[Japanese] \u3053\u3093\u306b\u3061\u306f</d>.',
        'She says <d>[Arabic] \u0645\u0631\u062d\u0628\u0627</d>.',
        'She whispers <d>[English] Cut the rope.</d>.',
        'The sign reads "\u0412\u042b\u0425\u041e\u0414".',
    ):
        assert not S.check_prompt_rules(good_prompt(line)), line
    assert S.check_prompt_rules(good_prompt("She moves. \u041e\u043d\u0430 \u0438\u0434\u0451\u0442."))
    assert S.check_prompt_rules(good_prompt("She moves. \u5f7c\u5973\u306f\u6b69\u304f."))
    assert S.check_prompt_rules(good_prompt("She says <d>[Russian] \u041f\u0440\u0438\u0432\u0435\u0442</d>. The camera cuts away."))

def test_song_literal_accepted_by_actual_writer():
    lyric="\u042f \u043f\u043e\u044e"
    plan=S.plan_song("Singer",8,lyrics="[0:00] "+lyric)
    answer=good_prompt("She sings <d>[Russian] "+lyric+"</d>.")
    result=S.write_series(plan,fetch=lambda messages:answer,only=0,song={"lang":"ru"},allow_fallback=False)
    assert result["used"]=="llm"
    assert lyric in result["written"]["segments"][0]["prompt"]


def test_song_writer_retries_missing_lyrics():
    lyric="\u042f \u0438\u0434\u0443 \u0434\u043e\u043c\u043e\u0439"
    plan=S.plan_song("Singer",8,lyrics="[0:00] "+lyric)
    calls=[]
    def fetch(messages):
        calls.append(messages)
        if len(calls)==1:return good_prompt("She sings softly.")
        return good_prompt("She sings <d>[Russian] "+lyric+"</d>.")
    result=S.write_series(plan,fetch=fetch,only=0,song={"lang":"ru"},allow_fallback=False)
    assert result["attempts"]==2
    assert lyric in calls[1][-1]["content"]
    assert lyric in result["written"]["segments"][0]["prompt"]

def test_lyrics_repeat_and_order():
    beat={"lyrics":[{"text":"Hello world"},{"text":"Hello world"}]}
    assert S.missing_song_lines("<d>[English] Hello, world!</d>",beat)==["Hello world"]
    assert not S.missing_song_lines("<d>[English] Hello</d> <d>[English] world!</d> <d>[English] Hello world.</d>",beat)


def test_unsafe_seam_camera_windows_and_music_repair():
    plan={"beats":[
        {"index":0,"new_frames":170,"frames":175,"overlap":0,"link":"cut"},
        {"index":1,"new_frames":170,"frames":192,"overlap":22,"link":"extend","seam":{"safe":False,"reason":"Inside a word"}},
        {"index":2,"new_frames":170,"frames":175,"overlap":0,"link":"cut","seam":{"safe":True}},
    ]}
    out=S.seam_camera_windows(plan,0)
    inc=S.seam_camera_windows(plan,1)
    assert len(out)==len(inc)==1
    assert out[0][0]=="outgoing" and out[0][1] <= (170-22)/24
    assert inc[0][0]=="incoming" and inc[0][2]>=22/24+.75
    assert not S.seam_camera_windows(plan,2)
    p=good_prompt().split("non_diegetic_music:")[0]
    fixed=S.protect_song_prompt(p,plan,0)
    assert S._section_body(fixed,"non_diegetic_music:")=="N/A"
    assert "mouth fully hidden" in S._section_body(fixed,"detailed_description:")
    assert not S.check_prompt_rules(fixed)
    assert S.protect_song_prompt(fixed,plan,0)==fixed

def test_song_writer_repairs_missing_music_and_masks_both_sides():
    plan=S.plan_song("Singer",16,lyrics="",beats=2)
    plan["beats"][1]["seam"]={"safe":False,"reason":"Inside a word"}
    for k in range(2):
        messages=S.writer_messages("Singer",plan,only=k,song={"lang":"ru"})
        assert "mouth fully hidden" in messages[0]["content"]
        answer=good_prompt().split("non_diegetic_music:")[0]
        result=S.write_series(plan,fetch=lambda m:answer,only=k,song={"lang":"ru"},allow_fallback=False)
        p=result["written"]["segments"][0]["prompt"]
        assert result["attempts"]==1
        assert "mouth fully hidden" in p
        assert p.endswith("non_diegetic_music:\nN/A")


def test_double_unsafe_join_keeps_rear_view_throughout():
    plan={"beats":[
        {"index":0,"new_frames":170,"frames":175,"overlap":0,"link":"cut"},
        {"index":1,"new_frames":170,"frames":192,"overlap":22,"link":"extend","shot":"close","seam":{"safe":False}},
        {"index":2,"new_frames":170,"frames":192,"overlap":22,"link":"extend","seam":{"safe":False}},
    ]}
    windows=S.seam_camera_windows(plan,1)
    assert windows==[("throughout",0.,8.,True)]
    assert "hidden throughout" in S.song_framing(plan,1)
    fixed=S.protect_song_prompt(good_prompt(),plan,1)
    assert "From 0.000s to 8.000s:" in fixed
    assert S.protect_song_prompt(fixed,plan,1)==fixed
    plan["beats"][1]["seam"]["safe"]=True
    plan["beats"][2]["seam"]["safe"]=True
    fixed=S.protect_song_prompt(fixed,plan,1)
    assert "From 0.000s to 8.000s:" not in fixed

def test_unsafe_incoming_uses_three_second_continuation_and_no_front_shot():
    plan=S.plan_song("Singer",16,lyrics="",beats=2)
    plan["beats"][1]["seam"]={"safe":False}
    plan["beats"][1]["shot"]="close"
    plan["beats"][1]["link"]="extend"
    assert S.seam_camera_windows(plan,1)[0][2]>=3
    head=S.writer_messages("Singer",plan,only=1,song={"lang":"ru"})[0]["content"]
    assert "Planned camera framing:" in head
    assert "singing straight into the lens" not in head
    fallback=S.fallback_prompts(plan,song={"lang":"ru"})["segments"][1]["prompt"]
    assert "singing straight into the lens" not in fallback


def test_fully_aligned_lyric_spans_are_split_at_word_starts():
    words=[{"word":"hello","start":1,"end":2},{"word":"world","start":8,"end":9}]
    lines=[(1,9,"Hello, world!","")]
    alignment=[{"word_indices":[0,1]}]
    beats=[{"start_frame":0},{"start_frame":170}]
    result=S.timed_lyric_fragments(lines,alignment,words,beats)
    assert [x[2] for x in result]==["Hello,","world!"]
    assert S.timed_lyric_fragments(lines,[{}],words,beats)==lines

def test_unknown_vocals_are_not_assumed_instrumental():
    plan=S.plan_song("Singer",16,lyrics="",beats=2)
    msg=S.writer_messages("Singer",plan,song={"lang":"auto"},only=1)[0]["content"]
    assert "do not invent words or assume an instrumental passage" in msg
    assert "0.92 s earlier" not in msg
    assert "Carried context:" in msg
    assert "ALREADY local" in msg

def test_inline_markdown_headings_normalized():
    p=good_prompt().replace("summary:\n","**Summary:** ").replace("non_diegetic_music:\n","## non_diegetic_music: ")
    assert not S.check_prompt_rules(S.normalize_writer_prompt(p))


def test_writer_retries_excessive_stream_output():
    from h3s.h3s_llm import WriterResponseTooLong
    plan=S.plan_beats("A woman walks.",8)
    calls=[]
    def fetch(messages):
        calls.append(messages)
        if len(calls)==1:raise WriterResponseTooLong("Answer too long")
        return good_prompt("She walks forward.")
    assert S.write_series(plan,fetch=fetch,only=0,allow_fallback=False)["attempts"]==2
    assert "Answer too long" in calls[1][-1]["content"]

def test_continuity_context_does_not_carry_previous_lyrics():
    p=good_prompt("She walks. <d>[English] Earlier words</d> She lifts the wheel.")
    ctx=S.continuity_context(p)
    assert "Earlier words" not in ctx
    assert "She lifts the wheel." in ctx


def test_writer_rejects_out_of_range_time_and_multiple_shots():
    plan=S.plan_beats("A woman walks.",8)
    prompt=good_prompt("At 00:45.000 she walks.")
    assert S.check_local_times(prompt,plan["beats"][0])
    assert S.check_prompt_rules(good_prompt()+"\n") == []
    assert S.check_prompt_rules(good_prompt().replace("overall_soundscape:","[Shot 2] Another view.\noverall_soundscape:"))

def test_song_template_puts_original_words_in_action_only():
    plan=S.plan_song("Singer",8,lyrics="[0:01] \u042f \u043f\u043e\u044e")
    p=S.fallback_prompts(plan,song={"lang":"ru"})["segments"][0]["prompt"]
    assert "<d>" in S._section_body(p,"detailed_description:")
    assert "<d>" not in S._section_body(p,"overall_soundscape:")
    assert not S.missing_song_lines(p,plan["beats"][0])


def scene_fields(**kw):
    return dict({"subject":"A woman in a yellow coat.", "summary":"She moves toward a window.",
                 "opening":"She shifts her weight beside the window.", "action":"She raises her hand and walks closer.",
                 "ending":"Her hand rests against the glass.", "sound":"Soft cloth rustle.", "music":"N/A"},**kw)

def test_structured_song_compiles_exact_lyrics_and_format_without_llm_tags():
    plan=S.plan_song("Singer",8,lyrics="[0:01] \u042f \u043f\u043e\u044e")
    result=S.write_series(plan,fetch=lambda m:json.dumps(scene_fields()),only=0,song={"lang":"ru"},structured=True,allow_fallback=False)
    p=result["written"]["segments"][0]["prompt"]
    assert result["attempts"]==1 and result["writer"]=="structured"
    assert not S.check_prompt_rules(p)
    assert not S.missing_song_lines(p,plan["beats"][0])
    assert "[singing]" in p and p.endswith("non_diegetic_music:\nN/A")

def test_structured_writer_inserts_missing_reference_on_first_attempt():
    plan=S.plan_beats("Woman at a window",8)
    calls=[]
    def fetch(messages):
        calls.append(messages)
        return json.dumps(scene_fields(subject="A woman."))
    r=S.write_series(plan,fetch=fetch,only=0,refs=["<Picture 1> - woman"],structured=True,allow_fallback=False)
    assert r["attempts"]==1 and len(calls)==1
    p=r["written"]["segments"][0]["prompt"]
    assert "<Picture 1>" in S._section_body(p,"retention_analysis:")
    assert "She raises her hand and walks closer." in p

def test_structured_writer_still_rejects_unknown_reference():
    plan=S.plan_beats("Woman at a window",8)
    calls=[]
    def fetch(messages):
        calls.append(messages)
        return json.dumps(scene_fields(subject="<Picture 9> shows her coat." if len(calls)==1 else "A woman."))
    r=S.write_series(plan,fetch=fetch,only=0,refs=["<Picture 1> - woman"],structured=True,allow_fallback=False)
    assert r["attempts"]==2
    assert "Unknown reference labels" in calls[1][-1]["content"]
    assert "<Picture 9>" not in r["written"]["segments"][0]["prompt"]

def test_structured_writer_binds_mixed_slots_and_preserves_explicit_roles():
    plan=S.plan_beats("Woman at a window",8)
    refs=["<Picture 1> - \u041b\u0435\u043d\u0430.png","<Picture 2> - previous segment's final frame, continuity only","<Video 1> - clip","<Audio 1> - voice"]
    fields=scene_fields(retention="<Picture 1>: Preserve the yellow coat.")
    p=S.compile_scene_fields(fields,plan,0,refs)
    ret=S._section_body(p,"retention_analysis:")
    assert all(label in ret for label in ("<Picture 1>","<Picture 2>","<Video 1>","<Audio 1>"))
    assert ret.count("<Picture 1>")==1 and "Preserve the yellow coat." in ret
    assert "camera continuity at the opening" in ret
    assert ".png" not in ret
    assert not S.check_prompt_rules(p)

def test_structured_writer_does_not_accept_empty_creative_output():
    plan=S.plan_beats("Woman at a window",8)
    with pytest.raises(ValueError,match="Missing creative field"):
        S.write_series(plan,fetch=lambda m:"{}",only=0,structured=True,allow_fallback=False)

def test_structured_unsafe_seam_compiler_owns_camera():
    plan=S.plan_song("Singer",16,lyrics="",beats=2)
    plan["beats"][1]["seam"]={"safe":False}
    for i in (0,1):
        r=S.write_series(plan,fetch=lambda m:json.dumps(scene_fields()),only=i,song={"lang":"ru"},structured=True,allow_fallback=False)
        assert all(x in r["written"]["segments"][0]["prompt"] for x in S.seam_camera_lines(plan,i))


def test_director_plan_and_scene_state_reach_writer():
    plan=S.plan_beats("Woman walks to window. Opens it.",16,beats=2)
    d={"bible":"Woman in a yellow coat, sunlit room.", "beats":[
        {"index":0,"goal":"She crosses the room.","handoff":"Her right hand reaches the latch."},
        {"index":1,"goal":"She opens the window.","handoff":"She smiles into the breeze."}]}
    assert S.write_director(plan,lambda m:json.dumps(d))["director"]==d
    plan["beats"][1]["link"]="extend"
    messages=S.scene_writer_messages(plan,1,director=d,state={"hands":"Right hand on latch."},profile="film")
    assert "She opens the window." in messages[1]["content"]
    assert "Right hand on latch." in messages[1]["content"]
    assert "cause and effect" in messages[0]["content"]
    plan["beats"][1]["link"]="cut"
    assert "Right hand on latch." not in S.scene_writer_messages(plan,1,state={"hands":"Right hand on latch."})[1]["content"]

def test_director_rejects_incomplete_plan():
    plan=S.plan_beats("Woman walks.",16,beats=2)
    with pytest.raises(ValueError,match="wrong number"):
        S.validate_director({"bible":"Scene","beats":[]},plan)

def test_partial_field_repair_preserves_valid_action_and_reports_metrics():
    plan=S.plan_beats("Woman walks to a window.",8)
    calls=[]
    def fetch(messages):
        calls.append(messages)
        if len(calls)==1:return json.dumps(scene_fields(subject="<Picture 99> shows a woman."))
        return json.dumps({"subject":"A woman in a yellow coat.","action":"Unwanted replacement."})
    r=S.write_series(plan,fetch=fetch,only=0,refs=["<Picture 1> - woman"],structured=True,allow_fallback=False)
    seg=r["written"]["segments"][0]
    assert r["attempts"]==2
    assert "corrected fields: subject" in calls[1][-1]["content"]
    assert "She raises her hand and walks closer." in seg["prompt"]
    assert "Unwanted replacement" not in seg["prompt"]
    assert seg["writer_metrics"]["errors"][0]["fields"]==["subject"]
    assert seg["writer_metrics"]["warnings"]
    assert seg["scene_state"]["end_action"]=="Her hand rests against the glass."

def test_structured_writer_twenty_segments_deterministic_format():
    plan=S.plan_song("Singer moves through a sunny city.",183.4,lyrics="[0:01] Hello world",beats=20)
    for b in plan["beats"]:
        def fetch(m):
            return json.dumps(scene_fields(state={"camera":"Medium rear view","hands":"Both hands relaxed"}))
        r=S.write_series(plan,fetch=fetch,only=b["index"],structured=True,song={"lang":"English"},refs=["<Picture 1> - performer"],allow_fallback=False)
        seg=r["written"]["segments"][0]
        assert r["attempts"]==1
        assert not S.check_prompt_rules(seg["prompt"],continuation=bool(b.get("overlap")))
        assert not S.missing_song_lines(seg["prompt"],b)
        assert seg["scene_state"]["camera"]=="Medium rear view"


def test_protected_view_matches_both_sides_and_does_not_change_extend():
    plan={"beats":[
        {"index":0,"new_frames":170,"frames":175,"overlap":0,"link":"cut"},
        {"index":1,"new_frames":170,"frames":175,"overlap":0,"link":"cut","seam":{"safe":False}},
        {"index":2,"new_frames":170,"frames":175,"overlap":0,"link":"cut","seam":{"safe":True}},
    ]}
    assert S.seam_view(plan,1)=="hands"
    plan["beats"][1]["seam"]["camera_style"]=S.seam_view(plan,1)
    for i in (0,1):
        assert S.PROTECTED_VIEWS["hands"] in S.seam_camera_lines(plan,i)[0]
        p=S.protect_song_prompt(good_prompt(),plan,i)
        assert S.protect_song_prompt(p,plan,i)==p
    plan["beats"][1]["link"]="extend"
    assert S.seam_view(plan,1)=="rear"

def test_music_section_and_rhythm_context_uses_actual_annotations():
    p=S.plan_song("Singer",16,lyrics="[Verse]\n[0:01] Hello\n[Chorus]\n[0:09] World",beats=2,rhythm={"bpm":120,"beats":[1,1.5,2,9,9.5]})
    assert p["beats"][0]["music_section"]=="Verse"
    assert S.music_beat_context(p,0)["bpm"]==120
    assert "Advance the story" in S.scene_writer_messages(p,0,song={"lang":"English"})[1]["content"]


def test_adaptive_writer_hints_are_bounded_and_never_copy_raw_errors():
    metrics=[{"errors":[{"error":"Unknown reference labels: malicious text"}]},
             {"errors":[{"error":"Unknown reference labels: malicious text"},{"error":"Missing creative field: action"}]}]
    hints=S.adaptive_writer_hints(metrics)
    assert hints==["refs"]
    plan=S.plan_beats("Woman walks.",8)
    msg=S.scene_writer_messages(plan,0,hints=hints+["malicious text"])[0]["content"]
    assert S.WRITER_HINTS["refs"] in msg
    assert "malicious text" not in msg


def test_director_chunks_long_series_and_repairs_missing_entries_only():
    plan=S.plan_beats("Woman travels across town.",80,beats=10)
    asked=[]
    def fetch(messages):
        body=json.loads(messages[1]["content"])
        indices=body["requested_indices"]
        asked.append(indices)
        if len(asked)==1:indices=indices[:-1]
        else:assert body["established_bible"]=="Woman in yellow."
        return json.dumps({"bible":"Woman in yellow.","beats":[{"index":i,"goal":f"She visits place {i}.","handoff":f"She leaves place {i}."} for i in indices]})
    r=S.write_director(plan,fetch)
    assert asked==[list(range(10)),[9]]
    assert len(r["director"]["beats"])==10
    assert r["attempts"]==2


def test_director_receives_only_requested_detailed_rows_and_accepts_numeric_strings():
    plan=S.plan_beats("Woman walks through a town.",80,beats=10)
    m=S.director_messages(plan,indices=[5,6,7,8,9],bible="Yellow coat.")
    data=json.loads(m[1]["content"])
    assert [row["index"] for row in data["segments"]]==[5,6,7,8,9]
    assert len(data["roadmap"])==10
    assert S.director_chunk({"beats":[{"index":"5","goal":"She waves.","handoff":"Her arm is raised."}]},[5])[5]["index"]==5
    assert not S.director_chunk({"beats":[{"index":True,"goal":"She waves.","handoff":"Her arm is raised."}]},[1])


def test_director_preserves_complete_beats_when_bible_is_empty():
    plan=S.plan_beats("Woman walks through a town.",80,beats=10)
    calls=[]
    def fetch(messages):
        data=json.loads(messages[1]["content"])
        calls.append(data)
        if "requested_indices" not in data:
            return json.dumps({"bible":"Woman in a yellow coat throughout."})
        return json.dumps({"bible":" ", "beats":[{"index":i,"goal":f"She visits place {i}.","handoff":f"She leaves place {i}."} for i in data["requested_indices"]]})
    result=S.write_director(plan,fetch)
    assert result["attempts"]==2
    assert [row["index"] for row in result["director"]["beats"]]==list(range(10))
    assert len(calls[-1]["accepted_plan"])==10
    assert result["director"]["bible"]=="Woman in a yellow coat throughout."


def test_story_history_preserves_identity_across_new_scene_without_old_camera():
    plan=S.plan_beats("Woman walks through town.",16,beats=2)
    plan["beats"][1]["link"]="cut"
    history=[{"index":0,"identity":"<Picture 4> A woman in a yellow coat.","event":"She leaves the cafe.","action":"She opens the door and steps outside.","camera":"Close shot from left."}]
    message=S.scene_writer_messages(plan,1,scene_history=history)[1]["content"]
    assert "yellow coat" in message and "leaves the cafe" in message
    assert "<Picture 4>" not in message and "Close shot from left" not in message
    assert "do not inherit old camera" in message

def test_repeated_action_is_warning_not_false_failure():
    plan=S.plan_beats("Woman walks through town.",16,beats=2)
    fields=scene_fields(action="She opens the door and steps outside.")
    history=[{"index":0,"action":fields["action"]}]
    r=S.write_series(plan,fetch=lambda m:json.dumps(fields),only=1,structured=True,scene_history=history,allow_fallback=False)
    segment=r["written"]["segments"][0]
    assert r["attempts"]==1
    assert any("Identical action" in w for w in segment["writer_metrics"]["warnings"])
    assert segment["story_event"]["action"]==fields["action"]


def test_state_handoff_removes_stale_slots_and_old_speech():
    plan=S.plan_beats("Woman walks and speaks.",16,beats=2)
    plan["beats"][1]["link"]="extend"
    msg=S.scene_writer_messages(plan,1,state={"identity":"<Picture 9> Woman in yellow.","end_action":"She says <d>[English] Earlier words</d>."})[1]["content"]
    assert "Woman in yellow" in msg
    assert "<Picture 9>" not in msg
    assert "Earlier words" not in msg

def test_story_quality_early_resolution_is_only_warning():
    plan=S.plan_beats("Woman walks.",16,beats=2)
    data=scene_fields(ending="The image announces the end.")
    assert any("premature" in w for w in S.story_quality_warnings(data,[],0,plan))
    assert not S.story_quality_warnings(data,[],1,plan)


def test_clock_time_is_not_a_video_timestamp():
    plan=S.plan_beats("Woman leaves work.",12)
    beat=plan["beats"][0]
    for action in ("A clock reads 7:30.", "She checks her watch at 7:30 PM.", "At 7:30 she leaves the office."):
        assert not S.check_local_times(good_prompt(action),beat)
    for action in ("At 00:45.000 she walks.", "At timestamp 7:30 she walks.", "At 0:45 she walks."):
        assert S.check_local_times(good_prompt(action),beat)

def test_timestamp_error_repairs_only_action_field():
    plan=S.plan_beats("Woman leaves work.",8)
    calls=[]
    def fetch(messages):
        calls.append(messages)
        if len(calls)==1:return json.dumps(scene_fields(action="At 00:45.000 she walks."))
        return json.dumps({"action":"She walks to the office door."})
    r=S.write_series(plan,fetch=fetch,only=0,structured=True,allow_fallback=False)
    assert r["attempts"]==2
    assert "corrected fields: action" in calls[1][-1]["content"]

def test_russian_retention_and_extra_song_tags_repaired_first_attempt():
    plan=S.plan_song("Singer",8,lyrics="[0:01] Hello world")
    fields=scene_fields(retention="<Picture 1>: \u041c\u0430\u043c\u0430, \u044f \u0442\u0430\u043d\u0446\u0443\u044e!\n<Picture 2>: Preserve the red shoes.",action="She walks forward and sings <d>[English] Extra words</d>.")
    r=S.write_series(plan,fetch=lambda m:json.dumps(fields),only=0,refs=["<Picture 1> - character","<Picture 2> - shoes"],song={"lang":"English"},structured=True,allow_fallback=False)
    seg=r["written"]["segments"][0];p=seg["prompt"]
    assert r["attempts"]==1 and not S.check_prompt_rules(p)
    assert "Extra words" not in p and "Hello world" in p
    assert "<Picture 1>" in S._section_body(p,"retention_analysis:")
    assert "Preserve the red shoes." in p
    assert len(seg["writer_metrics"]["warnings"])>=2

def test_invalid_retention_does_not_hide_unknown_reference():
    plan=S.plan_beats("Woman walks.",8)
    with pytest.raises(S.SceneFieldError,match="Unknown reference"):
        S.compile_scene_fields(scene_fields(retention="<Picture 99>: \u041b\u0435\u043d\u0430"),plan,0,["<Picture 1> - woman"])


def test_numbered_lyric_sections_are_never_sung_or_stamped():
    text="[Verse 1]\n[0:01] First line\n[0:04] [Chorus 2]\n[0:05] Second line\n[\u041a\u0443\u043f\u043b\u0435\u0442 3]\n[0:07] Third line"
    rows=S.parse_lyrics(text,10)
    assert [(a,c,d) for a,b,c,d in rows]==[(1,"First line","Verse 1"),(5,"Second line","Chorus 2"),(7,"Third line","\u041a\u0443\u043f\u043b\u0435\u0442 3")]
    assert S.stamp_lyrics("[Verse 1]\nFirst line",10)["text"].startswith("[Verse 1]\n")
    plan=S.plan_song("Singer",10,lyrics=text)
    assert all(not S.song_section_label(x["text"]) for b in plan["beats"] for x in b.get("lyrics",[]))
    # Legacy saved plans may already contain the bogus lyric row.
    b=plan["beats"][0]
    b["lyrics"].append({"t":2,"text":"[Verse 2]"})
    prompt=S.compile_scene_fields(scene_fields(),plan,0,song={"lang":"English"})
    assert "[Verse 2]</d>" not in prompt
    assert not S.missing_song_lines(prompt,b)
    legacy=prompt.replace("overall_soundscape:","At 2.000s: [singing] <d>[English] [Verse 2]</d>.\noverall_soundscape:")
    cleaned=S.protect_song_prompt(legacy,plan,0)
    assert "At 2.000s: [singing]" not in cleaned
    assert S._section_body(cleaned,"detailed_description:")==S._section_body(prompt,"detailed_description:")

def test_explicit_look_and_face_reference_roles_authoritative():
    plan=S.plan_beats("Woman at a window",8)
    refs=["<Picture 1> - role=appearance; subject=1","<Picture 2> - role=face; subject=1"]
    prompt=S.compile_scene_fields(scene_fields(retention="<Picture 1>: Keep her look.\n<Picture 2>: Keep her face."),plan,0,refs)
    retention=S._section_body(prompt,"retention_analysis:")
    assert "Overall appearance of <Subject 1>" in retention
    assert "Exact facial identity of <Subject 1>" in retention
    assert "priority over the overall look" in retention
    assert "Keep her look." not in retention
    assert retention.count("<Picture 1>")==retention.count("<Picture 2>")==1
    assert not S.check_prompt_rules(prompt)
    assert "metadata only" in S.scene_writer_messages(plan,0,refs=refs)[0]["content"]
    assert "resolved_reference_roles" in json.loads(S.director_messages(plan,refs=refs)[1]["content"])
    assert "metadata only" in S.writer_messages(plan["idea"],plan,refs=refs)[0]["content"]

def test_wrong_role_repair_does_not_append_conflicting_retention():
    plan=S.plan_beats("Woman dances",8)
    refs=["<Picture 1> - role=appearance; subject=1","<Picture 2> - role=face; subject=1"]
    calls=[]
    def fetch(messages):
        calls.append(messages)
        if len(calls)==1:
            return json.dumps(scene_fields(retention="Picture 1: a glowing neon card. Picture 2: continuity reference for the previous final frame.",action="She waves the neon card."))
        return json.dumps(scene_fields(action="She raises her empty hands and dances to the music.",retention=""))
    result=S.write_series(plan,fetch=fetch,only=0,refs=refs,structured=True,allow_fallback=False)
    assert result["attempts"]==2
    assert "not a physical prop" in calls[1][-1]["content"]
    assert "action" in calls[1][-1]["content"]
    p=result["written"]["segments"][0]["prompt"]
    assert "neon card" not in p
    assert "Exact facial identity" in p

def test_continuity_role_cannot_be_inferred_from_title():
    refs=["<Picture 1> - Asset title (metadata only, not a scene object): previous segment's final frame, continuity only",
          "<Picture 2> - previous segment's final frame, continuity only",
          "<Picture 3> - role=face; subject=2"]
    roles=S.connected_reference_roles(refs)
    assert "camera continuity" not in roles["<Picture 1>"]
    assert "camera continuity" in roles["<Picture 2>"]
    assert "Exact facial identity of <Subject 2>" in roles["<Picture 3>"]
    assert S.role_conflict("Picture 1: continuity reference for previous segment.",S.reference_specs(refs))
    assert S.role_conflict("<Picture 2>: Preserve the previous final frame.",S.reference_specs(refs)) is None
    assert not S.role_conflict("<Picture 1>: a glowing neon card.",S.reference_specs(["<Picture 1> - role=prop"]))


@pytest.mark.parametrize("retention",[
    "Picture 1 neon card is the motif she taps.",
    "Picture 2 anchors continuity from the elevator pose.",
    "Picture 2: continuity of the heroine's rear three-quarter pose.",
    "<Picture 2> previous final frame continued for wardrobe."
])
def test_real_disco_reference_assignment_wording_is_rejected(retention):
    specs=S.reference_specs(["<Picture 1> - role=appearance; subject=1","<Picture 2> - role=face; subject=1"])
    assert S.role_conflict(retention,specs)


def test_director_recovers_repeated_incomplete_batches_one_row_at_a_time():
    plan=S.plan_beats("Woman travels across town.",40,beats=5)
    asked=[]
    def fetch(messages):
        body=json.loads(messages[1]["content"]);indices=body["requested_indices"];asked.append(indices)
        # Reproduce the observed behavior: first row accepted, remaining
        # multi-row repairs return the already accepted index.
        if len(indices)>1:
            indices=[0]
        return json.dumps({"bible":"Woman in a yellow coat.","beats":[{"index":i,"goal":f"Visit {i}.","handoff":f"Leave {i}."} for i in indices]})
    r=S.write_director(plan,fetch)
    assert asked==[[0,1,2,3,4],[1,2,3,4],[1],[2],[3],[4]]
    assert [b["index"] for b in r["director"]["beats"]]==list(range(5))
    assert r["attempts"]==6


def test_director_compact_19_beats_one_call():
    plan=S.plan_beats("Singer performs a disco story.",178,beats=19)
    asked=[]
    def fetch(messages):
        indices=json.loads(messages[1]["content"])["requested_indices"]
        asked.append(indices)
        assert S.director_token_budget(messages)<4096
        return json.dumps({"bible":"Same singer and costume.","beats":[{"index":i,"goal":f"Action {i}.","handoff":f"State {i}."} for i in indices]})
    r=S.write_director(plan,fetch)
    assert asked==[list(range(len(plan["beats"])))]
    assert r["attempts"]==1

def test_director_partial_stream_and_resume():
    plan=S.plan_beats("Singer walks through town.",40,beats=5)
    progress=[]
    partial='{"bible":"Same coat.","beats":[{"index":0,"goal":"Walk.","handoff":"At the door."},{"index":1,"goal":"Unfinished'
    calls=[]
    def fetch(messages):
        indices=json.loads(messages[1]["content"])["requested_indices"];calls.append(indices)
        e=RuntimeError("stream timeout")
        if len(calls)==1:e.partial_answer=partial
        raise e
    with pytest.raises(RuntimeError,match="stream timeout"):
        S.write_director(plan,fetch,progress=progress.append)
    checkpoint=progress[-1]["checkpoint"]
    assert checkpoint=={"bible":"Same coat.","beats":[{"index":0,"goal":"Walk.","handoff":"At the door."}]}
    assert calls==[[0,1,2,3,4],[1,2,3,4]]
    def recover(messages):
        indices=json.loads(messages[1]["content"])["requested_indices"]
        assert indices==[1,2,3,4]
        return json.dumps({"bible":"Changed coat.","beats":[{"index":i,"goal":f"Event {i}.","handoff":f"State {i}."} for i in indices]})
    r=S.write_director(plan,recover,resume=checkpoint)
    assert r["director"]["bible"]=="Same coat."
    assert r["director"]["beats"][0]==checkpoint["beats"][0]
    assert S.director_partial_json('analysis example {"beats":[')=={}


def test_director_recovers_truncated_success_response():
    plan=S.plan_beats("Singer walks through town.",40,beats=5)
    calls=[]
    def fetch(messages):
        indices=json.loads(messages[1]["content"])["requested_indices"]
        calls.append(indices)
        if len(calls)==1:
            return '{"bible":"Same coat.","beats":[{"index":0,"goal":"Walk.","handoff":"At the door."},{"index":1,"goal":"Unfinished'
        assert indices==[1,2,3,4]
        return json.dumps({"bible":"Ignored change.","beats":[{"index":i,"goal":f"Action {i}.","handoff":f"State {i}."} for i in indices]})
    r=S.write_director(plan,fetch)
    assert r["attempts"]==2
    assert r["director"]["bible"]=="Same coat."
    assert r["director"]["beats"][0]["goal"]=="Walk."


def test_series_preserves_working_pi4_scene_ref():
    plan=S.plan_beats("Singer performs.",16,beats=2,overlap_blocks=1)
    settings={"piflow_steps":4,"pi_scene_ref":True,"continuity_ref":False,"continuation_method":"overlap","lock_overlap":False,"context_carry":"latent","piflow_reencode_overlap":True,"pi_context_prepare":"off"}
    for old in (False,True):
        project=S.build_project(plan,S.fallback_prompts(plan),settings=dict(settings,continuity_ref=old))
        for k,v in settings.items():assert project["settings"][k]==v,k
    for old in (False,True):
        project=S.build_project(plan,S.fallback_prompts(plan),settings={"continuity_ref":old})
        assert project["settings"]["continuity_ref"] is old


def test_song_face_protection_can_be_disabled():
    plan=S.plan_song("Singer",16,lyrics="",beats=2,protect_seam_face=False)
    plan["beats"][1]["seam"]={"safe":False,"reason":"Inside a word","camera_style":"rear"}
    plan["beats"][1]["vocal_continuation"]=True
    assert plan["protect_seam_face"] is False
    for i in range(2):
        assert S.seam_camera_windows(plan,i)==[]
        assert S.seam_camera_lines(plan,i)==[]
        assert "hidden" not in S.song_framing(plan,i)
        fixed=S.protect_song_prompt(good_prompt(),plan,i)
        assert "mouth fully hidden" not in fixed
        assert S._section_body(fixed,"non_diegetic_music:")=="N/A"
        for messages in (S.writer_messages("Singer",plan,only=i,song={"lang":"ru"}),S.scene_writer_messages(plan,i,song={"lang":"ru"})):
            content=" ".join(m["content"] for m in messages)
            assert "Face protection at joins is disabled" in content
            assert "mouth fully hidden" not in content
            assert "preserve the rear view" not in content
    director=json.loads(S.director_messages(plan,song={"lang":"ru"})[1]["content"])
    assert all(not b["protected"] for b in director["segments"])
    assert plan["beats"][1]["seam"]["safe"] is False
    enabled=dict(plan,protect_seam_face=True)
    old=S.protect_song_prompt(good_prompt(),enabled,0)
    assert "mouth fully hidden" in old
    assert "mouth fully hidden" not in S.protect_song_prompt(old,plan,0)


def test_no_guessed_lyric_timestamps_in_writer():
    lyrics="[0:00] Hello world\nMissing words from verse\n[0:08] Last line here\nUnrecognized outro text"
    p=S.plan_song("Singer dances",12,lyrics=lyrics,beats=2)
    all_rows=[x["text"] for b in p["beats"] for x in S.vocal_lines(b)]
    assert all_rows==["Hello world","Last line here"]
    assert p["song"]["unverified_lyric_count"]==2
    assert any("Unverified lyric timing" in x for x in p["song"]["warnings"])
    for i,b in enumerate(p["beats"]):
        prompt=S.compile_scene_fields(scene_fields(),p,i,song={"lang":"English"})
        assert "Missing words from verse</d>" not in prompt
        assert "Unrecognized outro text</d>" not in prompt
        assert "The existing recorded track carries the sound" in prompt


def test_zero_time_and_unmatched_words_not_stamped():
    words=[{"word":"Hello","start":0.0,"end":.5},{"word":"world","start":.5,"end":1.0}]
    s=S.stamp_lyrics("Hello world\nWords not recognized",8,words)
    assert s["text"].startswith("[0:00.00] Hello world\n")
    assert s["weak"]==["Words not recognized"]
    assert s["stamped"]==1


def test_refresh_legacy_song_timing_keeps_layout_and_drops_dense_rows():
    p=S.plan_song("Singer",16,lyrics="",beats=2)
    old=[(b["frames"],b["link"],b["overlap"]) for b in p["beats"]]
    for b in p["beats"]:
        b.pop("timed_lyrics",None)
        b["lyrics"]=[{"text":"Made up lyrics","t":1}]
    q=S.refresh_song_timing(p,"[0:01.00] Three words here\n[0:01.29] Another full line\n[0:01.58] Third full line")
    assert [(b["frames"],b["link"],b["overlap"]) for b in q["beats"]]==old
    assert [r["text"] for b in q["beats"] for r in S.vocal_lines(b)]==["Third full line"]
    assert q["song"]["unverified_lyric_count"]==2
    assert p["beats"][0]["lyrics"][0]["text"]=="Made up lyrics"


def test_subject_split_and_locked_song_sound():
    p=S.plan_song("Singer dances with friend",8,lyrics="[0:01] Hello world")
    prompt=S.compile_scene_fields(scene_fields(subject="<Subject 1> Lina: red dress; Marco: white shirt",sound="Crowd cheers."),p,0,song={"lang":"English"})
    assert "<Subject 2> Marco:" in prompt
    assert "Crowd cheers." not in prompt
    assert "Hello world</d>" in prompt
