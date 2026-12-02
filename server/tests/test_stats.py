#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 통계: 정답률 계산 규칙과 집계 값·계정 분리·화면 테스트 (VOCA-FR-031~034, 043)
# 파일 위치: server/tests/test_stats.py
# 이력은 화면을 거치지 않고 DB 에 직접 넣는다. 날짜·회차·정오를 정확히 정해 두고 집계 값을 비교하기 위해서다

import os
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.progress import percent  # noqa: E402

PASSWORD = "password123"


class PercentRuleTest(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(percent(4, 5), 80)
        self.assertEqual(percent(0, 7), 0)
        self.assertEqual(percent(7, 7), 100)

    def test_rounds_half_up(self):
        self.assertEqual(percent(1, 8), 13)     # 12.5 → 13 (round() 라면 12)
        self.assertEqual(percent(1, 3), 33)
        self.assertEqual(percent(2, 3), 67)

    def test_zero_whole(self):
        self.assertEqual(percent(0, 0), 0)


class StatsPageTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "voca.db"
        os.environ["DB_PATH"] = str(self.db_path)
        import app as app_module
        self.app = app_module.create_app()
        self.alice = self.new_client("alice")
        self.bob = self.new_client("bob")
        self.alice_id = self.user_id("alice")
        self.bob_id = self.user_id("bob")

    def tearDown(self):
        os.environ.pop("DB_PATH", None)
        self.temp_dir.cleanup()

    def new_client(self, username):
        client = self.app.test_client()
        client.post("/signup", data={"username": username, "password": PASSWORD, "password_confirm": PASSWORD})
        return client

    def execute(self, sql, params=()):
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            rows = connection.execute(sql, params).fetchall()
            connection.commit()
            return rows

    def user_id(self, username):
        return self.execute("SELECT id FROM users WHERE username = ?", (username,))[0][0]

    def word_ids(self):
        return [row[0] for row in self.execute("SELECT id FROM words ORDER BY id")]

    def word_name(self, word_id):
        return self.execute("SELECT word FROM words WHERE id = ?", (word_id,))[0][0]

    def add_answers(self, user_id, exam_no, answered_at, results):
        """results: [(단어 id, 정답 여부)]. 한 회차를 한 시각에 넣는다."""
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.executemany(
                "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct,"
                " user_answer, correct_answer, answered_at) VALUES (?, ?, ?, 'short', 'ko_en', ?, 'x', 'y', ?)",
                [(user_id, exam_no, word_id, int(ok), answered_at) for word_id, ok in results],
            )
            connection.commit()

    def add_study(self, user_id, word_ids, day_no=1):
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.executemany(
                "INSERT INTO study_records (user_id, word_id, day_no, studied_at)"
                " VALUES (?, ?, ?, '2026-12-01 09:00:00')",
                [(user_id, word_id, day_no) for word_id in word_ids],
            )
            connection.commit()

    def page(self, client=None):
        return (client or self.alice).get("/stats").get_data(as_text=True)

    def wrong_section(self, html):
        return html[html.index("자주 틀리는 단어"):]

    def seed_alice(self):
        """alice 시험 4회.

        1회 12-01 09:00  w0 X, w1 O, w2 O, w3 O, w4 O  → 4/5
        2회 12-01 21:30  w0 X, w1 X, w2 O, w5 X        → 1/4
        3회 12-02 08:00  w2 O, w3 O, w4 O              → 3/3
        4회 12-02 10:00  w0 X                          → 0/1
        """
        w = self.word_ids()
        self.add_answers(self.alice_id, 1, "2026-12-01 09:00:00",
                         [(w[0], False), (w[1], True), (w[2], True), (w[3], True), (w[4], True)])
        self.add_answers(self.alice_id, 2, "2026-12-01 21:30:00",
                         [(w[0], False), (w[1], False), (w[2], True), (w[5], False)])
        self.add_answers(self.alice_id, 3, "2026-12-02 08:00:00",
                         [(w[2], True), (w[3], True), (w[4], True)])
        self.add_answers(self.alice_id, 4, "2026-12-02 10:00:00", [(w[0], False)])
        return w

    # VOCA-FR-031 ---------------------------------------------------------
    def test_progress_from_history(self):
        w = self.word_ids()
        self.add_study(self.alice_id, w[:10])
        self.add_study(self.alice_id, w[:3], day_no=2)           # 복습으로 다시 본 단어는 한 번만 센다
        self.execute("INSERT OR REPLACE INTO user_settings (user_id, key, value) VALUES (?, 'current_day', '3')",
                     (self.alice_id,))
        html = self.page()
        self.assertIn("3일차", html)
        self.assertIn(f"10 <small>/ {len(w)}개</small>", html)
        self.assertIn(f'aria-label="외운 단어 비율 {percent(10, len(w))}%"', html)

    # VOCA-FR-032 ---------------------------------------------------------
    def test_accuracy_by_exam_and_date(self):
        self.seed_alice()
        html = self.page()
        self.assertIn('aria-label="1회 정답률 80%"', html)          # 4/5
        self.assertIn('aria-label="2회 정답률 25%"', html)          # 1/4
        self.assertIn('aria-label="3회 정답률 100%"', html)         # 3/3
        self.assertIn('aria-label="4회 정답률 0%"', html)           # 0/1
        self.assertIn('aria-label="2026-12-01 정답률 56%"', html)   # 5/9 = 55.6
        self.assertIn('aria-label="2026-12-02 정답률 75%"', html)   # 3/4
        self.assertIn("4회 · 8 / 13문항", html)                     # 전체 요약
        self.assertIn('<span class="stat-value">62%</span>', html)  # 8/13 = 61.5 → 62
        self.assertLess(html.index("1회 정답률"), html.index("4회 정답률"))   # 오래된 회차부터

    def test_recent_ten_exams_only(self):
        w = self.word_ids()
        for exam_no in range(1, 13):
            self.add_answers(self.alice_id, exam_no, f"2026-11-{exam_no + 10:02d} 09:00:00", [(w[0], True)])
        html = self.page()
        self.assertNotIn('"2회 정답률', html)
        self.assertIn('"3회 정답률', html)
        self.assertIn('"12회 정답률', html)
        self.assertIn("12회 · 12 / 12문항", html)                  # 요약은 전체 기준

    # VOCA-FR-033 ---------------------------------------------------------
    def test_most_wrong_words_order(self):
        w = self.seed_alice()
        section = self.wrong_section(self.page())
        # w0 오답 3번이 맨 위. w1·w5 는 1번씩, 마지막 오답 시각도 같아 단어 id 순
        positions = [section.index(f'<td class="word-cell">{self.word_name(word_id)}</td>') for word_id in (w[0], w[1], w[5])]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("3 / 3", section)                              # w0: 3번 나와 3번 틀림
        self.assertEqual(section.count('class="word-cell"'), 3)     # 안 틀린 단어는 없다

    def test_wrong_words_limit_ten(self):
        w = self.word_ids()
        self.add_answers(self.alice_id, 1, "2026-12-02 09:00:00", [(word_id, False) for word_id in w[:15]])
        self.assertEqual(self.wrong_section(self.page()).count('class="word-cell"'), 10)

    # VOCA-FR-034, 043 ----------------------------------------------------
    def test_other_account_history_excluded(self):
        w = self.word_ids()
        self.add_answers(self.bob_id, 1, "2026-12-02 09:00:00", [(w[0], False), (w[1], False)])
        self.add_study(self.bob_id, w[:5])
        html = self.page()
        self.assertIn("아직 본 시험이 없습니다", html)
        self.assertIn(f"0 <small>/ {len(w)}개</small>", html)
        bob_html = self.page(self.bob)
        self.assertIn("1회 · 0 / 2문항", bob_html)
        self.assertIn(f"5 <small>/ {len(w)}개</small>", bob_html)

    def test_follows_real_exam_flow(self):
        """화면으로 시험을 보면 통계가 바로 바뀐다 (따로 저장한 합계가 없다)."""
        html = self.alice.get("/exam/new", query_string={"count": 5, "direction": "ko_en", "format": "short"}).get_data(as_text=True)
        data = {"exam_no": re.search(r'name="exam_no" value="(\d+)"', html).group(1)}
        for number, word_id in re.findall(r'name="q(\d+)_word" value="(\d+)"', html):
            data[f"q{number}_word"] = word_id
            data[f"q{number}_direction"] = "ko_en"
            data[f"q{number}_format"] = "short"
            data[f"q{number}_answer"] = "zzz"
        self.alice.post("/exam/submit", data=data)
        stats = self.page()
        self.assertIn("1회 · 0 / 5문항", stats)
        self.assertEqual(self.wrong_section(stats).count('class="word-cell"'), 5)

    def test_deleted_word_history_removed(self):
        w = self.word_ids()
        self.add_answers(self.alice_id, 1, "2026-12-02 09:00:00", [(w[0], False)])
        self.execute("DELETE FROM words WHERE id = ?", (w[0],))
        self.assertIn("아직 본 시험이 없습니다", self.page())      # 단어와 함께 이력도 지워진다 (CASCADE)

    def test_empty_state(self):
        html = self.page()
        self.assertIn("1일차", html)
        self.assertIn('href="/exam"', html)
        self.assertNotIn("회차별 정답률", html)

    def test_needs_login_and_nav(self):
        self.assertEqual(self.app.test_client().get("/stats").headers["Location"], "/login")
        home = self.alice.get("/").get_data(as_text=True)
        self.assertIn('href="/stats"', home)
        self.assertIn('class="nav-link is-active" href="/stats"', self.page())


if __name__ == "__main__":
    unittest.main()
