#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 첫 화면 라우트: 현재 일차, 외운 단어 수 / 전체 (app.py 에서 분리, ADR-023)
# 파일 위치: server/routes/home.py

from flask import Blueprint, g, render_template

from repositories import settings as settings_repo
from repositories import study as study_repo
from repositories import words
from routes import open_db

bp = Blueprint("home", __name__)


@bp.get("/")
def index():
    with open_db() as connection:
        word_count = words.count_words(connection)
        settings = settings_repo.load_user_settings(connection, g.user["id"])
        studied = study_repo.count_studied_words(connection, g.user["id"])
    return render_template("index.html", word_count=word_count, settings=settings, studied=studied)
