from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from quizzes.models import Choice, Question, Quiz, QuizRequest

User = get_user_model()


class QuizModelTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")

    def make_request(self, **fields):
        values = {"user": self.user, "name": "OSINT basics", "stamp": "2026-11-30-1415", "number_of_questions": 10}
        values.update(fields)
        return QuizRequest.objects.create(**values)

    def assertDatabaseRefuses(self, create):
        # atomic() keeps the test's own transaction usable after the database error.
        with self.assertRaises(IntegrityError), transaction.atomic():
            create()


class QuizRequestTests(QuizModelTestCase):
    def test_defaults(self):
        request = self.make_request()
        self.assertEqual(request.status, QuizRequest.Status.WAITING)
        self.assertTrue(request.allow_multiple_choice)
        self.assertFalse(request.allow_true_false)
        self.assertFalse(request.allow_materials)

    def test_question_count_limits_are_allowed(self):
        self.make_request(stamp="2026-11-30-1400", number_of_questions=8)
        self.make_request(stamp="2026-11-30-1401", number_of_questions=15)
        self.assertEqual(QuizRequest.objects.count(), 2)

    def test_database_refuses_question_count_outside_range(self):
        self.assertDatabaseRefuses(lambda: self.make_request(number_of_questions=7))
        self.assertDatabaseRefuses(lambda: self.make_request(number_of_questions=16))

    def test_form_validation_refuses_question_count_outside_range(self):
        request = QuizRequest(user=self.user, name="Too short", stamp="2026-11-30-1500", number_of_questions=7)
        with self.assertRaises(ValidationError):
            request.full_clean()

    def test_database_refuses_no_question_type(self):
        self.assertDatabaseRefuses(lambda: self.make_request(allow_multiple_choice=False, allow_true_false=False))

    def test_stamp_must_be_unique(self):
        self.make_request()
        self.assertDatabaseRefuses(lambda: self.make_request(name="Another quiz"))


class QuizTests(QuizModelTestCase):
    def setUp(self):
        self.quiz = Quiz.objects.create(user=self.user, name="OSINT basics")
        self.question = Question.objects.create(quiz=self.quiz, order=1, question_type=Question.QuestionType.MULTIPLE_CHOICE, text="Which tool searches DNS records?")

    def test_one_correct_choice_is_allowed(self):
        Choice.objects.create(question=self.question, order=1, text="dig", is_correct=True)
        Choice.objects.create(question=self.question, order=2, text="ls")
        Choice.objects.create(question=self.question, order=3, text="cat")
        Choice.objects.create(question=self.question, order=4, text="pwd")
        self.assertEqual(self.question.choices.filter(is_correct=True).count(), 1)

    def test_multiple_select_can_store_two_correct_choices(self):
        question = Question.objects.create(quiz=self.quiz, order=2, question_type=Question.QuestionType.MULTIPLE_SELECT, text="Select the DNS lookup tools.")
        Choice.objects.create(question=question, order=1, text="dig", is_correct=True)
        Choice.objects.create(question=question, order=2, text="nslookup", is_correct=True)
        self.assertEqual(question.choices.filter(is_correct=True).count(), 2)

    def test_question_order_is_unique_in_quiz(self):
        self.assertDatabaseRefuses(lambda: Question.objects.create(quiz=self.quiz, order=1, question_type=Question.QuestionType.TRUE_OR_FALSE, text="Duplicate order"))

    def test_deleting_quiz_deletes_questions_and_choices(self):
        Choice.objects.create(question=self.question, order=1, text="dig", is_correct=True)
        self.quiz.delete()
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Choice.objects.exists())

    def test_deleting_request_keeps_quiz(self):
        request = self.make_request()
        self.quiz.request = request
        self.quiz.save()
        request.delete()
        self.quiz.refresh_from_db()
        self.assertIsNone(self.quiz.request)

    def test_pinned_quizzes_come_first(self):
        pinned = Quiz.objects.create(user=self.user, name="Pinned", is_pinned=True)
        self.assertEqual(Quiz.objects.first(), pinned)
