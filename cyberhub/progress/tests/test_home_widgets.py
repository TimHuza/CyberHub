from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from progress import services

User = get_user_model()


class HomeWidgetTests(TestCase):
    """The PTM tiles and rings that core's home page shows through {% ptm_home_tiles %} / {% ptm_home_rings %}."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")
        cls.url = reverse("core:home")

    def setUp(self):
        self.client.force_login(self.user)

    def test_empty_state(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Notes created")
        self.assertContains(response, "Quizzes created")
        self.assertContains(response, "Day streak")
        self.assertContains(response, "No quiz results yet", count=2)
        self.assertContains(response, "Open a command tab")

    def test_shows_real_numbers(self):
        services.record_event(self.user, "note_created", "ntt")
        # 2/10 then 5/5: correct answers 7/15 = 47%, quiz average (20% + 100%) / 2 = 60%
        for correct, total in [(2, 10), (5, 5)]:
            services.record_event(self.user, "quiz_completed", "qef", data={"quiz_id": 1, "topic": "Nmap", "total": total, "correct": correct, "incorrect": total - correct})
        services.record_event(self.user, "tab_viewed", "clv", data={"tab_id": 1, "tab_name": "Linux"})

        response = self.client.get(self.url)

        self.assertContains(response, "47%")
        self.assertContains(response, "60%")
        self.assertContains(response, "Linux")
        self.assertContains(response, "100%")  # Linux is the only tab visited
        self.assertNotContains(response, "No quiz results yet")

    def test_other_users_data_is_not_shown(self):
        services.record_event(self.other_user, "tab_viewed", "clv", data={"tab_id": 1, "tab_name": "Secret tab"})
        response = self.client.get(self.url)
        self.assertNotContains(response, "Secret tab")
