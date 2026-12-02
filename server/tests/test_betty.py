#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - Betty 표정·대사 규칙과 오늘 진행 상황 조회 테스트
# 파일 위치: server/tests/test_betty.py

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import db  # noqa: E402
from domain.betty import (  # noqa: E402
    MOOD_CHEER, MOOD_DEFAULT, MOOD_DONE, MOOD_HAPPY, daily_line, exam_result_line, is_day_done,
)
from repositories import users, words  # noqa: E402
from repositories.daily_status import load_daily_status  # noqa: E402

TODAY = "2026-12-02"


class BettyRuleTest(unittest.TestCase):
    def test_day_done_needs_both_study_and_exam(self):
        self.assertTrue(is_day_done(True, True))
        self.assertFalse(is_day_done(True, False))
        self.assertFalse(is_day_done(False, True))
        self.assertFalse(is_day_done(False, False))

    def test_daily_line_moods(self):
        self.assertEqual(daily_line(True, True).mood, MOOD_DONE)
        self.assertEqual(daily_line(True, False).mood, MOOD_DEFAULT)
        self.assertEqual(daily_line(False, True).mood, MOOD_DEFAULT)
        self.assertEqual(daily_line(False, False).mood, MOOD_DEFAULT)
        # 남은 할 일에 따라 대사가 다르다
        self.assertIn("시험", daily_line(True, False).message)
        self.assertIn("암기", daily_line(False, True).message)

    def test_exam_result_without_today_study_reacts_to_score(self):
        self.assertEqual(exam_result_line(8, 10, studied_today=False).mood, MOOD_HAPPY)    # 80% 경계 포함
        self.assertEqual(exam_result_line(7, 10, studied_today=False).mood, MOOD_CHEER)
        self.assertIn("80점", exam_result_line(8, 10, studied_today=False).message)

    def test_exam_result_after_today_study_is_done(self):
        # 오늘 암기 후 시험을 마치면 점수와 관계없이 done
        self.assertEqual(exam_result_line(10, 10, studied_today=True).mood, MOOD_DONE)
        self.assertEqual(exam_result_line(0, 10, studied_today=True).mood, MOOD_DONE)
        self.assertIn("100점", exam_result_line(10, 10, studied_today=True).message)

    def test_exam_result_with_no_questions(self):
        self.assertEqual(exam_result_line(0, 0, studied_today=False).mood, MOOD_CHEER)


class DailyStatusTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test.db"
        db.init_db(self.db_path)
        with db.connect(self.db_path) as connection:
            words.seed_starter_words(connection)
            self.user_id = users.create_user(connection, "betty", "password123")
            self.other_id = users.create_user(connection, "other", "password123")
            self.word_id = connection.execute("SELECT id FROM words LIMIT 1").fetchone()[0]

    def tearDown(self):
        self.temp_dir.cleanup()

    def add_study(self, user_id, studied_at):
        with db.connect(self.db_path) as connection:
            connection.execute(
                "INSERT INTO study_records (user_id, word_id, day_no, studied_at) VALUES (?, ?, 1, ?)",
                (user_id, self.word_id, studied_at),
            )

    def add_exam(self, user_id, answered_at):
        with db.connect(self.db_path) as connection:
            connection.execute(
                "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct,"
                " answered_at) VALUES (?, 1, ?, 'short', 'en_ko', 1, ?)",
                (user_id, self.word_id, answered_at),
            )

    def status(self, user_id=None):
        with db.connect(self.db_path) as connection:
            return load_daily_status(connection, user_id or self.user_id, TODAY)

    def test_nothing_done(self):
        status = self.status()
        self.assertFalse(status.studied_today)
        self.assertFalse(status.examined_today)

    def test_today_records_count_including_day_edges(self):
        self.add_study(self.user_id, f"{TODAY} 00:00:00")
        self.add_exam(self.user_id, f"{TODAY} 23:59:59")
        status = self.status()
        self.assertTrue(status.studied_today)
        self.assertTrue(status.examined_today)

    def test_other_days_are_ignored(self):
        self.add_study(self.user_id, "2026-12-01 23:59:59")
        self.add_exam(self.user_id, "2026-12-03 00:00:00")
        status = self.status()
        self.assertFalse(status.studied_today)
        self.assertFalse(status.examined_today)

    def test_other_accounts_are_ignored(self):
        self.add_study(self.other_id, f"{TODAY} 09:00:00")
        self.add_exam(self.other_id, f"{TODAY} 10:00:00")
        self.assertFalse(self.status().studied_today)
        self.assertFalse(self.status().examined_today)
        self.assertTrue(self.status(self.other_id).studied_today)


if __name__ == "__main__":
    unittest.main()
