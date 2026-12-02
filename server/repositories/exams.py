#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 시험 출제 후보·단어별 시험 통계 조회, 회차 저장, 결과 조회 (VOCA-FR-022, 025, 026, 043)
# 파일 위치: server/repositories/exams.py
# 모든 이력 조회는 로그인한 계정(user_id)으로 거른다. 단어는 공유, 이력은 계정별 (ADR-028)

import sqlite3

import clock
from domain.exam_builder import ExamCandidate, WordStats
from domain.grading import GradedAnswer
from domain.study_plan import WordCard
from repositories.study import WORD_ORDER

# 단어별 시험 통계: 시험 본 횟수, 오답 수, 마지막 시험 날짜(한국 날짜 'YYYY-MM-DD')
_STATS_JOIN = (
    "LEFT JOIN ("
    "  SELECT word_id, COUNT(*) AS exam_count, SUM(is_correct = 0) AS wrong_count,"
    "         substr(MAX(answered_at), 1, 10) AS last_exam_date"
    "  FROM exam_answers WHERE user_id = ? GROUP BY word_id"
    ") st ON st.word_id = w.id "
)
_CANDIDATE_COLUMNS = (
    "w.id, w.word, w.meaning, w.pos, "
    "COALESCE(st.exam_count, 0) AS exam_count, COALESCE(st.wrong_count, 0) AS wrong_count, st.last_exam_date"
)


def _to_candidate(row: sqlite3.Row) -> ExamCandidate:
    return ExamCandidate(
        card=WordCard(word_id=row["id"], word=row["word"], meaning=row["meaning"], pos=row["pos"]),
        stats=WordStats(row["exam_count"], row["wrong_count"], row["last_exam_date"]),
    )


def exam_candidates(connection: sqlite3.Connection, user_id: int, fill_to: int) -> list[ExamCandidate]:
    """출제 후보 = 이 계정이 암기한 단어 + 시험 통계.

    암기한 단어가 fill_to(문제 수)보다 적으면 아직 안 외운 단어를 단어 목록 앞에서부터 더한다.
    (암기를 한 번도 안 했으면 단어 목록 앞 fill_to 개가 후보, 설계서 §5.2 2단계)
    """
    studied = [
        _to_candidate(row) for row in connection.execute(
            f"SELECT {_CANDIDATE_COLUMNS} FROM words w {_STATS_JOIN}"
            "WHERE EXISTS (SELECT 1 FROM study_records s WHERE s.user_id = ? AND s.word_id = w.id) "
            f"ORDER BY {WORD_ORDER}",
            (user_id, user_id),
        )
    ]
    shortage = fill_to - len(studied)
    if shortage <= 0:
        return studied
    extra = connection.execute(
        f"SELECT {_CANDIDATE_COLUMNS} FROM words w {_STATS_JOIN}"
        "WHERE NOT EXISTS (SELECT 1 FROM study_records s WHERE s.user_id = ? AND s.word_id = w.id) "
        f"ORDER BY {WORD_ORDER} LIMIT ?",
        (user_id, user_id, shortage),
    )
    return studied + [_to_candidate(row) for row in extra]


def answer_pool(connection: sqlite3.Connection) -> list[WordCard]:
    """4지선다 오답 보기를 고를 전체 단어 (철자·뜻만). 단어 목록은 공유라 계정과 무관하다."""
    rows = connection.execute("SELECT id, word, meaning FROM words")
    return [WordCard(word_id=row["id"], word=row["word"], meaning=row["meaning"]) for row in rows]


def words_by_ids(connection: sqlite3.Connection, word_ids: list[int]) -> dict[int, sqlite3.Row]:
    """채점용: 폼으로 받은 id 의 철자와 뜻을 DB 에서 다시 읽는다 (ADR-024). 지워진 단어는 빠진다."""
    if not word_ids:
        return {}
    marks = ",".join("?" * len(word_ids))
    rows = connection.execute(f"SELECT id, word, meaning FROM words WHERE id IN ({marks})", word_ids)
    return {row["id"]: row for row in rows}


def next_exam_no(connection: sqlite3.Connection, user_id: int) -> int:
    """이 계정의 다음 회차 번호 = 지금까지 최대 + 1."""
    return connection.execute(
        "SELECT COALESCE(MAX(exam_no), 0) + 1 FROM exam_answers WHERE user_id = ?", (user_id,)
    ).fetchone()[0]


def save_exam(connection: sqlite3.Connection, user_id: int, exam_no: int, answers: list[GradedAnswer]) -> bool:
    """회차 저장. exam_no 가 아직 "다음 회차" 일 때만 넣는다 → 같은 답안을 두 번 내도 한 번만 남는다.

    첫 행을 조건부 INSERT 로 넣어 "확인하고 넣기" 를 한 문장에 한다 (암기 complete_day 와 같은 방식).
    0행이면(이미 제출됨, 또는 다른 탭에서 다음 회차를 먼저 냄) False. 나머지 행은 같은 트랜잭션에 넣는다.
    """
    if not answers:
        return False
    answered_at = clock.timestamp_kst()
    rows = [
        (user_id, exam_no, item.word_id, item.question_format, item.direction,
         int(item.is_correct), item.user_answer, item.correct_answer, answered_at)
        for item in answers
    ]
    cursor = connection.execute(
        "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct,"
        " user_answer, correct_answer, answered_at) "
        "SELECT ?, ?, ?, ?, ?, ?, ?, ?, ? "
        "WHERE (SELECT COALESCE(MAX(exam_no), 0) FROM exam_answers WHERE user_id = ?) = ?",
        (*rows[0], user_id, exam_no - 1),
    )
    if cursor.rowcount != 1:
        return False
    connection.executemany(
        "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct,"
        " user_answer, correct_answer, answered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        rows[1:],
    )
    return True


def exam_answers(connection: sqlite3.Connection, user_id: int, exam_no: int) -> list[sqlite3.Row]:
    """한 회차의 문항들 (푼 순서). 문제 글을 다시 만들기 위해 지금의 철자·뜻을 함께 읽는다."""
    return connection.execute(
        "SELECT a.word_id, a.direction, a.question_format, a.is_correct, a.user_answer, a.correct_answer,"
        " a.answered_at, w.word, w.meaning "
        "FROM exam_answers a JOIN words w ON w.id = a.word_id "
        "WHERE a.user_id = ? AND a.exam_no = ? ORDER BY a.id",
        (user_id, exam_no),
    ).fetchall()


def recent_exams(connection: sqlite3.Connection, user_id: int, limit: int = 5) -> list[sqlite3.Row]:
    """최근 회차 요약: 회차, 문항 수, 맞힌 수, 본 시각. 시험 첫 화면에 보여 준다."""
    return connection.execute(
        "SELECT exam_no, COUNT(*) AS total, SUM(is_correct) AS correct, MAX(answered_at) AS taken_at "
        "FROM exam_answers WHERE user_id = ? GROUP BY exam_no ORDER BY exam_no DESC LIMIT ?",
        (user_id, limit),
    ).fetchall()
