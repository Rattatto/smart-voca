#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 암기 예문 빈칸: 예문에서 단어 자리를 찾아 따라 쓰기 2회분을 만든다 (VOCA-FR-012, ADR-031)
# 파일 위치: server/domain/example_blank.py
# DB 를 모른다. 라우트가 카드의 단어·예문을 넘기면 빈칸 위치(앞·정답·뒤)를 돌려준다.
# 빈칸 위치를 JS 가 아니라 여기서 정하는 이유: 규칙을 단위 테스트로 확인하기 위해서다.

import re
from dataclasses import dataclass

TYPING_ROUNDS = 2   # 같은 카드에서 따라 쓰는 횟수
WORD_PATTERN = re.compile(r"[A-Za-z]+")


@dataclass(frozen=True)
class ExampleBlank:
    before: str          # 빈칸 앞 글
    answer: str          # 빈칸에 쓸 글자. 예문 속 모양 그대로 (예: happened)
    after: str           # 빈칸 뒤 글
    translation: str | None = None


def inflected_forms(word: str) -> list[str]:
    """규칙 변화형 후보. 원형은 넣지 않는다 (원형은 먼저 따로 찾는다)."""
    base = word.lower()
    forms = [base + "s", base + "es", base + "ed", base + "d", base + "ing"]
    if base.endswith("e"):
        forms.append(base[:-1] + "ing")                          # make → making
    if base.endswith("y") and len(base) > 1:
        forms += [base[:-1] + "ies", base[:-1] + "ied"]          # worry → worries, worried
    if len(base) >= 3 and base[-1] not in "aeiouwxy" and base[-2] in "aeiou" and base[-3] not in "aeiou":
        forms += [base + base[-1] + "ed", base + base[-1] + "ing"]   # stop → stopped, run → running
    return forms


def blank_example(word: str, sentence: str | None, translation: str | None = None) -> ExampleBlank | None:
    """예문에서 단어 자리를 비운다. 원형을 먼저, 없으면 규칙 변화형을 찾는다. 못 찾으면 None."""
    word = (word or "").strip()
    sentence = (sentence or "").strip()
    if not word or not sentence:
        return None
    if " " in word:
        # 두 단어 이상(구동사 등)은 예문에 그대로 있을 때만
        match = re.search(rf"(?<![A-Za-z]){re.escape(word)}(?![A-Za-z])", sentence, re.IGNORECASE)
    else:
        tokens = list(WORD_PATTERN.finditer(sentence))
        match = next((t for t in tokens if t.group().lower() == word.lower()), None)
        if match is None:
            forms = set(inflected_forms(word))
            match = next((t for t in tokens if t.group().lower() in forms), None)
    if match is None:
        return None
    return ExampleBlank(sentence[:match.start()], match.group(), sentence[match.end():], translation or None)


def typing_rounds(word: str, examples: list[tuple[str | None, str | None]]) -> list[ExampleBlank]:
    """따라 쓰기 2회분. 예문(영어, 한국어) 목록에서 빈칸을 만들 수 있는 것만 쓴다.
    1개면 같은 예문을 두 번, 2개 이상이면 앞의 두 개. 하나도 없으면 빈 목록 (단어만 따라 쓰기)."""
    blanks = [b for b in (blank_example(word, en, ko) for en, ko in examples) if b is not None]
    if not blanks:
        return []
    return [blanks[i % len(blanks)] for i in range(TYPING_ROUNDS)]
