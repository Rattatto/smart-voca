#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 말하는 캐릭터 Betty: 오늘 진행 상황과 시험 점수로 표정·대사를 고른다. Flask·sqlite3 에 의존하지 않는다 (ADR-023)
# 파일 위치: server/domain/betty.py
# 상세: ai-agent/claude/261202_캐릭터/261202_Betty캐릭터설정서.md §8

from dataclasses import dataclass

from domain.progress import percent

MOOD_DEFAULT = "default"   # 손 흔들기: 아직 할 일이 남음
MOOD_HAPPY = "happy"       # 눈웃음: 암기 완료, 시험 잘 봄
MOOD_CHEER = "cheer"       # 파이팅: 시험 점수가 낮음
MOOD_DONE = "done"         # 커피 한 잔: 오늘 일정(암기 + 시험) 끝
MOODS = (MOOD_DEFAULT, MOOD_HAPPY, MOOD_CHEER, MOOD_DONE)

HAPPY_PERCENT = 80   # 시험 정답률이 이 이상이면 happy, 미만이면 cheer


@dataclass(frozen=True)
class BettyLine:
    mood: str      # MOODS 중 하나. 이미지 파일 이름(betty_<mood>.webp)과 같다
    message: str   # 말풍선 문구


def is_day_done(studied_today: bool, examined_today: bool) -> bool:
    """오늘 일정 완료 = 오늘 암기를 1일차 이상 끝냈고, 오늘 시험을 1회 이상 채점했다 (사용자 결정 261202)."""
    return studied_today and examined_today


def daily_line(studied_today: bool, examined_today: bool) -> BettyLine:
    """화면 한켠의 기본 대사. 오늘 무엇을 했는지만 보고 고른다."""
    if is_day_done(studied_today, examined_today):
        return BettyLine(MOOD_DONE, "오늘 일정 끝! 커피 한잔하면서 쉬어요.")
    if studied_today:
        return BettyLine(MOOD_DEFAULT, "암기 끝! 이제 시험으로 확인해 볼 차례예요.")
    if examined_today:
        return BettyLine(MOOD_DEFAULT, "시험은 봤네요. 오늘 암기도 해 볼까요?")
    return BettyLine(MOOD_DEFAULT, "오늘 단어, 같이 외워 볼까요?")


def exam_result_line(correct: int, total: int, studied_today: bool) -> BettyLine:
    """시험 결과 화면의 대사. 점수에 먼저 반응하고, 이 시험으로 오늘 일정이 끝났으면 done 으로 마무리한다.

    결과 화면은 시험을 채점한 직후이므로 examined_today 는 항상 참이다.
    """
    score = percent(correct, total)
    if is_day_done(studied_today, examined_today=True):
        if score >= HAPPY_PERCENT:
            return BettyLine(MOOD_DONE, f"{score}점! 오늘 일정 끝, 커피 한잔해요.")
        return BettyLine(MOOD_DONE, "오늘 일정은 끝! 틀린 단어는 다음 암기에 다시 나와요.")
    if score >= HAPPY_PERCENT:
        return BettyLine(MOOD_HAPPY, f"{score}점! 완벽해요. 오늘 암기도 해 볼까요?")
    return BettyLine(MOOD_CHEER, "괜찮아요, 틀린 단어는 다음 암기에 다시 나와요!")
