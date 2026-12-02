#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 시험 채점 규칙: 답 정규화, 뜻 조각, 정답 판정 (VOCA-FR-025)
# 파일 위치: server/domain/grading.py
# 규칙 상세: ai-agent/claude/update/261202_아키텍처설계서.md §5.2 6단계
# DB 를 모른다. 라우트가 채점 때 DB 에서 다시 읽은 단어(철자, 뜻)를 넘긴다 (ADR-024: 정답은 폼으로 오가지 않는다)

import re
from dataclasses import dataclass

DIRECTION_EN_KO = "en_ko"   # 영단어를 보고 뜻을 답한다
DIRECTION_KO_EN = "ko_en"   # 뜻을 보고 영단어를 답한다
FORMAT_SHORT = "short"      # 단답형 (직접 입력)
FORMAT_CHOICE = "choice"    # 4지선다

DIRECTIONS = (DIRECTION_EN_KO, DIRECTION_KO_EN)
FORMATS = (FORMAT_SHORT, FORMAT_CHOICE)

_MEANING_SEPARATORS = re.compile(r"[;,]")


@dataclass(frozen=True)
class GradedAnswer:
    """채점을 마친 한 문항. exam_answers 한 행이 된다 (VOCA-FR-026)."""
    word_id: int
    direction: str
    question_format: str
    user_answer: str
    correct_answer: str
    is_correct: bool


def grade(direction: str, question_format: str, user_answer: str, word_id: int, word: str, meaning: str) -> GradedAnswer:
    """is_correct() 결과와 그때의 정답을 묶는다. 단어가 나중에 고쳐져도 결과 화면은 시험 볼 때의 정답을 보여 준다."""
    return GradedAnswer(
        word_id=word_id, direction=direction, question_format=question_format,
        user_answer=user_answer.strip(), correct_answer=correct_answer(direction, word, meaning),
        is_correct=is_correct(direction, question_format, user_answer, word, meaning),
    )


def normalize_answer(text: str) -> str:
    """비교용 문자열: 앞뒤 공백을 지우고, 안쪽 공백은 한 칸으로, 대소문자는 무시한다."""
    return " ".join(text.split()).casefold()


def _compact(text: str) -> str:
    """한국어 뜻 비교용: 공백을 모두 없앤다 ("가져 가다" == "가져가다")."""
    return "".join(text.split()).casefold()


def meaning_parts(meaning: str) -> list[str]:
    """뜻을 ; 와 , 로 나눈 조각. "얻다, 받다" → ["얻다", "받다"]. 빈 조각은 버린다."""
    return [part.strip() for part in _MEANING_SEPARATORS.split(meaning) if part.strip()]


def prompt_text(direction: str, word: str, meaning: str) -> str:
    """문제로 보여 줄 글: 영→한이면 영단어, 한→영이면 뜻."""
    return word if direction == DIRECTION_EN_KO else meaning


def correct_answer(direction: str, word: str, meaning: str) -> str:
    """정답 문자열: 영→한이면 뜻 전체, 한→영이면 영단어. 4지선다 보기와 결과 화면에 쓴다."""
    return meaning if direction == DIRECTION_EN_KO else word


def is_correct(direction: str, question_format: str, user_answer: str, word: str, meaning: str) -> bool:
    """한 문항 채점. 빈 답은 오답.

    - 4지선다: 고른 보기가 정답 문자열과 같으면 정답 (보기는 정답 문자열 그대로라 정규화만 한다)
    - 단답 한→영: 철자가 같으면 정답 (공백·대소문자 무시)
    - 단답 영→한: 뜻 조각 중 하나와 같으면 정답 (공백 무시). 뜻 전체를 그대로 써도 정답
    """
    if not user_answer.strip():
        return False
    expected = correct_answer(direction, word, meaning)
    if question_format == FORMAT_CHOICE:
        return normalize_answer(user_answer) == normalize_answer(expected)
    if direction == DIRECTION_KO_EN:
        return normalize_answer(user_answer) == normalize_answer(word)
    answer = _compact(user_answer)
    return answer == _compact(meaning) or any(answer == _compact(part) for part in meaning_parts(meaning))
