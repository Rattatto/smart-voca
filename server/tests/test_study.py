#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 암기: 일차 구성 규칙과 화면·완료 기록·계정 분리 테스트 (VOCA-FR-011~014, 043)
# 파일 위치: server/tests/test_study.py
# 2026-12-02 추가 (ADR-030): 따라 쓰기 칸, 오늘의 TIP, 완료하고 시험 보기
# 2026-12-02 추가 (ADR-031): 예문 빈칸 규칙과 화면 (VOCA-FR-012)

import os
import random
import re
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.example_blank import ExampleBlank, blank_example, typing_rounds  # noqa: E402
from domain.function_words import FunctionWordTip, daily_tip, parse_tips  # noqa: E402
from domain.study_plan import KIND_NEW, KIND_PREVIOUS, KIND_WRONG, WordCard, build_day_plan  # noqa: E402

PASSWORD = "password123"


def cards(start, count):
    return [WordCard(word_id=i, word=f"w{i}", meaning=f"뜻{i}") for i in range(start, start + count)]


class DayPlanRuleTest(unittest.TestCase):
    def plan(self, new, previous, wrong, daily=10, ratio=30, seed=1):
        return build_day_plan(1, new, previous, wrong, daily, ratio, random.Random(seed))

    def kinds(self, plan):
        return [item.kind for item in plan.cards]

    def test_new_words_first_then_reviews(self):
        plan = self.plan(cards(100, 20), cards(1, 10), cards(50, 5))
        # 새 10 + 복습 3 (전날 2 = 올림(3/2), 오답 1)
        self.assertEqual(self.kinds(plan), [KIND_NEW] * 10 + [KIND_PREVIOUS] * 2 + [KIND_WRONG])
        self.assertEqual([c.card.word_id for c in plan.cards[:10]], list(range(100, 110)))
        self.assertEqual(plan.cards[-1].card.word_id, 50)   # 오답은 많이 틀린 순(목록 앞)부터

    def test_missing_wrong_words_filled_from_previous(self):
        plan = self.plan(cards(100, 10), cards(1, 10), [])
        self.assertEqual(self.kinds(plan).count(KIND_PREVIOUS), 3)

    def test_missing_previous_filled_from_wrong(self):
        plan = self.plan(cards(100, 10), [], cards(50, 5))
        self.assertEqual(self.kinds(plan).count(KIND_WRONG), 3)

    def test_no_duplicates_between_groups(self):
        # 같은 단어가 전날 단어이면서 오답이면 한 번만 나온다
        overlap = cards(1, 3)
        plan = self.plan(cards(100, 10), overlap, overlap, ratio=100)
        ids = [c.card.word_id for c in plan.cards]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(plan.review_count, 3)

    def test_ratio_zero_means_no_review(self):
        plan = self.plan(cards(100, 10), cards(1, 10), cards(50, 5), ratio=0)
        self.assertEqual(plan.review_count, 0)

    def test_review_only_when_all_words_learned(self):
        plan = self.plan([], cards(1, 10), [])
        self.assertEqual(plan.new_count, 0)
        self.assertEqual(plan.review_count, 3)

    def test_same_seed_same_plan(self):
        first = self.plan(cards(100, 10), cards(1, 10), [], seed="study-1-2")
        second = self.plan(cards(100, 10), cards(1, 10), [], seed="study-1-2")
        self.assertEqual(first, second)


