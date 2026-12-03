from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import TestCase
from django.urls import reverse

from quizzes.models import Quiz
from quizzes.services import search_quizzes

User = get_user_model()
HOME_URL = reverse("quizzes:home")


class SearchQuizzesServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.recon = Quiz.objects.create(user=cls.user, name="Recon basics", description="Passive and active scanning")
        cls.crypto = Quiz.objects.create(user=cls.user, name="Crypto", description="Hashes and ciphers", is_pinned=True)
        Quiz.objects.create(user=User.objects.create_user(username="other", password="test-pass-123"), name="Recon of someone else")

    def test_only_own_quizzes_pinned_first(self):
        self.assertEqual(list(search_quizzes(self.user)), [self.crypto, self.recon])

    def test_query_matches_name_or_description_ignoring_case(self):
        self.assertEqual(list(search_quizzes(self.user, "RECON")), [self.recon])
        self.assertEqual(list(search_quizzes(self.user, "hashes")), [self.crypto])

    def test_blank_query_returns_everything(self):
        self.assertEqual(len(search_quizzes(self.user, "   ")), 2)


class HomeViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.quiz = Quiz.objects.create(user=cls.user, name="Recon basics", description="Passive scanning")
        Quiz.objects.create(user=User.objects.create_user(username="other", password="test-pass-123"), name="Their secret quiz")

    def setUp(self):
        self.client.force_login(self.user)

    def test_needs_login(self):
        self.client.logout()
        self.assertRedirects(self.client.get(HOME_URL), f"{resolve_url(settings.LOGIN_URL)}?next={HOME_URL}")

    def test_refuses_post(self):
        self.assertEqual(self.client.post(HOME_URL).status_code, 405)

    def test_shows_own_quiz_cards_with_enter_link(self):
        response = self.client.get(HOME_URL)
        self.assertContains(response, "Recon basics")
        self.assertContains(response, "Passive scanning")
        self.assertContains(response, f'href="{reverse("quizzes:detail", args=[self.quiz.id])}"')
        self.assertNotContains(response, "Their secret quiz")

    def test_home_is_active_in_sidebar(self):
        self.assertContains(self.client.get(HOME_URL), f'href="{HOME_URL}" aria-current="page">Home</a>', html=False)

    def test_search_without_match_shows_message(self):
        response = self.client.get(HOME_URL, {"q": "nmap"})
        self.assertNotContains(response, "Recon basics")
        self.assertContains(response, "No quizzes match")

    def test_search_text_is_escaped(self):
        response = self.client.get(HOME_URL, {"q": "<script>alert(1)</script>"})
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, "&lt;script&gt;")

    def test_no_quizzes_links_to_quiz_tab(self):
        Quiz.objects.filter(user=self.user).delete()
        response = self.client.get(HOME_URL)
        self.assertContains(response, "No quizzes yet")
        self.assertContains(response, f'href="{reverse("quizzes:list")}"')
