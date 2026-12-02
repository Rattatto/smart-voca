#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 회원 가입 입력 규칙: 아이디·비밀번호 검사 (VOCA-FR-041)
# 파일 위치: server/domain/accounts.py
# 규칙 상세: ai-agent/claude/update/261202_아키텍처설계서.md §5.5

import re

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,20}$")
PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 64


def normalize_username(username: str) -> str:
    """앞뒤 공백만 지운다. 대소문자 구분 없는 중복 검사는 DB(COLLATE NOCASE)가 맡는다."""
    return username.strip()


def validate_username(username: str) -> str | None:
    """문제가 있으면 화면에 보여 줄 문구, 없으면 None."""
    if not USERNAME_PATTERN.fullmatch(normalize_username(username)):
        return "아이디는 영문, 숫자, _ 로 3~20자입니다."
    return None


def validate_password(password: str, password_confirm: str) -> str | None:
    # 비밀번호는 공백도 그대로 쓴다 (사용자가 넣은 값을 바꾸지 않는다)
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        return f"비밀번호는 {PASSWORD_MIN_LENGTH}~{PASSWORD_MAX_LENGTH}자입니다."
    if password != password_confirm:
        return "비밀번호 확인이 일치하지 않습니다."
    return None
