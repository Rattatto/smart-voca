#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 2026-12-02 - Smart Voca - 시험: 가중치·출제·채점 규칙과 화면·저장·계정 분리 테스트 (VOCA-FR-021~026, 043)
# 파일 위치: server/tests/test_exam.py
# 2026-12-02 추가 (ADR-030): 한 문제씩 답하기·즉시 채점·마지막에 한 번 저장

import os
import random
import re
import sqlite3
import sys
import tempfile
import unittest
from collections import Counter
from contextlib import closing
from datetime import date
from html import unescape
from pathlib import Path

from werkzeug.datastructures import MultiDict

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from domain.exam_builder import (  # noqa: E402
    ExamCandidate, WordStats, build_questions, pick_exam_words, resolve_count, resolve_option, word_weight,
)
from domain.grading import grade, is_correct, meaning_parts, normalize_answer  # noqa: E402
from domain.study_plan import WordCard  # noqa: E402

PASSWORD = "password123"
TODAY = date(2026, 12, 2)


def cards(count, start=1):
    return [WordCard(word_id=i, word=f"word{i}", meaning=f"뜻{i}") for i in range(start, start + count)]


class WeightRuleTest(unittest.TestCase):
    def test_unseen_word(self):
        self.assertEqual(word_weight(WordStats(), TODAY), 4)            # 1 + 3

    def test_seen_today(self):
        self.assertEqual(word_weight(WordStats(1, 0, "2026-12-02"), TODAY), 1)

    def test_stale_word_capped_at_30_days(self):
        self.assertAlmostEqual(word_weight(WordStats(1, 0, "2026-11-22"), TODAY), 2.0)   # 10일 → +1
        self.assertAlmostEqual(word_weight(WordStats(1, 0, "2025-01-01"), TODAY), 4.0)   # 30일 상한 → +3

    def test_wrong_count_capped_at_5(self):
        self.assertEqual(word_weight(WordStats(3, 2, "2026-12-02"), TODAY), 5)          # 1 + 2×2
        self.assertEqual(word_weight(WordStats(9, 9, "2026-12-02"), TODAY), 11)         # 1 + 2×5


class PickRuleTest(unittest.TestCase):
    def candidates(self, stats_list):
        return [ExamCandidate(card, stats) for card, stats in zip(cards(len(stats_list)), stats_list)]

    def test_count_and_no_duplicates(self):
        picked = pick_exam_words(self.candidates([WordStats()] * 20), 10, TODAY, random.Random(1))
        ids = [item.card.word_id for item in picked]
        self.assertEqual(len(ids), 10)
        self.assertEqual(len(set(ids)), 10)

    def test_fewer_candidates_than_count(self):
        self.assertEqual(len(pick_exam_words(self.candidates([WordStats()] * 3), 10, TODAY, random.Random(1))), 3)

    def test_heavy_words_picked_more_often(self):
        # 단어 1: 자주 틀림(가중치 11), 단어 2~10: 오늘 맞힘(가중치 1). 한 개씩 2000번 뽑기
        stats = [WordStats(9, 9, "2026-12-02")] + [WordStats(1, 0, "2026-12-02")] * 9
        rng = random.Random(7)
        counts = Counter(pick_exam_words(self.candidates(stats), 1, TODAY, rng)[0].card.word_id for _ in range(2000))
        # 기대 비율 11/20 = 55%, 나머지 단어는 각 5%
        self.assertGreater(counts[1], 900)
        self.assertLess(max(counts[i] for i in range(2, 11)), 200)

    def test_same_seed_same_result(self):
        candidates = self.candidates([WordStats()] * 20)
        first = pick_exam_words(candidates, 5, TODAY, random.Random("x"))
        self.assertEqual(first, pick_exam_words(candidates, 5, TODAY, random.Random("x")))


