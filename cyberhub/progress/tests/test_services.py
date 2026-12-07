from datetime import date, datetime, timezone as dt_timezone

from django.contrib.auth import get_user_model
from django.test import TestCase

from progress import services
from progress.models import ActivityEvent

User = get_user_model()

NOTE = ActivityEvent.Kind.NOTE_CREATED
IMPORTED = ActivityEvent.Kind.QUIZ_IMPORTED
COMPLETED = ActivityEvent.Kind.QUIZ_COMPLETED
TAB_VIEWED = ActivityEvent.Kind.TAB_VIEWED
NTT = ActivityEvent.Source.NTT
QEF = ActivityEvent.Source.QEF
CLV = ActivityEvent.Source.CLV


def day(number):
    return datetime(2026, 12, number, 10, 0, tzinfo=dt_timezone.utc)


class ServiceTestCase(TestCase):
    """Two users, so every query can be checked to ignore the other user's events."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def complete_quiz(self, topic, correct, total, user=None, on_day=1, quiz_id=1):
        return services.record_event(
            user or self.user, COMPLETED, QEF,
            data={"quiz_id": quiz_id, "topic": topic, "total": total, "correct": correct, "incorrect": total - correct},
            occurred_at=day(on_day),
        )


class RecordEventTests(ServiceTestCase):
    def test_saves_event(self):
        event = services.record_event(self.user, NOTE, NTT, data={"note_id": 5})
        event.refresh_from_db()
        self.assertEqual((event.user, event.kind, event.source, event.data), (self.user, NOTE, NTT, {"note_id": 5}))

    def test_data_defaults_to_empty_dict(self):
        event = services.record_event(self.user, NOTE, NTT)
        self.assertEqual(event.data, {})

    def test_keeps_backfilled_date(self):
        event = services.record_event(self.user, NOTE, NTT, occurred_at=day(2))
        event.refresh_from_db()
        self.assertEqual(event.occurred_at, day(2))

    def test_rejects_unknown_kind(self):
        with self.assertRaises(ValueError):
            services.record_event(self.user, "note_creatd", NTT)
        self.assertFalse(ActivityEvent.objects.exists())

    def test_rejects_unknown_source(self):
        with self.assertRaises(ValueError):
            services.record_event(self.user, NOTE, "xyz")
        self.assertFalse(ActivityEvent.objects.exists())


class RecordEventOnceTests(ServiceTestCase):
    def test_adds_then_skips_same_id(self):
        first = services.record_event_once(self.user, NOTE, NTT, data={"note_id": 5}, occurred_at=day(1), id_key="note_id")
        second = services.record_event_once(self.user, NOTE, NTT, data={"note_id": 5}, occurred_at=day(1), id_key="note_id")
        self.assertEqual((first, second), (True, False))
        self.assertEqual(ActivityEvent.objects.count(), 1)

    def test_different_id_or_user_is_added(self):
        services.record_event_once(self.user, NOTE, NTT, data={"note_id": 5}, occurred_at=day(1), id_key="note_id")
        self.assertTrue(services.record_event_once(self.user, NOTE, NTT, data={"note_id": 6}, occurred_at=day(1), id_key="note_id"))
        self.assertTrue(services.record_event_once(self.other_user, NOTE, NTT, data={"note_id": 5}, occurred_at=day(1), id_key="note_id"))


class GetSummaryTests(ServiceTestCase):
    def test_no_events(self):
        self.assertEqual(services.get_summary(self.user), {
            "notes_created": 0, "quizzes_imported": 0, "quiz_questions": 0, "quizzes_completed": 0,
            "questions_answered": 0, "correct_answers": 0, "incorrect_answers": 0,
            "accuracy_percent": None,
        })

    def test_counts_mixed_events(self):
        services.record_event(self.user, NOTE, NTT)
        services.record_event(self.user, NOTE, NTT)
        services.record_event(self.user, IMPORTED, QEF, data={"quiz_id": 1, "topic": "Nmap", "questions": 10})
        services.record_event(self.user, IMPORTED, QEF, data={"quiz_id": 2, "topic": "Ports", "questions": 5})
        self.complete_quiz("Nmap", correct=7, total=10)
        self.complete_quiz("Ports", correct=3, total=5)

        self.assertEqual(services.get_summary(self.user), {
            "notes_created": 2, "quizzes_imported": 2, "quiz_questions": 15, "quizzes_completed": 2,
            "questions_answered": 15, "correct_answers": 10, "incorrect_answers": 5,
            "accuracy_percent": 67,  # 10 / 15 = 66.7 -> 67
        })

    def test_ignores_other_users_events(self):
        services.record_event(self.other_user, NOTE, NTT)
        self.complete_quiz("Nmap", correct=1, total=10, user=self.other_user)
        summary = services.get_summary(self.user)
        self.assertEqual((summary["notes_created"], summary["quizzes_completed"]), (0, 0))


class GetQuizHistoryTests(ServiceTestCase):
    def test_newest_first_with_scores(self):
        self.complete_quiz("Nmap", correct=7, total=10, on_day=1, quiz_id=1)
        self.complete_quiz("Ports", correct=4, total=5, on_day=2, quiz_id=2)

        history = services.get_quiz_history(self.user)

        self.assertEqual([item["topic"] for item in history], ["Ports", "Nmap"])
        self.assertEqual(history[0], {
            "occurred_at": day(2), "quiz_id": 2, "topic": "Ports",
            "total": 5, "correct": 4, "incorrect": 1, "percent": 80,
        })

    def test_limit(self):
        for number in range(1, 4):
            self.complete_quiz("Nmap", correct=1, total=2, on_day=number)
        history = services.get_quiz_history(self.user, limit=2)
        self.assertEqual([item["occurred_at"] for item in history], [day(3), day(2)])

    def test_ignores_other_events_and_users(self):
        services.record_event(self.user, NOTE, NTT)
        self.complete_quiz("Nmap", correct=1, total=2, user=self.other_user)
        self.assertEqual(services.get_quiz_history(self.user), [])


class GetWeakTopicsTests(ServiceTestCase):
    def test_only_weak_topics_weakest_first(self):
        self.complete_quiz("Nmap", correct=9, total=10)   # 90% - fine
        self.complete_quiz("Ports", correct=3, total=5)   # 60%
        self.complete_quiz("Crypto", correct=1, total=5)  # 20%

        weak = services.get_weak_topics(self.user)

        self.assertEqual(weak, [
            {"topic": "Crypto", "attempts": 1, "percent": 20},
            {"topic": "Ports", "attempts": 1, "percent": 60},
        ])

    def test_attempts_are_combined_per_question(self):
        # 2/10 then 5/5 -> 7/15 = 47%, not the 60% average of the two percents
        self.complete_quiz("Subnetting", correct=2, total=10, on_day=1)
        self.complete_quiz("Subnetting", correct=5, total=5, on_day=2)
        self.assertEqual(services.get_weak_topics(self.user), [{"topic": "Subnetting", "attempts": 2, "percent": 47}])

    def test_exactly_at_threshold_is_not_weak(self):
        self.complete_quiz("Ports", correct=7, total=10)  # 70%
        self.assertEqual(services.get_weak_topics(self.user), [])

    def test_ignores_other_users(self):
        self.complete_quiz("Crypto", correct=0, total=5, user=self.other_user)
        self.assertEqual(services.get_weak_topics(self.user), [])


class GetQuizAverageTests(ServiceTestCase):
    def test_no_attempts(self):
        self.assertIsNone(services.get_quiz_average(self.user))

    def test_every_attempt_weighs_the_same(self):
        # 20% and 100% -> 60%, while accuracy (7/15) would be 47%
        self.complete_quiz("Subnetting", correct=2, total=10)
        self.complete_quiz("Subnetting", correct=5, total=5)
        self.assertEqual(services.get_quiz_average(self.user), 60)

    def test_ignores_other_users(self):
        self.complete_quiz("Nmap", correct=0, total=5, user=self.other_user)
        self.assertIsNone(services.get_quiz_average(self.user))


class GetDayStreakTests(ServiceTestCase):
    TODAY = date(2026, 12, 5)

    def active_on(self, *days, kind=NOTE, source=NTT, user=None):
        for number in days:
            services.record_event(user or self.user, kind, source, occurred_at=day(number))

    def streak(self):
        return services.get_day_streak(self.user, today=self.TODAY)

    def test_no_activity(self):
        self.assertEqual(self.streak(), 0)

    def test_consecutive_days_up_to_today(self):
        self.active_on(3, 4, 5)
        self.assertEqual(self.streak(), 3)

    def test_nothing_yet_today_counts_up_to_yesterday(self):
        self.active_on(3, 4)
        self.assertEqual(self.streak(), 2)

    def test_gap_ends_the_streak(self):
        self.active_on(1, 2, 4, 5)
        self.assertEqual(self.streak(), 2)

    def test_missed_yesterday_and_today_is_zero(self):
        self.active_on(3)
        self.assertEqual(self.streak(), 0)

    def test_several_events_on_one_day_count_once(self):
        self.active_on(5, 5, 5)
        self.assertEqual(self.streak(), 1)

    def test_quiz_activity_counts(self):
        self.active_on(4, kind=IMPORTED, source=QEF)
        self.complete_quiz("Nmap", correct=1, total=2, on_day=5)
        self.assertEqual(self.streak(), 2)

    def test_tab_views_do_not_count(self):
        self.active_on(4, 5, kind=TAB_VIEWED, source=CLV)
        self.assertEqual(self.streak(), 0)

    def test_ignores_other_users(self):
        self.active_on(4, 5, user=self.other_user)
        self.assertEqual(self.streak(), 0)


class GetMostViewedTabTests(ServiceTestCase):
    def view_tab(self, tab_id, name, user=None):
        services.record_event(user or self.user, TAB_VIEWED, CLV, data={"tab_id": tab_id, "tab_name": name})

    def test_no_visits(self):
        self.assertIsNone(services.get_most_viewed_tab(self.user))

    def test_most_visited_with_share(self):
        for _ in range(3):
            self.view_tab(1, "Git")
        self.view_tab(2, "Linux")
        self.assertEqual(services.get_most_viewed_tab(self.user), {"name": "Git", "visits": 3, "percent": 75})

    def test_renamed_tab_shows_newest_name(self):
        services.record_event(self.user, TAB_VIEWED, CLV, data={"tab_id": 1, "tab_name": "Old"}, occurred_at=day(1))
        services.record_event(self.user, TAB_VIEWED, CLV, data={"tab_id": 1, "tab_name": "New"}, occurred_at=day(2))
        self.assertEqual(services.get_most_viewed_tab(self.user)["name"], "New")

    def test_ignores_other_users(self):
        self.view_tab(1, "Git", user=self.other_user)
        self.assertIsNone(services.get_most_viewed_tab(self.user))
