#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 한국 시각(UTC+9) 날짜·시각 문자열 (ADR-026)
# 파일 위치: server/clock.py
# 컨테이너 시계는 UTC 라 SQLite 의 datetime('now', 'localtime') 이 9시간 늦다.
# 한국은 서머타임이 없으므로 시간대 자료 없이 +9 고정으로 계산하고, 저장할 시각은 이 모듈에서만 만든다.

from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9), "KST")


def now_kst() -> datetime:
    return datetime.now(KST)


def timestamp_kst() -> str:
    """DB 에 넣는 시각 문자열 'YYYY-MM-DD HH:MM:SS' (기존 열과 같은 형식)."""
    return now_kst().strftime("%Y-%m-%d %H:%M:%S")


def today_kst() -> str:
    """'YYYY-MM-DD'. 통계의 날짜 묶음과 같은 형식."""
    return now_kst().strftime("%Y-%m-%d")
