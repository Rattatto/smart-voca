#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 암기 화면과 일차 완료 (VOCA-FR-011~014, 043)
# 파일 위치: server/routes/study.py
# 흐름: 아키텍처 설계서 §5.1. 일차는 날짜가 아니라 진도 (ADR-025)
# 2026-12-02 변경 (ADR-030): 오늘의 TIP, 완료 후 시험으로 바로 가기(next=exam)
# 2026-12-02 변경 (ADR-031): 카드마다 예문 빈칸 따라 쓰기 2회분

import random
from functools import lru_cache
from pathlib import Path

from flask import Blueprint, flash, g, redirect, render_template, request

import clock
from domain.example_blank import typing_rounds
from domain.function_words import FunctionWordTip, daily_tip, parse_tips
from domain.study_plan import build_day_plan, plan_seed
from repositories import settings as settings_repo
from repositories import study as study_repo
from repositories import words as words_repo
from routes import open_db

bp = Blueprint("study", __name__)

# 자주 틀린 단어 후보는 복습 칸(최대 50)보다 넉넉히 읽는다
WRONG_CANDIDATE_LIMIT = 100
# 폼으로 받는 단어 id 상한: 새 단어 50 + 복습 50
MAX_CARDS_PER_DAY = 100
# 오늘의 TIP 원본. web/public/function_words.csv 를 복사한 것 (ADR-030)
FUNCTION_WORDS_PATH = Path(__file__).resolve().parent.parent / "seed" / "function_words.csv"


@bp.get("/study")
def study():
    user_id = g.user["id"]
    with open_db() as connection:
        settings = settings_repo.load_user_settings(connection, user_id)
        day_no = settings["current_day"]
        plan = build_day_plan(
            day_no=day_no,
            new_words=study_repo.unstudied_words(connection, user_id, settings["daily_count"]),
            previous_words=study_repo.words_first_studied_on(connection, user_id, day_no - 1),
            wrong_words=study_repo.frequently_wrong_words(connection, user_id, WRONG_CANDIDATE_LIMIT),
            daily_count=settings["daily_count"],
            review_ratio=settings["review_ratio"],
            rng=random.Random(plan_seed(user_id, day_no)),
        )
        studied = study_repo.count_studied_words(connection, user_id)
        total = words_repo.count_words(connection)
    tip = daily_tip(_function_word_tips(), clock.today_kst())
    # 지금은 단어마다 예문이 하나라 같은 예문을 두 번 쓴다. 예문이 늘면 이 목록에 더 넣는다 (ADR-031)
    rounds = {
        item.card.word_id: typing_rounds(item.card.word, [(item.card.example_en, item.card.example_ko)])
        for item in plan.cards
    }
    return render_template("study.html", plan=plan, studied=studied, total=total, tip=tip, rounds=rounds)


@bp.post("/study/complete")
def study_complete():
    user_id = g.user["id"]
    day_no = request.form.get("day_no", type=int)
    word_ids = _unique_ints(request.form.getlist("word_id"))[:MAX_CARDS_PER_DAY]
    if day_no is None or not word_ids:
        flash("완료할 카드가 없습니다.", "error")
        return redirect("/study")
    with open_db() as connection:
        word_ids = study_repo.existing_word_ids(connection, word_ids)
        done = bool(word_ids) and study_repo.complete_day(connection, user_id, day_no, word_ids)
    if done:
        flash(f"{day_no}일차 암기를 완료했습니다. 단어 {len(word_ids)}개를 기록했습니다.", "ok")
    else:
        # 다른 탭에서 이미 완료했거나 새로고침으로 다시 보낸 경우. 기록은 한 번만 남는다
        flash(f"{day_no}일차는 이미 완료되었습니다. 지금 일차를 보여 드립니다.", "error")
    # "완료하고 시험 보기" 버튼. 정해진 값만 받아 다른 주소로 보내지 않는다
    return redirect("/exam" if done and request.form.get("next") == "exam" else "/study")


@lru_cache(maxsize=1)
def _function_word_tips() -> list[FunctionWordTip]:
    """바뀌지 않는 파일이라 워커마다 한 번만 읽는다 (화면 상태가 아니므로 ADR-024 와 맞다). 파일이 없으면 TIP 없이."""
    try:
        return parse_tips(FUNCTION_WORDS_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []


def _unique_ints(values: list[str]) -> list[int]:
    """숫자가 아닌 값은 버리고, 순서를 지키며 중복을 뺀다."""
    seen: dict[int, None] = {}
    for value in values:
        if value.isdigit():
            seen.setdefault(int(value), None)
    return list(seen)
