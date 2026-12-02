#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 라우트 계층 공통 도우미 (ADR-023)
# 파일 위치: server/routes/__init__.py
# 주소는 "/words" 처럼 / 로 시작하는 문자열로 쓴다. 학교 서버 nginx 가 앞에 /2026/voca-<학번>/ 을 붙인다 (R-04)

from flask import current_app

import db


def open_db():
    """요청마다 새 연결. with 블록이 끝나면 commit(예외면 rollback) 후 닫힌다.

    워커가 2개라 연결이나 화면 상태를 전역에 두지 않는다 (ADR-024).
    """
    return db.connect(current_app.config["DB_PATH"])
