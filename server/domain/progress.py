#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 통계 계산 규칙: 정답률(%) (VOCA-FR-031~033). Flask·sqlite3 에 의존하지 않는다 (ADR-023)
# 파일 위치: server/domain/progress.py


def percent(part: int, whole: int) -> int:
    """part / whole 을 0~100 정수 %로 (반올림). whole 이 0 이면 0.

    화면에서 막대 너비(style="width: N%")로도 그대로 쓰므로 정수로 돌려준다.
    round() 는 .5 를 짝수로 보내므로(은행가 반올림) 정수 계산으로 0.5 올림을 한다.
    """
    if whole <= 0:
        return 0
    return (part * 200 + whole) // (whole * 2)
