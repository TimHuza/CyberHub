from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.test import TestCase
from django.urls import reverse

from progress import services as progress_services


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
        self.assertContains(response, '<p class="small fw-semibold mb-1">Earned</p>', count=2, html=True)

        other_user = get_user_model().objects.create_user(username="another-collector")
        self.client.force_login(other_user)
        response = self.client.get(self.url)
        self.assertEqual(response.context["earned_slugs"], set())
        self.assertContains(response, "badge-gallery-image-locked", count=10)
