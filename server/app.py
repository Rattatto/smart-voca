#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-11-25 - Smart Voca - Flask 앱 생성: 비밀키·DB 준비·첫 실행 적재, 화면 라우트(Blueprint) 등록
# 파일 위치: server/app.py
# 구조: 라우트(routes/) → 도메인(domain/)·저장소(repositories/) → db.py. 상세: 261202_아키텍처설계서.md (ADR-023)

import os
import secrets
from datetime import timedelta

from flask import Flask, flash, redirect

import db
from repositories import words
from routes import auth, exam, home, settings, stats, study, words as word_routes

MAX_UPLOAD_BYTES = 20 * 1024 * 1024   # 학교 서버 업로드 한도와 같게


def create_app() -> Flask:
    """앱 팩토리. 테스트에서는 DB_PATH 를 임시 파일로 바꿔 새 앱을 만든다."""
    app = Flask(__name__)
    # R-08: 세션 키는 환경변수로 받고, 없으면 기동할 때마다 무작위로 만든다
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
    app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
    # 로그인 세션 쿠키 (ADR-027). Lax: 다른 사이트에서 보낸 POST 에는 쿠키가 붙지 않는다 (CSRF 방지)
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)
    app.config["DB_PATH"] = db.resolve_db_path()
    db.init_db(app.config["DB_PATH"])
    with db.connect(app.config["DB_PATH"]) as connection:
        words.seed_starter_words(connection)

    # auth 를 먼저 등록한다: 로그인 필수 검사(before_app_request)가 모든 화면 앞에서 돈다
    for blueprint in (auth.bp, home.bp, study.bp, exam.bp, stats.bp, word_routes.bp, settings.bp):
        app.register_blueprint(blueprint)

    @app.errorhandler(413)
    def upload_too_large(_error):
        flash("파일이 너무 큽니다 (20MB 까지).", "error")
        return redirect("/settings")

    return app


# gunicorn 이 "app:app" 으로 이 객체를 찾는다
app = create_app()

if __name__ == "__main__":
    # 개발 PC 확인용. 서버에서는 Dockerfile 의 gunicorn 으로 띄운다 (R-14)
    app.run(host="127.0.0.1", port=8080)
