import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.api.staff_learning import content_hash, public_course
from app.domain.learning_content import applies_to_store, load_package, validate_figure


MANIFEST = Path(__file__).resolve().parents[1] / "content/staff-learning/foot-landmarks-20261201-manifest.json"


def test_foot_course_is_scoped_and_makes_illustrations_available_before_grading():
    _, (course,), approved = load_package(MANIFEST)
    assert approved and course["storeIds"] == [1, 2]
    assert all(applies_to_store(course, store_id) for store_id in (1, 2))
    assert not applies_to_store(course, 3)
    public = public_course(SimpleNamespace(content=course, content_sha256=content_hash(course)))
    assert len(public["questions"]) == 6
    assert all(set(question) == {"id", "prompt", "choices", "figure"} for question in public["questions"])
    assert set(q["figure"]["asset"] for q in public["questions"]) == {s["figure"]["asset"] for s in public["sections"]}
    assert all(question["figure"]["alt"] for question in public["questions"])
    directory = MANIFEST.parents[3] / "admin-react/src/technician/learning/figures"
    for asset, expected in course["sourceEvidence"]["illustrations_sha256"].items():
        assert hashlib.sha256((directory / f"{asset}.svg").read_bytes()).hexdigest() == expected
    assert all(0 <= q["answer"] < len(q["choices"]) and q["explanation"] for q in course["questions"])


@pytest.mark.parametrize("bad", [
    {"asset": "https://example.test/image.svg", "alt": "External image"},
    {"asset": "sole-landmarks-v1", "alt": " "},
    {"asset": "sole-landmarks-v1", "alt": "Anatomy figure", "answer": 0},
    None,
])
def test_figure_requires_a_known_asset_and_no_other_fields(bad):
    with pytest.raises(ValueError, match="invalid_learning_figure"):
        validate_figure({"figure": bad})


def test_existing_text_only_package_retains_its_question_shape():
    _, courses, _ = load_package(MANIFEST.with_name("production-manifest.json"))
    old = courses[0]
    public = public_course(SimpleNamespace(content=old, content_sha256=content_hash(old)))
    assert set(public["questions"][0]) == {"id", "prompt", "choices"}
