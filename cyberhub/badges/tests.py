import re

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.db import IntegrityError, transaction
from django.templatetags.static import static
from django.test import Client, TestCase
from django.urls import reverse

from progress import services as progress_services
from progress.models import BadgeAward


class BadgeGalleryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="badge-collector")
        cls.url = reverse("badges:gallery")

    def test_gallery_requires_sign_in(self):
        response = self.client.get(self.url)
        self.assertRedirects(response, f"{reverse('accounts:signup')}?next={self.url}", fetch_redirect_response=False)

    def test_gallery_renders_all_badges_with_their_artwork(self):
        self.client.force_login(self.user)
        response = self.client.get(self.url)

        self.assertTemplateUsed(response, "badges/gallery.html")
        badges = response.context["badges"]
        self.assertEqual(len(badges), 10)
        self.assertEqual(len({badge.slug for badge in badges}), 10)
        for badge in badges:
            with self.subTest(badge=badge.slug):
                self.assertContains(response, badge.name)
                self.assertContains(response, badge.requirement)
                self.assertContains(response, static(badge.image_path))
                self.assertIsNotNone(finders.find(badge.image_path))

    def test_dashboard_links_to_gallery(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("core:home"))
        self.assertContains(response, f'href="{self.url}"')

    def test_earned_artwork_is_in_color_for_the_user_who_earned_it(self):
        progress_services.record_event(
            self.user,
            "quiz_completed",
            "qef",
            data={"attempt_id": 1, "quiz_id": 1, "correct": 15, "total": 15},
        )

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertEqual(response.context["earned_slugs"], {"clean-sweep", "perfect-at-full-power"})
        self.assertContains(response, "badge-gallery-image-locked", count=8)
        self.assertNotContains(response, '<p class="small fw-semibold mb-1">Earned</p>', html=True)
        self.assertContains(response, '<p class="small fw-semibold mb-1">Locked</p>', count=8, html=True)
        self.assertContains(response, 'class="stretched-link text-reset text-decoration-none"', count=2)

        other_user = get_user_model().objects.create_user(username="another-collector")
        self.client.force_login(other_user)
        response = self.client.get(self.url)
        self.assertEqual(response.context["earned_slugs"], set())
        self.assertContains(response, "badge-gallery-image-locked", count=10)


class BadgeNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="notification-owner")
        cls.other_user = get_user_model().objects.create_user(username="notification-other")
        cls.home = reverse("core:home")
        cls.gallery = reverse("badges:gallery")
        cls.url = reverse("badges:notifications")

    def setUp(self):
        self.client.force_login(self.user)

    def post_notification(self, action, *award_ids):
        return self.client.post(self.url, {"action": action, "award_id": award_ids})

    def test_new_awards_render_popups_in_order_and_show_no_counter_yet(self):
        progress_services.record_event(
            self.user,
            "quiz_completed",
            "qef",
            data={"attempt_id": 1, "quiz_id": 1, "correct": 15, "total": 15},
        )
        response = self.client.get(self.home)
        self.assertContains(response, "Congratulations!", count=2)
        self.assertContains(response, "Go to Badges", count=2)
        self.assertContains(response, "You aced a full-length quiz.")
        self.assertContains(response, static("badges/images/clean-sweep.png"))
        self.assertContains(response, 'data-badge-unread-count aria-hidden="true" hidden')
        markup = response.content.decode()
        self.assertLess(markup.index("Clean Sweep"), markup.index("Perfect at Full Power"))

    def test_ok_dismisses_one_popup_and_persists_the_unread_count(self):
        first = BadgeAward.objects.create(user=self.user, badge_slug="clean-sweep")
        second = BadgeAward.objects.create(user=self.user, badge_slug="perfect-at-full-power")

        self.assertEqual(self.post_notification("dismiss", first.pk).json(), {"unread_count": 1})
        response = self.client.get(self.home)
        self.assertContains(response, "Congratulations!", count=1)
        self.assertContains(response, "Perfect at Full Power")
        self.assertContains(response, "1 new badge</span>")
        self.assertEqual(self.post_notification("dismiss", first.pk).json(), {"unread_count": 1})

        self.assertEqual(self.post_notification("dismiss", second.pk).json(), {"unread_count": 2})
        response = self.client.get(self.home)
        self.assertNotContains(response, "Congratulations!")
        self.assertContains(response, "+2</span>")

    def test_gallery_receipt_marks_only_badges_in_its_render_seen(self):
        first = BadgeAward.objects.create(
            user=self.user, badge_slug="clean-sweep", notification_state=BadgeAward.NotificationState.UNREAD
        )
        second = BadgeAward.objects.create(user=self.user, badge_slug="perfect-at-full-power")

        response = self.client.get(self.gallery)
        self.assertNotContains(response, "Congratulations!")
        self.assertContains(response, "data-badge-gallery-receipt")
        for award in (first, second):
            self.assertContains(response, f'<input type="hidden" name="award_id" value="{award.pk}">', html=True)
        first.refresh_from_db()
        self.assertEqual(first.notification_state, BadgeAward.NotificationState.UNREAD)

        later = BadgeAward.objects.create(user=self.user, badge_slug="comeback")
        self.assertEqual(self.post_notification("seen", first.pk, second.pk).json(), {"unread_count": 0})
        self.assertEqual(self.post_notification("dismiss", first.pk).json(), {"unread_count": 0})
        first.refresh_from_db()
        later.refresh_from_db()
        self.assertEqual(first.notification_state, BadgeAward.NotificationState.SEEN)
        self.assertEqual(later.notification_state, BadgeAward.NotificationState.PENDING)
        response = self.client.get(self.home)
        self.assertContains(response, "Congratulations!", count=1)
        self.assertContains(response, "Comeback")

    def test_notifications_are_private_and_post_only(self):
        other_award = BadgeAward.objects.create(user=self.other_user, badge_slug="clean-sweep")
        self.assertNotContains(self.client.get(self.home), "Congratulations!")
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertEqual(self.post_notification("dismiss", other_award.pk).json(), {"unread_count": 0})
        self.assertEqual(self.post_notification("seen", other_award.pk).json(), {"unread_count": 0})
        other_award.refresh_from_db()
        self.assertEqual(other_award.notification_state, BadgeAward.NotificationState.PENDING)

        self.client.logout()
        self.assertEqual(self.post_notification("dismiss", other_award.pk).status_code, 302)

    def test_popup_form_supplies_a_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        award = BadgeAward.objects.create(user=self.user, badge_slug="clean-sweep")
        payload = {"action": "dismiss", "award_id": award.pk}
        self.assertEqual(client.post(self.url, payload).status_code, 403)

        markup = client.get(self.home).content.decode()
        dialog_markup = markup.split("data-badge-dismiss", maxsplit=1)[1].split("</form>", maxsplit=1)[0]
        token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', dialog_markup)
        self.assertIsNotNone(token)
        payload["csrfmiddlewaretoken"] = token.group(1)
        self.assertEqual(client.post(self.url, payload).json(), {"unread_count": 1})

    def test_pending_fragment_shows_only_the_users_pending_badge(self):
        url = reverse("badges:pending_notification", kwargs={"slug": "vault-explorer"})
        BadgeAward.objects.create(user=self.other_user, badge_slug="vault-explorer")
        self.assertEqual(self.client.get(url).status_code, 204)

        award = BadgeAward.objects.create(user=self.user, badge_slug="vault-explorer")
        response = self.client.get(url)
        self.assertTemplateUsed(response, "badges/_notification_modal.html")
        self.assertContains(response, "Vault Explorer")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertIn("no-store", response.headers["Cache-Control"])

        self.post_notification("dismiss", award.pk)
        self.assertEqual(self.client.get(url).status_code, 204)


class FeaturedBadgeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.user = user_model.objects.create_user(username="featured-owner")
        cls.other_user = user_model.objects.create_user(username="featured-other")
        awards = {"user": cls.user, "notification_state": BadgeAward.NotificationState.SEEN}
        cls.sweep = BadgeAward.objects.create(badge_slug="clean-sweep", **awards)
        cls.orbit = BadgeAward.objects.create(badge_slug="unbroken-orbit", **awards)
        cls.other_award = BadgeAward.objects.create(
            user=cls.other_user, badge_slug="vault-explorer", is_featured=True,
            notification_state=BadgeAward.NotificationState.SEEN,
        )

    def setUp(self):
        self.client.force_login(self.user)

    def badge_url(self, name, slug):
        return reverse(f"badges:{name}", args=[slug])

    def test_gallery_links_to_earned_badge_details(self):
        response = self.client.get(reverse("badges:gallery"))
        detail_url = self.badge_url("detail", self.sweep.badge_slug)
        self.assertContains(response, f'href="{detail_url}"')
        self.assertNotContains(response, f'href="{self.badge_url("detail", self.other_award.badge_slug)}"')

        detail = self.client.get(detail_url)
        self.assertTemplateUsed(detail, "badges/detail.html")
        self.assertContains(detail, "Clean Sweep")
        self.assertContains(detail, "You got every answer right.")
        self.assertContains(detail, static("badges/images/clean-sweep.png"))
        self.assertContains(detail, "Set badge")

    def test_feature_can_be_replaced_without_changing_other_users_selection(self):
        for award in (self.sweep, self.sweep, self.orbit):
            with self.subTest(badge=award.badge_slug):
                response = self.client.post(self.badge_url("feature", award.badge_slug))
                self.assertRedirects(response, self.badge_url("detail", award.badge_slug))
                self.assertEqual(progress_services.get_featured_badge(self.user).slug, award.badge_slug)
        self.assertContains(self.client.get(self.badge_url("detail", self.orbit.badge_slug)), "Featured badge")
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), {"clean-sweep", "unbroken-orbit"})
        self.assertEqual(progress_services.get_featured_badge(self.other_user).slug, self.other_award.badge_slug)

    def test_locked_or_unknown_detail_and_feature_leave_current_choice_intact(self):
        self.client.post(self.badge_url("feature", self.sweep.badge_slug))
        for slug in (self.other_award.badge_slug, "field-notes", "unknown-badge"):
            with self.subTest(slug=slug):
                self.assertEqual(self.client.get(self.badge_url("detail", slug)).status_code, 404)
                self.assertEqual(self.client.post(self.badge_url("feature", slug)).status_code, 404)
                self.assertEqual(progress_services.get_featured_badge(self.user).slug, self.sweep.badge_slug)

    def test_feature_requires_sign_in_post_and_csrf(self):
        url = self.badge_url("feature", self.sweep.badge_slug)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.get(self.badge_url("detail", self.sweep.badge_slug)).status_code, 302)
        self.assertEqual(self.client.post(url).status_code, 302)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(url).status_code, 403)
        client.get(self.badge_url("detail", self.sweep.badge_slug))
        self.assertEqual(client.post(url, headers={"X-CSRFToken": client.cookies["csrftoken"].value}).status_code, 302)

    def test_database_rejects_a_second_featured_badge_for_the_same_user(self):
        BadgeAward.objects.filter(pk=self.sweep.pk).update(is_featured=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            BadgeAward.objects.filter(pk=self.orbit.pk).update(is_featured=True)
