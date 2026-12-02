#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 계정 저장·조회·로그인 확인. 비밀번호는 해시만 저장 (VOCA-FR-041, 042)
# 파일 위치: server/repositories/users.py

import sqlite3

from werkzeug.security import check_password_hash, generate_password_hash

import clock
from domain.accounts import normalize_username

# 아이디가 없을 때도 해시 비교를 한 번 해서, 응답 시간으로 아이디 존재 여부가 드러나지 않게 한다
_DUMMY_HASH = generate_password_hash("not-a-real-password")


class DuplicateUserError(ValueError):
    """같은 아이디(대소문자 무시)가 이미 있다."""


def create_user(connection: sqlite3.Connection, username: str, password: str) -> int:
    """가입. werkzeug 의 scrypt 해시(솔트 포함)만 저장하고 평문은 어디에도 남기지 않는다."""
    username = normalize_username(username)
    if find_user(connection, username) is not None:
        raise DuplicateUserError(username)
    cursor = connection.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (?, ?, ?)",
        (username, generate_password_hash(password), clock.timestamp_kst()),
    )
    return cursor.lastrowid


def find_user(connection: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    # users.username 이 COLLATE NOCASE 라 = 비교가 대소문자를 무시한다
    return connection.execute(
        "SELECT * FROM users WHERE username = ?", (normalize_username(username),)
    ).fetchone()


def get_user(connection: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def verify_login(connection: sqlite3.Connection, username: str, password: str) -> sqlite3.Row | None:
    """아이디·비밀번호가 맞으면 계정 행, 아니면 None. 어느 쪽이 틀렸는지는 알려 주지 않는다."""
    user = find_user(connection, username)
    if user is None:
        check_password_hash(_DUMMY_HASH, password)
        return None
    return user if check_password_hash(user["password_hash"], password) else None