class QuestionRuleTest(unittest.TestCase):
    def test_choice_has_answer_and_three_distinct_distractors(self):
        pool = cards(10)
        questions = build_questions(pool[:5], pool, "en_ko", "choice", random.Random(3))
        for question, card in zip(questions, pool):
            self.assertEqual(question.question_format, "choice")
            self.assertEqual(question.prompt, card.word)
            self.assertEqual(len(question.options), 4)
            self.assertEqual(len(set(question.options)), 4)
            self.assertIn(card.meaning, question.options)

    def test_ko_en_choice_options_are_words(self):
        pool = cards(6)
        question = build_questions(pool[:1], pool, "ko_en", "choice", random.Random(3))[0]
        self.assertEqual(question.prompt, "뜻1")
        self.assertIn("word1", question.options)
        self.assertTrue(all(option.startswith("word") for option in question.options))

    def test_choice_falls_back_to_short_with_few_words(self):
        pool = cards(3)
        questions = build_questions(pool, pool, "en_ko", "choice", random.Random(3))
        self.assertEqual({q.question_format for q in questions}, {"short"})
        self.assertEqual(questions[0].options, ())

    def test_same_meaning_not_offered_twice(self):
        # 뜻이 같은 단어가 여럿이면 보기 4개를 서로 다르게 만들 수 없다 → 단답형
        pool = [WordCard(i, f"w{i}", "가다") for i in range(1, 6)]
        question = build_questions(pool[:1], pool, "en_ko", "choice", random.Random(3))[0]
        self.assertEqual(question.question_format, "short")

    def test_mix_uses_both_directions_and_formats(self):
        pool = cards(40)
        questions = build_questions(pool, pool, "mix", "mix", random.Random(5))
        self.assertEqual({q.direction for q in questions}, {"en_ko", "ko_en"})
        self.assertEqual({q.question_format for q in questions}, {"short", "choice"})
        self.assertEqual([q.number for q in questions], list(range(1, 41)))

    def test_resolve_bad_values_to_default(self):
        self.assertEqual(resolve_count(None, 5, 50, 10), 10)
        self.assertEqual(resolve_count(4, 5, 50, 10), 10)
        self.assertEqual(resolve_count(51, 5, 50, 10), 10)
        self.assertEqual(resolve_count(50, 5, 50, 10), 50)
        self.assertEqual(resolve_option("up", ("en_ko", "ko_en", "mix"), "mix"), "mix")
        self.assertEqual(resolve_option("ko_en", ("en_ko", "ko_en", "mix"), "mix"), "ko_en")


class GradingRuleTest(unittest.TestCase):
    def test_meaning_parts(self):
        self.assertEqual(meaning_parts("얻다, 받다"), ["얻다", "받다"])
        self.assertEqual(meaning_parts("가져가다; 타다,"), ["가져가다", "타다"])

    def test_ko_en_short_ignores_case_and_spaces(self):
        self.assertTrue(is_correct("ko_en", "short", "  Look   For ", "look for", "찾다"))
        self.assertFalse(is_correct("ko_en", "short", "lookfor", "look for", "찾다"))
        self.assertFalse(is_correct("ko_en", "short", "go", "get", "얻다, 받다"))

    def test_en_ko_short_accepts_any_part(self):
        self.assertTrue(is_correct("en_ko", "short", "받다", "get", "얻다, 받다"))
        self.assertTrue(is_correct("en_ko", "short", "얻 다", "get", "얻다, 받다"))
        self.assertTrue(is_correct("en_ko", "short", "얻다, 받다", "get", "얻다, 받다"))
        self.assertFalse(is_correct("en_ko", "short", "얻", "get", "얻다, 받다"))

    def test_blank_is_wrong(self):
        self.assertFalse(is_correct("en_ko", "short", "   ", "get", "얻다"))
        self.assertFalse(is_correct("en_ko", "choice", "", "get", "얻다"))

    def test_choice_must_match_whole_answer(self):
        self.assertTrue(is_correct("en_ko", "choice", "얻다, 받다", "get", "얻다, 받다"))
        self.assertFalse(is_correct("en_ko", "choice", "받다", "get", "얻다, 받다"))

    def test_grade_keeps_correct_answer(self):
        result = grade("ko_en", "short", " Get ", 3, "get", "얻다")
        self.assertEqual((result.user_answer, result.correct_answer, result.is_correct), ("Get", "get", True))
        self.assertEqual(normalize_answer(" A  b "), "a b")


