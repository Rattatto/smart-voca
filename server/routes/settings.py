#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-11-25 - Smart Voca - 설정 화면과 CSV 가져오기 라우트 (VOCA-FR-003, 설정 항목은 VOCA-FR-061 에서 추가)
# 파일 위치: server/routes/settings.py (261202 app.py 에서 분리, ADR-023)

from flask import Blueprint, flash, redirect, render_template, request

from domain.csv_import import CsvFormatError, decode_csv_bytes, parse_word_csv
from repositories import words
from routes import open_db

bp = Blueprint("settings", __name__)


@bp.get("/settings")
def settings():
    return render_template("settings.html", report=None)


@bp.post("/settings/import")
def settings_import():
    upload = request.files.get("csv_file")
    if upload is None or not upload.filename:
        flash("가져올 CSV 파일을 골라 주세요.", "error")
        return redirect("/settings")
    try:
        # 서버는 /data, /tmp 에만 쓸 수 있으므로 파일로 저장하지 않고 메모리에서 처리한다
        parsed = parse_word_csv(decode_csv_bytes(upload.read()))
    except CsvFormatError as error:
        flash(str(error), "error")
        return redirect("/settings")
    summary = None
    if not parsed.missing_columns:
        with open_db() as connection:
            summary = words.import_words(connection, parsed.items)
    report = {"file_name": upload.filename, "parsed": parsed, "summary": summary}
    return render_template("settings.html", report=report)
