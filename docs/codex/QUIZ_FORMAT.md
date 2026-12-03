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
| `type` | string | `"multiple-choice"` or `"true-or-false"`, and only the types listed in the request's `question-types`. |
| `question` | string | 1–500 characters. |
| `options` | array | **multiple-choice only.** Exactly 4 objects: `{"text": string, "correct": boolean}`. |
| `answer` | boolean | **true-or-false only.** A JSON `true` or `false`, not the string `"true"`. |
| `explanation` | string | Why the correct answer is right. 1–1000 characters. |

## Rules
- Use only the fields listed above. Extra or missing fields reject the quiz.
- multiple-choice:
  - exactly 1 option has `"correct": true`;
  - the other 3 are plausible but wrong;
  - every option `text` is 1–200 characters;
  - no two options have the same text, ignoring upper/lower case and spaces at the start or end;
  - vary the position of the correct option between questions.
- true-or-false: the `question` is a statement that is clearly true or clearly false.
- Text must not be empty or only spaces. Use plain text, not HTML.
- Text must not contain control characters. Line breaks and tabs are fine.
- The whole file must be at most 100 KB.
- Write valid JSON only: no comments and no trailing commas.
