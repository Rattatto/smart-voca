#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-11-25 - Smart Voca - SQLite 연결과 첫 실행 시 테이블 자동 생성·버전 변환 (VOCA-NFR-002, VOCA-NFR-003)
# 파일 위치: server/db.py

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

# 서버에서는 Dockerfile 이 DB_PATH=/data/voca.db 를 준다 (R-06).
# 개발 PC 에서는 환경변수가 없으므로 server/data/voca.db 를 쓴다 (커밋하지 않음).
DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "voca.db"

# 스키마 버전 (PRAGMA user_version). 테이블을 바꿀 때는 숫자를 올리고
# MIGRATIONS 에 "이전 버전 → 새 버전" 단계를 추가한다. 상세: 261125_데이터설계서.md
SCHEMA_VERSION = 3

SCHEMA_V1 = """
CREATE TABLE IF NOT EXISTS words (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word TEXT NOT NULL UNIQUE COLLATE NOCASE,
    meaning TEXT NOT NULL,
    freq_rank INTEGER,
    level TEXT CHECK (level IN ('basic', 'intermediate', 'advanced')),
    pos TEXT,
    example_en TEXT,
    example_ko TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE INDEX IF NOT EXISTS idx_words_freq_rank ON words (freq_rank);
CREATE TABLE IF NOT EXISTS study_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    day_no INTEGER NOT NULL,
    studied_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS exam_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    exam_no INTEGER NOT NULL,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    question_format TEXT NOT NULL,
    direction TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    answered_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""

# 1 → 2 (261202, 아키텍처 설계서 §4): 시험 결과 화면에 내 답과 그때의 정답을 보여 주고,
# 일차·오답·통계 조회를 빠르게 한다. ALTER TABLE ADD COLUMN 은 기존 행을 NULL 로 두므로 데이터가 그대로 남는다
SCHEMA_V2 = """
ALTER TABLE exam_answers ADD COLUMN user_answer TEXT;
ALTER TABLE exam_answers ADD COLUMN correct_answer TEXT;
CREATE INDEX IF NOT EXISTS idx_study_records_word_id ON study_records (word_id);
CREATE INDEX IF NOT EXISTS idx_study_records_day_no ON study_records (day_no);
CREATE INDEX IF NOT EXISTS idx_exam_answers_word_id ON exam_answers (word_id);
CREATE INDEX IF NOT EXISTS idx_exam_answers_exam_no ON exam_answers (exam_no);
"""

# 2 → 3 (261202, ADR-027·028): 계정을 넣는다. 단어는 공유, 암기·시험 이력과 설정은 계정별.
# study_records, exam_answers 는 아직 쓰는 코드가 없어 비어 있으므로 user_id 를 넣어 새로 만든다.
# (SQLite 는 기존 표에 NOT NULL 외래 키 열을 ALTER 로 더할 수 없다)
SCHEMA_V3 = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    is_public INTEGER NOT NULL DEFAULT 0 CHECK (is_public IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (user_id, key)
);
DROP TABLE IF EXISTS study_records;
CREATE TABLE study_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    day_no INTEGER NOT NULL,
    studied_at TEXT NOT NULL
);
CREATE INDEX idx_study_records_user_word ON study_records (user_id, word_id);
CREATE INDEX idx_study_records_user_day ON study_records (user_id, day_no);
DROP TABLE IF EXISTS exam_answers;
CREATE TABLE exam_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exam_no INTEGER NOT NULL,
    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE,
    question_format TEXT NOT NULL CHECK (question_format IN ('short', 'choice')),
    direction TEXT NOT NULL CHECK (direction IN ('en_ko', 'ko_en')),
    is_correct INTEGER NOT NULL CHECK (is_correct IN (0, 1)),
    user_answer TEXT,
    correct_answer TEXT,
    answered_at TEXT NOT NULL
);
CREATE INDEX idx_exam_answers_user_exam ON exam_answers (user_id, exam_no);
CREATE INDEX idx_exam_answers_user_word ON exam_answers (user_id, word_id);
"""

# 키 = 지금 버전, 값 = 다음 버전으로 올리는 SQL. 새 버전은 {3: "..."} 처럼 이어 붙인다
MIGRATIONS = {0: SCHEMA_V1, 1: SCHEMA_V2, 2: SCHEMA_V3}


def resolve_db_path() -> Path:
    """환경변수 DB_PATH 가 있으면 그것을, 없으면 개발용 기본 경로를 쓴다."""
    configured = os.environ.get("DB_PATH")
    return Path(configured) if configured else DEFAULT_DB_PATH


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """요청마다 새로 여는 연결. 성공하면 commit, 예외면 rollback 하고 항상 닫는다.

    sqlite3 연결의 기본 `with` 는 commit 만 하고 닫지 않아 파일이 잠긴 채 남는다.
    """
    connection = sqlite3.connect(db_path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


# 버전 관리 이전(1주차 뼈대, 1차 제출 e8e34b3) DB: user_version 이 0 인데 words 표가 옛 모양으로 이미 있다.
# 그대로 SCHEMA_V1 을 돌리면 CREATE TABLE IF NOT EXISTS 가 옛 표를 남겨 두어 freq_rank 인덱스에서 기동이 실패한다.
# 그 판은 단어를 넣는 기능이 없어 표가 비어 있으므로 옛 표를 지우고 v1 부터 새로 만든다 (데이터 설계서 §1)
LEGACY_V0_RESET = """
DROP TABLE IF EXISTS study_records;
DROP TABLE IF EXISTS exam_answers;
DROP TABLE IF EXISTS words;
"""


def _is_legacy_v0(connection: sqlite3.Connection) -> bool:
    """버전 0 인데 freq_rank 열이 없는 words 표가 있으면 버전 관리 이전 DB 다."""
    columns = [row[1] for row in connection.execute("PRAGMA table_info(words)")]
    return bool(columns) and "freq_rank" not in columns


def init_db(db_path: Path) -> None:
    """DB 파일이 없으면 만들고, 스키마를 최신 버전까지 올린다. 여러 번 불러도 안전하다."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 and _is_legacy_v0(connection):
            connection.executescript(LEGACY_V0_RESET)
        while version < SCHEMA_VERSION:
            connection.executescript(MIGRATIONS[version])
            version += 1
            # PRAGMA 는 ? 자리표시자를 받지 않는다. 값은 코드 안의 정수라 안전하다
            connection.execute(f"PRAGMA user_version = {version}")

