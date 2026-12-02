#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 오늘(한국 시각) 암기·시험을 했는지 조회. Betty 대사 고르기에 쓴다
# 파일 위치: server/repositories/daily_status.py
# 시각 열은 'YYYY-MM-DD HH:MM:SS' (clock.timestamp_kst) 라 앞 10글자가 날짜다.
# substr 대신 범위 비교를 써서 (user_id, ...) 인덱스 뒤 조건으로도 문자열 비교만 하게 한다.

import sqlite3
from dataclasses import dataclass

import clock


@dataclass(frozen=True)
class DailyStatus:
    studied_today: bool    # 오늘 일차 암기를 1번 이상 완료
    examined_today: bool   # 오늘 시험을 1회 이상 채점


def _day_range(day: str) -> tuple[str, str]:
    """'YYYY-MM-DD' 하루를 [그날 00:00:00, 다음 날 00:00:00) 문자열 범위로. ' ' 다음 글자 '~' 로 상한을 잡는다."""
    return f"{day} 00:00:00", f"{day}~"


def load_daily_status(connection: sqlite3.Connection, user_id: int, day: str | None = None) -> DailyStatus:
    """day 를 주지 않으면 오늘(한국 시각). 테스트는 day 를 넘겨 날짜를 고정한다."""
    start, end = _day_range(day or clock.today_kst())
    studied = connection.execute(
        "SELECT 1 FROM study_records WHERE user_id = ? AND studied_at >= ? AND studied_at < ? LIMIT 1",
        (user_id, start, end),
    ).fetchone()
    examined = connection.execute(
        "SELECT 1 FROM exam_answers WHERE user_id = ? AND answered_at >= ? AND answered_at < ? LIMIT 1",
        (user_id, start, end),
    ).fetchone()
    return DailyStatus(studied_today=studied is not None, examined_today=examined is not None)
