from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import TestCase
from django.urls import reverse

# Test setup only: app code reads notes through notes.services, never these models.
from notes.models import Folder, Note
from quizzes.models import QuizRequest
from quizzes.services import QuizRequestError

User = get_user_model()

LIST_URL = reverse("quizzes:list")
CREATE_URL = reverse("quizzes:create")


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
        return {"name": "OSINT basics", "folder_ids": [str(self.folder.id)], "number_of_questions": "10", "allow_multiple_choice": "on"}

    # --- Access rules ---

    def test_pages_need_login(self):
        self.client.logout()
        for method, url in [("get", LIST_URL), ("post", CREATE_URL)]:
            with self.subTest(url=url):
                response = getattr(self.client, method)(url)
                self.assertEqual(response.status_code, 302)
                self.assertIn(resolve_url(settings.LOGIN_URL), response["Location"])

    def test_list_refuses_post_and_create_refuses_get(self):
        self.assertEqual(self.client.post(LIST_URL).status_code, 405)
        self.assertEqual(self.client.get(CREATE_URL).status_code, 405)

    # --- Quiz page ---

    def test_list_shows_only_own_requests_and_notes(self):
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "My quiz")
        self.assertNotContains(response, "Their quiz")
        self.assertContains(response, 'name="note_ids" value="%d"' % self.note.id)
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
        self.assertContains(response, "was created")
        create.assert_called_once_with(self.user, name="OSINT basics", folder_ids=[self.folder.id], note_ids=[], number_of_questions=10, allow_multiple_choice=True, allow_true_false=False, allow_materials=False)

    @mock.patch("quizzes.views.create_quiz_request")
    def test_invalid_create_reopens_popup_without_calling_service(self, create):
        response = self.client.post(CREATE_URL, {"name": "", "number_of_questions": "10"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["open_create_modal"])
        # Both form-level problems are shown together.
        self.assertContains(response, "Choose at least one question type.")
        self.assertContains(response, "Choose at least one folder or note.")
        create.assert_not_called()

    @mock.patch("quizzes.views.create_quiz_request")
    def test_invalid_create_keeps_ticked_boxes(self, create):
        data = {**self.valid_data(), "number_of_questions": "99"}
        response = self.client.post(CREATE_URL, data)
        self.assertTrue(response.context["notes_tree"][0]["checked"])
        create.assert_not_called()

    @mock.patch("quizzes.views.create_quiz_request", side_effect=QuizRequestError("Quiz generation is not set up: CODEX_SOURCES_DIR is empty."))
    def test_service_error_is_shown_in_popup(self, create):
        response = self.client.post(CREATE_URL, self.valid_data())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["open_create_modal"])
        self.assertContains(response, "CODEX_SOURCES_DIR is empty")
