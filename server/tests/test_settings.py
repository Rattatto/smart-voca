#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 계정별 설정: 규칙(기본값·범위·검증)과 화면 저장·유지·계정 분리 테스트 (VOCA-FR-061, 062)
# 파일 위치: server/tests/test_settings.py

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.settings_rules import (  # noqa: E402
    default_settings, parse_stored_settings, review_count, validate_settings,
)

PASSWORD = "password123"
VALID_FORM = {
    "daily_count": "20", "review_ratio": "50", "exam_count": "15",
    "exam_direction": "ko_en", "exam_format": "short",
}


class SettingsRuleTest(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(default_settings(), {
            "current_day": 1, "daily_count": 10, "review_ratio": 30,
            "exam_count": 10, "exam_direction": "mix", "exam_format": "choice",
        })

    def test_valid_form(self):
        values, errors = validate_settings(VALID_FORM)
        self.assertEqual(errors, {})
        self.assertEqual(values["daily_count"], 20)
        self.assertEqual(values["exam_direction"], "ko_en")
        # 진도는 설정 화면에서 바꾸지 않는다
        self.assertNotIn("current_day", values)

    def test_out_of_range_and_bad_values(self):
        form = VALID_FORM | {"daily_count": "4", "review_ratio": "101", "exam_count": "abc", "exam_format": "ox"}
        _values, errors = validate_settings(form)
        self.assertEqual(set(errors), {"daily_count", "review_ratio", "exam_count", "exam_format"})

    def test_boundaries_accepted(self):
        for daily, ratio, count in (("5", "0", "5"), ("50", "100", "50")):
            form = VALID_FORM | {"daily_count": daily, "review_ratio": ratio, "exam_count": count}
            self.assertEqual(validate_settings(form)[1], {}, form)

    def test_stored_values_fall_back_to_default_when_broken(self):
        values = parse_stored_settings({"daily_count": "999", "exam_direction": "en_ko", "current_day": "7"})
        self.assertEqual(values["daily_count"], 10)
        self.assertEqual(values["exam_direction"], "en_ko")
        self.assertEqual(values["current_day"], 7)

    def test_review_count_rounds_half_up(self):
        self.assertEqual(review_count(10, 30), 3)
        self.assertEqual(review_count(5, 30), 2)     # 1.5 → 2
        self.assertEqual(review_count(10, 0), 0)
        self.assertEqual(review_count(50, 100), 50)


class SettingsPageTest(unittest.TestCase):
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

    def test_page_shows_defaults(self):
        html = self.alice.get("/settings").get_data(as_text=True)
        self.assertIn('name="daily_count" type="number" value="10"', html)
        self.assertIn('value="choice" checked', html)
        self.assertIn("1일차", html)

    def test_save_persists_after_relogin(self):
        response = self.alice.post("/settings", data=VALID_FORM)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.headers["Location"], "/settings")
        self.alice.post("/logout")
        self.alice.post("/login", data={"username": "alice", "password": PASSWORD})
        html = self.alice.get("/settings").get_data(as_text=True)
        self.assertIn('name="daily_count" type="number" value="20"', html)
        self.assertIn('value="ko_en" checked', html)
        self.assertIn('value="short" checked', html)

    def test_settings_are_per_account(self):
        self.alice.post("/settings", data=VALID_FORM)
        bob = self.new_client("bob")
        html = bob.get("/settings").get_data(as_text=True)
        self.assertIn('name="daily_count" type="number" value="10"', html)
        rows = self.query(
            "SELECT u.username, s.value FROM user_settings s JOIN users u ON u.id = s.user_id WHERE s.key = 'daily_count'"
        )
        self.assertEqual(rows, [("alice", "20")])

    def test_invalid_input_saves_nothing(self):
        response = self.alice.post("/settings", data=VALID_FORM | {"daily_count": "100"})
        self.assertEqual(response.status_code, 400)
        html = response.get_data(as_text=True)
        self.assertIn("5~50 사이로", html)
        self.assertIn('value="100"', html)          # 입력한 값을 다시 보여 준다
        self.assertNotIn("새 단어 100개", html)     # 틀린 값으로 계산한 안내는 보이지 않는다
        self.assertEqual(self.query("SELECT COUNT(*) FROM user_settings")[0][0], 0)

    def test_tampered_form_cannot_change_progress(self):
        self.alice.post("/settings", data=VALID_FORM | {"current_day": "99"})
        self.assertEqual(self.query("SELECT COUNT(*) FROM user_settings WHERE key = 'current_day'")[0][0], 0)

    def test_settings_need_login(self):
        client = self.app.test_client()
        response = client.post("/settings", data=VALID_FORM)
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(self.query("SELECT COUNT(*) FROM user_settings")[0][0], 0)


if __name__ == "__main__":
    unittest.main()
