#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 학습 진척 통계 집계 쿼리 (VOCA-FR-031~034, 043)
# 파일 위치: server/repositories/stats.py
# 모든 값은 DB 이력(study_records, exam_answers)에서 그때그때 계산한다 (VOCA-FR-034). 따로 저장한 합계는 없다.
# 모든 조회는 로그인한 계정(user_id)으로 거른다 (ADR-028)

import sqlite3

RECENT_EXAM_LIMIT = 10    # 회차별 정답률: 최근 10회 (설계서 §5.3)
RECENT_DAY_LIMIT = 14     # 날짜별 정답률: 시험 본 날 최근 14일
WRONG_WORD_LIMIT = 10     # 자주 틀리는 단어 상위 10개


def exam_totals(connection: sqlite3.Connection, user_id: int) -> sqlite3.Row:
    """전체 시험 요약: 회차 수, 문항 수, 맞힌 수."""
    return connection.execute(
        "SELECT COUNT(DISTINCT exam_no) AS exams, COUNT(*) AS total, COALESCE(SUM(is_correct), 0) AS correct "
        "FROM exam_answers WHERE user_id = ?",
        (user_id,),
    ).fetchone()


def accuracy_by_exam(connection: sqlite3.Connection, user_id: int, limit: int = RECENT_EXAM_LIMIT) -> list[sqlite3.Row]:
    """회차별 맞힌 수 / 문항 수. 최근 limit 회를 오래된 회차부터 (막대가 왼쪽→오른쪽 시간순이 되게)."""
    return connection.execute(
        "SELECT * FROM ("
        "  SELECT exam_no, COUNT(*) AS total, SUM(is_correct) AS correct, MAX(answered_at) AS taken_at"
        "  FROM exam_answers WHERE user_id = ? GROUP BY exam_no ORDER BY exam_no DESC LIMIT ?"
        ") ORDER BY exam_no",
        (user_id, limit),
    ).fetchall()


def accuracy_by_date(connection: sqlite3.Connection, user_id: int, limit: int = RECENT_DAY_LIMIT) -> list[sqlite3.Row]:
    """날짜별 맞힌 수 / 문항 수와 그날 본 회차 수. 시험 본 날 최근 limit 일을 오래된 날부터.

    answered_at 은 한국 시각 'YYYY-MM-DD HH:MM:SS' 문자열이라 앞 10자리가 한국 날짜다 (ADR-026).
    """
    return connection.execute(
        "SELECT * FROM ("
        "  SELECT substr(answered_at, 1, 10) AS exam_date, COUNT(*) AS total, SUM(is_correct) AS correct,"
        "         COUNT(DISTINCT exam_no) AS exams"
        "  FROM exam_answers WHERE user_id = ? GROUP BY exam_date ORDER BY exam_date DESC LIMIT ?"
        ") ORDER BY exam_date",
        (user_id, limit),
    ).fetchall()


def most_wrong_words(connection: sqlite3.Connection, user_id: int, limit: int = WRONG_WORD_LIMIT) -> list[sqlite3.Row]:
    """한 번 이상 틀린 단어 상위 limit 개: 오답 수 많은 순 → 최근에 틀린 순.

    정답률을 함께 보이려고 그 단어의 전체 출제 수도 센다. 지워진 단어는 JOIN 에서 빠진다.
    """
    return connection.execute(
        "SELECT w.id, w.word, w.meaning, st.exam_count, st.wrong_count, st.last_wrong "
        "FROM words w JOIN ("
        "  SELECT word_id, COUNT(*) AS exam_count, SUM(is_correct = 0) AS wrong_count,"
        "         MAX(CASE WHEN is_correct = 0 THEN answered_at END) AS last_wrong"
        "  FROM exam_answers WHERE user_id = ? GROUP BY word_id HAVING wrong_count > 0"
        ") st ON st.word_id = w.id "
        "ORDER BY st.wrong_count DESC, st.last_wrong DESC, w.id LIMIT ?",
        (user_id, limit),
    ).fetchall()
