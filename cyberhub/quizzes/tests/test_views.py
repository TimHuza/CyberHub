import json
import tempfile
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import TestCase, override_settings
from django.urls import reverse

# Test setup only: app code reads notes through notes.services, never these models.
from notes.models import Folder, Note
from quizzes.models import Choice, Question, Quiz, QuizRequest
from quizzes.services import QuizRequestError, quiz_file_path, request_manifest_path
from quizzes.tests.test_quiz_import import mc_question, quiz_data, tf_question

User = get_user_model()

LIST_URL = reverse("quizzes:list")
LIST_UPDATES_URL = reverse("quizzes:list-updates")
CREATE_URL = reverse("quizzes:create")
UPLOAD_URL = reverse("quizzes:upload")


# Empty, so the list page's ready check never looks into the real CODEX_SOURCES_DIR during tests.
@override_settings(CODEX_SOURCES_DIR="")
class QuizViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.folder = Folder.objects.create(user=cls.user, name="OSINT")
        cls.note = Note.objects.create(user=cls.user, folder=cls.folder, title="Tools", content="Shodan searches devices.")
        QuizRequest.objects.create(user=cls.user, name="My quiz", stamp="2026-11-30-1000", number_of_questions=10)
        QuizRequest.objects.create(user=cls.other_user, name="Their quiz", stamp="2026-11-30-1001", number_of_questions=10)

    def setUp(self):
        self.client.force_login(self.user)

    def valid_data(self):
        return {"name": "OSINT basics", "folder_ids": [str(self.folder.id)], "number_of_questions": "10", "difficulty": "hard", "generator": "notebooklm"}

    # --- Access rules ---

    def test_pages_need_login(self):
        self.client.logout()
        for method, url in [("get", LIST_URL), ("get", LIST_UPDATES_URL), ("post", CREATE_URL)]:
            with self.subTest(url=url):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(resolve_url(settings.LOGIN_URL), response["Location"])

    def test_list_refuses_post_and_create_refuses_get(self):
        self.assertEqual(self.client.post(LIST_URL).status_code, 405)
        self.assertEqual(self.client.post(LIST_UPDATES_URL).status_code, 405)
        self.assertEqual(self.client.get(CREATE_URL).status_code, 405)

    # --- Quiz page ---

    def test_list_shows_only_own_requests_and_notes(self):
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My quiz")
        self.assertNotContains(response, "Their quiz")
        self.assertContains(response, 'name="note_ids" value="%d"' % self.note.id)
        self.assertContains(response, '<option value="10" selected>Standard (Default)</option>', html=True)
        self.assertContains(response, '<option value="medium" selected>Medium (Default)</option>', html=True)
        self.assertContains(response, "Not queued")
        self.assertNotContains(response, "Prepare for Codex")
        self.assertNotContains(response, 'name="allow_multiple_select"')
        self.assertFalse(response.context["open_create_modal"])

    def test_notes_tree_puts_subfolders_under_their_parent(self):
        sub = Folder.objects.create(user=self.user, name="AAA sub", parent=self.folder)
        rows = self.client.get(LIST_URL).context["notes_tree"]
        # "AAA sub" sorts first by name, but must still come after its parent.
        self.assertEqual([(row["folder"], row["depth"]) for row in rows], [(self.folder, 0), (sub, 1)])

    # --- Create Quiz ---

    @mock.patch("quizzes.views.create_quiz_request")
    def test_valid_create_calls_service_and_redirects(self, create):
        create.return_value = QuizRequest(name="OSINT basics")
        response = self.client.post(CREATE_URL, self.valid_data(), follow=True)
        self.assertRedirects(response, LIST_URL)
        self.assertContains(response, "was queued for NotebookLM")
        create.assert_called_once_with(self.user, name="OSINT basics", folder_ids=[self.folder.id], note_ids=[], number_of_questions=10, difficulty="hard")

    @override_settings(QEF_NOTEBOOKLM_NOTEBOOK_ID="", QEF_NOTEBOOKLM_PROFILE="default")
    def test_notebooklm_requires_a_configured_notebook(self):
        with self.settings(QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)):
            response = self.client.post(CREATE_URL, {**self.valid_data(), "generator": "notebooklm"})

        self.assertContains(response, "NotebookLM needs a configured notebook ID and signed-in profile.")
        self.assertFalse(QuizRequest.objects.filter(name="OSINT basics").exists())

    @mock.patch("quizzes.views.create_quiz_request")
    def test_create_requires_the_notebooklm_action(self, create):
        data = self.valid_data()
        data.pop("generator")
        with self.settings(QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)):
            response = self.client.post(CREATE_URL, data)

        self.assertContains(response, "Choose Send to NotebookLM to create the quiz.")
        self.assertTrue(response.context["open_create_modal"])
        create.assert_not_called()

    @mock.patch("quizzes.views.create_quiz_request")
    def test_stale_codex_form_is_rejected(self, create):
        with self.settings(QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)):
            response = self.client.post(CREATE_URL, {**self.valid_data(), "generator": "codex"})

        self.assertContains(response, "Use Send to NotebookLM to create a new quiz.")
        create.assert_not_called()

    @override_settings(QEF_NOTEBOOKLM_NOTEBOOK_ID="notebook-id", QEF_NOTEBOOKLM_PROFILE="study")
    def test_notebooklm_is_hidden_and_rejects_requests_from_other_accounts(self):
        former_username = self.other_user.username
        self.other_user.username = "renamed-owner"
        self.other_user.save(update_fields=["username"])
        self.user.username = former_username
        self.user.save(update_fields=["username"])

        with self.settings(QEF_NOTEBOOKLM_USER_ID=str(self.other_user.pk)):
            self.assertNotContains(self.client.get(LIST_URL), 'name="generator" value="notebooklm"')
            response = self.client.post(CREATE_URL, {**self.valid_data(), "generator": "notebooklm"})
        self.assertContains(response, "NotebookLM generation is not available for this CyberHub account.")
        self.assertFalse(QuizRequest.objects.filter(name="OSINT basics").exists())

    @mock.patch("quizzes.views.create_quiz_request")
    def test_invalid_create_reopens_popup_without_calling_service(self, create):
        response = self.client.post(CREATE_URL, {"name": "", "number_of_questions": "10"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["open_create_modal"])
        # Both form-level problems are shown together.
        self.assertContains(response, "Choose Send to NotebookLM to create the quiz.")
        self.assertContains(response, "Choose at least one folder or note.")
        create.assert_not_called()

    @mock.patch("quizzes.views.create_quiz_request")
    def test_invalid_create_keeps_ticked_boxes(self, create):
        data = {**self.valid_data(), "number_of_questions": "99"}
        response = self.client.post(CREATE_URL, data)
        self.assertTrue(response.context["notes_tree"][0]["checked"])
        self.assertContains(response, '<option value="hard" selected>Hard</option>', html=True)
        create.assert_not_called()

    @mock.patch("quizzes.views.create_quiz_request", side_effect=QuizRequestError("Quiz generation is not set up: CODEX_SOURCES_DIR is empty."))
    def test_service_error_is_shown_in_popup(self, create):
        response = self.client.post(CREATE_URL, self.valid_data())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["open_create_modal"])
        self.assertContains(response, "CODEX_SOURCES_DIR is empty")


class NotebookLMRetryViewTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="owner")
        self.other_user = User.objects.create_user(username="other")
        workspace = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(override_settings(CODEX_SOURCES_DIR=str(workspace), QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)))
        self.quiz_request = QuizRequest.objects.create(
            user=self.user, name="Retry quiz", stamp="2026-12-30-1000", number_of_questions=10,
            notebooklm_notebook_id="notebook-id", notebooklm_profile="study",
            status=QuizRequest.Status.FAILED, error_message="Sign in again.",
        )
        self.retry_url = reverse("quizzes:retry", args=[self.quiz_request.pk])
        self.client.force_login(self.user)

    def test_retry_is_post_only(self):
        self.assertEqual(self.client.get(self.retry_url).status_code, 405)
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)

    def test_retry_is_available_only_without_an_importable_file(self):
        self.assertContains(self.client.get(LIST_URL), "Retry NotebookLM")
        path = quiz_file_path(self.quiz_request)
        path.parent.mkdir()
        path.write_text("existing result", encoding="utf-8")

        response = self.client.post(self.retry_url, follow=True)

        self.assertContains(response, "A quiz file already exists for this request. Use Upload Quiz.")
        self.assertNotContains(response, "Retry NotebookLM")
        self.assertEqual(path.read_text(encoding="utf-8"), "existing result")
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)

    def test_retry_rejects_a_request_owned_by_someone_else(self):
        # Grant the signed-in account NotebookLM access, but keep the request owned by the other account.
        self.client.force_login(self.other_user)
        with override_settings(QEF_NOTEBOOKLM_USER_ID=str(self.other_user.pk)):
            response = self.client.post(self.retry_url, follow=True)

        self.assertContains(response, "This request is not available to retry.")
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)

    def test_retry_refuses_missing_export_and_duplicate_queueing(self):
        response = self.client.post(self.retry_url, follow=True)
        self.assertContains(response, "The original note export is missing.")
        manifest = request_manifest_path(self.quiz_request)
        manifest.parent.mkdir()
        manifest.write_text("{}", encoding="utf-8")

        self.assertContains(self.client.post(self.retry_url, follow=True), "was queued again for NotebookLM")
        self.assertContains(self.client.post(self.retry_url, follow=True), "This request is not available to retry.")
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.WAITING)


