from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from progress import services

User = get_user_model()


class DashboardViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.url = reverse("progress:dashboard")

    def setUp(self):
        self.client.force_login(self.user)

    def complete_quiz(self, user, topic, correct, total):
        services.record_event(user, "quiz_completed", "qef", data={"quiz_id": 1, "topic": topic, "total": total, "correct": correct, "incorrect": total - correct})

    def test_anonymous_user_is_redirected(self):
        self.client.logout()
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)

    def test_post_is_not_allowed(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)

    def test_empty_state(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No quiz results yet.")
        self.assertContains(response, "Finish a quiz to see which topics need more study.")
        self.assertContains(response, "—")  # accuracy with nothing answered

    def test_shows_own_stats_history_and_weak_topics(self):
        self.complete_quiz(self.user, "Subnetting", correct=2, total=10)
        response = self.client.get(self.url)
        self.assertContains(response, "20%")
        self.assertContains(response, "2/10")
        self.assertContains(response, "Subnetting")
        self.assertEqual(response.context["weak_topics"], [{"topic": "Subnetting", "attempts": 1, "percent": 20}])

    def test_other_users_data_is_not_shown(self):
        self.complete_quiz(self.other_user, "Secret topic", correct=1, total=10)
        response = self.client.get(self.url)
        self.assertNotContains(response, "Secret topic")
        self.assertEqual(response.context["history"], [])

    def test_topic_is_html_escaped(self):
        self.complete_quiz(self.user, "<script>alert(1)</script>", correct=1, total=10)
        response = self.client.get(self.url)
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")

    def test_home_page_ptm_card_links_to_dashboard(self):
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, f'href="{self.url}"')
