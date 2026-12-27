# Quiz JSON format

Write the quiz to the path in the request's `output` field, as one JSON object in UTF-8.
CyberHub checks the file strictly. If any rule below is broken, the whole quiz is rejected.

## Example
```json
{
  "description": "Ten questions on OSINT tools and passive reconnaissance.",
  "questions": [
    {
      "type": "multiple-choice",
      "question": "Which tool collects emails and subdomains from public sources?",
      "options": [
        {"text": "Nmap", "correct": false},
        {"text": "theHarvester", "correct": true},
        {"text": "Hydra", "correct": false},
        {"text": "John the Ripper", "correct": false}
      ],
      "explanation": "theHarvester queries search engines and public data sources; it never touches the target directly."
    },
    {
      "type": "true-or-false",
      "question": "Passive reconnaissance sends packets to the target.",
      "answer": false,
      "explanation": "Passive recon only uses public information, so the target never sees any traffic from you."
    }
  ]
}
```

## Top-level fields
| Field | Type | Rules |
|---|---|---|
| `description` | string | One sentence about what the quiz covers. 1–300 characters. |
| `questions` | array | Exactly `number-of-questions` items from the request. |

## Question fields
| Field | Type | Rules |
|---|---|---|
| `type` | string | `"multiple-choice"`, `"multiple-select"`, `"fill-in-the-blank"`, `"short-answer"`, or `"true-or-false"`. The type must appear in the request's `question-types`. |
| `question` | string | 1–500 characters. |
| `options` | array | **multiple-choice and multiple-select.** Exactly 4 objects in the form `{"text": string, "correct": boolean}`. |
| `accepted_answers` | array | **fill-in-the-blank and short-answer.** 1 to 5 distinct strings, each 1–200 characters. |
| `answer` | boolean | **true-or-false only.** A JSON `true` or `false`, not the string `"true"`. |
| `explanation` | string | Why the correct answer is right. 1–1000 characters. |

## Rules
- Use only the fields listed above. Extra or missing fields reject the quiz.
- Multiple-choice has exactly one correct option. Multiple-select has two or three correct options and requires the full correct set for credit. Use plausible wrong choices and vary the positions of the correct choices.
- Each option's `text` must be 1–200 characters. Option text must be distinct after trimming spaces and ignoring case.
- Fill-in-the-blank uses one blank (`___`). Short-answer asks for a word or brief phrase. Both compare the submitted text with the accepted answers after ignoring case and normalizing whitespace.
- true-or-false: the `question` is a statement that is clearly true or clearly false.
- Text must not be empty or only spaces. Use plain text, not HTML.
- Text must not contain control characters. Line breaks and tabs are fine.
- The whole file must be at most 100 KB.
- Write valid JSON only: no comments and no trailing commas.
