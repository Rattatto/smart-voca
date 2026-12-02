#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 오늘의 TIP: 기능어 CSV 읽기와 날짜별 TIP 고르기 (ADR-030, 웹 web/src/domain/functionWords.ts 와 같은 규칙)
# 파일 위치: server/domain/function_words.py
# 파일을 열지 않는다 (글을 받아 나눈다). 파일 읽기는 라우트가 한다 (ADR-023)

from dataclasses import dataclass
from datetime import date

EPOCH = date(1970, 1, 1)


@dataclass(frozen=True)
class FunctionWordTip:
    word: str
    category: str
    tip_ko: str


def parse_tips(csv_text: str) -> list[FunctionWordTip]:
    """`word,category,tip_ko` 형식. 첫 줄은 헤더, 빈 줄은 건너뛴다.

    TIP 글에는 쉼표가 들어가지 않는다는 약속이지만, 웹과 같게 앞 쉼표 두 개로만 나눠 셋째 칸은 그대로 둔다.
    """
    tips: list[FunctionWordTip] = []
    for line in csv_text.splitlines()[1:]:
        if not line.strip():
            continue
        parts = line.split(",", 2)
        if len(parts) < 3:
            raise ValueError(f"기능어 CSV 형식 오류: {line}")
        word, category, tip_ko = (part.strip() for part in parts)
        tips.append(FunctionWordTip(word=word, category=category, tip_ko=tip_ko))
    return tips


def daily_tip(tips: list[FunctionWordTip], today: str) -> FunctionWordTip | None:
    """날짜('YYYY-MM-DD', 한국 날짜)마다 하나. 1970-01-01 부터 지난 날 수 % 개수 → 웹과 같은 날 같은 TIP."""
    if not tips:
        return None
    epoch_day = (date.fromisoformat(today) - EPOCH).days
    return tips[epoch_day % len(tips)]
