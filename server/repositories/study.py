#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 암기 후보 조회와 일차 완료 기록 (VOCA-FR-011, 013, 014, 043)
# 파일 위치: server/repositories/study.py
# 모든 조회는 로그인한 계정(user_id)으로 거른다. 단어는 공유, 이력은 계정별 (ADR-028)

import sqlite3

import clock
from domain.study_plan import WordCard

WORD_COLUMNS = "w.id, w.word, w.meaning, w.pos, w.example_en, w.example_ko"
WORD_ORDER = "w.freq_rank IS NULL, w.freq_rank, w.id"   # 빈도 순위 있는 것 먼저 → 순위 → 등록 순


def _to_card(row: sqlite3.Row) -> WordCard:
    return WordCard(
        word_id=row["id"], word=row["word"], meaning=row["meaning"],
        pos=row["pos"], example_en=row["example_en"], example_ko=row["example_ko"],
    )


def unstudied_words(connection: sqlite3.Connection, user_id: int, limit: int) -> list[WordCard]:
    """이 계정이 아직 한 번도 외우지 않은 단어, 앞에서부터 limit 개 (새 단어 후보)."""
    rows = connection.execute(
        f"SELECT {WORD_COLUMNS} FROM words w "
        "WHERE NOT EXISTS (SELECT 1 FROM study_records s WHERE s.user_id = ? AND s.word_id = w.id) "
        f"ORDER BY {WORD_ORDER} LIMIT ?",
        (user_id, limit),
    )
    return [_to_card(row) for row in rows]


def words_first_studied_on(connection: sqlite3.Connection, user_id: int, day_no: int) -> list[WordCard]:
    """day_no 일차에 처음 외운 단어 (전날 단어). 복습으로 다시 본 단어는 처음 일차로만 센다."""
    rows = connection.execute(
        f"SELECT {WORD_COLUMNS} FROM words w JOIN ("
        "  SELECT word_id FROM study_records WHERE user_id = ? GROUP BY word_id HAVING MIN(day_no) = ?"
        f") first ON first.word_id = w.id ORDER BY {WORD_ORDER}",
        (user_id, day_no),
    )
    return [_to_card(row) for row in rows]


def frequently_wrong_words(connection: sqlite3.Connection, user_id: int, limit: int) -> list[WordCard]:
    """이 계정의 시험에서 한 번 이상 틀린 단어. 많이 틀린 순 → 최근에 틀린 순."""
    rows = connection.execute(
        f"SELECT {WORD_COLUMNS} FROM words w JOIN ("
        "  SELECT word_id, COUNT(*) AS wrong_count, MAX(answered_at) AS last_wrong FROM exam_answers"
        "  WHERE user_id = ? AND is_correct = 0 GROUP BY word_id"
        ") wrong ON wrong.word_id = w.id "
        "ORDER BY wrong.wrong_count DESC, wrong.last_wrong DESC, w.id LIMIT ?",
        (user_id, limit),
    )
    return [_to_card(row) for row in rows]


def existing_word_ids(connection: sqlite3.Connection, word_ids: list[int]) -> list[int]:
    """폼으로 받은 id 중 실제로 있는 단어만 (그 사이 지워졌을 수 있다)."""
    if not word_ids:
        return []
    marks = ",".join("?" * len(word_ids))
    rows = connection.execute(f"SELECT id FROM words WHERE id IN ({marks})", word_ids)
    found = {row["id"] for row in rows}
    return [word_id for word_id in word_ids if word_id in found]


def complete_day(connection: sqlite3.Connection, user_id: int, day_no: int, word_ids: list[int]) -> bool:
    """일차 완료: current_day 가 아직 day_no 일 때만 +1 하고 암기 기록을 남긴다.

    조건부 UPDATE 한 문장이 "확인하고 올리기"를 한 번에 한다. 두 탭·두 워커가 동시에 눌러도
    SQLite 가 쓰기를 하나씩 처리하므로 두 번째 요청은 바뀐 값을 보고 0행을 고친다 → False.
    """
    # 설정을 저장한 적 없는 계정은 current_day 행이 없으므로 기본값 1 로 만들어 둔다
    connection.execute(
        "INSERT OR IGNORE INTO user_settings (user_id, key, value) VALUES (?, 'current_day', '1')", (user_id,)
    )
    cursor = connection.execute(
        "UPDATE user_settings SET value = ? WHERE user_id = ? AND key = 'current_day' AND value = ?",
        (str(day_no + 1), user_id, str(day_no)),
    )
    if cursor.rowcount != 1:
        return False
    studied_at = clock.timestamp_kst()
    connection.executemany(
        "INSERT INTO study_records (user_id, word_id, day_no, studied_at) VALUES (?, ?, ?, ?)",
        [(user_id, word_id, day_no, studied_at) for word_id in word_ids],
    )
    return True


def count_studied_words(connection: sqlite3.Connection, user_id: int) -> int:
    """이 계정이 한 번이라도 외운 서로 다른 단어 수 (VOCA-FR-031 에서도 쓴다)."""
    return connection.execute(
        "SELECT COUNT(DISTINCT word_id) FROM study_records WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
