#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 회원 가입·로그인·로그아웃과 로그인 필수 검사 (VOCA-FR-041~043, ADR-027)
# 파일 위치: server/routes/auth.py
# 로그인 상태는 SECRET_KEY 로 서명한 세션 쿠키의 user_id 하나뿐이다. 서버 메모리를 쓰지 않아 워커 2개에서도 맞다 (ADR-024)

from flask import Blueprint, flash, g, redirect, render_template, request, session

from domain.accounts import validate_password, validate_username
from repositories import users
from routes import open_db

bp = Blueprint("auth", __name__)

# 로그인하지 않아도 열 수 있는 엔드포인트 (Flask 가 정적 파일에 붙이는 이름은 "static")
PUBLIC_ENDPOINTS = {"auth.login", "auth.login_submit", "auth.signup", "auth.signup_submit", "static"}


def _start_session(user_id: int) -> None:
    # 이전 세션 값을 버리고 새로 시작한다 (로그인 전 세션을 그대로 이어 쓰지 않게)
    session.clear()
    session["user_id"] = user_id
    session.permanent = True   # 브라우저를 닫아도 PERMANENT_SESSION_LIFETIME 동안 유지


@bp.before_app_request
def load_current_user():
    """모든 요청 전에 로그인한 계정을 g.user 에 둔다. 로그인 안 했으면 /login 으로 보낸다."""
    g.user = None
    user_id = session.get("user_id")
    if user_id is not None:
        with open_db() as connection:
            g.user = users.get_user(connection, user_id)
        if g.user is None:
            session.clear()   # DB 를 새로 만들었거나 계정이 지워졌다
    if g.user is None and request.endpoint not in PUBLIC_ENDPOINTS:
        # 없는 주소(endpoint None)도 로그인부터 하게 한다. 주소는 / 로 시작 (R-04)
        return redirect("/login")
    return None


@bp.get("/signup")
def signup():
    if g.user is not None:
        return redirect("/")
    return render_template("signup.html", username="")


@bp.post("/signup")
def signup_submit():
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    password_confirm = request.form.get("password_confirm", "")
    error = validate_username(username) or validate_password(password, password_confirm)
    if error is None:
        try:
            with open_db() as connection:
                user_id = users.create_user(connection, username, password)
        except users.DuplicateUserError:
            error = "이미 쓰고 있는 아이디입니다."
    if error is not None:
        flash(error, "error")
        # 비밀번호는 다시 채워 보내지 않는다
        return render_template("signup.html", username=username.strip()), 400
    _start_session(user_id)
    flash(f"{username.strip()} 님, 가입을 환영합니다.", "ok")
    return redirect("/")


@bp.get("/login")
def login():
    if g.user is not None:
        return redirect("/")
    return render_template("login.html", username="")


@bp.post("/login")
def login_submit():
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    with open_db() as connection:
        user = users.verify_login(connection, username, password)
    if user is None:
        flash("아이디 또는 비밀번호가 맞지 않습니다.", "error")
        return render_template("login.html", username=username.strip()), 401
    _start_session(user["id"])
    return redirect("/")


@bp.post("/logout")
def logout():
    session.clear()
    flash("로그아웃했습니다.", "ok")
    return redirect("/login")
