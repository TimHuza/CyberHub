import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from quizzes import services
from quizzes.models import Question, Quiz, QuizAttempt, QuizRequest

from .test_take_quiz import make_quiz

User = get_user_model()
SETTINGS_URL = reverse("quizzes:settings")
STAMP = "2026-12-01-1000"


def make_request(user, stamp=STAMP, name="Recon", binned=False, with_quiz=True):
    quiz_request = QuizRequest.objects.create(user=user, name=name, stamp=stamp, number_of_questions=8, status=QuizRequest.Status.IMPORTED, deleted_at=timezone.now() if binned else None)
    if with_quiz:
        quiz = make_quiz(user, name=name)
        quiz.request = quiz_request
        quiz.save()
    return quiz_request


class BinServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def test_move_to_bin_hides_request_and_quiz(self):
        quiz_request = make_request(self.user)
        self.assertEqual(services.move_to_bin(self.user, quiz_request.id), "Recon")
        self.assertFalse(services.active_requests(self.user).exists())
        self.assertFalse(services.active_quizzes(self.user).exists())
        self.assertFalse(services.search_quizzes(self.user).exists())
        self.assertEqual(list(services.binned_requests(self.user)), [quiz_request])

    def test_quiz_without_request_stays_active(self):
        quiz = make_quiz(self.user)
        self.assertEqual(list(services.active_quizzes(self.user)), [quiz])

    def test_restore_brings_it_back(self):
        quiz_request = make_request(self.user, binned=True)
        self.assertEqual(services.restore_from_bin(self.user, quiz_request.id), "Recon")
        self.assertTrue(services.active_quizzes(self.user).exists())
        self.assertFalse(services.binned_requests(self.user).exists())

    def test_restore_only_works_on_binned_rows(self):
        quiz_request = make_request(self.user)
        self.assertIsNone(services.restore_from_bin(self.user, quiz_request.id))

    def test_delete_forever_only_works_on_binned_rows(self):
        quiz_request = make_request(self.user)
        self.assertIsNone(services.delete_quiz_request(self.user, quiz_request.id))
        self.assertTrue(QuizRequest.objects.filter(id=quiz_request.id).exists())

    def test_delete_forever_removes_quiz_and_attempts(self):
        quiz_request = make_request(self.user, binned=True)
        QuizAttempt.objects.create(user=self.user, quiz=quiz_request.quiz, score=1, total=2)
        self.assertEqual(services.delete_quiz_request(self.user, quiz_request.id), "Recon")
        self.assertFalse(QuizRequest.objects.exists())
        self.assertFalse(Quiz.objects.exists())
        self.assertFalse(Question.objects.exists())
        self.assertFalse(QuizAttempt.objects.exists())

    def test_other_user_cannot_bin_restore_or_delete(self):
        active = make_request(self.user)
        binned = make_request(self.user, stamp="2026-12-01-1001", binned=True)
        self.assertIsNone(services.move_to_bin(self.other_user, active.id))
        self.assertIsNone(services.restore_from_bin(self.other_user, binned.id))
        self.assertIsNone(services.delete_quiz_request(self.other_user, binned.id))
        self.assertEqual(QuizRequest.objects.count(), 2)

    def test_binned_ready_request_is_not_offered_for_upload(self):
        with tempfile.TemporaryDirectory() as temp_dir, override_settings(CODEX_SOURCES_DIR=temp_dir):
            (Path(temp_dir) / "quizzes").mkdir()
            (Path(temp_dir) / "quizzes" / f"{STAMP}-quiz.json").write_text("{}", encoding="utf-8")
            quiz_request = QuizRequest.objects.create(user=self.user, name="Ready", stamp=STAMP, number_of_questions=8, status=QuizRequest.Status.READY, deleted_at=timezone.now())
            self.assertFalse(services.importable_requests(self.user).exists())
            with self.assertRaises(services.QuizImportError):
                services.import_quiz(self.user, quiz_request.id)


# Empty, so the list page's ready check never looks into the real CODEX_SOURCES_DIR during tests.
@override_settings(CODEX_SOURCES_DIR="")
class BinViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def setUp(self):
        self.client.force_login(self.user)

    def test_settings_needs_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(SETTINGS_URL), f"{resolve_url(settings.LOGIN_URL)}?next={SETTINGS_URL}")

    def test_restore_and_delete_need_post(self):
        quiz_request = make_request(self.user, binned=True)
        for name in ["bin_restore", "bin_delete"]:
            self.assertEqual(self.client.get(reverse(f"quizzes:{name}", args=[quiz_request.id])).status_code, 405)

    def test_settings_shows_bin_tab_and_binned_rows_only(self):
        make_request(self.user, name="In the bin", binned=True)
        make_request(self.user, stamp="2026-12-01-1001", name="Still active")
        make_request(self.other_user, stamp="2026-12-01-1002", name="Their binned", binned=True)
        response = self.client.get(SETTINGS_URL)
        self.assertContains(response, '<i class="fa-solid fa-trash-can"></i> Bin</a>', html=False)
        self.assertContains(response, "In the bin")
        self.assertNotContains(response, "Still active")
        self.assertNotContains(response, "Their binned")

    def test_empty_bin_message(self):
        self.assertContains(self.client.get(SETTINGS_URL), "The Bin is empty.")

    def test_binned_quiz_is_hidden_and_its_pages_are_not_found(self):
        quiz_request = make_request(self.user, binned=True)
        quiz = quiz_request.quiz
        self.assertNotContains(self.client.get(reverse("quizzes:home")), "Recon")
        self.assertNotContains(self.client.get(reverse("quizzes:list")), "Recon")
        self.assertEqual(self.client.get(reverse("quizzes:detail", args=[quiz.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("quizzes:start", args=[quiz.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("quizzes:pin", args=[quiz.id])).status_code, 404)

    def test_restore_view(self):
        quiz_request = make_request(self.user, binned=True)
        response = self.client.post(reverse("quizzes:bin_restore", args=[quiz_request.id]), follow=True)
        self.assertRedirects(response, SETTINGS_URL)
        self.assertContains(response, "was restored")
        self.assertContains(self.client.get(reverse("quizzes:home")), "Recon")

    def test_delete_forever_view(self):
        quiz_request = make_request(self.user, binned=True)
        response = self.client.post(reverse("quizzes:bin_delete", args=[quiz_request.id]), follow=True)
        self.assertRedirects(response, SETTINGS_URL)
        self.assertContains(response, "was deleted forever")
        self.assertFalse(QuizRequest.objects.exists())

    def test_other_users_rows_are_not_found(self):
        theirs = make_request(self.other_user, binned=True)
        self.assertEqual(self.client.post(reverse("quizzes:bin_restore", args=[theirs.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("quizzes:bin_delete", args=[theirs.id])).status_code, 404)
        self.assertTrue(QuizRequest.objects.filter(id=theirs.id).exists())

    def test_qef_sidebar_links_to_settings(self):
        self.assertContains(self.client.get(reverse("quizzes:home")), f'href="{SETTINGS_URL}"')
