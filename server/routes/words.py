#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-11-25 - Smart Voca - 단어 목록·등록·수정·삭제·검색 라우트 (VOCA-FR-001, 002, 004)
# 파일 위치: server/routes/words.py (261202 app.py 에서 분리, ADR-023)

from flask import Blueprint, abort, flash, redirect, render_template, request

from repositories import words
from routes import open_db

bp = Blueprint("words", __name__)


@bp.get("/words")
def word_list():
    query = request.args.get("q", "")
    page = request.args.get("page", 1, type=int)
    with open_db() as connection:
        result = words.search_words(connection, query, page)
    return render_template("words.html", result=result, query=query)


@bp.post("/words")
def word_add():
    word, meaning = request.form.get("word", ""), request.form.get("meaning", "")
    if not word.strip() or not meaning.strip():
        flash("영단어와 뜻을 모두 입력해 주세요.", "error")
        return redirect("/words")
    try:
        with open_db() as connection:
            words.add_word(connection, word, meaning)
        flash(f"'{word.strip()}' 을(를) 등록했습니다.", "ok")
    except words.DuplicateWordError as error:
        flash(f"'{word.strip()}' 은(는) 이미 등록된 단어입니다. 뜻을 바꾸려면 수정하세요.", "error")
        return redirect(f"/words/{error.existing_id}/edit")
    return redirect("/words")


@bp.get("/words/<int:word_id>/edit")
def word_edit(word_id: int):
    with open_db() as connection:
        word = words.get_word(connection, word_id)
    if word is None:
        abort(404)
    return render_template("word_edit.html", word=word)


@bp.post("/words/<int:word_id>/edit")
def word_update(word_id: int):
    word, meaning = request.form.get("word", ""), request.form.get("meaning", "")
    if not word.strip() or not meaning.strip():
        flash("영단어와 뜻을 모두 입력해 주세요.", "error")
        return redirect(f"/words/{word_id}/edit")
    try:
        with open_db() as connection:
            if words.get_word(connection, word_id) is None:
                abort(404)
            words.update_word(connection, word_id, word, meaning)
    except words.DuplicateWordError:
        flash(f"'{word.strip()}' 은(는) 다른 단어로 이미 등록되어 있습니다.", "error")
        return redirect(f"/words/{word_id}/edit")
    flash(f"'{word.strip()}' 을(를) 수정했습니다.", "ok")
    return redirect("/words")


@bp.post("/words/<int:word_id>/delete")
def word_delete(word_id: int):
    with open_db() as connection:
        word = words.get_word(connection, word_id)
        if word is None:
            abort(404)
        words.delete_word(connection, word_id)
    flash(f"'{word['word']}' 을(를) 삭제했습니다.", "ok")
    return redirect("/words")