class ExampleBlankRuleTest(unittest.TestCase):
    # VOCA-FR-012, ADR-031: 예문에서 단어 자리를 찾아 비운다
    def test_base_form_split_into_before_answer_after(self):
        blank = blank_example("go", "Let's go grab some lunch.", "점심 먹으러 가자.")
        self.assertEqual(blank, ExampleBlank("Let's ", "go", " grab some lunch.", "점심 먹으러 가자."))

    def test_keeps_sentence_case_of_answer(self):
        self.assertEqual(blank_example("come", "Come over to my place.").answer, "Come")

    def test_whole_word_only(self):
        # good 안의 go 는 빈칸이 아니다
        self.assertEqual(blank_example("go", "Good, let's go.").before, "Good, let's ")
        self.assertIsNone(blank_example("go", "That sounds good."))

    def test_regular_inflections(self):
        cases = {
            ("happen", "What happened to your phone?"): "happened",
            ("learn", "I'm learning to cook."): "learning",
            ("make", "She is making dinner."): "making",
            ("worry", "He worried all night."): "worried",
            ("stop", "The bus stopped here."): "stopped",
            ("watch", "She watches movies."): "watches",
        }
        for (word, sentence), answer in cases.items():
            with self.subTest(word=word):
                self.assertEqual(blank_example(word, sentence).answer, answer)

    def test_base_form_preferred_over_inflection(self):
        self.assertEqual(blank_example("go", "He goes there, so I go too.").answer, "go")

    def test_not_found_or_empty_returns_none(self):
        self.assertIsNone(blank_example("go", "We went home."))     # 불규칙 변화는 못 찾음
        self.assertIsNone(blank_example("say", None))
        self.assertIsNone(blank_example("say", "  "))

    def test_phrase_word(self):
        self.assertEqual(blank_example("pick up", "Can you pick up the kids?").answer, "pick up")

    def test_rounds_repeat_single_example(self):
        rounds = typing_rounds("go", [("Let's go.", "가자.")])
        self.assertEqual(len(rounds), 2)
        self.assertEqual(rounds[0], rounds[1])

    def test_rounds_use_two_different_examples(self):
        rounds = typing_rounds("go", [("We went home.", None), ("Let's go.", None), ("Go now.", None)])
        self.assertEqual([r.answer for r in rounds], ["go", "Go"])     # 빈칸을 못 만든 예문은 건너뜀

    def test_every_starter_verb_has_blankable_example(self):
        # 임시 동사 120개 모두 예문 빈칸으로 학습한다 (예문이 빠지거나 단어가 예문에 없으면 실패)
        import csv
        seed = Path(__file__).resolve().parent.parent / "seed" / "starter_verbs.csv"
        rows = list(csv.DictReader(seed.open(encoding="utf-8")))
        self.assertEqual(len(rows), 120)
        missing = [r["word"] for r in rows if not (r["example_ko"] and blank_example(r["word"], r["example_en"]))]
        self.assertEqual(missing, [])

    def test_no_usable_example_means_word_typing(self):
        self.assertEqual(typing_rounds("say", [(None, None)]), [])


class FunctionWordTipTest(unittest.TestCase):
    SERVER_CSV = Path(__file__).resolve().parent.parent / "seed" / "function_words.csv"
    WEB_CSV = Path(__file__).resolve().parent.parent.parent / "web" / "public" / "function_words.csv"

    def test_parse_keeps_third_column_whole(self):
        tips = parse_tips("word,category,tip_ko\na,관사,처음 말하는 것 (a book)\n\nthe,관사,하나뿐, 이미 아는 것\n")
        self.assertEqual(tips[0], FunctionWordTip("a", "관사", "처음 말하는 것 (a book)"))
        self.assertEqual(tips[1].tip_ko, "하나뿐, 이미 아는 것")   # 앞 쉼표 두 개로만 나눈다 (웹과 같음)
        with self.assertRaises(ValueError):
            parse_tips("word,category,tip_ko\nbroken\n")

    def test_daily_tip_rule_same_as_web(self):
        tips = [FunctionWordTip(str(i), "c", "t") for i in range(7)]
        self.assertEqual(daily_tip(tips, "1970-01-01").word, "0")
        self.assertEqual(daily_tip(tips, "1970-01-09").word, "1")   # 8일 % 7
        self.assertEqual(daily_tip(tips, "2026-12-02"), daily_tip(tips, "2026-12-02"))
        self.assertIsNone(daily_tip([], "2026-12-02"))

    def test_server_copy_matches_web(self):
        self.assertTrue(parse_tips(self.SERVER_CSV.read_text(encoding="utf-8")))
        if not self.WEB_CSV.exists():
            self.skipTest("web/ 이 없는 환경 (서버 이미지)")
        self.assertEqual(self.SERVER_CSV.read_text(encoding="utf-8"), self.WEB_CSV.read_text(encoding="utf-8"))


class StudyPageTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "voca.db"
        os.environ["DB_PATH"] = str(self.db_path)
        import app as app_module
        self.app = app_module.create_app()
        self.alice = self.new_client("alice")

    def tearDown(self):
        os.environ.pop("DB_PATH", None)
        self.temp_dir.cleanup()

    def new_client(self, username):
        client = self.app.test_client()
        client.post("/signup", data={"username": username, "password": PASSWORD, "password_confirm": PASSWORD})
        return client

    def query(self, sql, params=()):
        with closing(sqlite3.connect(self.db_path)) as connection:
            return connection.execute(sql, params).fetchall()

    def user_id(self, username):
        return self.query("SELECT id FROM users WHERE username = ?", (username,))[0][0]

    def page(self, client):
        html = client.get("/study").get_data(as_text=True)
        day_no = int(re.search(r'name="day_no" value="(\d+)"', html).group(1)) if 'name="day_no"' in html else None
        word_ids = [int(v) for v in re.findall(r'name="word_id" value="(\d+)"', html)]
        return html, day_no, word_ids

    def complete(self, client):
        html, day_no, word_ids = self.page(client)
        return client.post("/study/complete", data={"day_no": day_no, "word_id": word_ids}), word_ids

    def test_day1_shows_first_ten_new_words(self):
        html, day_no, word_ids = self.page(self.alice)
        self.assertEqual(day_no, 1)
        self.assertEqual(len(word_ids), 10)              # 기본 하루 10개, 1일차는 복습 없음
        self.assertIn(">go<", html)                      # 빈도 순위 1번이 첫 카드
        self.assertIn("1일차 완료", html)
        self.assertIn('src="/static/study.js"', html)
        self.assertEqual(html.count('class="study-input'), 20)   # 카드마다 따라 쓰기 칸 2개 (JS 가 보이게 함)
        self.assertIn("오늘의 TIP", html)
        self.assertIn('class="tip-word"', html)

    def test_example_blank_cards(self):
        # VOCA-FR-012, ADR-031: 예문이 있는 9개는 예문 빈칸 2회, 예문이 없는 단어(say 예문을 지움)는 영단어 빈칸 2개
        with closing(sqlite3.connect(self.db_path)) as connection, connection:
            connection.execute("UPDATE words SET example_en = NULL, example_ko = NULL WHERE word = 'say'")
        html, _day_no, _word_ids = self.page(self.alice)
        self.assertEqual(html.count("study-input-inline"), 18)
        self.assertEqual(html.count('class="study-round"'), 18)
        self.assertEqual(html.count('class="study-round" hidden'), 9)   # 2회차는 JS 가 뜸을 들인 뒤 연다
        self.assertIn("Let&#39;s <span class=\"study-slot\">", html)
        self.assertIn('data-answer="go" placeholder="go"', html)
        self.assertIn("</span> grab some lunch.</p>", html)
        self.assertIn('data-answer="Come"', html)                      # 문장 첫 글자 대문자 그대로
        self.assertEqual(html.count('class="study-input" type="text" lang="en" data-answer="say"'), 2)

    def test_complete_then_go_to_exam(self):
        html, day_no, word_ids = self.page(self.alice)
        response = self.alice.post("/study/complete", data={"day_no": day_no, "word_id": word_ids, "next": "exam"})
        self.assertEqual(response.headers["Location"], "/exam")
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 10)
        # 이미 완료한 일차를 다시 내면 시험이 아니라 암기 화면으로 (안내를 보이게)
        response = self.alice.post("/study/complete", data={"day_no": day_no, "word_id": word_ids, "next": "exam"})
        self.assertEqual(response.headers["Location"], "/study")
        # 정해진 값 말고는 무시한다
        _html, day_no, word_ids = self.page(self.alice)
        response = self.alice.post("/study/complete", data={"day_no": day_no, "word_id": word_ids, "next": "https://example.com"})
        self.assertEqual(response.headers["Location"], "/study")

    def test_complete_records_history_and_advances(self):
        response, word_ids = self.complete(self.alice)
        self.assertEqual(response.headers["Location"], "/study")
        rows = self.query("SELECT user_id, word_id, day_no, studied_at FROM study_records ORDER BY id")
        self.assertEqual(len(rows), 10)
        # VOCA-FR-014: 누가·언제·어느 단어·몇 일차
        self.assertEqual({row[0] for row in rows}, {self.user_id("alice")})
        self.assertEqual([row[1] for row in rows], word_ids)
        self.assertEqual({row[2] for row in rows}, {1})
        self.assertRegex(rows[0][3], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        self.assertIn("2일차", self.alice.get("/").get_data(as_text=True))

    def test_double_submit_records_once(self):
        _html, day_no, word_ids = self.page(self.alice)
        data = {"day_no": day_no, "word_id": word_ids}
        self.alice.post("/study/complete", data=data)
        self.alice.post("/study/complete", data=data)    # 새로고침·다른 탭
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 10)
        self.assertEqual(self.query("SELECT value FROM user_settings WHERE key = 'current_day'"), [("2",)])

    def test_day2_mixes_previous_and_wrong_words(self):
        _response, day1_ids = self.complete(self.alice)
        # 1일차 단어 중 하나를 시험에서 두 번 틀렸다고 넣는다
        wrong_id = day1_ids[-1]
        with closing(sqlite3.connect(self.db_path)) as connection:
            for exam_no in (1, 2):
                connection.execute(
                    "INSERT INTO exam_answers (user_id, exam_no, word_id, question_format, direction, is_correct, answered_at) "
                    "VALUES (?, ?, ?, 'short', 'ko_en', 0, '2026-12-02 10:00:00')",
                    (self.user_id("alice"), exam_no, wrong_id),
                )
            connection.commit()
        html, day_no, word_ids = self.page(self.alice)
        self.assertEqual(day_no, 2)
        self.assertEqual(len(word_ids), 13)              # 새 10 + 복습 3
        self.assertTrue(set(word_ids[:10]).isdisjoint(day1_ids))   # 새 단어는 안 외운 단어
        self.assertTrue(set(word_ids[10:]) <= set(day1_ids))       # 복습은 1일차 단어에서
        self.assertIn(wrong_id, word_ids[10:])
        self.assertIn("오답 복습", html)
        self.assertIn("전날 복습", html)
        # 새로고침해도 같은 카드
        self.assertEqual(self.page(self.alice)[2], word_ids)

    def test_progress_is_per_account(self):
        self.complete(self.alice)
        bob = self.new_client("bob")
        _html, day_no, word_ids = self.page(bob)
        self.assertEqual(day_no, 1)
        self.assertEqual(len(word_ids), 10)              # alice 가 외운 단어도 bob 에게는 새 단어
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records WHERE user_id = ?", (self.user_id("bob"),))[0][0], 0)

    def test_daily_count_setting_applies(self):
        self.alice.post("/settings", data={
            "daily_count": "5", "review_ratio": "0", "exam_count": "10",
            "exam_direction": "mix", "exam_format": "choice",
        })
        self.assertEqual(len(self.page(self.alice)[2]), 5)

    def test_bad_form_values_ignored(self):
        response = self.alice.post("/study/complete", data={"day_no": "1", "word_id": ["x", "999999"]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 0)
        self.assertEqual(self.query("SELECT COUNT(*) FROM user_settings WHERE key = 'current_day'")[0][0], 0)

    def test_stale_day_rejected(self):
        self.complete(self.alice)
        response = self.alice.post("/study/complete", data={"day_no": "1", "word_id": ["1"]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 10)

    def test_empty_word_list_message(self):
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute("DELETE FROM words")
            connection.commit()
        html = self.alice.get("/study").get_data(as_text=True)
        self.assertIn("등록된 단어가 없습니다", html)
        self.assertNotIn('action="/study/complete"', html)

    def test_study_needs_login(self):
        client = self.app.test_client()
        self.assertEqual(client.get("/study").headers["Location"], "/login")
        response = client.post("/study/complete", data={"day_no": "1", "word_id": ["1"]})
        self.assertEqual(response.headers["Location"], "/login")
        self.assertEqual(self.query("SELECT COUNT(*) FROM study_records")[0][0], 0)


if __name__ == "__main__":
    unittest.main()
