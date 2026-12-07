from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from progress import services as progress_services

User = get_user_model()


class QuizProgressViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.url = reverse("quizzes:progress")

    def setUp(self):
        self.client.force_login(self.user)

    def complete_quiz(self, user, topic, correct, total):
        progress_services.record_event(user, "quiz_completed", "qef", data={"quiz_id": 1, "topic": topic, "total": total, "correct": correct, "incorrect": total - correct})

    def test_anonymous_user_is_redirected(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)

    def test_post_is_not_allowed(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_empty_state(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No quiz results yet.")
        self.assertContains(response, "Finish a quiz to see which topics need more study.")

    def test_shows_quiz_stats_history_and_weak_topics(self):
        # 2/10 then 5/5: accuracy 7/15 = 47%, quiz average (20% + 100%) / 2 = 60%
        self.complete_quiz(self.user, "Subnetting", correct=2, total=10)
        self.complete_quiz(self.user, "Subnetting", correct=5, total=5)

        response = self.client.get(self.url)

        self.assertContains(response, "47%")
        self.assertContains(response, "60%")
        self.assertContains(response, "2/10")
        self.assertContains(response, "2 tries")
        self.assertEqual(response.context["weak_topics"], [{"topic": "Subnetting", "attempts": 2, "percent": 47}])

    def test_other_users_data_is_not_shown(self):
        self.complete_quiz(self.other_user, "Secret quiz", correct=1, total=10)
        response = self.client.get(self.url)
        self.assertNotContains(response, "Secret quiz")
        self.assertEqual(response.context["history"], [])

    def test_progress_link_is_active_in_sidebar(self):
        response = self.client.get(self.url)
        self.assertContains(response, f'href="{self.url}" aria-current="page"')
