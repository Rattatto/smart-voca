#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 시험: 조건 고르기, 문항 생성, 채점·저장, 회차 결과 (VOCA-FR-021~026, 043)
# 파일 위치: server/routes/exam.py
# 흐름: 아키텍처 설계서 §5.2. 문항은 폼 숨은 값(단어 id, 방향, 형식)으로 왕복하고 정답은 채점 때 DB 에서 읽는다 (ADR-024)
# 2026-12-02 변경 (ADR-030): 한 문제씩 보여 주고 답하면 바로 채점 결과를 보여 준다 (/exam/answer, /exam/next).
#   회차 상태(문항·보기·낸 답)는 계속 숨은 값으로 왕복하고, 저장은 마지막 /exam/submit 에서 한 번만 한다 (ADR-029 그대로)
# 2026-12-02 변경: 결과 화면의 Betty 가 오늘 본 회차면 점수에 반응하고, 오늘 일정이 끝났으면 done (Betty 설정서 §8)
# 2026-12-02 변경: 한 문제를 답하면 정답/오답 반응을 카드 대신 Betty 가 말한다 (answer_line, 설정서 §8.4)

import random
from dataclasses import dataclass

from flask import Blueprint, abort, flash, g, redirect, render_template, request

import clock
from domain.betty import answer_line, daily_line, exam_result_line
from domain.exam_builder import (
    CHOICE_OPTION_COUNT, DIRECTION_OPTIONS, FORMAT_OPTIONS, build_questions, pick_exam_words, resolve_count, resolve_option,
)
from domain.grading import DIRECTIONS, FORMAT_CHOICE, FORMATS, grade, prompt_text
from domain.settings_rules import DIRECTION_CHOICES, FORMAT_CHOICES, SETTING_SPECS
from repositories import daily_status
from repositories import exams as exams_repo
from repositories import settings as settings_repo
from repositories import study as study_repo
from repositories import words as words_repo
from routes import open_db

bp = Blueprint("exam", __name__)

COUNT_SPEC = SETTING_SPECS["exam_count"]   # 문제 수 범위는 설정과 같다 (5~50)


@dataclass(frozen=True)
class ExamItem:
    """폼 숨은 값으로 왕복하는 문항 하나. 정답은 들어 있지 않다 (ADR-024)."""
    number: int                       # 폼 이름의 번호 (q<번호>_...)
    word_id: int
    direction: str
    question_format: str
    options: tuple[str, ...] = ()     # 4지선다 보기
    answer: str | None = None         # 낸 답. 아직 안 냈으면 None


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
    items = [
        ExamItem(number=q.number, word_id=q.word_id, direction=q.direction, question_format=q.question_format, options=q.options)
        for q in questions
    ]
    return _render_step(exam_no, items, items[0], requested=count)


@bp.post("/exam/answer")
def exam_answer():
    """지금 문제 하나만 채점해 정답/오답을 보여 준다. 저장하지 않는다 (저장은 /exam/submit 에서 한 번)."""
    state = _read_state(request.form)
    if state is None:
        flash("시험 정보가 올바르지 않습니다. 시험을 다시 시작해 주세요.", "error")
        return redirect("/exam")
    exam_no, items, item = state
    if item.answer is None:
        return _render_step(exam_no, items, item)   # 답 없이 왔으면 같은 문제를 다시
    return _render_step(exam_no, items, item, answered=True)


@bp.post("/exam/next")
def exam_next():
    """다음 문제를 보여 준다. 숨은 값의 current 가 보여 줄 문제 번호다."""
    state = _read_state(request.form)
    if state is None:
        flash("시험 정보가 올바르지 않습니다. 시험을 다시 시작해 주세요.", "error")
        return redirect("/exam")
    exam_no, items, item = state
    return _render_step(exam_no, items, item)


@bp.post("/exam/submit")
def exam_submit():
    user_id = g.user["id"]
    exam_no = request.form.get("exam_no", type=int)
    submitted = [(item.word_id, item.direction, item.question_format, item.answer or "") for item in _read_items(request.form)]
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
        status = daily_status.load_daily_status(connection, g.user["id"])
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
    taken_at = rows[-1]["answered_at"]
    # 지난 회차를 다시 열었으면 점수 반응 대신 평소 대사 (오늘 회차일 때만 "방금 본 시험")
    if taken_at.startswith(clock.today_kst()):
        betty = exam_result_line(correct, len(items), status.studied_today)
    else:
        betty = daily_line(status.studied_today, status.examined_today)
    return render_template(
        "exam_result.html", exam_no=exam_no, items=items, correct=correct, total=len(items),
        wrong_items=[item for item in items if not item["is_correct"]], taken_at=taken_at, betty=betty,
    )


def _render_step(exam_no: int, items: list[ExamItem], item: ExamItem, *, answered: bool = False, requested: int | None = None):
    """문제 한 개 화면. answered 면 채점 결과와 다음 버튼, 아니면 답하는 칸.

    문제 글과 정답은 그릴 때마다 DB 에서 읽는다. 시험 중에 지워진 단어면 word 가 None 이라 건너뛰기 안내를 한다.
    """
    with open_db() as connection:
        word = exams_repo.words_by_ids(connection, [item.word_id]).get(item.word_id)
    position = items.index(item) + 1
    next_item = items[position] if position < len(items) else None
    result = None
    if answered and word is not None:
        result = grade(item.direction, item.question_format, item.answer or "", item.word_id, word["word"], word["meaning"])
    return render_template(
        "exam_take.html", exam_no=exam_no, items=items, item=item, position=position, total=len(items),
        requested=requested, word=word, answered=answered or word is None, result=result, next_item=next_item,
        prompt=prompt_text(item.direction, word["word"], word["meaning"]) if word is not None else None,
        # 답한 직후에는 Betty 가 정답/오답에 반응한다. 아니면 평소 대사(컨텍스트 프로세서)
        **({"betty": answer_line(result.is_correct, word["word"], word["meaning"])} if result is not None else {}),
    )


def _read_state(form) -> tuple[int, list[ExamItem], ExamItem] | None:
    """회차 번호, 문항 목록, 지금 문제(current). 하나라도 없거나 망가졌으면 None."""
    exam_no = form.get("exam_no", type=int)
    current = form.get("current", type=int)
    items = _read_items(form)
    item = next((each for each in items if each.number == current), None)
    if exam_no is None or item is None:
        return None
    return exam_no, items, item


def _read_items(form) -> list[ExamItem]:
    """폼의 q<번호>_word / _direction / _format / _option(여러 개) / _answer 를 문항 목록으로.

    값이 망가진 문항과 같은 단어의 두 번째 문항은 버린다. 문항 수는 최대 문제 수까지만 읽는다.
    """
    items: list[ExamItem] = []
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
        options = tuple(form.getlist(f"q{index}_option")[:CHOICE_OPTION_COUNT]) if question_format == FORMAT_CHOICE else ()
        items.append(ExamItem(
            number=index, word_id=word_id, direction=direction, question_format=question_format,
            options=options, answer=form.get(f"q{index}_answer"),
        ))
    return items
