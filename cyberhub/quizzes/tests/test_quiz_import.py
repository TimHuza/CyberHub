import json
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.db import DatabaseError, IntegrityError
from django.test import SimpleTestCase, TestCase, override_settings

from progress import services as progress_services
from quizzes.models import Choice, Question, Quiz, QuizRequest
from quizzes.services import ALREADY_IMPORTED_MESSAGE, MAX_REPORTED_PROBLEMS, NOT_READY_MESSAGE, QUIZ_FILE_MAX_BYTES, QuizImportError, import_quiz, validate_quiz_data

User = get_user_model()

STAMP = "2026-11-30-1415"


def mc_question(**changes) -> dict:
    question = {
        "type": "multiple-choice",
        "question": "Which tool collects subdomains from public sources?",
        "options": [
            {"text": "Nmap", "correct": False},
            {"text": "theHarvester", "correct": True},
            {"text": "Hydra", "correct": False},
            {"text": "John the Ripper", "correct": False},
        ],
        "explanation": "theHarvester searches public sources.",
    }
    question.update(changes)
    return question


def tf_question(**changes) -> dict:
    question = {"type": "true-or-false", "question": "Passive recon sends packets to the target.", "answer": False, "explanation": "Passive recon only uses public information."}
    question.update(changes)
    return question


def multiple_select_question() -> dict:
    question = mc_question(type="multiple-select", question="Select both colors.")
    question["options"] = [
        {"text": "Red", "correct": True}, {"text": "Blue", "correct": True},
        {"text": "One", "correct": False}, {"text": "Two", "correct": False},
    ]
    return question


def written_question(question_type="fill-in-the-blank", **changes) -> dict:
    question = {"type": question_type, "question": "Earth is the ___ planet from the Sun.", "accepted_answers": ["third", "3rd"], "explanation": "Earth is third in order from the Sun."}
    question.update(changes)
    return question


def quiz_data(questions: list, **changes) -> dict:
    data = {"description": "OSINT basics.", "questions": questions}
    data.update(changes)
    return data


