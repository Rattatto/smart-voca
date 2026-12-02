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

    def test_v1_database_upgrades_and_keeps_rows(self):
        # 이미 배포된 서버의 v1 DB 를 흉내 낸다: v1 테이블 + 시험 이력 한 줄
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.executescript(db.SCHEMA_V1)
            connection.execute("INSERT INTO words (word, meaning) VALUES ('go', '가다')")
            connection.execute(
                "INSERT INTO exam_answers (exam_no, word_id, question_format, direction, is_correct) "
                "VALUES (1, 1, 'short', 'ko_en', 1)"
            )
            connection.execute("PRAGMA user_version = 1")
            connection.commit()

        db.init_db(self.db_path)

        with closing(sqlite3.connect(self.db_path)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 2)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM exam_answers").fetchone()[0], 1)
            indexes = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
        self.assertIn("user_answer", self.columns("exam_answers"))
        self.assertIn("correct_answer", self.columns("exam_answers"))
        self.assertIn("idx_exam_answers_exam_no", indexes)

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
