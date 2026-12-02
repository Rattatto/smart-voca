#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 첫 화면 라우트 (app.py 에서 분리, ADR-023)
# 파일 위치: server/routes/home.py

from flask import Blueprint, render_template

from repositories import words
from routes import open_db

bp = Blueprint("home", __name__)


@bp.get("/")
def index():
    with open_db() as connection:
        word_count = words.count_words(connection)
    return render_template("index.html", word_count=word_count)