class QuizUploadAndDetailViewTests(TestCase):
    STAMP = "2026-12-01-1000"

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.sources = Path(temp_dir.name).resolve()
        settings_override = override_settings(CODEX_SOURCES_DIR=str(self.sources))
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        (self.sources / "quizzes").mkdir()
        self.quiz_request = QuizRequest.objects.create(user=self.user, name="OSINT basics", stamp=self.STAMP, number_of_questions=8, allow_true_false=True)
        self.client.force_login(self.user)

    def write_quiz_file(self, data):
        (self.sources / "quizzes" / f"{self.STAMP}-quiz.json").write_text(json.dumps(data), encoding="utf-8")

    def valid_quiz(self):
        return quiz_data([mc_question() for _ in range(7)] + [tf_question()])

    def make_quiz(self, user):
        quiz = Quiz.objects.create(user=user, name="Imported quiz", description="About OSINT.")
        question = Question.objects.create(quiz=quiz, order=1, question_type="multiple-choice", text="Which tool finds subdomains?", explanation="SECRET EXPLANATION")
        Choice.objects.create(question=question, order=1, text="theHarvester", is_correct=True)
        Choice.objects.create(question=question, order=2, text="Nmap")
        return quiz

    # --- Access rules ---

    def test_upload_and_detail_need_login(self):
        quiz = self.make_quiz(self.user)
        self.client.logout()
        for method, url in [("post", UPLOAD_URL), ("get", reverse("quizzes:detail", args=[quiz.id]))]:
            with self.subTest(url=url):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(resolve_url(settings.LOGIN_URL), response["Location"])

    def test_upload_refuses_get(self):
        self.assertEqual(self.client.get(UPLOAD_URL).status_code, 405)

    # --- Quiz page: ready detection and the Upload button ---

    def test_list_marks_finished_quiz_as_ready_and_offers_it_for_upload(self):
        self.write_quiz_file(self.valid_quiz())
        response = self.client.get(LIST_URL)
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.READY)
        self.assertEqual(response.context["upload_requests"], [self.quiz_request])
        self.assertContains(response, 'id="upload-quiz-modal"')
        self.assertContains(response, 'name="quiz_request" value="%d"' % self.quiz_request.id)

    def test_upload_button_is_disabled_when_nothing_is_ready(self):
        response = self.client.get(LIST_URL)
        self.assertContains(response, "No quizzes are ready yet.")
        self.assertContains(response, 'id="upload-quiz-modal"')
        self.assertContains(response, 'id="qef-upload-submit" type="submit" class="btn btn-accent" disabled')
        self.assertNotContains(response, 'name="quiz_request"')

    def test_poll_updates_a_generating_request_and_its_upload_choice(self):
        self.quiz_request.notebooklm_notebook_id = "notebook-id"
        self.quiz_request.notebooklm_profile = "study"
        self.quiz_request.status = QuizRequest.Status.GENERATING
        self.quiz_request.save()
        theirs = QuizRequest.objects.create(
            user=self.other_user, name="Other user's quiz", stamp="2026-12-01-1002",
            number_of_questions=8, status=QuizRequest.Status.READY,
        )
        quiz_dir = self.sources / "quizzes"
        (quiz_dir / f"{theirs.stamp}-quiz.json").write_text(json.dumps(self.valid_quiz()), encoding="utf-8")
        page = self.client.get(LIST_URL)

        response = self.client.get(LIST_UPDATES_URL)
        generating = response.json()
        self.assertIn("no-store", response["Cache-Control"])
        self.assertEqual(generating["state"], page.context["quiz_list_state"])
        self.assertIn("data-qef-pending", generating["rows_html"])
        self.assertEqual(generating["upload_count"], 0)

        self.write_quiz_file(self.valid_quiz())
        self.quiz_request.status = QuizRequest.Status.READY
        self.quiz_request.save()
        ready = self.client.get(LIST_UPDATES_URL).json()

        self.assertNotEqual(ready["state"], generating["state"])
        self.assertNotIn("data-qef-pending", ready["rows_html"])
        self.assertIn(">Ready</span>", ready["rows_html"])
        self.assertEqual(ready["upload_count"], 1)
        self.assertIn(f'id="upload-{self.quiz_request.pk}"', ready["upload_choices_html"])
        self.assertNotIn(f'id="upload-{theirs.pk}"', ready["upload_choices_html"])
        self.assertNotIn("Other user", ready["rows_html"])

    def test_poll_shows_failed_request_details_and_retry(self):
        self.quiz_request.notebooklm_notebook_id = "notebook-id"
        self.quiz_request.status = QuizRequest.Status.FAILED
        self.quiz_request.error_message = "Check NotebookLM <sign-in>."
        self.quiz_request.save()

        with self.settings(QEF_NOTEBOOKLM_USER_ID=str(self.user.pk)):
            failed = self.client.get(LIST_UPDATES_URL).json()

        self.assertIn("Check NotebookLM &lt;sign-in&gt;.", failed["rows_html"])
        self.assertIn(reverse("quizzes:retry", args=[self.quiz_request.pk]), failed["rows_html"])
        self.assertNotIn("data-qef-pending", failed["rows_html"])
        self.assertEqual(failed["upload_count"], 0)

    # --- Upload Quiz ---

    def test_valid_upload_imports_and_shows_enter(self):
        self.write_quiz_file(self.valid_quiz())
        self.client.get(LIST_URL)  # marks it ready, like opening the page does
        response = self.client.post(UPLOAD_URL, {"quiz_request": self.quiz_request.id}, follow=True)
        self.assertRedirects(response, LIST_URL)
        self.assertContains(response, "was imported")
        quiz = Quiz.objects.get()
        self.assertContains(response, reverse("quizzes:detail", args=[quiz.id]))

    def test_bad_file_shows_error_and_details(self):
        self.write_quiz_file(quiz_data([mc_question()]))
        self.client.get(LIST_URL)
        response = self.client.post(UPLOAD_URL, {"quiz_request": self.quiz_request.id}, follow=True)
        self.assertContains(response, "the quiz file has problems")
        self.assertContains(response, "expected 8 questions, found 1")
        self.assertFalse(Quiz.objects.exists())

    def test_problem_text_from_the_file_is_escaped(self):
        # error_message can quote the untrusted file (e.g. field names); it must never become HTML.
        self.quiz_request.status = QuizRequest.Status.FAILED
        self.quiz_request.error_message = 'Quiz: unknown field(s) "<script>alert(1)</script>".'
        self.quiz_request.save()
        response = self.client.get(LIST_URL)
        self.assertContains(response, "&lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_request_that_is_not_ready_is_refused(self):
        theirs = QuizRequest.objects.create(user=self.other_user, name="Theirs", stamp="2026-12-01-1001", number_of_questions=8, status=QuizRequest.Status.READY)
        (self.sources / "quizzes" / f"{theirs.stamp}-quiz.json").write_text(json.dumps(self.valid_quiz()), encoding="utf-8")
        for quiz_request in [self.quiz_request, theirs]:
            with self.subTest(name=quiz_request.name):
                response = self.client.post(UPLOAD_URL, {"quiz_request": quiz_request.id}, follow=True)
                self.assertContains(response, "not ready to import")
        self.assertFalse(Quiz.objects.exists())

    # --- Enter (quiz page) ---

    def test_detail_is_a_start_page_without_questions(self):
        quiz = self.make_quiz(self.user)
        Question.objects.create(quiz=quiz, order=2, question_type="true-or-false", text="Shodan scans the target itself.")
        with self.assertNumQueries(4):  # session, user, quiz, question counts
            response = self.client.get(reverse("quizzes:detail", args=[quiz.id]))
        self.assertContains(response, "Imported quiz")
        self.assertContains(response, "About OSINT.")
        self.assertContains(response, "2 questions")
        self.assertContains(response, "1 multiple choice")
        self.assertContains(response, "1 true or false")
        self.assertContains(response, reverse("quizzes:start", args=[quiz.id]))
        # Nothing from the questions themselves, so the quiz can't be previewed.
        for text in ["Which tool finds subdomains?", "Shodan scans the target itself.", "theHarvester", "Nmap", "SECRET EXPLANATION"]:
            self.assertNotContains(response, text)

    def test_detail_hides_sidebar_but_keeps_top_bar(self):
        quiz = self.make_quiz(self.user)
        response = self.client.get(reverse("quizzes:detail", args=[quiz.id]))
        self.assertNotContains(response, 'id="sidebar"')
        self.assertNotContains(response, 'aria-label="Open menu"')
        self.assertContains(response, 'class="ch-topbar"')
        self.assertContains(response, 'aria-label="Account menu for owner"')
        self.assertContains(response, '<div class="qef-focus-brand d-none d-lg-flex"><a class="ch-brand" href="%s">CyberHub</a></div>' % reverse("core:home"), html=True)

    # --- Pin and delete ---

    def test_pin_and_delete_need_login_and_post(self):
        quiz = self.make_quiz(self.user)
        urls = [reverse("quizzes:pin", args=[quiz.id]), reverse("quizzes:delete", args=[self.quiz_request.id])]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        for url in urls:
            with self.subTest(url=url):
                self.assertIn(resolve_url(settings.LOGIN_URL), self.client.post(url)["Location"])

    def test_pin_moves_quiz_to_top_and_shows_unpin(self):
        newer = QuizRequest.objects.create(user=self.user, name="Newer", stamp="2026-12-01-1001", number_of_questions=8)
        quiz = self.make_quiz(self.user)
        quiz.request = self.quiz_request
        quiz.save()
        response = self.client.post(reverse("quizzes:pin", args=[quiz.id]), follow=True)
        self.assertRedirects(response, LIST_URL)
        self.assertEqual(list(response.context["quiz_requests"]), [self.quiz_request, newer])
        self.assertContains(response, 'aria-label="Unpin OSINT basics"')

    def test_other_users_quiz_cannot_be_pinned_or_deleted(self):
        their_quiz = self.make_quiz(self.other_user)
        theirs = QuizRequest.objects.create(user=self.other_user, name="Theirs", stamp="2026-12-01-1001", number_of_questions=8)
        self.assertEqual(self.client.post(reverse("quizzes:pin", args=[their_quiz.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("quizzes:delete", args=[theirs.id])).status_code, 404)
        their_quiz.refresh_from_db()
        self.assertFalse(their_quiz.is_pinned)
        self.assertTrue(QuizRequest.objects.filter(id=theirs.id).exists())

    def test_delete_redirects_with_message(self):
        response = self.client.post(reverse("quizzes:delete", args=[self.quiz_request.id]), follow=True)
        self.assertRedirects(response, LIST_URL)
        self.assertContains(response, "was moved to the Bin")
        self.quiz_request.refresh_from_db()
        self.assertIsNotNone(self.quiz_request.deleted_at)

    def test_list_has_delete_button_and_confirmation_popup(self):
        response = self.client.get(LIST_URL)
        self.assertContains(response, 'data-delete-url="%s"' % reverse("quizzes:delete", args=[self.quiz_request.id]))
        self.assertContains(response, 'id="delete-quiz-modal"')

    def test_detail_of_other_users_quiz_is_404(self):
        quiz = self.make_quiz(self.other_user)
        self.assertEqual(self.client.get(reverse("quizzes:detail", args=[quiz.id])).status_code, 404)
