from django.contrib.auth import get_user_model
from django.test import TestCase

from progress import services
from progress.models import BadgeAward


class VaultExplorerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="explorer")
        cls.other_user = get_user_model().objects.create_user(username="other-explorer")

    def open_detail(self, tab_id, command_id, *, user=None):
        return services.record_event(
            user or self.user, "command_detail_opened", "clv",
            data={"tab_id": tab_id, "command_id": command_id},
        )

    def test_awards_once_for_three_distinct_tabs(self):
        first = self.open_detail(1, 10)
        self.open_detail(1, 10)
        self.open_detail(1, 11)
        self.open_detail(2, 20)
        self.open_detail(3, 30, user=self.other_user)
        services.record_event(self.user, "tab_viewed", "clv", data={"tab_id": 3, "tab_name": "Networking"})
        self.assertEqual(services.get_earned_badge_slugs(self.user), set())

        self.open_detail(3, 30)
        self.open_detail(4, 40)
        first.delete()
        self.assertEqual(services.get_earned_badge_slugs(self.user), {"vault-explorer"})
        self.assertEqual(services.get_earned_badge_slugs(self.other_user), set())
        self.assertEqual(BadgeAward.objects.filter(user=self.user, badge_slug="vault-explorer").count(), 1)

    def test_detail_opens_do_not_count_as_tab_visits_or_study_days(self):
        self.open_detail(1, 10)
        self.open_detail(2, 20)
        self.open_detail(3, 30)
        self.assertIsNone(services.get_most_viewed_tab(self.user))
        self.assertEqual(services.get_day_streak(self.user), 0)