class ValidateQuizDataTests(SimpleTestCase):
    """validate_quiz_data is pure: no database or files, so an unsaved QuizRequest is enough."""

    def setUp(self):
        self.quiz_request = QuizRequest(number_of_questions=2, allow_multiple_choice=True, allow_true_false=True)

    def problems_for(self, data) -> list[str]:
        return validate_quiz_data(data, self.quiz_request)

    def assertProblem(self, data, fragment: str):
        problems = self.problems_for(data)
        self.assertTrue(any(fragment in problem for problem in problems), f"{fragment!r} not in {problems}")

    def test_valid_quiz_has_no_problems(self):
        self.assertEqual(self.problems_for(quiz_data([mc_question(), tf_question()])), [])

    def test_multiple_select_requires_more_than_one_correct_choice(self):
        self.quiz_request.allow_multiple_select = True
        self.assertEqual(self.problems_for(quiz_data([multiple_select_question(), tf_question()])), [])
        self.assertProblem(quiz_data([mc_question(type="multiple-select"), tf_question()]), "two or three options must be correct")

    def test_written_questions_require_a_valid_answer_key(self):
        self.quiz_request.allow_fill_in_the_blank = True
        self.quiz_request.allow_short_answer = True
        self.assertProblem(quiz_data([written_question(accepted_answers=[]), tf_question()]), '"accepted_answers" must be a list')
        self.assertProblem(quiz_data([written_question(accepted_answers=["third", " THIRD "]), tf_question()]), "two accepted answers have the same text")
        self.assertProblem(quiz_data([written_question(question="A sentence without a blank."), tf_question()]), "must contain one blank")
        self.assertEqual(self.problems_for(quiz_data([written_question(), written_question("short-answer", question="What is Earth's position from the Sun?")])), [])

    def test_top_level_must_be_an_object(self):
        self.assertProblem([mc_question(), tf_question()], "must be a JSON object")

    def test_missing_and_unknown_top_level_fields(self):
        data = {"questions": [mc_question(), tf_question()], "name": "Sneaky"}
        self.assertProblem(data, 'missing field(s) "description"')
        self.assertProblem(data, 'unknown field(s) "name"')

    def test_questions_must_be_a_list(self):
        self.assertProblem(quiz_data("not a list"), '"questions" must be a list')

    def test_question_count_must_match_request(self):
        self.assertProblem(quiz_data([mc_question()]), "expected 2 questions, found 1")

    def test_type_not_allowed_by_request(self):
        self.quiz_request.allow_true_false = False
        self.assertProblem(quiz_data([mc_question(), tf_question()]), 'Question 2: type "true-or-false" was not allowed')

    def test_unknown_type(self):
        self.assertProblem(quiz_data([mc_question(type="essay"), tf_question()]), '"type" must be')
        self.assertProblem(quiz_data([mc_question(type=["list"]), tf_question()]), '"type" must be')

    def test_question_must_be_an_object(self):
        self.assertProblem(quiz_data(["What is OSINT?", tf_question()]), "Question 1 must be a JSON object")

    def test_unknown_question_field(self):
        self.assertProblem(quiz_data([mc_question(), tf_question(options=[])]), 'Question 2: unknown field(s) "options"')

    def test_missing_question_field(self):
        question = tf_question()
        del question["explanation"]
        self.assertProblem(quiz_data([mc_question(), question]), 'Question 2: missing field(s) "explanation"')

    def test_empty_or_blank_text(self):
        self.assertProblem(quiz_data([mc_question(question="   "), tf_question()]), 'Question 1: "question" must be non-empty text')
        self.assertProblem(quiz_data([mc_question(), tf_question(explanation=5)]), 'Question 2: "explanation" must be non-empty text')
        self.assertProblem(quiz_data([mc_question(), tf_question()], description=""), '"description" must be non-empty text')

    def test_text_too_long(self):
        self.assertProblem(quiz_data([mc_question(question="x" * 501), tf_question()]), "at most 500 characters (found 501)")
        self.assertProblem(quiz_data([mc_question(), tf_question()], description="x" * 301), "at most 300 characters")

    def test_multiple_choice_needs_four_options(self):
        question = mc_question()
        question["options"] = question["options"][:3]
        self.assertProblem(quiz_data([question, tf_question()]), "exactly 4 options")

    def test_option_fields_and_length(self):
        question = mc_question()
        question["options"][0] = {"text": "x" * 201, "correct": False, "hint": "no"}
        self.assertProblem(quiz_data([question, tf_question()]), 'option A: unknown field(s) "hint"')
        self.assertProblem(quiz_data([question, tf_question()]), "at most 200 characters")

    def test_exactly_one_correct_option(self):
        none_correct = mc_question()
        none_correct["options"][1]["correct"] = False
        self.assertProblem(quiz_data([none_correct, tf_question()]), "exactly one option must be correct (found 0)")
        two_correct = mc_question()
        two_correct["options"][0]["correct"] = True
        self.assertProblem(quiz_data([two_correct, tf_question()]), "exactly one option must be correct (found 2)")

    def test_correct_must_be_a_real_boolean(self):
        question = mc_question()
        question["options"][1]["correct"] = 1
        self.assertProblem(quiz_data([question, tf_question()]), 'option B: "correct" must be true or false')

    def test_duplicate_option_texts_ignore_case(self):
        question = mc_question()
        question["options"][0]["text"] = " THEHARVESTER "
        self.assertProblem(quiz_data([question, tf_question()]), "two options have the same text")

    def test_true_false_answer_must_be_a_real_boolean(self):
        self.assertProblem(quiz_data([mc_question(), tf_question(answer="true")]), '"answer" must be true or false')

    def test_unsaveable_or_control_characters_are_rejected(self):
        # A lone surrogate is valid in JSON ("\ud800") but SQLite can't save it.
        self.assertProblem(quiz_data([mc_question(question="Bad \ud800 text"), tf_question()]), '"question" contains characters that are not allowed')
        self.assertProblem(quiz_data([mc_question(), tf_question(explanation="Null\x00byte")]), '"explanation" contains characters that are not allowed')

    def test_line_breaks_and_tabs_are_allowed(self):
        self.assertEqual(self.problems_for(quiz_data([mc_question(explanation="Line one.\nLine two.\tDone."), tf_question()])), [])

    def test_field_names_in_messages_are_printable_only(self):
        problems = self.problems_for(quiz_data([mc_question(), tf_question()], **{"fake\nline": 1, "bad\ud800": 2}))
        message = next(problem for problem in problems if "unknown field" in problem)
        self.assertIn('"fakeline"', message)
        self.assertIn('"bad"', message)

    def test_problems_are_capped(self):
        self.quiz_request.number_of_questions = 15
        problems = self.problems_for(quiz_data([mc_question(question="")] * 15))
        self.assertEqual(len(problems), MAX_REPORTED_PROBLEMS)


class ImportQuizTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="owner", password="test-pass-123")
        cls.other_user = User.objects.create_user(username="other", password="test-pass-123")

    def setUp(self):
        # Each test gets its own empty CODEX_SOURCES_DIR.
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.sources = Path(temp_dir.name).resolve()
        settings_override = override_settings(CODEX_SOURCES_DIR=str(self.sources))
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.quiz_request = QuizRequest.objects.create(user=self.user, name="OSINT basics", stamp=STAMP, number_of_questions=8, allow_multiple_choice=True, allow_true_false=True, status=QuizRequest.Status.READY)
        self.valid_data = quiz_data([mc_question() for _ in range(7)] + [tf_question()])

    def write_quiz_file(self, content) -> Path:
        path = self.sources / "quizzes" / f"{STAMP}-quiz.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return path

    def assertNothingImported(self):
        self.assertFalse(Quiz.objects.exists())
        self.assertFalse(Question.objects.exists())
        self.assertFalse(Choice.objects.exists())
        self.assertEqual(progress_services.get_summary(self.user)["quizzes_imported"], 0)

    def test_import_is_reported_to_ptm(self):
        self.write_quiz_file(self.valid_data)
        import_quiz(self.user, self.quiz_request.id)
        summary = progress_services.get_summary(self.user)
        self.assertEqual((summary["quizzes_imported"], summary["quiz_questions"]), (1, 8))

    def test_imports_quiz_questions_and_choices(self):
        self.write_quiz_file(self.valid_data)

        quiz = import_quiz(self.user, self.quiz_request.id)

        self.assertEqual(quiz.user, self.user)
        self.assertEqual(quiz.name, "OSINT basics")
        self.assertEqual(quiz.description, "OSINT basics.")
        self.assertEqual(quiz.request, self.quiz_request)
        self.assertEqual(list(quiz.questions.values_list("order", flat=True)), list(range(1, 9)))
        first = quiz.questions.get(order=1)
        self.assertEqual(first.question_type, "multiple-choice")
        self.assertEqual([(c.order, c.text, c.is_correct) for c in first.choices.all()], [(1, "Nmap", False), (2, "theHarvester", True), (3, "Hydra", False), (4, "John the Ripper", False)])
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.IMPORTED)

    def test_true_false_becomes_two_choices(self):
        self.write_quiz_file(self.valid_data)

        quiz = import_quiz(self.user, self.quiz_request.id)

        last = quiz.questions.get(order=8)
        self.assertEqual(last.question_type, "true-or-false")
        self.assertEqual([(c.text, c.is_correct) for c in last.choices.all()], [("True", False), ("False", True)])

    def test_imports_multiple_select_and_written_answers(self):
        self.quiz_request.allow_multiple_select = True
        self.quiz_request.allow_fill_in_the_blank = True
        self.quiz_request.allow_short_answer = True
        self.quiz_request.save()
        self.valid_data["questions"][:3] = [multiple_select_question(), written_question(), written_question("short-answer", question="What is Earth's position from the Sun?")]
        self.write_quiz_file(self.valid_data)

        quiz = import_quiz(self.user, self.quiz_request.id)
        multiple, blank, short = list(quiz.questions.all())[:3]
        self.assertEqual(multiple.choices.filter(is_correct=True).count(), 2)
        for question in (blank, short):
            self.assertEqual(question.accepted_answers, ["third", "3rd"])
            self.assertFalse(question.choices.exists())

    def test_accepts_file_with_bom(self):
        self.write_quiz_file(b"\xef\xbb\xbf" + json.dumps(self.valid_data).encode("utf-8"))
        import_quiz(self.user, self.quiz_request.id)
        self.assertEqual(Quiz.objects.count(), 1)

    def test_missing_file_is_not_ready_and_keeps_status(self):
        with self.assertRaisesMessage(QuizImportError, NOT_READY_MESSAGE):
            import_quiz(self.user, self.quiz_request.id)
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.READY)

    def test_too_big_file_marks_failed(self):
        self.write_quiz_file(b" " * (QUIZ_FILE_MAX_BYTES + 1))
        with self.assertRaises(QuizImportError) as caught:
            import_quiz(self.user, self.quiz_request.id)
        self.assertIn("larger than 100 KB", caught.exception.problems[0])
        self.assertNothingImported()

    def test_invalid_json_marks_failed(self):
        self.write_quiz_file('{"description": "x",')
        with self.assertRaises(QuizImportError) as caught:
            import_quiz(self.user, self.quiz_request.id)
        self.assertIn("not valid JSON", caught.exception.problems[0])
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)
        self.assertNothingImported()

    def test_json_python_refuses_marks_failed_instead_of_crashing(self):
        deep_nesting = "[" * 50_000  # RecursionError inside json.loads
        huge_number = '{"description": ' + "9" * 5_000 + "}"  # ValueError: over 4300 digits
        for content in [deep_nesting, huge_number]:
            with self.subTest(content=content[:20]):
                self.write_quiz_file(content)
                with self.assertRaises(QuizImportError) as caught:
                    import_quiz(self.user, self.quiz_request.id)
                self.assertIn("not valid JSON", caught.exception.problems[0])
                self.quiz_request.refresh_from_db()
                self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)
        self.assertNothingImported()

    def test_unsaveable_text_marks_failed_instead_of_crashing(self):
        # json.dumps writes the lone surrogate as the escape \ud800, exactly as a hostile file could.
        self.valid_data["questions"][0]["question"] = "Bad \ud800 text"
        self.valid_data["bad\ud800field"] = 1
        self.write_quiz_file(self.valid_data)
        with self.assertRaises(QuizImportError):
            import_quiz(self.user, self.quiz_request.id)
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)
        self.assertIn("not allowed", self.quiz_request.error_message)
        self.assertNothingImported()

    def test_waiting_or_generating_request_is_not_imported(self):
        self.write_quiz_file(self.valid_data)
        for status in [QuizRequest.Status.WAITING, QuizRequest.Status.GENERATING]:
            with self.subTest(status=status):
                self.quiz_request.status = status
                self.quiz_request.save()
                with self.assertRaisesMessage(QuizImportError, NOT_READY_MESSAGE):
                    import_quiz(self.user, self.quiz_request.id)
        self.assertNothingImported()

    def test_other_integrity_errors_are_not_hidden(self):
        # Only a real duplicate import becomes "already imported"; anything else is a bug and must surface.
        self.write_quiz_file(self.valid_data)
        with mock.patch.object(Question.objects, "create", side_effect=IntegrityError("some other constraint")):
            with self.assertRaises(IntegrityError):
                import_quiz(self.user, self.quiz_request.id)
        self.assertNothingImported()

    def test_invalid_data_marks_failed_with_problems_and_saves_nothing(self):
        self.write_quiz_file(quiz_data([mc_question()]))
        with self.assertRaises(QuizImportError) as caught:
            import_quiz(self.user, self.quiz_request.id)
        self.assertIn("expected 8 questions, found 1", caught.exception.problems[0])
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.FAILED)
        self.assertIn("expected 8 questions", self.quiz_request.error_message)
        self.assertNothingImported()

    def test_failed_request_can_be_imported_after_the_file_is_fixed(self):
        self.write_quiz_file("not json")
        with self.assertRaises(QuizImportError):
            import_quiz(self.user, self.quiz_request.id)

        self.write_quiz_file(self.valid_data)
        import_quiz(self.user, self.quiz_request.id)

        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.IMPORTED)
        self.assertEqual(self.quiz_request.error_message, "")

    def test_other_users_request_is_refused(self):
        self.write_quiz_file(self.valid_data)
        with self.assertRaisesMessage(QuizImportError, "not found"):
            import_quiz(self.other_user, self.quiz_request.id)
        self.assertNothingImported()

    def test_importing_twice_is_refused(self):
        self.write_quiz_file(self.valid_data)
        import_quiz(self.user, self.quiz_request.id)
        with self.assertRaisesMessage(QuizImportError, ALREADY_IMPORTED_MESSAGE):
            import_quiz(self.user, self.quiz_request.id)
        self.assertEqual(Quiz.objects.count(), 1)

    def test_simultaneous_second_import_is_refused(self):
        # Simulates a double-click: another import already saved a Quiz, but our status is still "ready".
        Quiz.objects.create(user=self.user, request=self.quiz_request, name="First")
        self.write_quiz_file(self.valid_data)
        with self.assertRaisesMessage(QuizImportError, ALREADY_IMPORTED_MESSAGE):
            import_quiz(self.user, self.quiz_request.id)
        self.assertEqual(Quiz.objects.count(), 1)

    def test_failure_halfway_leaves_no_partial_quiz(self):
        self.write_quiz_file(self.valid_data)
        with mock.patch.object(Choice.objects, "bulk_create", side_effect=DatabaseError("disk full")):
            with self.assertRaises(DatabaseError):
                import_quiz(self.user, self.quiz_request.id)
        self.assertNothingImported()
        self.quiz_request.refresh_from_db()
        self.assertEqual(self.quiz_request.status, QuizRequest.Status.READY)
