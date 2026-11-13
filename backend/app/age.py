"""Who may join: 만 19세 이상 at launch (decided 2026-11-14), lowered later with guardian consent.

Why 19: it is the age of majority under the Civil Code (contracts a minor signs alone can be cancelled), the line the
Youth Protection Act uses, and it keeps face analysis, payment and the "contract" framing simple at launch.

What is kept: only that the check passed, when and how ("self" = date of birth typed in, "pass" = phone identity
verification once it is wired). The date of birth itself is not stored. Nothing here is legal advice; the consent
text still needs a lawyer's review.
"""
from __future__ import annotations

import os
from datetime import date

MIN_AGE = int(os.environ.get("MOOD_MIN_AGE", "19"))
METHODS = ("self", "pass")


class TooYoung(ValueError):
    pass


def full_age(birth: date, today: date) -> int:
    """만 나이: years completed, counting the birthday itself."""
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def check(birth: date, today: date, min_age: int = MIN_AGE) -> int:
    if birth > today:
        raise ValueError("date of birth is in the future")
    if birth.year < today.year - 120:
        raise ValueError("date of birth is not plausible")
    age = full_age(birth, today)
    if age < min_age:
        raise TooYoung(f"must be at least {min_age}")
    return age
