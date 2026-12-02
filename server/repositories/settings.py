#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 앱 상태(settings)와 계정별 설정(user_settings) 읽기·쓰기 (VOCA-FR-062)
# 파일 위치: server/repositories/settings.py (get_setting·set_setting 은 db.py 에서 이동, ADR-023)

import sqlite3
from collections.abc import Mapping

from domain.settings_rules import parse_stored_settings

# ── 앱 전체 상태 (예: starter_seeded). 단어 목록이 공유라 계정과 무관하다 ──


def get_setting(connection: sqlite3.Connection, key: str) -> str | None:
    row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def set_setting(connection: sqlite3.Connection, key: str, value: str) -> None:
    connection.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, value),
    )


# ── 계정별 설정 (ADR-028) ──


def load_user_settings(connection: sqlite3.Connection, user_id: int) -> dict[str, int | str]:
    """저장된 값에 기본값을 채워 돌려준다. 처음 가입한 계정은 모두 기본값."""
    rows = connection.execute("SELECT key, value FROM user_settings WHERE user_id = ?", (user_id,))
    return parse_stored_settings({row["key"]: row["value"] for row in rows})


def save_user_settings(connection: sqlite3.Connection, user_id: int, values: Mapping[str, int | str]) -> None:
    """검증을 마친 값만 받는다 (domain.settings_rules.validate_settings). 문자열로 바꿔 저장한다."""
    connection.executemany(
        "INSERT INTO user_settings (user_id, key, value) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value",
        [(user_id, key, str(value)) for key, value in values.items()],
    )
