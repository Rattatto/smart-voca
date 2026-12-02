#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 암기: 일차 구성 규칙과 화면·완료 기록·계정 분리 테스트 (VOCA-FR-011~014, 043)
# 파일 위치: server/tests/test_study.py

import os
import random
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.study_plan import KIND_NEW, KIND_PREVIOUS, KIND_WRONG, WordCard, build_day_plan  # noqa: E402

PASSWORD = "password123"


def cards(start, count):
    return [WordCard(word_id=i, word=f"w{i}", meaning=f"뜻{i}") for i in range(start, start + count)]


class DayPlanRuleTest(unittest.TestCase):
    def plan(self, new, previous, wrong, daily=10, ratio=30, seed=1):
        return build_day_plan(1, new, previous, wrong, daily, ratio, random.Random(seed))

    def kinds(self, plan):
        return [item.kind for item in plan.cards]

    def test_new_words_first_then_reviews(self):
        plan = self.plan(cards(100, 20), cards(1, 10), cards(50, 5))
        # 새 10 + 복습 3 (전날 2 = 올림(3/2), 오답 1)
        self.assertEqual(self.kinds(plan), [KIND_NEW] * 10 + [KIND_PREVIOUS] * 2 + [KIND_WRONG])
        self.assertEqual([c.card.word_id for c in plan.cards[:10]], list(range(100, 110)))
        self.assertEqual(plan.cards[-1].card.word_id, 50)   # 오답은 많이 틀린 순(목록 앞)부터

    def test_missing_wrong_words_filled_from_previous(self):
        plan = self.plan(cards(100, 10), cards(1, 10), [])
        self.assertEqual(self.kinds(plan).count(KIND_PREVIOUS), 3)

    def test_missing_previous_filled_from_wrong(self):
        plan = self.plan(cards(100, 10), [], cards(50, 5))
        self.assertEqual(self.kinds(plan).count(KIND_WRONG), 3)

    def test_no_duplicates_between_groups(self):
        # 같은 단어가 전날 단어이면서 오답이면 한 번만 나온다
        overlap = cards(1, 3)
        plan = self.plan(cards(100, 10), overlap, overlap, ratio=100)
        ids = [c.card.word_id for c in plan.cards]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(plan.review_count, 3)

    def test_ratio_zero_means_no_review(self):
        plan = self.plan(cards(100, 10), cards(1, 10), cards(50, 5), ratio=0)
        self.assertEqual(plan.review_count, 0)

    def test_review_only_when_all_words_learned(self):
        plan = self.plan([], cards(1, 10), [])
        self.assertEqual(plan.new_count, 0)
        self.assertEqual(plan.review_count, 3)

    def test_same_seed_same_plan(self):
        first = self.plan(cards(100, 10), cards(1, 10), [], seed="study-1-2")
        second = self.plan(cards(100, 10), cards(1, 10), [], seed="study-1-2")
        self.assertEqual(first, second)


class StudyPageTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "voca.db"
        os.environ["DB_PATH"] = str(self.db_path)
        import app as app_module
        self.app = app_module.create_app()
        self.alice = self.new_client("alice")

    def tearDown(self):
        os.environ.pop("DB_PATH", None)
        self.temp_dir.cleanup()

    def new_client(self, username):
        client = self.app.test_client()
        client.post("/signup", data={"username": username, "password": PASSWORD, "password_confirm": PASSWORD})
        return client

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.db_path)) as connection:
            return connection.execute(sql, params).fetchall()

    def user_id(self, username):
        return self.query("SELECT id FROM users WHERE username = ?", (username,))[0][0]

    def page(self, client):
        html = client.get("/study").get_data(as_text=True)
        day_no = int(re.search(r'name="day_no" value="(\d+)"', html).group(1)) if 'name="day_no"' in html else None
        word_ids = [int(v) for v in re.findall(r'name="word_id" value="(\d+)"', html)]
        return html, day_no, word_ids

    def complete(self, client):
        html, day_no, word_ids = self.page(client)
        return client.post("/study/complete", data={"day_no": day_no, "word_id": word_ids}), word_ids

    def test_day1_shows_first_ten_new_words(self):
        html, day_no, word_ids = self.page(self.alice)
        self.assertEqual(day_no, 1)
        self.assertEqual(len(word_ids), 10)              # 기본 하루 10개, 1일차는 복습 없음
        self.assertIn(">go<", html)                      # 빈도 순위 1번이 첫 카드
        self.assertIn("1일차 완료", html)
        self.assertIn('src="/static/study.js"', html)

    def test_complete_records_history_and_advances(self):
        response, word_ids = self.complete(self.alice)
        self.assertEqual(response.headers["Location"], "/study")
        rows = self.query("SELECT user_id, word_id, day_no, studied_at FROM study_records ORDER BY id")
        self.assertEqual(len(rows), 10)
        # VOCA-FR-014: 누가·언제·어느 단어·몇 일차
        self.assertEqual({row[0] for row in rows}, {self.user_id("alice")})
        self.assertEqual([row[1] for row in rows], word_ids)
        self.assertEqual({row[2] for row in rows}, {1})
        self.assertRegex(rows[0][3], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertIn("2일차", self.alice.get("/").get_data(as_text=True))

    def test_double_submit_records_once(self):
        _html, day_no, word_ids = self.page(self.alice)
        data = {"day_no": day_no, "word_id": word_ids}
        self.alice.post("/study/complete", data=data)
        self.alice.post("/study/complete", data=data)    # 새로고침·다른 탭
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 10)
        self.assertEqual(self.query("SELECT value FROM user_settings WHERE key = 'current_day'"), [("2",)])

    def test_day2_mixes_previous_and_wrong_words(self):
        _response, day1_ids = self.complete(self.alice)
        # 1일차 단어 중 하나를 시험에서 두 번 틀렸다고 넣는다
        wrong_id = day1_ids[-1]
        with closing(sqlite3.connect(self.db_path)) as connection:
            for exam_no in (1, 2):
                connection.execute(
                    "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct, answered_at) "
                    "VALUES (?, ?, ?, 'short', 'ko_en', 0, '2026-12-02 10:00:00')",
                    (self.user_id("alice"), exam_no, wrong_id),
                )
            connection.commit()
        html, day_no, word_ids = self.page(self.alice)
        self.assertEqual(day_no, 2)
        self.assertEqual(len(word_ids), 13)              # 새 10 + 복습 3
        self.assertTrue(set(word_ids[:10]).isdisjoint(day1_ids))   # 새 단어는 안 외운 단어
        self.assertTrue(set(word_ids[10:]) <= set(day1_ids))       # 복습은 1일차 단어에서
        self.assertIn(wrong_id, word_ids[10:])
        self.assertIn("오답 복습", html)
        self.assertIn("전날 복습", html)
        # 새로고침해도 같은 카드
        self.assertEqual(self.page(self.alice)[2], word_ids)

    def test_progress_is_per_account(self):
        self.complete(self.alice)
        bob = self.new_client("bob")
        _html, day_no, word_ids = self.page(bob)
        self.assertEqual(day_no, 1)
        self.assertEqual(len(word_ids), 10)              # alice 가 외운 단어도 bob 에게는 새 단어
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records WHERE user_id = ?", (self.user_id("bob"),))[0][0], 0)

    def test_daily_count_setting_applies(self):
        self.alice.post("/settings", data={
            "daily_count": "5", "review_ratio": "0", "exam_count": "10",
            "exam_direction": "mix", "exam_format": "choice",
        })
        self.assertEqual(len(self.page(self.alice)[2]), 5)

    def test_bad_form_values_ignored(self):
        response = self.alice.post("/study/complete", data={"day_no": "1", "word_id": ["x", "999999"]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM user_settings WHERE key = 'current_day'")[0][0], 0)

    def test_stale_day_rejected(self):
        self.complete(self.alice)
        response = self.alice.post("/study/complete", data={"day_no": "1", "word_id": ["1"]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 10)

    def test_empty_word_list_message(self):
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute("DELETE FROM words")
            connection.commit()
        html = self.alice.get("/study").get_data(as_text=True)
        self.assertIn("등록된 단어가 없습니다", html)
        self.assertNotIn('action="/study/complete"', html)

    def test_study_needs_login(self):
        client = self.app.test_client()
        self.assertEqual(client.get("/study").headers["Location"], "/login")
        response = client.post("/study/complete", data={"day_no": "1", "word_id": ["1"]})
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 0)


if __name__ == "__main__":
    unittest.main()
