#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - Betty 표정·대사 규칙과 오늘 진행 상황 조회 테스트
# 파일 위치: server/tests/test_betty.py
# 2026-12-02 추가: 화면 연결 (모든 화면 한켠, 시험 결과 점수 반응, 지난 회차)
# 2026-12-02 추가: 시험 정답/오답 반응, 누르면 반응 대사, 암기 화면은 TIP 아래 (설정서 §8.4)

import json
import os
import re
import sys
import tempfile
import unittest
from html import unescape
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import clock  # noqa: E402
import db  # noqa: E402
from domain import betty  # noqa: E402
from domain.betty import (  # noqa: E402
    MOOD_CHEER, MOOD_DEFAULT, MOOD_DONE, MOOD_HAPPY, answer_line, daily_line, exam_result_line, is_day_done,
)
from repositories import users, words  # noqa: E402
from repositories.daily_status import load_daily_status  # noqa: E402

TODAY = "2026-12-02"
PASSWORD = "password123"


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

    def test_answer_line_reacts_and_tells_answer_when_wrong(self):
        self.assertEqual(answer_line(True, "go", "가다").mood, MOOD_HAPPY)
        wrong = answer_line(False, "go", "가다")
        self.assertEqual(wrong.mood, MOOD_CHEER)
        self.assertIn("go (가다)", wrong.message)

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


class BettyPageTest(unittest.TestCase):
    """화면 연결: 모든 화면 한켠의 Betty, 시험 결과 화면의 점수 반응."""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "voca.db"
        os.environ["DB_PATH"] = str(self.db_path)
        import app as app_module
        self.app = app_module.create_app()
        self.client = self.app.test_client()
        self.client.post("/signup", data={"username": "alice", "password": PASSWORD, "password_confirm": PASSWORD})
        with db.connect(self.db_path) as connection:
            self.user_id = connection.execute("SELECT id FROM users WHERE username = 'alice'").fetchone()[0]
            self.word_ids = [row[0] for row in connection.execute("SELECT id FROM words ORDER BY id LIMIT 10")]

    def tearDown(self):
        os.environ.pop("DB_PATH", None)
        self.temp_dir.cleanup()

    def add_study_today(self):
        with db.connect(self.db_path) as connection:
            connection.execute(
                "INSERT INTO study_records (user_id, word_id, day_no, studied_at) VALUES (?, ?, 1, ?)",
                (self.user_id, self.word_ids[0], clock.timestamp_kst()),
            )

    def add_exam(self, exam_no, correct_count, answered_at=None):
        answered_at = answered_at or clock.timestamp_kst()
        rows = [
            (self.user_id, exam_no, word_id, int(index < correct_count), answered_at)
            for index, word_id in enumerate(self.word_ids)
        ]
        with db.connect(self.db_path) as connection:
            connection.executemany(
                "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct,"
                " user_answer, correct_answer, answered_at) VALUES (?, ?, ?, 'short', 'en_ko', ?, 'a', 'a', ?)",
                rows,
            )

    def page(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_home_shows_default_betty(self):
        html = self.page("/")
        self.assertIn('src="/static/character/betty_default.webp"', html)   # R-04: "/ 로 시작
        self.assertIn("오늘 단어, 같이 외워 볼까요?", html)

    def test_other_pages_show_betty_too(self):
        for path in ("/study", "/exam", "/stats", "/words", "/settings"):
            self.assertIn('class="betty betty-default"', self.page(path), path)

    def test_betty_is_tappable_with_reaction_lines(self):
        # 누르면 반응 대사 (설정서 §8.4): 캐릭터는 버튼, 대사 목록은 data-taps, 대사를 바꾸는 betty.js
        html = self.page("/")
        self.assertIn('class="betty-button" type="button"', html)
        self.assertIn('src="/static/betty.js"', html)
        taps = re.search(r'data-taps="([^"]*)"', html).group(1)
        lines = json.loads(unescape(taps))
        self.assertEqual(len(lines), len(betty.TAP_LINES))
        self.assertTrue(all(line["mood"] in betty.MOODS and line["message"] for line in lines))
        self.assertIn('role="status"', html)   # 바뀐 대사를 화면 읽기 프로그램이 읽는다

    def test_study_page_puts_betty_under_tip(self):
        # 암기 화면은 Betty 가 본문 끝이 아니라 오늘의 TIP 아래 옆 칸에 한 번만 나온다
        html = self.page("/study")
        self.assertEqual(html.count('class="betty '), 1)
        side = html[html.index('class="study-side"'):]
        self.assertLess(side.index("tip-card"), side.index('class="betty '))
        self.assertNotIn("study-status", html)   # 안내 문구는 카드 대신 Betty 가 말한다

    def test_other_pages_keep_betty_after_content(self):
        html = self.page("/stats")
        self.assertEqual(html.count('class="betty '), 1)
        self.assertNotIn("study-side", html)

    def test_login_page_has_no_betty(self):
        html = self.app.test_client().get("/login").get_data(as_text=True)
        self.assertNotIn('class="betty', html)

    def test_home_shows_done_after_study_and_exam_today(self):
        self.add_study_today()
        self.add_exam(1, 5)
        html = self.page("/")
        self.assertIn("betty_done.webp", html)
        self.assertIn("오늘 일정 끝!", html)

    def test_exam_result_reacts_to_score_without_study(self):
        self.add_exam(1, 9)
        self.add_exam(2, 3)
        self.assertIn("betty_happy.webp", self.page("/exam/1"))
        self.assertIn("betty_cheer.webp", self.page("/exam/2"))

    def test_exam_result_is_done_after_today_study(self):
        self.add_study_today()
        self.add_exam(1, 3)
        self.assertIn("betty_done.webp", self.page("/exam/1"))

    def test_old_exam_result_shows_daily_line(self):
        # 지난 회차를 다시 열면 점수 반응(happy) 대신 평소 대사
        self.add_exam(1, 10, answered_at="2026-01-01 10:00:00")
        html = self.page("/exam/1")
        self.assertIn("betty_default.webp", html)
        self.assertNotIn("betty_happy.webp", html)


if __name__ == "__main__":
    unittest.main()
