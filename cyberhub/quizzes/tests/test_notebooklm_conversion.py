from django.test import SimpleTestCase

from quizzes.models import QuizRequest
from quizzes.services import QuizImportError, convert_notebooklm_quiz, validate_quiz_data


class NotebookLMQuizConversionTests(SimpleTestCase):
    description = "A quiz on Python lists and tuples."

    def setUp(self):
        self.quiz_request = QuizRequest(number_of_questions=10, allow_multiple_choice=True)

    def _export(self, count=10):
        return {
            "title": "Python Quiz",
            "questions": [
                {
                    "type": "multiple_choice",
                    "question": f"Which expression defines a single-item tuple containing {number}?",
                    "answerOptions": [
                        {"text": f"({number})", "isCorrect": False, "rationale": "Parentheses only group the number."},
                        {"text": f"({number},)", "isCorrect": True, "rationale": "The trailing comma creates the tuple."},
                        {"text": f"[{number}]", "isCorrect": False},
                        {"text": f"{{{number}}}", "isCorrect": False},
                    ],
                    "hint": "Look for a comma.",
                }
                for number in range(1, count + 1)
            ],
        }

    def test_converts_ten_questions_with_answer_keys_and_explanations(self):
        quiz = convert_notebooklm_quiz(self._export(), self.quiz_request, description=self.description)

        self.assertEqual(validate_quiz_data(quiz, self.quiz_request), [])
        self.assertEqual(len(quiz["questions"]), 10)
        self.assertEqual(quiz["description"], self.description)
        self.assertEqual(quiz["questions"][0]["options"][1], {"text": "(1,)", "correct": True})
        self.assertEqual(quiz["questions"][0]["explanation"], "The trailing comma creates the tuple.")

    def test_keeps_first_ten_valid_questions_in_order(self):
        data = self._export(count=12)
        data["questions"][0]["answerOptions"][1].pop("rationale")
        data["questions"][1]["answerOptions"][1].pop("isCorrect")
        data["questions"].insert(0, {"type": "short_answer"})

        quiz = convert_notebooklm_quiz(data, self.quiz_request, description=self.description)

        self.assertEqual(
            [question["question"] for question in quiz["questions"]],
            [item["question"] for item in data["questions"][3:]],
        )

        extra = self._export(count=11)
        quiz = convert_notebooklm_quiz(extra, self.quiz_request, description=self.description)
        self.assertEqual(quiz["questions"][-1]["question"], extra["questions"][9]["question"])

    def test_reports_valid_count_when_answer_keys_or_explanations_are_missing(self):
        data = self._export()
        data["questions"][0]["answerOptions"][1].pop("rationale")
        data["questions"][1]["answerOptions"][1].pop("isCorrect")
        data["questions"][2]["answerOptions"][1]["isCorrect"] = False
        data["questions"][3]["answerOptions"][0]["isCorrect"] = True

        with self.assertRaisesMessage(QuizImportError, "returned 6 valid multiple-choice questions"):
            convert_notebooklm_quiz(data, self.quiz_request, description=self.description)

    def test_rejects_a_missing_question_list(self):
        with self.assertRaisesMessage(QuizImportError, "did not return a quiz with a question list"):
            convert_notebooklm_quiz({}, self.quiz_request, description=self.description)

    def test_respects_the_request_question_types(self):
        self.quiz_request.allow_multiple_choice = False

        with self.assertRaisesMessage(QuizImportError, "requires multiple choice to be selected"):
            convert_notebooklm_quiz(self._export(), self.quiz_request, description=self.description)
