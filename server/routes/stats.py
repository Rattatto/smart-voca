#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 통계 화면: 진도, 회차별·날짜별 정답률, 자주 틀리는 단어 (VOCA-FR-031~034, 043)
# 파일 위치: server/routes/stats.py
# 흐름: 아키텍처 설계서 §5.3. 저장소가 이력에서 집계하고, 라우트는 % 만 계산해 템플릿에 넘긴다

from flask import Blueprint, g, render_template

from domain.progress import percent
from repositories import settings as settings_repo
from repositories import stats as stats_repo
from repositories import study as study_repo
from repositories import words as words_repo
from routes import open_db

bp = Blueprint("stats", __name__)


def _with_percent(rows) -> list[dict]:
    """집계 행에 정답률 rate(0~100)를 붙인 dict 목록."""
    return [{**dict(row), "rate": percent(row["correct"], row["total"])} for row in rows]


@bp.get("/stats")
def stats_page():
    user_id = g.user["id"]
    with open_db() as connection:
        settings = settings_repo.load_user_settings(connection, user_id)
        studied = study_repo.count_studied_words(connection, user_id)
        total_words = words_repo.count_words(connection)
        totals = stats_repo.exam_totals(connection, user_id)
        by_exam = stats_repo.accuracy_by_exam(connection, user_id)
        by_date = stats_repo.accuracy_by_date(connection, user_id)
        wrong_words = stats_repo.most_wrong_words(connection, user_id)
    return render_template(
        "stats.html",
        current_day=settings["current_day"],
        studied=studied,
        total_words=total_words,
        studied_rate=percent(studied, total_words),
        exam_count=totals["exams"],
        answer_total=totals["total"],
        answer_correct=totals["correct"],
        overall_rate=percent(totals["correct"], totals["total"]),
        by_exam=_with_percent(by_exam),
        by_date=_with_percent(by_date),
        wrong_words=[
            {**dict(row), "rate": percent(row["exam_count"] - row["wrong_count"], row["exam_count"])}
            for row in wrong_words
        ],
        exam_limit=stats_repo.RECENT_EXAM_LIMIT,
        day_limit=stats_repo.RECENT_DAY_LIMIT,
        wrong_limit=stats_repo.WRONG_WORD_LIMIT,
    )
