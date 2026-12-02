#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 스키마 버전 변환(v1 → v2)과 한국 시각 도우미 테스트 (VOCA-NFR-003, ADR-026)
# 파일 위치: server/tests/test_db.py

import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clock  # noqa: E402
import db  # noqa: E402


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "voca.db"

    def tearDown(self):
        self.temp_dir.cleanup()

    def columns(self, table):
        with closing(sqlite3.connect(self.db_path)) as connection:
            return [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]

    def test_v1_database_upgrades_to_latest_and_keeps_words(self):
        # 1차 제출 때 배포된 서버의 v1 DB 를 흉내 낸다: v1 테이블 + 단어 한 줄
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.executescript(db.SCHEMA_V1)
            connection.execute("INSERT INTO words (word, meaning) VALUES ('go', '가다')")
            connection.execute("PRAGMA user_version = 1")
            connection.commit()

        db.init_db(self.db_path)

        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertEqual(connection.execute("SELECT word FROM words").fetchall(), [("go",)])
            tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            indexes = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        self.assertTrue({"users", "user_settings"} <= tables)
        # 이력은 계정별 (VOCA-FR-014 "누가", VOCA-FR-043)
        self.assertIn("user_id", self.columns("study_records"))
        self.assertIn("user_id", self.columns("exam_answers"))
        self.assertIn("user_answer", self.columns("exam_answers"))
        self.assertIn("correct_answer", self.columns("exam_answers"))
        self.assertIn("idx_exam_answers_user_exam", indexes)

    def test_legacy_v0_database_from_first_submission_upgrades(self):
        # 1차 제출 커밋 e8e34b3 의 뼈대 DB: user_version 0, freq_rank 없는 words 표 (261202 학교 서버 503 원인)
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.executescript("""
                CREATE TABLE words (id INTEGER PRIMARY KEY AUTOINCREMENT, word TEXT NOT NULL UNIQUE,
                    meaning TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')));
                CREATE TABLE study_records (id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE, day_no INTEGER NOT NULL,
                    studied_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')));
                CREATE TABLE exam_answers (id INTEGER PRIMARY KEY AUTOINCREMENT, exam_no INTEGER NOT NULL,
                    word_id INTEGER NOT NULL REFERENCES words(id) ON DELETE CASCADE, question_format TEXT NOT NULL,
                    direction TEXT NOT NULL, is_correct INTEGER NOT NULL,
                    answered_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')));
            """)

        db.init_db(self.db_path)

        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
        self.assertIn("freq_rank", self.columns("words"))
        self.assertIn("user_id", self.columns("exam_answers"))

    def test_users_table_has_hash_column_only(self):
        # VOCA-FR-042: 평문 비밀번호 열이 없다
        db.init_db(self.db_path)
        self.assertEqual(self.columns("users"), ["id", "username", "password_hash", "is_public", "created_at"])

    def test_init_twice_is_safe(self):
        db.init_db(self.db_path)
        db.init_db(self.db_path)
        self.assertEqual(self.columns("exam_answers").count("user_answer"), 1)


class ClockTest(unittest.TestCase):
    def test_formats(self):
        self.assertRegex(clock.timestamp_kst(), r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertRegex(clock.today_kst(), r"^\d{4}-\d{2}-\d{2}$")

    def test_offset_is_plus_nine_hours(self):
        self.assertEqual(clock.now_kst().utcoffset().total_seconds(), 9 * 3600)
        self.assertTrue(re.match(r"^\d{4}", clock.today_kst()))


if __name__ == "__main__":
    unittest.main()