class ExamPageTest(unittest.TestCase):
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

    def word(self, word_id):
        return self.query("SELECT word, meaning FROM words WHERE id = ?", (word_id,))[0]

    def take(self, client, **params):
        """시험 화면을 열고 (html, exam_no, [(번호, 단어 id, 방향, 형식, 보기들)])."""
        html = client.get("/exam/new", query_string=params).get_data(as_text=True)
        exam_no = int(re.search(r'name="exam_no" value="(\d+)"', html).group(1))
        questions = []
        for number, word_id in re.findall(r'name="q(\d+)_word" value="(\d+)"', html):
            direction = re.search(rf'name="q{number}_direction" value="(\w+)"', html).group(1)
            question_format = re.search(rf'name="q{number}_format" value="(\w+)"', html).group(1)
            options = [unescape(o) for o in re.findall(rf'name="q{number}_option" value="([^"]*)"', html)]
            questions.append((int(number), int(word_id), direction, question_format, options))
        return html, exam_no, questions

    def hidden_fields(self, html):
        """화면의 숨은 값 전부 (한 화면에 폼이 하나뿐이다)."""
        return [(name, unescape(value)) for name, value in re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', html)]

    def answer(self, html, number, answer):
        """지금 화면의 숨은 값에 답을 더해 /exam/answer 로 보낸다."""
        data = MultiDict(self.hidden_fields(html) + [(f"q{number}_answer", answer)])
        return self.alice.post("/exam/answer", data=data).get_data(as_text=True)

    def answer_form(self, exam_no, questions, correct=True):
        data = {"exam_no": exam_no}
        for number, word_id, direction, question_format, _options in questions:
            word, meaning = self.word(word_id)
            data[f"q{number}_word"] = word_id
            data[f"q{number}_direction"] = direction
            data[f"q{number}_format"] = question_format
            right = meaning if direction == "en_ko" else word
            data[f"q{number}_answer"] = right if correct else "zzz"
        return data

    def test_setup_preselects_settings(self):
        self.alice.post("/settings", data={
            "daily_count": "10", "review_ratio": "30", "exam_count": "7",
            "exam_direction": "ko_en", "exam_format": "short",
        })
        html = self.alice.get("/exam").get_data(as_text=True)
        self.assertIn('name="count" type="number" value="7"', html)
        self.assertIn('value="ko_en" checked', html)
        self.assertIn('value="short" checked', html)
        self.assertIn('action="/exam/new"', html)

    def test_new_exam_count_direction_format(self):
        _html, exam_no, questions = self.take(self.alice, count=6, direction="ko_en", format="choice")
        self.assertEqual(exam_no, 1)
        self.assertEqual(len(questions), 6)
        self.assertEqual({q[2] for q in questions}, {"ko_en"})
        self.assertEqual({q[3] for q in questions}, {"choice"})
        self.assertTrue(all(len(q[4]) == 4 for q in questions))

    def test_bad_params_use_settings_defaults(self):
        _html, _exam_no, questions = self.take(self.alice, count=999, direction="up", format="essay")
        self.assertEqual(len(questions), 10)                       # 기본 문제 수
        self.assertEqual({q[3] for q in questions}, {"choice"})    # 기본 형식 4지선다

    def test_correct_answer_not_in_short_answer_html(self):
        html, _exam_no, questions = self.take(self.alice, count=10, direction="en_ko", format="short")
        for _number, word_id, *_rest in questions:
            _word, meaning = self.word(word_id)
            self.assertNotIn(meaning, html)                        # 정답(뜻)이 화면 소스에 없다 (ADR-024)

    def test_candidates_are_studied_words(self):
        studied = self.complete_day1()
        _html, _exam_no, questions = self.take(self.alice, count=5)
        self.assertTrue({q[1] for q in questions} <= set(studied))

    def test_submit_saves_each_answer_and_shows_score(self):
        _html, exam_no, questions = self.take(self.alice, count=5, direction="mix", format="short")
        data = self.answer_form(exam_no, questions)
        data["q1_answer"] = "zzz"                                  # 1번만 틀린다
        response = self.alice.post("/exam/submit", data=data)
        self.assertEqual(response.headers["Location"], "/exam/1")
        rows = self.query(
            "SELECT user_id, exam_no, word_id, question_format, direction, is_correct, user_answer, correct_answer, answered_at "
            "FROM exam_answers ORDER BY id"
        )
        self.assertEqual(len(rows), 5)                             # VOCA-FR-026: 문항 단위
        self.assertEqual({row[0] for row in rows}, {self.user_id("alice")})
        self.assertEqual([row[2] for row in rows], [q[1] for q in questions])
        self.assertEqual([row[5] for row in rows], [0, 1, 1, 1, 1])
        self.assertEqual(rows[0][6], "zzz")
        self.assertRegex(rows[0][8], r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
        page = self.alice.get("/exam/1").get_data(as_text=True)
        self.assertIn("<strong>4</strong> / 5", page)
        self.assertIn("틀린 문항 1개", page)
        self.assertIn(rows[0][7], page)                            # 정답 표시

    def test_double_submit_saved_once(self):
        _html, exam_no, questions = self.take(self.alice, count=5)
        data = self.answer_form(exam_no, questions)
        self.alice.post("/exam/submit", data=data)
        response = self.alice.post("/exam/submit", data=data)      # 뒤로 가기 후 다시 제출
        self.assertEqual(response.headers["Location"], "/exam/1")
        self.assertEqual(self.query("SELECT COUNT(*) FROM exam_answers")[0][0], 5)
        # 다음 시험은 2회
        self.assertEqual(self.take(self.alice, count=5)[1], 2)

    def test_forged_exam_no_rejected(self):
        _html, _exam_no, questions = self.take(self.alice, count=5)
        self.alice.post("/exam/submit", data=self.answer_form(99, questions))
        self.assertEqual(self.query("SELECT COUNT(*) FROM exam_answers")[0][0], 0)

    def test_broken_form_values_ignored(self):
        response = self.alice.post("/exam/submit", data={
            "exam_no": "1", "q1_word": "abc", "q1_direction": "en_ko", "q1_format": "short",
            "q2_word": "999999", "q2_direction": "en_ko", "q2_format": "short",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.query("SELECT COUNT(*) FROM exam_answers")[0][0], 0)

    def complete_day1(self):
        html = self.alice.get("/study").get_data(as_text=True)
        studied = [int(v) for v in re.findall(r'name="word_id" value="(\d+)"', html)]
        self.alice.post("/study/complete", data={"day_no": 1, "word_id": studied})
        return studied

    def test_wrong_answers_feed_study_review(self):
        self.complete_day1()
        _html, exam_no, questions = self.take(self.alice, count=5, direction="ko_en", format="short")
        self.alice.post("/exam/submit", data=self.answer_form(exam_no, questions, correct=False))
        html = self.alice.get("/study").get_data(as_text=True)
        self.assertIn("오답 복습", html)                           # VOCA-FR-013 과 이어짐

    def test_results_are_per_account(self):
        _html, exam_no, questions = self.take(self.alice, count=5)
        self.alice.post("/exam/submit", data=self.answer_form(exam_no, questions))
        bob = self.new_client("bob")
        self.assertEqual(bob.get("/exam/1").status_code, 404)      # 다른 계정의 회차는 안 보인다
        self.assertNotIn("최근 시험", bob.get("/exam").get_data(as_text=True))
        self.assertEqual(self.take(bob, count=5)[1], 1)            # bob 은 1회부터
        self.assertIn("최근 시험", self.alice.get("/exam").get_data(as_text=True))

    def test_empty_word_list(self):
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute("DELETE FROM words")
            connection.commit()
        response = self.alice.get("/exam/new")
        self.assertEqual(response.headers["Location"], "/exam")

    def test_exam_needs_login(self):
        client = self.app.test_client()
        for path in ("/exam", "/exam/new", "/exam/1"):
            self.assertEqual(client.get(path).headers["Location"], "/login")
        for path in ("/exam/submit", "/exam/answer", "/exam/next"):
            self.assertEqual(client.post(path, data={"exam_no": "1"}).headers["Location"], "/login")

    # ---------- 한 문제씩 (ADR-030) ----------

    def test_first_page_shows_one_question(self):
        html, _exam_no, questions = self.take(self.alice, count=5, direction="ko_en", format="short")
        self.assertEqual(len(questions), 5)                        # 회차 상태는 숨은 값으로 모두 들고 다닌다
        self.assertEqual(html.count('class="exam-prompt'), 1)      # 보이는 문제는 하나
        self.assertIn("문제 1 / 5", html)
        self.assertIn('action="/exam/answer"', html)
        self.assertIn('name="current" value="1"', html)

    def test_one_question_at_a_time_then_submit_once(self):
        html, _exam_no, questions = self.take(self.alice, count=5, direction="ko_en", format="short")
        response = None
        for position, (number, word_id, *_rest) in enumerate(questions, start=1):
            word, meaning = self.word(word_id)
            html = self.answer(html, number, "zzz" if position == 1 else word.upper())   # 1번만 틀린다, 대소문자 무시
            # 카드에는 결과 표시만, 반응 대사는 Betty 가 말한다 (Betty 설정서 §8.4)
            if position == 1:
                self.assertIn(f"✗ 정답: {word} ({meaning})", html)
                self.assertIn(f"아쉬워요! 정답은 {word} ({meaning}) 예요.", html)
                self.assertIn("betty_cheer.webp", html)
            else:
                self.assertIn("✓ 정답", html)
                self.assertIn("정답이에요! 잘했어요.", html)
                self.assertIn("betty_happy.webp", html)
            self.assertEqual(self.query("SELECT COUNT(*) FROM exam_answers")[0][0], 0)   # 문제마다 저장하지 않는다
            fields = MultiDict(self.hidden_fields(html))
            if position < len(questions):
                self.assertIn('action="/exam/next"', html)
                html = self.alice.post("/exam/next", data=fields).get_data(as_text=True)
                self.assertIn(f"문제 {position + 1} / 5", html)
            else:
                self.assertIn('action="/exam/submit"', html)
                self.assertIn("결과 보기", html)
                response = self.alice.post("/exam/submit", data=fields)
        self.assertEqual(response.headers["Location"], "/exam/1")
        rows = self.query("SELECT word_id, is_correct, user_answer FROM exam_answers ORDER BY id")
        self.assertEqual([row[0] for row in rows], [q[1] for q in questions])
        self.assertEqual([row[1] for row in rows], [0, 1, 1, 1, 1])
        self.assertEqual(rows[0][2], "zzz")

    def test_choice_buttons_and_feedback(self):
        html, _exam_no, questions = self.take(self.alice, count=5, direction="en_ko", format="choice")
        number, word_id, _direction, _format, options = questions[0]
        self.assertEqual(html.count(f'type="submit" name="q{number}_answer"'), 4)   # 보기마다 제출 버튼 (JS 없음)
        _word, meaning = self.word(word_id)
        self.assertIn(meaning, options)
        html = self.answer(html, number, next(option for option in options if option != meaning))
        self.assertIn("is-picked-wrong", html)
        self.assertIn("is-answer", html)
        self.assertIn("아쉬워요! 정답은", html)

    def test_short_answer_page_has_no_answer(self):
        html, _exam_no, questions = self.take(self.alice, count=5, direction="en_ko", format="short")
        number, word_id, *_rest = questions[0]
        _word, meaning = self.word(word_id)
        html = self.answer(html, number, meaning)
        html = self.alice.post("/exam/next", data=MultiDict(self.hidden_fields(html))).get_data(as_text=True)
        values = [value for name, value in self.hidden_fields(html)]
        for _number, other_id, *_rest in questions[1:]:
            other_meaning = self.word(other_id)[1]
            self.assertNotIn(other_meaning, values)                 # 다음 문제 화면의 숨은 값에도 아직 안 푼 정답이 없다
            self.assertNotIn(f">{other_meaning}<", html)

    def test_broken_step_state_goes_back_to_setup(self):
        for path in ("/exam/answer", "/exam/next"):
            response = self.alice.post(path, data={
                "exam_no": "1", "current": "3", "q1_word": "1", "q1_direction": "en_ko", "q1_format": "short",
            })
            self.assertEqual(response.headers["Location"], "/exam")

    def test_word_deleted_during_exam_is_skipped(self):
        html, _exam_no, questions = self.take(self.alice, count=5, direction="ko_en", format="short")
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.execute("DELETE FROM words WHERE id = ?", (questions[1][1],))
            connection.commit()
        html = self.answer(html, questions[0][0], self.word(questions[0][1])[0])
        html = self.alice.post("/exam/next", data=MultiDict(self.hidden_fields(html))).get_data(as_text=True)
        self.assertIn("지워진 단어라", html)
        self.assertIn('action="/exam/next"', html)                 # 답 없이 다음으로 넘어갈 수 있다

    def test_nav_has_exam_link(self):
        self.assertIn('href="/exam"', self.alice.get("/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
