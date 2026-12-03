# QEF — Quiz Exam Forge

Generates quizzes for exam preparation and records results.

## Requirements
- Sources (selecting a source is **optional**):
  - One or more individual NTT notes.
  - Entire NTT folders.
  - Other supported educational files (when appropriate).
  - No source — quiz generated from a topic/prompt alone.
- Flow: open QEF → optionally select NTT folder(s)/note(s) → QEF analyzes material → generates quiz → user takes it → results stored.
- Question types (initial ideas): multiple choice, true/false; difficulty levels.
- Review incorrect answers after a quiz.

## Implementation notes
- Generation loop (Codex, ChatGPT Plus): Create Quiz form → CyberHub writes `CODEX_SOURCES_DIR/requests/<stamp>-quiz.json` and exports chosen notes to `notes/<stamp>/` → `codex_watch` runs `codex exec` → Codex writes `quizzes/<stamp>-quiz.json` → user clicks Upload Quiz → QEF validates and saves. Template for Codex's rules: `docs/codex/AGENTS.md`.
- Request: name, notes, allow-materials, number-of-questions (8–15), question-types (multiple-choice: 4 options, 1 correct; true-or-false). Codex's quiz JSON is untrusted input: validate before saving.
- Optional fallback: local Ollama, same JSON formats and importer.
- Long folders may exceed the model's context — plan for chunking/summarizing.
- Store generated questions with the quiz so results stay meaningful even if source notes change later.
- Track a quiz's state: created vs. completed.

## Interfaces
- **Consumes**: NTT read-only services.
- **Reports to PTM**: quiz created, quiz completed (questions answered, correct, incorrect, score, topic/source).
