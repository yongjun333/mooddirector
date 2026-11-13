import pytest

from app.feedback import BANNED
from app.rules_feedback import rule_feedback
from app.selection import ShotScore


def shot(**kw):
    base = dict(index=0, sharp=0.8, eyes=1.0, ear=0.28, framing=1.0, exposure=0.9, face_found=True, face_ratio=0.2)
    base.update(kw)
    return ShotScore(**base)


def test_shape_and_rules():
    fb = rule_feedback(shot(), "출근룩", day=3)
    assert len(fb.good) == 2 and fb.fix and fb.next_shot and fb.headline
    text = " ".join([fb.headline, *fb.good, fb.fix, fb.next_shot])
    assert not any(b in text for b in BANNED)
    assert not any(ch.isdigit() for ch in text)            # never a number or score in front of the user
    assert "출근룩" in fb.headline


@pytest.mark.parametrize("kw,word", [
    (dict(problems=["too_far"]), "가까이"), (dict(problems=["too_close"]), "뒤로"),
    (dict(problems=["headroom"]), "여백"), (dict(problems=["dark"], exposure=0.2), "창문"),
    (dict(problems=["blown"]), "그늘"), (dict(ear=0.17, eyes=0.6), "눈"), (dict(sharp=0.3), "흔들"),
])
def test_fix_names_the_measured_problem(kw, word):
    assert word in rule_feedback(shot(**kw)).fix


def test_weak_shot_still_gets_two_true_praises():
    fb = rule_feedback(shot(sharp=0.3, eyes=None, ear=None, framing=0.5, exposure=0.3, face_ratio=None, problems=["dark"]))
    assert len(fb.good) == 2 and all(fb.good)


def test_next_shot_follows_the_shot_type_and_rotates_by_day():
    assert "클로즈업" in rule_feedback(shot(), shot_type="full").next_shot
    assert "상반신" in rule_feedback(shot(face_ratio=0.5)).next_shot
    assert rule_feedback(shot(), day=0).next_shot != rule_feedback(shot(), day=1).next_shot


def test_no_goal_headline():
    assert rule_feedback(shot()).headline.startswith("오늘은")


def test_feedback_uses_structured_output_not_forced_tool_choice():
    from types import SimpleNamespace as N
    from app import feedback
    seen = {}

    class C:
        class messages:
            @staticmethod
            def create(**kw):
                seen.update(kw)
                return N(content=[N(type="text", text="no tool here")])
    try:
        feedback.get_feedback(__import__("io").BytesIO().getvalue() or _tiny(), client=C, retries=0)
    except RuntimeError:
        pass
    assert "tool_choice" not in seen and seen["output_config"]["format"]["type"] == "json_schema"


def _tiny():
    import io
    from PIL import Image
    b = io.BytesIO(); Image.new("RGB", (32, 32), (120, 120, 120)).save(b, "JPEG"); return b.getvalue()
