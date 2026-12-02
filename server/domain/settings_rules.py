#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 계정별 설정 항목의 기본값·범위·검증 (VOCA-FR-061, 062)
# 파일 위치: server/domain/settings_rules.py
# 규칙 상세: ai-agent/claude/update/261202_아키텍처설계서.md §4, §5.4
# DB 에는 문자열로 저장하고, 이 모듈이 정수·선택값으로 바꾼다. 화면·DB 를 모르는 순수 함수만 둔다.

from collections.abc import Mapping
from dataclasses import dataclass

DIRECTION_CHOICES = {"en_ko": "영 → 한", "ko_en": "한 → 영", "mix": "섞기"}
FORMAT_CHOICES = {"short": "단답형", "choice": "4지선다", "mix": "섞기"}


@dataclass(frozen=True)
class SettingSpec:
    key: str
    label: str
    default: int | str
    minimum: int | None = None      # 정수 항목의 범위
    maximum: int | None = None
    choices: Mapping[str, str] | None = None   # 선택 항목의 값 → 화면 이름
    editable: bool = True           # 설정 화면에서 바꾸는 항목인지 (current_day 는 암기 진도가 바꾼다)

    @property
    def is_choice(self) -> bool:
        return self.choices is not None


SETTING_SPECS: dict[str, SettingSpec] = {
    spec.key: spec
    for spec in (
        SettingSpec("current_day", "현재 일차", 1, minimum=1, editable=False),
        SettingSpec("daily_count", "하루 새 단어 수", 10, minimum=5, maximum=50),
        SettingSpec("review_ratio", "복습 비율 (%)", 30, minimum=0, maximum=100),
        SettingSpec("exam_count", "시험 문제 수", 10, minimum=5, maximum=50),
        SettingSpec("exam_direction", "시험 방향", "mix", choices=DIRECTION_CHOICES),
        SettingSpec("exam_format", "시험 형식", "choice", choices=FORMAT_CHOICES),
    )
}
EDITABLE_KEYS = tuple(key for key, spec in SETTING_SPECS.items() if spec.editable)


def default_settings() -> dict[str, int | str]:
    return {key: spec.default for key, spec in SETTING_SPECS.items()}


def _parse_value(spec: SettingSpec, raw: str) -> tuple[int | str | None, str | None]:
    """문자열 하나를 검사해 (값, None) 또는 (None, 오류 문구)."""
    text = raw.strip()
    if spec.is_choice:
        if text in spec.choices:
            return text, None
        return None, f"{spec.label}: 보기 중에서 골라 주세요."
    try:
        number = int(text)
    except ValueError:
        return None, f"{spec.label}: 숫자를 입력해 주세요."
    if spec.minimum is not None and number < spec.minimum:
        return None, _range_message(spec)
    if spec.maximum is not None and number > spec.maximum:
        return None, _range_message(spec)
    return number, None


def _range_message(spec: SettingSpec) -> str:
    if spec.maximum is None:
        return f"{spec.label}: {spec.minimum} 이상이어야 합니다."
    return f"{spec.label}: {spec.minimum}~{spec.maximum} 사이로 입력해 주세요."


def parse_stored_settings(stored: Mapping[str, str]) -> dict[str, int | str]:
    """DB 에서 읽은 문자열을 값으로 바꾼다. 없거나 망가진 값은 기본값으로 채운다."""
    values = default_settings()
    for key, spec in SETTING_SPECS.items():
        if key in stored:
            value, error = _parse_value(spec, stored[key])
            if error is None:
                values[key] = value
    return values


def validate_settings(form: Mapping[str, str]) -> tuple[dict[str, int | str], dict[str, str]]:
    """설정 화면에서 보낸 값 검사. (저장할 값, 항목별 오류). 오류가 하나라도 있으면 저장하지 않는다."""
    values: dict[str, int | str] = {}
    errors: dict[str, str] = {}
    for key in EDITABLE_KEYS:
        value, error = _parse_value(SETTING_SPECS[key], form.get(key, ""))
        if error is None:
            values[key] = value
        else:
            errors[key] = error
    return values, errors


def review_count(daily_count: int, review_ratio: int) -> int:
    """하루 복습 단어 수 = 반올림(하루 새 단어 수 × 비율). 0.5 는 올린다 (파이썬 round 는 짝수 쪽으로 반올림)."""
    return (daily_count * review_ratio + 50) // 100
