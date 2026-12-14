from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from commands.models import Category, Command, CommandFavorite, Tab
from progress import services as progress_services

User = get_user_model()


class CommandViewTestCase(TestCase):
    """The seeded library is in the test database, so pages are tested against real content."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.git = Tab.objects.get(name="Git")

    def setUp(self):
        self.client.force_login(self.user)


class LoginRequiredTests(CommandViewTestCase):
    def test_anonymous_user_is_redirected_from_library(self):
        self.client.logout()
        response = self.client.get(reverse("commands:library"))
        self.assertEqual(response.status_code, 302)

    def test_anonymous_user_is_redirected_from_tab_page(self):
        self.client.logout()
        response = self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertEqual(response.status_code, 302)


class LibraryPageTests(CommandViewTestCase):
    def test_shows_all_tabs_in_order(self):
        response = self.client.get(reverse("commands:library"))
        self.assertEqual(response.status_code, 200)
        names = [tab.name for tab in response.context["tabs"]]
        self.assertEqual(names, ["Python", "Networking", "Linux", "PowerShell", "Bash", "Git"])

    def test_home_link_is_marked_active(self):
        response = self.client.get(reverse("commands:library"))
        self.assertIsNone(response.context["active_tab"])
        self.assertContains(response, 'aria-current="page"', count=1)

    def test_cards_link_to_tab_pages(self):
        response = self.client.get(reverse("commands:library"))
        self.assertContains(response, reverse("commands:tab_detail", args=[self.git.pk]))

    def test_search_data_is_embedded_as_json(self):
        response = self.client.get(reverse("commands:library"))
        self.assertContains(response, 'id="clv-tabs"')
        self.assertEqual(len(response.context["search_data"]), 6)

    def test_command_search_data_has_every_command(self):
        response = self.client.get(reverse("commands:library"))
        self.assertContains(response, 'id="clv-commands"')
        self.assertEqual(len(response.context["command_search_data"]), Command.objects.count())

    def test_command_search_links_to_tab_page_and_row(self):
        command = Command.objects.get(name="git init")
        response = self.client.get(reverse("commands:library"))
        entry = next(item for item in response.context["command_search_data"] if item["name"] == "git init")
        self.assertEqual(entry["url"], reverse("commands:tab_detail", args=[self.git.pk]) + f"#command-{command.pk}")
        self.assertEqual(entry["location"], "Git › Setup & Configuration")

    def test_library_page_query_count_does_not_grow_with_commands(self):
        # Session + user + tabs + commands (with category and tab joined in) + badge notifications.
        with self.assertNumQueries(5):
            self.client.get(reverse("commands:library"))


class TabPageTests(CommandViewTestCase):
    def test_shows_categories_and_commands(self):
        response = self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Setup &amp; Configuration")
        self.assertContains(response, "git init")

    def test_active_tab_is_marked_in_sidebar(self):
        response = self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertEqual(response.context["active_tab"], self.git)
        self.assertContains(response, 'aria-current="page"', count=1)

    def test_unknown_tab_returns_404(self):
        response = self.client.get(reverse("commands:tab_detail", args=[99999]))
        self.assertEqual(response.status_code, 404)

    def test_opening_tab_is_reported_to_ptm(self):
        self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertEqual(progress_services.get_most_viewed_tab(self.user), {"name": "Git", "visits": 1, "percent": 100})

    def test_unknown_tab_is_not_reported_to_ptm(self):
        self.client.get(reverse("commands:tab_detail", args=[99999]))
        self.assertIsNone(progress_services.get_most_viewed_tab(self.user))

    def test_markdown_in_examples_is_sanitized(self):
        category = Category.objects.create(tab=self.git, name="Unsafe")
        Command.objects.create(category=category, name="evil", description="Test.", examples="<script>alert(1)</script>")
        response = self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertNotContains(response, "<script>alert(1)</script>")

    def test_command_without_details_has_no_expand_button(self):
        category = Category.objects.create(tab=self.git, name="Plain")
        command = Command.objects.create(category=category, name="plain", description="No extras.")
        response = self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertNotContains(response, f'data-bs-target="#command-{command.pk}"')
        self.assertNotContains(response, reverse("commands:command_detail_opened", args=[command.pk]))


class CommandDetailOpenTests(CommandViewTestCase):
    def detail_open_url(self, command):
        return reverse("commands:command_detail_opened", args=[command.pk])

    def test_search_target_panel_has_a_detail_tracking_url(self):
        command = Command.objects.get(name="git init")
        search_page = self.client.get(reverse("commands:library"))
        entry = next(item for item in search_page.context["command_search_data"] if item["name"] == command.name)
        tab_url, panel_id = entry["url"].split("#")
        response = self.client.get(tab_url)
        self.assertContains(response, f'id="{panel_id}" data-detail-open-url="{self.detail_open_url(command)}"')
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), set())

    def test_endpoint_uses_the_command_tab_and_does_not_log_another_tab_visit(self):
        third_command = None
        for index, tab_name in enumerate(("Git", "Python", "Linux"), start=1):
            tab = Tab.objects.get(name=tab_name)
            category = Category.objects.create(tab=tab, name="Badge test")
            command = Command.objects.create(category=category, name="Example", description="Test", syntax="example")
            self.client.get(reverse("commands:tab_detail", args=[tab.pk]))

            response = self.client.post(self.detail_open_url(command), {"tab_id": self.git.pk})
            if index < 3:
                self.assertEqual(response.status_code, 204)
            else:
                third_command = command
                self.assertEqual(response.json(), {
                    "notification_url": reverse("badges:pending_notification", kwargs={"slug": "vault-explorer"}),
                })
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), {"vault-explorer"})
        self.assertEqual(progress_services.get_most_viewed_tab(self.user)["visits"], 1)

        self.client.post(self.detail_open_url(third_command))
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), {"vault-explorer"})

    def test_unknown_or_description_only_command_is_rejected(self):
        category = Category.objects.create(tab=self.git, name="Description only")
        command = Command.objects.create(category=category, name="Example", description="No detail panel.")
        self.assertEqual(self.client.post(self.detail_open_url(command)).status_code, 404)
        self.assertEqual(self.client.post(reverse("commands:command_detail_opened", args=[99999])).status_code, 404)

    def test_tracking_requires_sign_in_post_and_csrf(self):
        url = self.detail_open_url(Command.objects.get(name="git init"))
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code, 302)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(url).status_code, 403)
        client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(url, headers={"X-CSRFToken": token}).status_code, 204)


class FavoritesViewTests(CommandViewTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.other_user = User.objects.create_user(username="other-learner")
        cls.group = Category.objects.create(tab=cls.git, name="Favorite tests")
        cls.commands = [
            Command.objects.create(category=cls.group, name=f"Test favorite {number}", description="Reference only.")
            for number in range(1, 7)
        ]
        cls.favorites_url = reverse("commands:favorites")

    def favorite_url(self, command):
        return reverse("commands:set_favorite", args=[command.pk])

    def change_favorite(self, command, favorite):
        return self.client.post(
            self.favorite_url(command), {"favorite": "1" if favorite else "0"},
            headers={"Accept": "application/json"},
        )

    def test_favorites_are_private_and_description_only_commands_can_be_starred(self):
        mine, theirs = self.commands[:2]
        self.change_favorite(mine, True)
        CommandFavorite.objects.create(user=self.other_user, command=theirs)

        response = self.client.get(self.favorites_url)
        self.assertContains(response, mine.name)
        self.assertNotContains(response, theirs.name)
        self.assertContains(response, f'#category-{self.group.pk}')

        tab_page = self.client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        self.assertContains(tab_page, f'aria-label="Favorite {mine.name}" aria-pressed="true"')
        self.assertContains(tab_page, f'aria-label="Favorite {theirs.name}" aria-pressed="false"')
        self.change_favorite(theirs, False)
        self.assertTrue(CommandFavorite.objects.filter(user=self.other_user, command=theirs).exists())

    def test_quick_reference_needs_five_simultaneous_favorites_and_is_permanent(self):
        first, fifth, sixth = self.commands[0], self.commands[4], self.commands[5]
        for command in self.commands[:4]:
            self.assertEqual(self.change_favorite(command, True).json(), {"favorite": True})
        self.assertEqual(self.change_favorite(first, True).json(), {"favorite": True})
        self.assertEqual(CommandFavorite.objects.filter(user=self.user).count(), 4)

        self.change_favorite(first, False)
        self.assertEqual(self.change_favorite(fifth, True).json(), {"favorite": True})
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), set())

        unlocked = self.change_favorite(sixth, True).json()
        self.assertEqual(unlocked, {
            "favorite": True,
            "notification_url": reverse("badges:pending_notification", kwargs={"slug": "quick-reference"}),
        })
        self.assertEqual(CommandFavorite.objects.filter(user=self.user).count(), 5)
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), {"quick-reference"})

        self.assertEqual(self.change_favorite(sixth, False).json(), {"favorite": False})
        self.change_favorite(sixth, False)
        self.assertEqual(CommandFavorite.objects.filter(user=self.user).count(), 4)
        self.assertEqual(progress_services.get_earned_badge_slugs(self.user), {"quick-reference"})
        self.assertEqual(progress_services.get_day_streak(self.user), 0)

    def test_favorite_changes_require_post_sign_in_and_csrf(self):
        url = self.favorite_url(self.commands[0])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url, {"favorite": "maybe"}).status_code, 400)
        self.client.logout()
        self.assertEqual(self.client.get(self.favorites_url).status_code, 302)
        self.assertEqual(self.client.post(url, {"favorite": "1"}).status_code, 302)

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertEqual(client.post(url, {"favorite": "1"}).status_code, 403)
        client.get(reverse("commands:tab_detail", args=[self.git.pk]))
        token = client.cookies["csrftoken"].value
        self.assertEqual(client.post(url, {"favorite": "1"}, headers={"X-CSRFToken": token}).status_code, 302)

    def test_removing_from_the_favorites_page_can_redirect_back_to_the_list(self):
        command = self.commands[0]
        self.change_favorite(command, True)
        response = self.client.post(self.favorite_url(command), {"favorite": "0", "source": "favorites"})
        self.assertRedirects(response, self.favorites_url)
        self.assertContains(self.client.get(self.favorites_url), "Star a command to save it here.")
