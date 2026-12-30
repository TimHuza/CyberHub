from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import TestCase
from django.urls import reverse

from quizzes.models import Choice, Question, Quiz, QuizAttempt
from quizzes.services import count_correct, grade_answer

User = get_user_model()


def make_quiz(user, name="Recon") -> Quiz:
    """A two-question quiz: multiple choice (option B is right), then true-or-false (False is right)."""
    quiz = Quiz.objects.create(user=user, name=name)
    first = Question.objects.create(quiz=quiz, order=1, question_type=Question.QuestionType.MULTIPLE_CHOICE, text="Which tool collects subdomains?", explanation="theHarvester searches public sources.")
    for order, (text, is_correct) in enumerate([("Nmap", False), ("theHarvester", True), ("Hydra", False), ("John", False)], start=1):
        Choice.objects.create(question=first, order=order, text=text, is_correct=is_correct)
    second = Question.objects.create(quiz=quiz, order=2, question_type=Question.QuestionType.TRUE_OR_FALSE, text="Passive recon sends packets.", explanation="Passive recon only uses public information.")
    Choice.objects.create(question=second, order=1, text="True", is_correct=False)
    Choice.objects.create(question=second, order=2, text="False", is_correct=True)
    return quiz


def choice(quiz: Quiz, question_order: int, text: str) -> Choice:
    return Choice.objects.get(question__quiz=quiz, question__order=question_order, text=text)


class TakeQuizServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.quiz = make_quiz(User.objects.create_user(username="owner", password="test-pass-123"))
        cls.first = cls.quiz.questions.get(order=1)

    def test_grade_single_choice(self):
        self.assertIs(grade_answer(self.first, choice(self.quiz, 1, "theHarvester").id), True)
        self.assertIs(grade_answer(self.first, choice(self.quiz, 1, "Nmap").id), False)

    def test_grading_refuses_another_questions_option(self):
        self.assertIsNone(grade_answer(self.first, choice(self.quiz, 2, "False").id))
        self.assertIsNone(grade_answer(self.first, 999999))

    def test_count_correct(self):
        second = self.quiz.questions.get(order=2)
        answers = {self.first.id: choice(self.quiz, 1, "theHarvester").id, second.id: choice(self.quiz, 2, "True").id}
        self.assertEqual(count_correct(self.quiz, answers), 1)
        self.assertEqual(count_correct(self.quiz, {}), 0)

    def test_count_correct_ignores_right_choice_given_to_the_wrong_question(self):
        second = self.quiz.questions.get(order=2)
        self.assertEqual(count_correct(self.quiz, {second.id: choice(self.quiz, 1, "theHarvester").id}), 0)

    def test_invalid_stored_answer_key_does_not_crash_grading(self):
        question = Question(question_type=Question.QuestionType.SHORT_ANSWER, accepted_answers=[42])
        self.assertIsNone(grade_answer(question, "42"))


class TakeQuizViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.quiz = make_quiz(cls.user)
        cls.other_quiz = make_quiz(cls.other_user, name="Theirs")

    def setUp(self):
        self.client.force_login(self.user)

    def url(self, name, quiz=None):
        return reverse(f"quizzes:{name}", args=[(quiz or self.quiz).id])

    def progress(self):
        return self.client.session.get(f"qef_take_{self.quiz.id}")

    def answer(self, question_order, text):
        return self.client.post(self.url("take"), {"choice": choice(self.quiz, question_order, text).id})

    # --- Access rules ---

    def test_pages_need_login(self):
        self.client.logout()
        for method, name in [("post", "start"), ("get", "take"), ("post", "take"), ("post", "next"), ("get", "result")]:
            with self.subTest(name=name, method=method):
                response = getattr(self.client, method)(self.url(name))
                self.assertEqual(response.status_code, 302)
                self.assertIn(resolve_url(settings.LOGIN_URL), response["Location"])

    def test_wrong_methods_are_refused(self):
        self.assertEqual(self.client.get(self.url("start")).status_code, 405)
        self.assertEqual(self.client.get(self.url("next")).status_code, 405)
        self.assertEqual(self.client.post(self.url("result")).status_code, 405)

    def test_another_users_quiz_is_not_found(self):
        for method, name in [("post", "start"), ("get", "take"), ("post", "take"), ("post", "next"), ("get", "result")]:
            with self.subTest(name=name, method=method):
                self.assertEqual(getattr(self.client, method)(self.url(name, self.other_quiz)).status_code, 404)

    def test_pages_without_start_go_back_to_the_quiz_page(self):
        for method, name in [("get", "take"), ("post", "next"), ("get", "result")]:
            with self.subTest(name=name, method=method):
                self.assertRedirects(getattr(self.client, method)(self.url(name)), self.url("detail"))

    # --- Answering ---

    def test_detail_page_has_start_button(self):
        self.assertContains(self.client.get(self.url("detail")), self.url("start"))

    def test_start_shows_first_question_without_spoilers(self):
        self.assertRedirects(self.client.post(self.url("start")), self.url("take"))
        self.assertEqual(self.progress()["position"], 0)
        self.assertEqual(self.progress()["answers"], {})
        self.assertTrue(self.progress()["choice_seed"])
        response = self.client.get(self.url("take"))
        self.assertContains(response, "Which tool collects subdomains?")
        self.assertContains(response, "1 / 2")
        self.assertContains(response, 'name="choice"', count=4)
        self.assertNotContains(response, "theHarvester searches public sources.")
        self.assertNotContains(response, "qef-choice-correct")

    def test_right_answer(self):
        self.client.post(self.url("start"))
        self.assertRedirects(self.answer(1, "theHarvester"), self.url("take"))
        response = self.client.get(self.url("take"))
        self.assertContains(response, "That's right!")
        self.assertContains(response, "theHarvester searches public sources.")
        self.assertContains(response, "qef-choice-correct", count=1)
        self.assertNotContains(response, "qef-choice-wrong")
        self.assertNotContains(response, 'name="choice"')

    def test_choices_keep_attempt_order_on_refresh_and_feedback(self):
        question = self.quiz.questions.get(order=1)
        saved_ids = list(question.choices.values_list("id", flat=True))
        self.client.post(self.url("start"))
        seed = self.progress()["choice_seed"]

        with patch("quizzes.views.Random") as random:
            random.return_value.shuffle.side_effect = list.reverse
            before_answer = self.client.get(self.url("take"))
            refreshed = self.client.get(self.url("take"))
            self.answer(1, "theHarvester")
            feedback = self.client.get(self.url("take"))

        random.assert_called_with(f"{seed}:{question.id}")
        self.assertEqual(random.call_count, 3)
        for response in (before_answer, refreshed, feedback):
            self.assertEqual([item.pk for item in response.context["choices"]], saved_ids[::-1])
        self.assertContains(feedback, "That's right!")
        self.assertEqual(list(question.choices.values_list("id", flat=True)), saved_ids)

    def test_attempt_started_before_choice_shuffle_keeps_its_existing_order(self):
        session = self.client.session
        session[f"qef_take_{self.quiz.id}"] = {"position": 0, "answers": {}}
        session.save()
        response = self.client.get(self.url("take"))

        self.assertEqual([item.text for item in response.context["choices"]], ["Nmap", "theHarvester", "Hydra", "John"])

    def test_wrong_answer_shows_right_one_and_explanation(self):
        self.client.post(self.url("start"))
        self.answer(1, "Nmap")
        response = self.client.get(self.url("take"))
        self.assertContains(response, "Not quite.")
        self.assertContains(response, "theHarvester searches public sources.")
        self.assertContains(response, "qef-choice-correct", count=1)
        self.assertContains(response, "qef-choice-wrong", count=1)

    def test_bad_choices_are_not_saved(self):
        self.client.post(self.url("start"))
        for value in ["", "abc", "999999", str(choice(self.quiz, 2, "False").id), str(choice(self.other_quiz, 1, "theHarvester").id)]:
            with self.subTest(value=value):
                self.assertRedirects(self.client.post(self.url("take"), {"choice": value}), self.url("take"))
                self.assertEqual(self.progress()["answers"], {})

    def test_first_answer_counts(self):
        self.client.post(self.url("start"))
        self.answer(1, "Nmap")
        self.answer(1, "theHarvester")
        first = self.quiz.questions.get(order=1)
        self.assertEqual(self.progress()["answers"], {str(first.id): choice(self.quiz, 1, "Nmap").id})

    def test_next_needs_an_answer(self):
        self.client.post(self.url("start"))
        self.client.post(self.url("next"))
        self.assertEqual(self.progress()["position"], 0)

    def test_new_question_types_can_be_answered_and_recorded(self):
        multiple = Question.objects.create(quiz=self.quiz, order=3, question_type=Question.QuestionType.MULTIPLE_SELECT, text="Select red and blue.")
        red = Choice.objects.create(question=multiple, order=1, text="Red", is_correct=True)
        blue = Choice.objects.create(question=multiple, order=2, text="Blue", is_correct=True)
        green = Choice.objects.create(question=multiple, order=3, text="Green")
        blank = Question.objects.create(quiz=self.quiz, order=4, question_type=Question.QuestionType.FILL_IN_THE_BLANK, text="Earth is the ___ planet from the Sun.", accepted_answers=["third", "3rd"])
        short = Question.objects.create(quiz=self.quiz, order=5, question_type=Question.QuestionType.SHORT_ANSWER, text="Name Earth's nearest star.", accepted_answers=["the Sun", "Sun"])

        self.assertFalse(grade_answer(multiple, [red.id]))
        self.assertFalse(grade_answer(multiple, [red.id, blue.id, green.id]))
        self.assertIsNone(grade_answer(multiple, [red.id, red.id]))
        self.client.post(self.url("start"))
        self.answer(1, "theHarvester")
        self.client.post(self.url("next"))
        self.answer(2, "False")
        self.client.post(self.url("next"))
        self.assertContains(self.client.get(self.url("take")), "Select all that apply.")
        response = self.client.post(self.url("take"), {"choice": [blue.id, red.id]}, follow=True)
        self.assertContains(response, "That's right!")
        self.client.post(self.url("next"))
        self.assertNotContains(self.client.get(self.url("take")), "3rd")
        blank_answer = {"question_id": blank.id, "answer": "3RD"}
        response = self.client.post(self.url("take"), blank_answer, follow=True)
        self.assertContains(response, "That's right!")
        self.client.post(self.url("next"))
        self.client.post(self.url("take"), blank_answer)
        self.assertNotIn(str(short.id), self.progress()["answers"])
        response = self.client.post(self.url("take"), {"question_id": short.id, "answer": "  THE   SUN  "}, follow=True)
        self.assertContains(response, "That's right!")
        response = self.client.post(self.url("next"), follow=True)
        self.assertEqual(response.context["score"], 5)
        self.assertEqual(QuizAttempt.objects.get(quiz=self.quiz).score, 5)

    # --- Finishing ---

    def test_whole_quiz_then_result(self):
        self.client.post(self.url("start"))
        self.answer(1, "theHarvester")
        self.client.post(self.url("next"))
        response = self.client.get(self.url("take"))
        self.assertContains(response, "2 / 2")
        self.answer(2, "True")
        self.assertContains(self.client.get(self.url("take")), "See result")
        # After the last question, take sends the user on to the result.
        self.assertRedirects(self.client.post(self.url("next")), self.url("take"), target_status_code=302)
        self.assertRedirects(self.client.get(self.url("take")), self.url("result"))
        self.assertContains(self.client.get(self.url("result")), "1 / 2")

    def test_result_before_finishing_goes_back_to_question(self):
        self.client.post(self.url("start"))
        self.assertRedirects(self.client.get(self.url("result")), self.url("take"))

    def test_start_again_resets_progress(self):
        self.client.post(self.url("start"))
        self.answer(1, "theHarvester")
        self.client.post(self.url("next"))
        self.client.post(self.url("start"))
        self.assertEqual(self.progress()["position"], 0)
        self.assertEqual(self.progress()["answers"], {})
