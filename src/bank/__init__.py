"""Curated question bank, packaged with the code so it works when everything else fails."""
import json
import random
from pathlib import Path

QUESTIONS = json.loads((Path(__file__).parent / "questions.json").read_text(encoding="utf-8"))
BY_ID = {q["id"]: q for q in QUESTIONS}


def pick(role: str, level: str, exclude, rng=random) -> dict:
    """First question is behavioral, the rest technical for the role and level."""
    exclude = set(exclude)
    kind = "technical" if any(BY_ID[q]["type"] == "behavioral" for q in exclude if q in BY_ID) else "behavioral"
    pool = [q for q in QUESTIONS if q["type"] == kind and q["id"] not in exclude]
    if kind == "technical":
        same_role = [q for q in pool if q["role"] == role]
        pool = [q for q in same_role if q["level"] == level] or same_role or pool
    return rng.choice(pool)
