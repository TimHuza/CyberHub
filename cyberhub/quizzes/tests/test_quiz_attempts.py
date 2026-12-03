from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse

from quizzes.models import QuizAttempt
from quizzes.services import record_attempt

from .test_take_quiz import choice, make_quiz

User = get_user_model()


class QuizAttemptModelTests(TestCase):
    def test_score_cannot_be_above_total(self):
        user = User.objects.create_user(username="owner", password="test-pass-123")
        with self.assertRaises(IntegrityError):
            QuizAttempt.objects.create(user=user, quiz=make_quiz(user), score=3, total=2)


class RecordAttemptServiceTests(TestCase):
    def test_saves_score_and_total(self):
        user = User.objects.create_user(username="owner", password="test-pass-123")
        quiz = make_quiz(user)
        first = quiz.questions.get(order=1)
        attempt = record_attempt(user, quiz, {first.id: choice(quiz, 1, "theHarvester").id})
        self.assertEqual((attempt.user, attempt.quiz, attempt.score, attempt.total), (user, quiz, 1, 2))


class SaveAttemptViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.quiz = make_quiz(cls.user)

    def setUp(self):
        self.client.force_login(self.user)

    def url(self, name):
        return reverse(f"quizzes:{name}", args=[self.quiz.id])

    def answer(self, question_order, text):
        self.client.post(self.url("take"), {"choice": choice(self.quiz, question_order, text).id})

    def finish(self):
        """Start the quiz and answer both questions: the first right, the second wrong."""
        self.client.post(self.url("start"))
        self.answer(1, "theHarvester")
        self.client.post(self.url("next"))
        self.answer(2, "True")
        self.client.post(self.url("next"))

    def test_finishing_saves_one_attempt(self):
        self.finish()
        attempt = QuizAttempt.objects.get()
        self.assertEqual((attempt.user, attempt.quiz, attempt.score, attempt.total), (self.user, self.quiz, 1, 2))

    def test_next_again_after_finishing_does_not_save_twice(self):
        self.finish()
        self.client.post(self.url("next"))
        self.client.get(self.url("result"))
        self.assertEqual(QuizAttempt.objects.count(), 1)

    def test_unfinished_quiz_saves_nothing(self):
        self.client.post(self.url("start"))
        self.answer(1, "theHarvester")
        self.client.post(self.url("next"))
        self.answer(2, "False")
        self.assertFalse(QuizAttempt.objects.exists())

    def test_start_again_and_finish_saves_second_attempt(self):
        self.finish()
        self.finish()
        self.assertEqual(QuizAttempt.objects.count(), 2)
