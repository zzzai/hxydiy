import json
from pathlib import Path
from xml.etree import ElementTree

import pytest

from app.api.staff_learning import content_hash
from app.domain import foot_practice_bank as bank


SERVER = Path(__file__).resolve().parents[1]
COURSE = json.loads((SERVER / "content/staff-learning/foot-landmarks-20261201-v1.json").read_text())[0]
ASSETS = SERVER.parent / "admin-react/public/technician/learning-figures"
DRILL_ANSWERS = {"fd1": 2, "fd2": 1, "fd3": 1, "fd4": 0, "fd5": 0, "fd6": 2}
RETEST_ANSWERS = {"fr1": 2, "fr2": 0, "fr3": 1, "fr4": 2, "fr5": 0, "fr6": 1}


def test_first_attempt_uses_the_frozen_course_and_maps_each_mistake_separately():
    assert bank.PRACTICE_VERSION == "foot-figures-v1"
    assert bank.COURSE_SHA == content_hash(COURSE)
    questions = COURSE["questions"]
    correct = {q["id"]: q["answer"] for q in questions}
    assert bank.wrong_skills(questions, correct) == []
    assert len(bank.all_skill_ids()) == len(questions) == 6
    for question, skill in zip(questions, bank.all_skill_ids(), strict=True):
        wrong = (question["answer"] + 1) % len(question["choices"])
        assert bank.wrong_skills(questions, correct | {question["id"]: wrong}) == [skill]


def test_only_assigned_drills_are_shown_and_graded():
    skills = bank.all_skill_ids()
    drills = bank.drills_for(skills)
    assert [q["id"] for q in drills] == list(DRILL_ANSWERS)
    assert all(set(q) == {"id", "title", "instruction", "prompt", "choices"} for q in drills)
    assert bank.grade_drills(skills, DRILL_ANSWERS) == (6, 6)
    assert bank.drills_for([]) == []
    assert bank.grade_drills([], {}) == (0, 0)
    assert [q["id"] for q in bank.drills_for(["f6", "f2"])] == ["fd6", "fd2"]
    assert bank.grade_drills(["f2", "f6"], {"fd2": 0, "fd6": 2}) == (1, 2)
    with pytest.raises(ValueError):
        bank.grade_drills(["f2", "f6"], DRILL_ANSWERS)
    for invalid in (["unknown"], ["f1", "f1"]):
        with pytest.raises(ValueError):
            bank.drills_for(invalid)


def test_retest_uses_new_local_figures_and_reports_each_missed_skill():
    questions = bank.retest_questions()
    assert [q["id"] for q in questions] == list(RETEST_ANSWERS)
    assert all(set(q) == {"id", "prompt", "asset", "alt", "choices"} for q in questions)
    original = {q["figure"]["asset"] for q in COURSE["questions"]}
    assets = {q["asset"] for q in questions}
    assert len(assets) == 4 and assets.isdisjoint(original)
    for question in questions:
        assert question["alt"].strip()
        svg = ElementTree.parse(ASSETS / (question["asset"] + ".svg")).getroot()
        assert svg.tag == "{http://www.w3.org/2000/svg}svg"
    assert bank.grade_retest(RETEST_ANSWERS) == (6, 6, [])
    for q, skill in zip(questions, bank.all_skill_ids(), strict=True):
        incorrect = (RETEST_ANSWERS[q["id"]] + 1) % len(q["choices"])
        assert bank.grade_retest(RETEST_ANSWERS | {q["id"]: incorrect}) == (5, 6, [skill])


@pytest.mark.parametrize("form", ["first", "drill", "retest"])
@pytest.mark.parametrize("error", ["missing", "extra", "below", "above", "bool", "float", "string", "null"])
def test_grading_requires_exact_ids_and_strict_zero_based_choice_indices(form, error):
    questions = COURSE["questions"]
    if form == "first":
        answers = {q["id"]: q["answer"] for q in questions}
        grade = lambda data: bank.wrong_skills(questions, data)
    elif form == "drill":
        answers = DRILL_ANSWERS.copy()
        grade = lambda data: bank.grade_drills(bank.all_skill_ids(), data)
    else:
        answers = RETEST_ANSWERS.copy()
        grade = bank.grade_retest
    key = next(iter(answers))
    if error == "missing":
        del answers[key]
    elif error == "extra":
        answers["unassigned"] = 0
    elif error == "null":
        answers = None
    else:
        answers[key] = {"below": -1, "above": 3, "bool": True, "float": 1.0, "string": "1"}[error]
    with pytest.raises(ValueError):
        grade(answers)


def test_public_choices_are_fresh_and_cannot_modify_the_bank():
    drill = bank.drills_for(["f1"])[0]
    original = list(drill["choices"])
    drill["choices"].clear()
    assert bank.drills_for(["f1"])[0]["choices"] == original
    question = bank.retest_questions()[0]
    original = list(question["choices"])
    question["choices"].clear()
    assert bank.retest_questions()[0]["choices"] == original
