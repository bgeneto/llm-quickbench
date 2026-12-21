"""Shared helpers: items, answer extraction, fake-but-plausible vocab."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Callable

THINK_RE = re.compile(r"<think>.*?</think>", re.S | re.I)


@dataclass
class Result:
    score: float            # 0..1
    passed: bool            # strict pass
    detail: str = ""


@dataclass
class Item:
    id: str
    category: str
    messages: list
    check: Callable[["Response"], Result]
    expected: Any = None
    extra: dict = field(default_factory=dict)   # tools, response_format, ...
    max_tokens: int | None = None


@dataclass
class Response:
    content: str
    reasoning: str
    tool_calls: list
    finish_reason: str | None

    @property
    def text(self) -> str:
        """Visible answer with any inline <think> blocks removed."""
        t = THINK_RE.sub("", self.content or "")
        if "</think>" in t:                  # unterminated opening tag
            t = t.split("</think>")[-1]
        return t.strip()


ANSWER_RE = re.compile(r"(?:ANSWER|RESPOSTA)\s*[:：]\s*(.+)", re.I)


def final_answer(text: str) -> str | None:
    """Value after the LAST 'ANSWER:' marker, stripped of markdown noise."""
    m = ANSWER_RE.findall(text or "")
    if not m:
        return None
    a = m[-1].strip()
    a = re.sub(r"^[\*`_\s]+|[\*`_\s\.]+$", "", a)
    return a.strip()


def parse_number(s: str | None):
    if s is None:
        return None
    s = s.replace("\u2212", "-")
    m = re.search(r"-?\d[\d,\.]*(?:\s*/\s*\d+)?(?:[eE][-+]?\d+)?", s)
    if not m:
        return None
    tok = m.group(0).replace(" ", "")
    if "/" in tok:
        try:
            return Fraction(tok.replace(",", ""))
        except (ValueError, ZeroDivisionError):
            return None
    # 1,234.5 / 1.234,5 / 1234,5
    if "," in tok and "." in tok:
        tok = tok.replace(",", "") if tok.rfind(".") > tok.rfind(",") else tok.replace(".", "").replace(",", ".")
    elif "," in tok:
        parts = tok.split(",")
        tok = tok.replace(",", "") if len(parts[-1]) == 3 and len(parts) > 1 else tok.replace(",", ".")
    try:
        return float(tok)
    except ValueError:
        return None


def fmt_num(v):
    """Display a parsed number without a spurious trailing '.0' (35.0 -> 35)."""
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e15:
        return int(v)
    return v


def extract_json(text: str):
    """First JSON object/array in the text (fenced or bare)."""
    t = text or ""
    for m in re.finditer(r"```(?:json)?\s*(.*?)```", t, re.S):
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    dec = json.JSONDecoder()
    for i, ch in enumerate(t):
        if ch in "{[":
            try:
                return dec.raw_decode(t[i:])[0]
            except json.JSONDecodeError:
                continue
    return None


def norm(s) -> str:
    return re.sub(r"\s+", " ", str(s)).strip().lower()


# Invented names/words so nothing is answerable from memory.
SYL = ["ka", "lo", "mi", "ren", "do", "va", "su", "tir", "bel", "no", "ra", "zu", "fen", "pa", "qui", "mo", "tal", "ve", "xo", "lin"]


def fake_word(rng, n=None):
    n = n or rng.randint(2, 3)
    return "".join(rng.choice(SYL) for _ in range(n))


def fake_name(rng):
    return fake_word(rng).capitalize()


FIRST = ["Ana", "Bruno", "Carla", "Diego", "Elisa", "Fabio", "Gisele", "Heitor", "Iara", "Joao", "Kauã", "Luana",
         "Marcos", "Nadia", "Otavio", "Paula", "Renan", "Sofia", "Tomas", "Vera"]
