import json
from types import SimpleNamespace
from unittest.mock import patch

from httpx import ReadTimeout

from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from core.views import COMPONENTS

from . import services
from .models import Conversation, Message


class MentorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="learner")

    def setUp(self):
        self.url = reverse("mentor:chat")
        self.client.force_login(self.user)
        patcher = patch("core.ai.client.Client")
        self.ollama_client_factory = patcher.start()
        self.ollama = self.ollama_client_factory.return_value.__enter__.return_value
        self.addCleanup(patcher.stop)

    def mock_reply(self, status, answer):
        content = json.dumps({"status": status, "answer": answer})
        self.ollama.chat.return_value = SimpleNamespace(message=SimpleNamespace(content=content))

    def test_chat_page_links_from_sidebar_and_dashboard(self):
        response = self.client.get(self.url)

        self.assertContains(response, "Cybersecurity question")
        self.assertContains(response, "<title>Aster · CyberHub</title>", html=True)
        self.assertContains(response, "New Chat")
        self.assertContains(response, "Aster is thinking")
        self.assertContains(response, f'href="{self.url}"')
        aim = next(component for component in COMPONENTS if component["code"] == "AIM")
        self.assertEqual(aim["name"], "Aster")
        self.assertEqual(reverse(aim["url_name"]), self.url)
        self.ollama.chat.assert_not_called()

    def test_chat_requires_login(self):
        self.client.logout()

        response = self.client.post(self.url, {"question": "What is MFA?"})

        self.assertRedirects(response, f"{reverse('accounts:signup')}?next={self.url}")
        self.ollama.chat.assert_not_called()

    def test_chat_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)

        response = client.post(self.url, {"question": "What is MFA?"})

        self.assertEqual(response.status_code, 403)
        self.ollama.chat.assert_not_called()

    @override_settings(OLLAMA_TIMEOUT=125, OLLAMA_KEEP_ALIVE="45m")
    def test_cybersecurity_question_gets_sanitized_markdown_reply(self):
        question = "How does MFA protect an account?"
        self.mock_reply("cybersecurity", "**MFA** adds a second check. <script>alert(1)</script>")

        response = self.client.post(self.url, {"question": question}, follow=True)

        self.assertContains(response, "<strong>MFA</strong> adds a second check.")
        self.assertNotContains(response, "<script>alert(1)</script>")
        self.assertContains(response, question)
        self.ollama.chat.assert_called_once()
        request = self.ollama.chat.call_args.kwargs
        self.assertEqual(request["messages"][1], {"role": "user", "content": question})
        self.assertEqual(request["messages"][0]["role"], "system")
        self.assertFalse(request["think"])
        self.assertEqual(self.ollama_client_factory.call_args.kwargs["timeout"], 125)
        self.assertEqual(request["keep_alive"], "45m")

    def test_off_topic_question_receives_fixed_reply(self):
        self.mock_reply("off_topic", "This text should be discarded.")

        response = self.client.post(self.url, {"question": "What is a cucumber?"}, follow=True)

        self.assertContains(response, "Please ask a cybersecurity question.")
        self.assertNotContains(response, "This text should be discarded.")

    def test_async_reply_contains_sanitized_markdown(self):
        self.mock_reply("cybersecurity", "**MFA** adds a second check. <script>alert(1)</script>")

        response = self.client.post(
            self.url, {"question": "What is MFA?"}, headers={"Accept": "application/json"},
        )

        self.assertEqual(response.status_code, 200)
        reply = response.json()["reply_html"]
        self.assertIn("<strong>MFA</strong>", reply)
        self.assertNotIn("<script>", reply)
        self.assertContains(self.client.get(response.json()["conversation_url"]), "<strong>MFA</strong>", html=True)

    def test_async_reply_preserves_study_markdown_without_model_thinking(self):
        markdown = (
            "### How MFA works\n\n"
            "1. Enter a **password**.\n"
            "2. Confirm with a security key.\n\n"
            "### Limitations\n\n"
            "- Some MFA methods still allow phishing."
        )
        content = json.dumps({"status": "cybersecurity", "answer": markdown})
        self.ollama.chat.return_value = SimpleNamespace(
            message=SimpleNamespace(content=content, thinking="Private model draft."),
        )

        response = self.client.post(
            self.url, {"question": "How does MFA protect an account?"},
            headers={"Accept": "application/json"},
        )

        reply = response.json()["reply_html"]
        self.assertIn("<h3>How MFA works</h3>", reply)
        self.assertIn("<ol>", reply)
        self.assertIn("<strong>password</strong>", reply)
        self.assertIn("<ul>", reply)
        self.assertNotIn("Private model draft.", reply)
        saved = Message.objects.get(role=Message.Role.ASSISTANT)
        self.assertEqual(saved.content, markdown)

    def test_async_validation_error_skips_ollama(self):
        response = self.client.post(
            self.url, {"question": "  "}, headers={"Accept": "application/json"},
        )

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json(), {"error": "This field is required."})
        self.ollama.chat.assert_not_called()

    def test_async_ollama_failure_returns_readable_error(self):
        self.ollama.chat.side_effect = ReadTimeout("internal detail")

        response = self.client.post(
            self.url, {"question": "What is MFA?"}, headers={"Accept": "application/json"},
        )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"error": "Ollama took too long to answer. Please try again."})
        self.assertFalse(Conversation.objects.exists())

    def test_unsafe_answer_is_discarded(self):
        self.mock_reply("unsafe", "This text should be discarded.")

        response = self.client.post(self.url, {"question": "Can you help me break into an account?"}, follow=True)

        self.assertContains(response, "I can help with cybersecurity concepts, prevention, and defense.")
        self.assertNotContains(response, "This text should be discarded.")

    def test_malformed_reply_is_rejected(self):
        content = '{"status": "cybersecurity", "answer": false}'
        self.ollama.chat.return_value = SimpleNamespace(message=SimpleNamespace(content=content))

        response = self.client.post(self.url, {"question": "What is MFA?"})

        self.assertContains(response, "Ollama returned an invalid reply.")

    def test_empty_or_long_questions_do_not_call_ollama(self):
        for question in ("  ", "q" * 2001):
            with self.subTest(question_length=len(question)):
                response = self.client.post(self.url, {"question": question})
                self.assertIn("question", response.context["form"].errors)
        self.ollama.chat.assert_not_called()

    def test_ollama_offline(self):
        self.ollama.chat.side_effect = ConnectionError()

        response = self.client.post(self.url, {"question": "What is MFA?"})

        self.assertContains(response, "Start Ollama and try again.")

    def test_ollama_timeout(self):
        self.ollama.chat.side_effect = ReadTimeout("internal detail")

        response = self.client.post(self.url, {"question": "What is MFA?"})

        self.assertContains(response, "Ollama took too long to answer.")
        self.assertNotContains(response, "internal detail")

    def test_saved_chat_can_be_reopened_and_continued(self):
        self.mock_reply("cybersecurity", "**MFA** adds a second check.")
        first = self.client.post(self.url, {"question": "What is MFA?"})

        self.mock_reply("cybersecurity", "A hardware key is one example.")
        response = self.client.post(first.url, {"question": "Can you give an example?"}, follow=True)

        self.assertContains(response, "What is MFA?")
        self.assertContains(response, "Can you give an example?")
        self.assertContains(response, "A hardware key is one example.")
        self.assertContains(response, f'href="{first.url}" aria-current="page"')
        self.assertEqual(Conversation.objects.count(), 1)
        self.assertEqual(Message.objects.count(), 4)
        self.assertEqual(self.ollama.chat.call_args.kwargs["messages"][1:], [
            {"role": "user", "content": "What is MFA?"},
            {"role": "assistant", "content": "**MFA** adds a second check."},
            {"role": "user", "content": "Can you give an example?"},
        ])

    def test_new_chat_starts_without_transcript_or_model_context(self):
        self.mock_reply("cybersecurity", "First conversation answer.")
        first = self.client.post(self.url, {"question": "What is MFA?"})
        blank = self.client.get(self.url)
        self.assertContains(blank, "What's on your mind?")
        self.assertContains(blank, f'href="{first.url}"')
        self.assertNotContains(blank, "First conversation answer.")

        second = self.client.post(self.url, {"question": "What is a firewall?"})
        self.assertNotEqual(first.url, second.url)
        self.assertEqual(Conversation.objects.count(), 2)
        self.assertEqual(len(self.ollama.chat.call_args.kwargs["messages"]), 2)

    def test_rejected_exchange_is_visible_but_excluded_from_context(self):
        self.mock_reply("off_topic", "")
        first = self.client.post(self.url, {"question": "What is a cucumber?"})

        self.mock_reply("cybersecurity", "MFA adds a second check.")
        response = self.client.post(first.url, {"question": "What is MFA?"}, follow=True)

        self.assertContains(response, "Please ask a cybersecurity question.")
        self.assertEqual(len(self.ollama.chat.call_args.kwargs["messages"]), 2)

    def test_saved_chats_are_private(self):
        other = get_user_model().objects.create_user(username="other")
        private_chat = Conversation.objects.create(user=other, title="Private chat")
        chat_url = reverse("mentor:conversation", args=[private_chat.pk])
        self.assertNotContains(self.client.get(self.url), "Private chat")
        self.assertEqual(self.client.get(chat_url).status_code, 404)
        self.assertEqual(self.client.post(chat_url, {"question": "What is MFA?"}).status_code, 404)
        for action in ("rename", "delete"):
            with self.subTest(action=action):
                url = reverse(f"mentor:{action}_conversation", args=[private_chat.pk])
                self.assertEqual(self.client.post(url, {"title": "Changed"}).status_code, 404)
        private_chat.refresh_from_db()
        self.assertEqual(private_chat.title, "Private chat")
        self.ollama.chat.assert_not_called()

    def test_new_async_chat_supplies_sidebar_action_urls(self):
        self.mock_reply("cybersecurity", "MFA adds a second check.")
        response = self.client.post(self.url, {"question": "What is MFA?"}, HTTP_ACCEPT="application/json")
        chat = Conversation.objects.get(user=self.user)
        for action in ("rename", "delete"):
            url = reverse(f"mentor:{action}_conversation", args=[chat.pk])
            self.assertEqual(response.json()[f"{action}_url"], url)
            self.assertContains(self.client.get(self.url), f'data-{action}-url="{url}"')

    def test_rename_updates_title_and_preserves_thread(self):
        chat = Conversation.objects.create(user=self.user, title="MFA")
        Message.objects.create(conversation=chat, role=Message.Role.USER, content="What is MFA?")
        rename_url = reverse("mentor:rename_conversation", args=[chat.pk])
        chat_url = reverse("mentor:conversation", args=[chat.pk])

        response = self.client.post(rename_url, {"title": "  My MFA notes  "}, follow=True)

        self.assertRedirects(response, chat_url)
        self.assertContains(response, "My MFA notes")
        self.assertContains(response, "What is MFA?")
        chat.refresh_from_db()
        self.assertEqual(chat.title, "My MFA notes")
        self.ollama.chat.assert_not_called()

    def test_rename_rejects_invalid_titles(self):
        chat = Conversation.objects.create(user=self.user, title="MFA")
        url = reverse("mentor:rename_conversation", args=[chat.pk])
        for title in ("  ", "x" * 81):
            with self.subTest(title=title):
                self.assertEqual(self.client.post(url, {"title": title}).status_code, 400)
        chat.refresh_from_db()
        self.assertEqual(chat.title, "MFA")

    def test_delete_removes_the_selected_chat_and_its_messages(self):
        chat = Conversation.objects.create(user=self.user, title="MFA")
        Message.objects.create(conversation=chat, role=Message.Role.USER, content="What is MFA?")
        other_chat = Conversation.objects.create(user=self.user, title="Firewall")
        url = reverse("mentor:delete_conversation", args=[chat.pk])

        response = self.client.post(url, follow=True)

        self.assertRedirects(response, self.url)
        self.assertNotContains(response, "MFA")
        self.assertContains(response, other_chat.title)
        self.assertFalse(Conversation.objects.filter(pk=chat.pk).exists())
        self.assertFalse(Message.objects.filter(conversation_id=chat.pk).exists())
        self.ollama.chat.assert_not_called()

    def test_sidebar_actions_require_post_and_csrf(self):
        chat = Conversation.objects.create(user=self.user, title="MFA")
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        for action in ("rename", "delete"):
            with self.subTest(action=action):
                url = reverse(f"mentor:{action}_conversation", args=[chat.pk])
                self.assertEqual(client.get(url).status_code, 405)
                self.assertEqual(client.post(url, {"title": "Changed"}).status_code, 403)

    def test_async_rename_and_delete_return_sidebar_updates(self):
        chat = Conversation.objects.create(user=self.user, title="MFA")
        rename_url = reverse("mentor:rename_conversation", args=[chat.pk])
        delete_url = reverse("mentor:delete_conversation", args=[chat.pk])

        invalid = self.client.post(rename_url, {"title": " "}, HTTP_ACCEPT="application/json")
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("error", invalid.json())
        renamed = self.client.post(rename_url, {"title": "  MFA notes "}, HTTP_ACCEPT="application/json")
        self.assertEqual(renamed.json(), {"title": "MFA notes"})
        self.assertEqual(Conversation.objects.get(pk=chat.pk).title, "MFA notes")
        deleted = self.client.post(delete_url, HTTP_ACCEPT="application/json")
        self.assertEqual(deleted.status_code, 204)
        self.assertFalse(Conversation.objects.filter(pk=chat.pk).exists())

    def test_stale_reply_does_not_overwrite_saved_history(self):
        chat = Conversation.objects.create(user=self.user, title="MFA")
        services.save_exchange(self.user, chat, "What is MFA?", "Two factors.", include_in_context=True)

        with self.assertRaises(services.ConversationChanged):
            services.save_exchange(self.user, chat, "What is MFA?", "Stale reply.", include_in_context=True)

        self.assertEqual(list(chat.messages.values_list("content", flat=True)), ["What is MFA?", "Two factors."])
