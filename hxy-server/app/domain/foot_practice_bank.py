"""Targeted practice and a new illustrated test for one immutable course."""

import json
from pathlib import Path


PRACTICE_VERSION = "foot-figures-v1"
COURSE_SHA = "d1e485796989bf41d672bccf29a4a9da82bdec9f735c95049a7f8e4747c932ab"

_BANK_PATH = Path(__file__).resolve().parents[2] / "content/staff-learning/practice" / f"{PRACTICE_VERSION}.json"
_BANK = json.loads(_BANK_PATH.read_text(encoding="utf-8"))
_SKILLS = {skill["id"]: skill for skill in _BANK["skills"]}


def all_skill_ids() -> list[str]:
    return list(_SKILLS)


def _select_skills(skills):
    if not isinstance(skills, (list, tuple, set, frozenset)) or any(
        not isinstance(key, str) or key not in _SKILLS for key in skills
    ) or len(set(skills)) != len(skills):
        raise ValueError("invalid_foot_practice_skills")
    return [_SKILLS[key] for key in skills]


def _wrong_question_ids(questions, answers):
    if not isinstance(answers, dict) or set(answers) != {question["id"] for question in questions}:
        raise ValueError("invalid_foot_practice_answers")
    wrong = set()
    for question in questions:
        key = question["id"]
        choice = answers[key]
        if type(choice) is not int or not 0 <= choice < len(question["choices"]):
            raise ValueError("invalid_foot_practice_answers")
        if choice != question["answer"]:
            wrong.add(key)
    return wrong


def wrong_skills(course_questions, answers) -> list[str]:
    first_ids = {skill["first"] for skill in _SKILLS.values()}
    if len(course_questions) != len(first_ids) or {q["id"] for q in course_questions} != first_ids:
        raise ValueError("invalid_foot_first_questions")
    wrong = _wrong_question_ids(course_questions, answers)
    return [key for key, skill in _SKILLS.items() if skill["first"] in wrong]


def _public(question, fields):
    return {key: question[key] for key in fields} | {"choices": list(question["choices"])}


def drills_for(skills) -> list[dict]:
    return [_public(skill["drill"], ("id", "title", "instruction", "prompt")) for skill in _select_skills(skills)]


def grade_drills(skills, answers) -> tuple[int, int]:
    questions = [skill["drill"] for skill in _select_skills(skills)]
    wrong = _wrong_question_ids(questions, answers)
    return len(questions) - len(wrong), len(questions)


def retest_questions() -> list[dict]:
    questions = []
    for skill in _SKILLS.values():
        question = skill["retest"]
        questions.append(_public(question, ("id", "prompt", "asset")) | {"alt": _BANK["figures"][question["asset"]]})
    return questions


def grade_retest(answers) -> tuple[int, int, list[str]]:
    questions = [skill["retest"] for skill in _SKILLS.values()]
    wrong = _wrong_question_ids(questions, answers)
    missed_skills = [key for key, skill in _SKILLS.items() if skill["retest"]["id"] in wrong]
    return len(questions) - len(wrong), len(questions), missed_skills
