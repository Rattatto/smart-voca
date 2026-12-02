#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 일차 암기 카드 구성: 새 단어 + 전날 단어 일부 + 자주 틀린 단어 (VOCA-FR-011, 013)
# 파일 위치: server/domain/study_plan.py
# 규칙 상세: ai-agent/claude/update/261202_아키텍처설계서.md §5.1, ADR-025 (일차 = 진도)
# DB 를 모른다. 라우트가 저장소에서 읽은 후보 목록을 넘기면 카드 순서를 정해 돌려준다.

import random
from dataclasses import dataclass

from domain.settings_rules import review_count

KIND_NEW = "new"
KIND_PREVIOUS = "previous"   # 전날(직전 일차)에 처음 외운 단어
KIND_WRONG = "wrong"         # 시험에서 자주 틀린 단어


@dataclass(frozen=True)
class WordCard:
    word_id: int
    word: str
    meaning: str
    pos: str | None = None
    example_en: str | None = None
    example_ko: str | None = None


@dataclass(frozen=True)
class StudyCard:
    card: WordCard
    kind: str

    @property
    def is_review(self) -> bool:
        return self.kind != KIND_NEW


@dataclass(frozen=True)
class DayPlan:
    day_no: int
    cards: list[StudyCard]

    @property
    def new_count(self) -> int:
        return sum(1 for item in self.cards if item.kind == KIND_NEW)

    @property
    def review_count(self) -> int:
        return len(self.cards) - self.new_count


def build_day_plan(
    day_no: int,
    new_words: list[WordCard],
    previous_words: list[WordCard],
    wrong_words: list[WordCard],
    daily_count: int,
    review_ratio: int,
    rng: random.Random,
) -> DayPlan:
    """그날 카드 목록. 새 단어가 먼저, 복습(전날 → 오답) 이 뒤에 온다.

    - new_words: 아직 외우지 않은 단어, 앞에서부터 daily_count 개만 쓴다
    - previous_words: 직전 일차에 처음 외운 단어 (무작위로 뽑는다)
    - wrong_words: 자주 틀린 순으로 정렬된 단어 (위에서부터 쓴다)
    - 복습 칸 = 반올림(daily_count × review_ratio%). 절반(올림)은 전날, 나머지는 오답.
      한쪽이 모자라면 다른 쪽으로 채운다. 이미 들어간 단어는 다시 넣지 않는다.
    """
    chosen_new = new_words[:daily_count]
    used_ids = {card.word_id for card in chosen_new}

    slots = review_count(daily_count, review_ratio)
    previous_pool = [card for card in previous_words if card.word_id not in used_ids]
    previous_pool = rng.sample(previous_pool, len(previous_pool))   # 섞은 사본

    previous_target = (slots + 1) // 2
    picked_previous = _take(previous_pool, previous_target, used_ids)
    picked_wrong = _take(wrong_words, slots - len(picked_previous), used_ids)
    # 오답이 모자라 남은 칸은 전날 단어로 더 채운다
    picked_previous += _take(previous_pool, slots - len(picked_previous) - len(picked_wrong), used_ids)

    cards = (
        [StudyCard(card, KIND_NEW) for card in chosen_new]
        + [StudyCard(card, KIND_PREVIOUS) for card in picked_previous]
        + [StudyCard(card, KIND_WRONG) for card in picked_wrong]
    )
    return DayPlan(day_no=day_no, cards=cards)


def _take(pool: list[WordCard], count: int, used_ids: set[int]) -> list[WordCard]:
    """pool 앞에서부터 아직 안 쓴 단어를 count 개 고르고 used_ids 에 표시한다."""
    picked: list[WordCard] = []
    for card in pool:
        if len(picked) >= count:
            break
        if card.word_id not in used_ids:
            picked.append(card)
            used_ids.add(card.word_id)
    return picked


def plan_seed(user_id: int, day_no: int) -> str:
    """같은 계정·같은 일차는 새로고침해도 같은 복습 단어가 나오도록 무작위 씨앗을 고정한다."""
    return f"study-{user_id}-{day_no}"
