#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-11-25 - Smart Voca - 설정 화면: 계정별 학습·시험 설정(VOCA-FR-061, 062)과 CSV 가져오기(VOCA-FR-003)
# 파일 위치: server/routes/settings.py (261202 app.py 에서 분리, ADR-023)

from flask import Blueprint, flash, g, redirect, render_template, request

from domain.csv_import import CsvFormatError, decode_csv_bytes, parse_word_csv
from domain.settings_rules import SETTING_SPECS, review_count, validate_settings
from repositories import settings as settings_repo
from repositories import words
from routes import open_db

bp = Blueprint("settings", __name__)


def _render(values, errors=None, report=None, status=200):
    return render_template(
        "settings.html",
        values=values,
        errors=errors or {},
        specs=SETTING_SPECS,
        review_example=None if errors else _review_example(values),
        report=report,
    ), status


def _review_example(values) -> int | None:
    # 오류가 있어 숫자가 아닌 값이 들어 있을 수 있다
    try:
        return review_count(int(values["daily_count"]), int(values["review_ratio"]))
    except (KeyError, TypeError, ValueError):
        return None


def _load_values():
    with open_db() as connection:
        return settings_repo.load_user_settings(connection, g.user["id"])


@bp.get("/settings")
def settings():
    return _render(_load_values())


@bp.post("/settings")
def settings_save():
    values, errors = validate_settings(request.form)
    if errors:
        # 하나라도 틀리면 아무것도 저장하지 않고, 입력한 값을 그대로 다시 보여 준다
        shown = _load_values() | {key: request.form.get(key, "") for key in errors} | values
        flash("고칠 항목이 있어 저장하지 않았습니다.", "error")
        return _render(shown, errors, status=400)
    with open_db() as connection:
        settings_repo.save_user_settings(connection, g.user["id"], values)
    flash("설정을 저장했습니다.", "ok")
    return redirect("/settings")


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
    return _render(_load_values(), report=report)
