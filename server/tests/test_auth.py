#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 회원 가입·로그인·로그아웃, 해시 저장, 로그인 필수 테스트 (VOCA-FR-041, 042)
# 파일 위치: server/tests/test_auth.py

import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.accounts import validate_password, validate_username  # noqa: E402

PASSWORD = "password123"


class AuthTestCase(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "voca.db"
        os.environ["DB_PATH"] = str(self.db_path)
        import app as app_module
        self.client = app_module.create_app().test_client()

    def tearDown(self):
        os.environ.pop("DB_PATH", None)
        self.temp_dir.cleanup()

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.db_path)) as connection:
            return connection.execute(sql, params).fetchall()

    def signup(self, username="alice", password=PASSWORD, confirm=None):
        return self.client.post("/signup", data={
            "username": username,
            "password": password,
            "password_confirm": password if confirm is None else confirm,
        })

    def login(self, username="alice", password=PASSWORD):
        return self.client.post("/login", data={"username": username, "password": password})


class LoginRequiredTest(AuthTestCase):
    def test_pages_redirect_to_login(self):
        for path in ("/", "/words", "/settings", "/words/1/edit"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302, path)
            # / 로 시작하는 앱 안쪽 주소여야 nginx 가 /2026/voca-<학번>/ 아래로 고쳐 준다 (R-04, docker-check 4단계)
            self.assertEqual(response.headers["Location"], "/login", path)

    def test_post_without_login_changes_nothing(self):
        before = self.query("SELECT COUNT(*) FROM words")[0][0]
        response = self.client.post("/words", data={"word": "zebra", "meaning": "얼룩말"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM words")[0][0], before)

    def test_public_pages_and_static_open(self):
        for path in ("/login", "/signup"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        response = self.client.get("/static/style.css")
        self.assertEqual(response.status_code, 200)
        response.close()


class SignupTest(AuthTestCase):
    def test_signup_logs_in_and_stores_hash_only(self):
        response = self.signup()
        self.assertEqual(response.status_code, 302)
        page = self.client.get("/").get_data(as_text=True)
        self.assertIn("alice", page)
        self.assertIn("로그아웃", page)
        stored = self.query("SELECT password_hash FROM users WHERE username = 'alice'")[0][0]
        # VOCA-FR-042: 평문이 아니라 솔트가 들어간 scrypt 해시
        self.assertNotIn(PASSWORD, stored)
        self.assertTrue(stored.startswith("scrypt:"), stored)

    def test_same_password_gets_different_hash(self):
        self.signup("alice")
        self.client.post("/logout")
        self.signup("bob")
        hashes = {row[0] for row in self.query("SELECT password_hash FROM users")}
        self.assertEqual(len(hashes), 2)

    def test_duplicate_username_ignores_case(self):
        self.signup("alice")
        self.client.post("/logout")
        response = self.signup("ALICE")
        self.assertEqual(response.status_code, 400)
        self.assertIn("이미 쓰고 있는 아이디", response.get_data(as_text=True))
        self.assertEqual(self.query("SELECT COUNT(*) FROM users")[0][0], 1)

    def test_invalid_input_rejected(self):
        self.assertEqual(self.signup("a").status_code, 400)
        self.assertEqual(self.signup("alice", "short").status_code, 400)
        self.assertEqual(self.signup("alice", PASSWORD, "different1").status_code, 400)
        self.assertEqual(self.query("SELECT COUNT(*) FROM users")[0][0], 0)


class LoginLogoutTest(AuthTestCase):
    def setUp(self):
        super().setUp()
        self.signup()
        self.client.post("/logout")

    def test_logout_then_pages_need_login(self):
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_login_success(self):
        response = self.login()
        self.assertEqual(response.headers["Location"], "/")
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_login_username_ignores_case(self):
        self.assertEqual(self.login("Alice").status_code, 302)

    def test_wrong_password_and_unknown_user_same_message(self):
        wrong = self.login(password="wrong-password")
        unknown = self.login(username="nobody")
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(unknown.status_code, 401)
        message = "아이디 또는 비밀번호가 맞지 않습니다"
        self.assertIn(message, wrong.get_data(as_text=True))
        self.assertIn(message, unknown.get_data(as_text=True))
        self.assertEqual(self.client.get("/").status_code, 302)

    def test_logout_requires_post(self):
        self.login()
        self.assertEqual(self.client.get("/logout").status_code, 405)
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_session_cookie_flags(self):
        response = self.login()
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_deleted_account_session_is_cleared(self):
        self.login()
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute("DELETE FROM users")
            connection.commit()
        self.assertEqual(self.client.get("/").status_code, 302)


class AccountRuleTest(unittest.TestCase):
    def test_username_rules(self):
        self.assertIsNone(validate_username("user_01"))
        self.assertIsNone(validate_username("  abc  "))
        for bad in ("ab", "a" * 21, "한글이름", "has space", "semi;colon"):
            self.assertIsNotNone(validate_username(bad), bad)

    def test_password_rules(self):
        self.assertIsNone(validate_password("12345678", "12345678"))
        self.assertIsNotNone(validate_password("1234567", "1234567"))
        self.assertIsNotNone(validate_password("x" * 65, "x" * 65))
        self.assertIsNotNone(validate_password("12345678", "12345679"))


if __name__ == "__main__":
    unittest.main()
