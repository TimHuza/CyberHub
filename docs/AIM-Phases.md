# AIM Development Phases

Use this file as the starting point when opening a new chat for an AIM phase.

## Phase 1 - Command Registry and Study Commands

- Add a registry that recognizes slash commands at the start of a user-typed chat message.
- Implement `/help`, `/exlit`, `/cmpra`, `/tldr`, `/feynman`, and `/simpler`. Give clear feedback when a command is unknown or needs more input.

## Phase 2 - Progress Tracking and Command Library Integration

- Connect `/ptm` to Progress Tracking Manager services for progress summaries, weak topics, and the current daily streak.
- Use `/dstrk` to show only the current daily streak. Progress reads require an explicit `/ptm` or `/dstrk` command.
- Use local Ollama for questions typed after `/ptm`. Keep the question and reply visible in the chat transcript and out of later model context.
- Connect `/cmd [category]` to a read-only Command Library Vault service that lists matching categories and links to their saved entries.

## Phase 3 - Note and Folder Attachments

- Let users select individual notes or folders from Note Taker as sources for a chat question.
- Read the selected material through Note Taker's existing services and respect source ownership.

## Phase 4 - School File Uploads and Text Extraction

- Confirm the supported transcript formats.
- Add private, validated uploads for PDFs and supported transcripts. Extract text at upload and show a clear message when a scanned PDF has no text layer.

## Phase 5 - Source Context Limits and Prompt Safety

- Fit system instructions, selected sources, recent chat history, and room for the reply into Ollama's context limit.
- Keep source text separate from instructions and tell the user when too much material is selected.

## Phase 6 - End-to-End Testing with Local Ollama

- Verify the new command handlers and source handling with automated tests that use a fake Ollama client.
- Try the complete workflow with local Ollama and representative study materials, including questions about selected notes and uploaded files.

## Phase 7 - Retrieval for Large Study Materials (Optional)

- Revisit retrieval-augmented generation (RAG) if study materials regularly exceed the context limit. Evaluate retrieving relevant passages from large sources before choosing an implementation.
