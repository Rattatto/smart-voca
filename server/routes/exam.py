#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 시험: 조건 고르기, 문항 생성, 채점·저장, 회차 결과 (VOCA-FR-021~026, 043)
# 파일 위치: server/routes/exam.py
# 흐름: 아키텍처 설계서 §5.2. 문항은 폼 숨은 값(단어 id, 방향, 형식)으로 왕복하고 정답은 채점 때 DB 에서 읽는다 (ADR-024)

import random

from flask import Blueprint, abort, flash, g, redirect, render_template, request

import clock
from domain.exam_builder import (
    DIRECTION_OPTIONS, FORMAT_OPTIONS, build_questions, pick_exam_words, resolve_count, resolve_option,
)
from domain.grading import DIRECTIONS, FORMATS, grade, prompt_text
from domain.settings_rules import DIRECTION_CHOICES, FORMAT_CHOICES, SETTING_SPECS
from repositories import exams as exams_repo
from repositories import settings as settings_repo
from repositories import study as study_repo
from repositories import words as words_repo
from routes import open_db

bp = Blueprint("exam", __name__)

COUNT_SPEC = SETTING_SPECS["exam_count"]   # 문제 수 범위는 설정과 같다 (5~50)


@bp.get("/exam")
def exam_setup():
    user_id = g.user["id"]
    with open_db() as connection:
        settings = settings_repo.load_user_settings(connection, user_id)
        recent = exams_repo.recent_exams(connection, user_id)
        studied = study_repo.count_studied_words(connection, user_id)
        total = words_repo.count_words(connection)
    return render_template(
        "exam_setup.html", settings=settings, recent=recent, studied=studied, total=total,
        count_spec=COUNT_SPEC, direction_choices=DIRECTION_CHOICES, format_choices=FORMAT_CHOICES,
    )


@bp.get("/exam/new")
def exam_new():
    user_id = g.user["id"]
    with open_db() as connection:
        settings = settings_repo.load_user_settings(connection, user_id)
        # 범위 밖·모르는 값은 설정의 기본값으로 (설계서 §5.2 2단계)
        count = resolve_count(request.args.get("count", type=int), COUNT_SPEC.minimum, COUNT_SPEC.maximum,
                              settings["exam_count"])
        direction = resolve_option(request.args.get("direction"), DIRECTION_OPTIONS, settings["exam_direction"])
        question_format = resolve_option(request.args.get("format"), FORMAT_OPTIONS, settings["exam_format"])
        candidates = exams_repo.exam_candidates(connection, user_id, count)
        pool = exams_repo.answer_pool(connection)
        exam_no = exams_repo.next_exam_no(connection, user_id)
    if not candidates:
        flash("등록된 단어가 없어 시험을 낼 수 없습니다. 먼저 단어를 등록해 주세요.", "error")
        return redirect("/exam")
    # 시험은 볼 때마다 다른 문제가 나와야 하므로 씨앗을 고정하지 않는다
    rng = random.Random()
    picked = pick_exam_words(candidates, count, clock.now_kst().date(), rng)
    questions = build_questions([item.card for item in picked], pool, direction, question_format, rng)
    return render_template("exam_take.html", questions=questions, exam_no=exam_no, requested=count)


@bp.post("/exam/submit")
def exam_submit():
    user_id = g.user["id"]
    exam_no = request.form.get("exam_no", type=int)
    submitted = _read_questions(request.form)
    if exam_no is None or not submitted:
        flash("채점할 문항이 없습니다. 시험을 다시 시작해 주세요.", "error")
        return redirect("/exam")
    with open_db() as connection:
        words = exams_repo.words_by_ids(connection, [item[0] for item in submitted])
        graded = [
            grade(direction, question_format, answer, word_id, words[word_id]["word"], words[word_id]["meaning"])
            for word_id, direction, question_format, answer in submitted
            if word_id in words   # 시험 보는 사이 지워진 단어는 뺀다
        ]
        saved = exams_repo.save_exam(connection, user_id, exam_no, graded)
    if not saved:
        # 새로고침·뒤로 가기로 다시 냈거나, 다른 탭에서 먼저 냈다. 기록은 한 번만 남는다
        flash("이미 제출된 시험입니다. 같은 답안은 다시 저장하지 않습니다.", "error")
        return redirect(f"/exam/{exam_no}" if graded else "/exam")
    return redirect(f"/exam/{exam_no}")


@bp.get("/exam/<int:exam_no>")
def exam_result(exam_no: int):
    with open_db() as connection:
        rows = exams_repo.exam_answers(connection, g.user["id"], exam_no)
    if not rows:
        abort(404)   # 없는 회차이거나 다른 계정의 회차
    items = [
        {
            "number": number,
            "prompt": prompt_text(row["direction"], row["word"], row["meaning"]),
            "direction": DIRECTION_CHOICES[row["direction"]],
            "format": FORMAT_CHOICES[row["question_format"]],
            "user_answer": row["user_answer"],
            "correct_answer": row["correct_answer"],
            "is_correct": bool(row["is_correct"]),
        }
        for number, row in enumerate(rows, start=1)
    ]
    correct = sum(item["is_correct"] for item in items)
    return render_template(
        "exam_result.html", exam_no=exam_no, items=items, correct=correct, total=len(items),
        wrong_items=[item for item in items if not item["is_correct"]], taken_at=rows[-1]["answered_at"],
    )


def _read_questions(form) -> list[tuple[int, str, str, str]]:
    """폼의 q<번호>_word / _direction / _format / _answer 를 (단어 id, 방향, 형식, 답) 목록으로.

    값이 망가진 문항과 같은 단어의 두 번째 문항은 버린다. 문항 수는 최대 문제 수까지만 읽는다.
    """
    questions: list[tuple[int, str, str, str]] = []
    seen: set[int] = set()
    for index in range(1, COUNT_SPEC.maximum + 1):
        raw_id = form.get(f"q{index}_word", "")
        if not raw_id:
            break
        direction = form.get(f"q{index}_direction", "")
        question_format = form.get(f"q{index}_format", "")
        if not raw_id.isdigit() or direction not in DIRECTIONS or question_format not in FORMATS:
            continue
        word_id = int(raw_id)
        if word_id in seen:
            continue
        seen.add(word_id)
        questions.append((word_id, direction, question_format, form.get(f"q{index}_answer", "")))
    return questions
