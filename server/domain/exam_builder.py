#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 시험 출제: 단어별 가중치, 가중 무작위 뽑기, 문항(방향·형식·보기) 만들기 (VOCA-FR-021~024)
# 파일 위치: server/domain/exam_builder.py
# 규칙 상세: ai-agent/claude/update/261202_아키텍처설계서.md §5.2 3~4단계, AD-11 (계수는 제안값)
# DB 를 모른다. 무작위는 인자로 받은 random.Random 만 쓴다 (테스트에서 씨앗 고정)

import random
from dataclasses import dataclass
from datetime import date

from domain.grading import (
    DIRECTIONS, FORMAT_CHOICE, FORMAT_SHORT, FORMATS, correct_answer, normalize_answer, prompt_text,
)
from domain.study_plan import WordCard

MIX = "mix"
CHOICE_OPTION_COUNT = 4     # 정답 1 + 오답 보기 3

# 가중치 계수 (AD-11 제안값). 안 본 단어 +3, 오래된 단어 최대 +3, 자주 틀린 단어 최대 +10
UNSEEN_BONUS = 3
STALE_DAYS_CAP = 30
STALE_DIVISOR = 10
WRONG_BONUS = 2
WRONG_COUNT_CAP = 5


@dataclass(frozen=True)
class WordStats:
    """한 계정의 단어별 시험 기록. last_exam_date 는 'YYYY-MM-DD' (한국 날짜), 본 적 없으면 None."""
    exam_count: int = 0
    wrong_count: int = 0
    last_exam_date: str | None = None


@dataclass(frozen=True)
class ExamCandidate:
    card: WordCard
    stats: WordStats


@dataclass(frozen=True)
class Question:
    number: int              # 화면 번호 (1부터)
    word_id: int
    direction: str           # en_ko / ko_en
    question_format: str     # short / choice
    prompt: str              # 보여 줄 글 (영단어 또는 뜻)
    options: tuple[str, ...] = ()   # 4지선다 보기. 단답형이면 비어 있다


def word_weight(stats: WordStats, today: date) -> float:
    """출제 가중치 = 1 + 3×(본 적 없음) + min(지난 날, 30)/10 + 2×min(오답 수, 5).

    본 적 없는 단어는 "지난 날" 이 없으므로 그 항은 0 이다 (대신 +3).
    """
    weight = 1.0
    if stats.exam_count == 0 or stats.last_exam_date is None:
        weight += UNSEEN_BONUS
    else:
        days = max((today - date.fromisoformat(stats.last_exam_date)).days, 0)
        weight += min(days, STALE_DAYS_CAP) / STALE_DIVISOR
    weight += WRONG_BONUS * min(stats.wrong_count, WRONG_COUNT_CAP)
    return weight


def pick_exam_words(
    candidates: list[ExamCandidate], count: int, today: date, rng: random.Random,
) -> list[ExamCandidate]:
    """가중치에 비례해 중복 없이 count 개를 뽑는다. 후보가 적으면 모두 (순서는 섞인다).

    한 개 뽑을 때마다 남은 후보의 가중치 합 안에서 무작위 지점을 골라 그 자리의 단어를 꺼낸다.
    """
    pool = [(candidate, word_weight(candidate.stats, today)) for candidate in candidates]
    picked: list[ExamCandidate] = []
    while pool and len(picked) < count:
        point = rng.uniform(0, sum(weight for _candidate, weight in pool))
        index = _index_at(pool, point)
        picked.append(pool.pop(index)[0])
    return picked


def _index_at(pool: list[tuple[ExamCandidate, float]], point: float) -> int:
    running = 0.0
    for index, (_candidate, weight) in enumerate(pool):
        running += weight
        if point < running:
            return index
    return len(pool) - 1   # 부동소수 오차로 끝에 닿은 경우


def build_questions(
    words: list[WordCard], answer_pool: list[WordCard], direction: str, question_format: str, rng: random.Random,
) -> list[Question]:
    """뽑힌 단어마다 문항을 만든다.

    - direction / question_format 이 mix 면 문항마다 무작위로 정한다
    - 4지선다 오답 보기는 answer_pool(다른 단어)에서 정답과 글자가 다른 것 3개를 무작위로 고른다.
      서로 다른 보기 3개를 못 만들면(단어가 4개 미만 등) 그 문항은 단답형으로 바꾼다
    """
    questions: list[Question] = []
    for number, card in enumerate(words, start=1):
        this_direction = rng.choice(DIRECTIONS) if direction == MIX else direction
        this_format = rng.choice(FORMATS) if question_format == MIX else question_format
        options: tuple[str, ...] = ()
        if this_format == FORMAT_CHOICE:
            options = _choice_options(card, answer_pool, this_direction, rng)
            if not options:
                this_format = FORMAT_SHORT
        questions.append(Question(
            number=number, word_id=card.word_id, direction=this_direction, question_format=this_format,
            prompt=prompt_text(this_direction, card.word, card.meaning), options=options,
        ))
    return questions


def _choice_options(card: WordCard, answer_pool: list[WordCard], direction: str, rng: random.Random) -> tuple[str, ...]:
    """정답 + 오답 3개를 섞은 보기. 같은 글자의 보기가 두 번 나오지 않게 한다. 모자라면 빈 튜플."""
    answer = correct_answer(direction, card.word, card.meaning)
    seen = {normalize_answer(answer)}
    distractors: list[str] = []
    for other in rng.sample(answer_pool, len(answer_pool)):
        if len(distractors) == CHOICE_OPTION_COUNT - 1:
            break
        if other.word_id == card.word_id:
            continue
        text = correct_answer(direction, other.word, other.meaning)
        key = normalize_answer(text)
        if key and key not in seen:
            seen.add(key)
            distractors.append(text)
    if len(distractors) < CHOICE_OPTION_COUNT - 1:
        return ()
    options = [answer, *distractors]
    rng.shuffle(options)
    return tuple(options)


def resolve_option(value: str | None, allowed: tuple[str, ...], default: str) -> str:
    """주소로 받은 방향·형식 값 검사. 보기에 없으면 기본값 (설계서 §5.2 2단계: 범위 밖이면 기본값)."""
    return value if value in allowed else default


def resolve_count(value: int | None, minimum: int, maximum: int, default: int) -> int:
    """문제 수 검사. 숫자가 아니거나 범위 밖이면 기본값."""
    if value is None or not minimum <= value <= maximum:
        return default
    return value


# 라우트가 쓰는 허용값 (mix 포함)
DIRECTION_OPTIONS = (*DIRECTIONS, MIX)
FORMAT_OPTIONS = (*FORMATS, MIX)
