# CyberHub — Architecture

> **Status:** Draft proposal — not yet approved. Decisions marked "recommended" become final only after the owner approves them (see §13 Open questions).
> **Date:** 2026-11-20

## Contents
1. Architecture overview
2. Recommended architectural approach
3. Technology stack evaluation
4. Project structure
5. Database design
6. Component integration
7. [Aster (AIM) and the shared AI client](#7-aster-aim-and-the-shared-ai-client)
8. NTT architecture
9. Security architecture
10. Testing strategy
11. Development roadmap
12. Architectural decisions
13. Open questions

### Development environment (checked 2026-11-20)
| Item | Value | Impact |
|---|---|---|
| Python | 3.12.4 | Supported by Django 5.2 |
| Django | 5.2.4 installed globally | Project will use a `venv/` instead |
| Ollama | 0.40.16 — `llama3.1:8b`, `nomic-embed-text` | Embedding model available for future RAG |
| GPU | GTX 1070 Ti, 8 GB VRAM | Model (~4.9 GB) fits on GPU; ~8K–16K token context is realistic |
| RAM | 8 GB | Tight — keep the stack light |

### AI coding assistants
| Tool | Role | Instructions it reads |
|---|---|---|
| Claude Code | Original assistant; still used alongside Codex | `CLAUDE.md`, `.claude/skills/`, `.claude/agents/` |
| Codex | Main assistant from 2026-11-30 | `AGENTS.md`, `.agents/skills/`, `.codex/agents/` |

- **Shared history:** Codex reads Claude Code's memory and past sessions, read-only, from `C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\`. The index is `.codex/AGENTS.md`, and a session can be found by its title (`"customTitle":"<title>"`).
- **Decisions live in the repo** (this file, `docs/QEF-Plan.md`), not only in chats, so every tool sees them.

---

## 1. Architecture overview

CyberHub is **one Django website** made of **five feature modules** plus a small shared core. Everything runs locally: the browser talks to Django, Django stores data in SQLite, and Django talks to Ollama over `localhost` when AI is needed.

**Aster** is CyberHub's built-in AI assistant for studying cybersecurity. It is the user-facing name of the AI Mentor (AIM) component, implemented in the `mentor` Django app and available at `/aster/`.

```mermaid
flowchart LR
    B[Browser<br/>HTML + Bootstrap + a little JS] -->|HTTP| D

    subgraph D[Django project: CyberHub]
        direction TB
        CORE[core<br/>base template, Markdown renderer, AI client]
        ACC[accounts<br/>login / user]
        NTT[notes - NTT]
        QEF[quizzes - QEF]
        CLV[commands - CLV]
        AIM[Aster<br/>mentor app - AIM]
        PTM[progress - PTM]
    end

    D --> DB[(SQLite<br/>later PostgreSQL)]
    D --> MEDIA[/media folder<br/>uploaded PDFs, images/]
    CORE -->|HTTP localhost:11434| OLL[Ollama<br/>AIM default: qwen3.5:4b]
```

---

## 2. Recommended architectural approach — modular monolith

**What it is:** a single application split internally into clearly separated modules that talk only through small public "front doors".

**Why:**
- **Microservices** (5 programs + APIs between them) add deployments, network calls and inter-service auth — no benefit for one user on one machine.
- **A "big ball of mud"** (everything imports everything) is easy at first and painful later.
- A modular monolith is **as simple to run as one app** and **as organized as separate services**; clean boundaries allow splitting later if ever needed.

### Django organization
- **One Django app per component:** `notes` (NTT), `quizzes` (QEF), `commands` (CLV), `mentor` (AIM), `progress` (PTM).
- **`core`** — shared, feature-free building blocks: base template, Markdown renderer + sanitizer, Ollama client. `core` never imports component apps.
- **`accounts`** — custom user model and login pages.

### Communication — service functions
Each app exposes **`services.py`** as its public API. Other apps call only these functions:

```python
# quizzes calls notes like this — never imports notes.models
from notes import services as notes_services
notes = notes_services.get_notes(user, folder_ids=[3])
```

| Option | Verdict |
|---|---|
| **Service functions** ✅ | Explicit, readable, testable — recommended |
| Importing other apps' models | Tight coupling; renaming a field breaks other apps |
| Internal REST API | Network overhead inside one program |
| Django signals | Hidden control flow; possibly useful later |

**Loose-coupling rules**
1. **Read services return plain data, not model objects** (e.g. a `NoteData` dataclass). Callers cannot accidentally `save()` — "read-only" is enforced by code.
2. **Dependencies point one way.** PTM has no component dependencies. NTT, QEF, and CLV report activity to PTM, and Aster reports successful badge commands. QEF calls NTT, and Aster will use the same NTT read services when note attachments are available. Aster reads CLV only through `/cmd` and reads PTM only through `/ptm` or `/dstrk`. `/dstrk` reads only the current streak. No component calls AIM.

```mermaid
flowchart LR
    NTT -->|record_event| PTM
    QEF -->|record_event| PTM
    CLV -->|record_event| PTM
    AIM -->|successful badge commands| PTM
    QEF -->|get_notes / list_folders| NTT
    AIM -.->|planned note attachments| NTT
    AIM -.->|/ptm or /dstrk| PTM
    AIM -.->|/cmd| CLV
    QEF & AIM --> CORE_AI[core.ai]
```

---

## 3. Technology stack evaluation

| Technology | Verdict | Reasoning |
|---|---|---|
| Python | ✅ Keep | Right language for Django and AI; part of the course |
| Django | ✅ **5.2 LTS** | Batteries included (auth, admin, forms, CSRF, ORM). LTS security support until April 2028 covers the whole course. Django 6.x adds features (built-in tasks, CSP) but is less stable as a learning base |
| HTML/CSS/Bootstrap 5 | ✅ Keep | Server-rendered pages are simplest to learn. Ship Bootstrap as **local static files** (offline, no third-party requests, CSP-friendly) |
| Vanilla JavaScript (minimal) | ✅ Necessary | Only for the Preview tab and chat box. No React/Vue |
| SQLite | ✅ Initially | Zero setup, ideal for one user |
| PostgreSQL | ⏳ Later | When deploying, using Docker, or needing `pgvector`. ORM-only code makes switching mostly a settings change |
| Ollama + `qwen3.5:4b` | ✅ AIM default | Local chat with thinking disabled for everyday use |
| LangChain | ❌ Not now | Our pipeline is ~100–150 lines of plain Python. Useful later for complex chains/agents or as a learning exercise |
| Docker | ⏳ Later | With PostgreSQL/deployment. Needs WSL2 on Windows 10 Home. Ollama stays on the host for GPU access |
| Git + GitHub | ✅ Day 1 | Project is not yet a Git repository — first step |

### Packages needed later (each requires approval in its phase)
| Need | Recommended | Alternative | Phase |
|---|---|---|---|
| Read `.env` | `django-environ` (also parses `DATABASE_URL`) | `python-dotenv` | 0 |
| Markdown → HTML | `markdown-it-py` (closest to GitHub) | `Python-Markdown` | 1 |
| HTML sanitizing | `nh3` (`bleach` is deprecated) | — | 1 |
| Code highlighting | `Pygments` (server-side) | highlight.js | 1 |
| Ollama access | `ollama` (official library) | `requests` | 3 |
| PDF text | `pypdf` (pure Python, permissive licence) | PyMuPDF (AGPL) | 6 |

---

## 4. Project structure

```
CyberHub/
├── manage.py
├── requirements.txt          # pinned dependency versions
├── .env.example              # variable NAMES only (committed); real .env is gitignored
├── .gitignore                # venv/, .env, db.sqlite3, media/, logs/, __pycache__/
├── README.md                 # portfolio front page
├── docs/                     # setup guide, decision records (ADRs)
│
├── config/                   # Django project settings
│   ├── settings.py
│   ├── urls.py               # root URLs: includes each app's urls.py
│   └── wsgi.py / asgi.py
│
├── core/                     # shared, feature-free building blocks
│   ├── markdown.py           # render_markdown(text) → sanitized HTML (one renderer for all)
│   ├── ai/
│   │   └── client.py         # the only code that talks to Ollama
│   ├── templates/core/base.html
│   └── static/core/          # bootstrap/, app.css, preview.js
│
├── accounts/                 # custom User model, login/logout templates
│
├── notes/        (NTT)       # every component app has the same shape:
├── quizzes/      (QEF)       #   models.py   – data owned by this component
├── commands/     (CLV)       #   services.py – public functions for other apps
├── mentor/       (AIM)       #   views.py, urls.py, forms.py, admin.py
├── progress/     (PTM)       #   templates/<app>/, tests/
│   mentor/ also: commands.py (secret-command registry), prompts.py, documents.py (PDF text)
│
├── media/                    # uploads (gitignored, never served publicly)
│   ├── mentor/files/
│   └── notes/attachments/
├── logs/                     # log files (gitignored)
└── venv/                     # virtual environment (gitignored)
```

- **Templates, static files and tests live inside each app** — components are self-contained; only the shared layout is in `core`.
- **Markdown notes live in the database**, not in a folder (§8). `media/` is only for real uploads.
- **AI client is in `core`**, not `mentor`, because QEF uses it too.

---

## 5. Database design

### Basics
- **Table** = spreadsheet, one row per item. **Foreign key (FK)** = a column holding another row's ID (creates a relationship).
- **`on_delete`**: CASCADE (delete children), PROTECT (refuse), SET_NULL (blank the link).
- Every table has a `user` FK and every query filters by user — prevents accessing others' data by changing an ID in the URL.

### ER diagram

```mermaid
erDiagram
    USER ||--o{ FOLDER : owns
    USER ||--o{ NOTE : owns
    FOLDER ||--o{ FOLDER : "contains (parent, optional)"
    FOLDER ||--o{ NOTE : contains

    USER ||--o{ QUIZ : owns
    QUIZ }o--o{ NOTE : "source notes"
    QUIZ }o--o{ FOLDER : "source folders"
    QUIZ ||--o{ QUESTION : has
    QUESTION ||--o{ CHOICE : has
    QUIZ ||--o{ QUIZ_ATTEMPT : "taken as"
    QUIZ_ATTEMPT ||--o{ ANSWER : records
    ANSWER }o--|| QUESTION : answers
    ANSWER }o--o| CHOICE : selected

    USER ||--o{ TAB : owns
    TAB ||--o{ CATEGORY : has
    CATEGORY ||--o{ CATEGORY : "sub-category (optional)"
    CATEGORY ||--o{ COMMAND : contains

    USER ||--o{ CONVERSATION : owns
    CONVERSATION ||--o{ MESSAGE : has

    USER ||--o{ ACTIVITY_EVENT : generates

    NOTE { int id string title text content datetime created_at datetime updated_at }
    FOLDER { int id string name int parent_id }
    QUIZ { int id string title string topic string difficulty string source_label datetime created_at }
    QUESTION { int id string type text text text explanation int order }
    CHOICE { int id string text bool is_correct }
    QUIZ_ATTEMPT { int id datetime started_at datetime completed_at int total int correct }
    ANSWER { int id bool is_correct }
    TAB { int id string name int order }
    CATEGORY { int id string name int order }
    COMMAND { int id string name string syntax text description text parameters text examples text personal_notes bool is_favorite }
    CONVERSATION { int id string title int revision datetime updated_at }
    MESSAGE { int id string role text content bool include_in_context datetime created_at }
    ACTIVITY_EVENT { int id string kind string source datetime occurred_at json data }
```

### NTT — notes and folders
- **Folder:** `name`, optional `parent` (Folder), `created_at`. `parent = NULL` → top-level.
- **Note:** `folder` (FK), `title`, `content` (raw Markdown), `created_at` (shown under the name), `updated_at`.
- Deleting a non-empty folder is **PROTECTed** — a misclick never wipes notes.

### QEF — quizzes, questions, attempts, answers
- **Quiz:** `topic`, `difficulty`, `source_label` (e.g. "Folder: Networking"), M2M links to source notes/folders (links disappear if a note is deleted; the quiz survives).
- **Question:** `type` (multiple choice / true-false), `text`, `explanation`. Stored **as generated** — a deliberate snapshot so old quizzes don't change when notes are edited.
- **Choice:** one row per option; true/false = 2 choices, so all types work the same.
- **QuizAttempt:** one row per attempt (retakes allowed). `completed_at` empty = in progress.
- **Answer:** chosen option per question + `is_correct` — enables reviewing incorrect answers.

### PTM — event log
- **ActivityEvent:** `kind` (`note_created`, `quiz_completed`, …), `source` (`ntt`, `qef`), `occurred_at`, `data` (small JSON, e.g. `{"quiz_id": 7, "topic": "Subnetting", "total": 10, "correct": 7}`).
- Statistics are **computed by queries** over events — no counters that can drift.
- **Not duplication:** QEF owns *the quiz*; PTM owns *the history of activity* (like a bank statement vs. a wallet). Computing stats live from other apps would make deleted notes vanish from history and make PTM depend on every component.

#### Badges

PTM owns the catalog of 10 badges, each with a stable ID. PTM evaluates each user's recorded activity and unlocks badges automatically. Each user can earn a badge once, and awards are permanent. The featured badge is a single per-user selection from that user's earned badges.

At launch, run a repeatable check against reliable existing note and quiz activity, including historical study streaks. Command detail opens and successful Aster commands require newly recorded events because existing tab visits and chat transcripts do not establish those outcomes. CLV reports the current count of personal favorites so PTM can award Quick Reference.

- **Badges page.** The **Badges** tab in the left sidebar opens a page listing all 10 badges, their generated images, and their earning requirements. Unearned badges appear in grayscale. Earned badges appear in full color.
- **Badge details.** Clicking an earned badge opens its details with the badge image, name, and description. The **Set badge** button at the bottom saves it as the user's featured badge. Setting another earned badge replaces the current selection.
- **Featured badge on the home dashboard.** The top-right **Notes created** card becomes the featured badge card and shows the selected badge's image and name. Before the user selects a badge, the card shows **Choose a badge** and links to the Badges page.
- **Badge progress on the home dashboard.** Replace **Correct answers** with **Earned badges** and move it to third in the progress row. The order is **Quiz average**, **Most visited tab**, then **Earned badges**. It is rightmost on desktop and last when the cards stack on mobile. The card shows a blue ring on the left with the percentage centered inside. On the right, **Earned badges** sits above an underlined **View my badges** link to the Badges page. The percentage is earned badges divided by all available badges. It starts at **0%**, and one of 10 badges displays **10%**.

| Badge | Description | How to earn it |
|---|---|---|
| **Bicentury Cipher** | A milestone for all the quiz practice you’ve put in. | Answer 200 quiz questions correctly across completed attempts, including retakes. |
| **Aster Insider** | You figured out Aster’s special command. | Use `/getasterbdg` on its own and save the exchange. The command is hidden from `/help` and the gallery. |
| **Clean Sweep** | You got every answer right. | Get every question right on a completed quiz with at least 10 questions. |
| **Comeback** | You learned from your mistakes and came back stronger. | Score below 70%, then at least 90% on a later completed attempt of the same quiz. Compare scores before rounding. |
| **Vault Explorer** | You explored different parts of the Command Library. | Open command details in 3 distinct library tabs. Details opened from a search result count. |
| **Quick Reference** | You built a shortlist of commands worth keeping handy. | Have 5 distinct commands favorited at the same time. Unfavoriting a command after earning the badge has no effect on the award. |
| **Teach It Back** | You practiced explaining a concept in your own words. | Receive and save successful feedback from `/feynman`. |
| **Unbroken Orbit** | A full month of showing up to study. | Record qualifying activity on 31 consecutive days using PTM's existing streak rules and project time zone. A completed historical streak counts. |
| **Field Notes** | You built an organized collection of study notes. | Create at least 3 distinct notes directly in each of 5 distinct folders. Nested folders count separately. Count each note in its original folder even if it is later moved or deleted. |
| **Perfect at Full Power** | You aced a full-length quiz. | Get 15 out of 15 on a completed quiz. Review the badge rule separately if the quiz length limit changes. |

Badge artwork will be decided later.

**Acceptance checks.** Verify threshold boundaries, retrying an event without granting duplicate awards, historical awards, and permanent awards after later activity changes. Confirm that one user's activity and featured selection are isolated from other users, and that a locked badge cannot be featured. A tab visit alone or an unsuccessful slash command earns no badge. Two earned badges display as **20%**.

### CLV — command library
- **Tab** → **Category** (optional `parent` for sub-categories) → **Command**.
- **Command:** `name`, `syntax`, `description`, `parameters`, `examples`, `personal_notes` (Markdown text).
- **Favorites:** CLV stores each user's favorites separately from the shared command entries, with one favorite per user and command.
- Tabs and categories are data created in the UI — no code changes to add new ones.

### Aster (AIM) — conversations and messages
- **Conversation:** belongs to the signed-in user and stores the title, last update time, and a revision used to detect overlapping replies.
- **Message:** belongs to a conversation and stores the role, original text, creation time, and whether it can be included in later model requests.
- Planned **EducationalFile:** uploaded file with text extracted and stored at upload time.
- Later, only if RAG is approved: **Chunk** (text + embedding) — a rebuildable index (§7).

---

## 6. Component integration

| Flow | How | Data copied? |
|---|---|---|
| NTT → QEF | `notes.services.get_notes(user, note_ids=…, folder_ids=…)` at generation time | No — only generated questions are stored |
| NTT → AIM (planned) | Aster will use the NTT read services for selected notes and folders. | No separate copy of the source material |
| NTT → PTM | `progress.services.record_event(user, "note_created", source="ntt", data={note_id, folder_id})` after save | Event only |
| QEF → PTM | `record_event(user, "quiz_completed", source="qef", data={attempt_id, quiz_id, total, correct, incorrect, topic})` | Event only |
| CLV → PTM | CLV records tab visits and will report command detail opens with the command and tab IDs, plus the milestone when a user reaches 5 concurrent favorites. | Event only |
| AIM → PTM | Aster will report the registered slash command name after it succeeds and the exchange is saved. Failed commands and exchanges that were never saved are excluded. | Event only |
| CLV → AIM | `/cmd [category]` reads command names and links from the shared library through `commands.services.list_category_commands(name)`. | Only the reply is saved in the transcript |
| PTM → AIM | `/ptm` reads `progress.services.get_summary(user)`, `get_weak_topics(user)`, and `get_day_streak(user)`. `/dstrk` calls only `get_day_streak(user)`. | Only the reply is saved in the transcript |

**Entry into PTM:** direct `record_event()` calls (recommended — visible, easy to trace and test) vs. Django signals (looser coupling, hidden flow). Because everything goes through one function, switching later only touches callers.

---

## 7. Aster (AIM) and the shared AI client

Aster explains cybersecurity concepts in plain language, answers follow-up questions, and helps users practice explaining what they have learned. Signed-in users can start a chat from the Aster navigation entry and reopen, rename, or delete conversations from the chat sidebar. Chat history is stored in CyberHub's database, and model requests go to local Ollama.

### Django ↔ Ollama
Ollama is a local HTTP server (`http://127.0.0.1:11434`). Aster calls it through the shared `core.ai.client.chat()` function.

- Django settings define the model, host, timeout, and context size. Aster uses `qwen3.5:4b` by default with thinking disabled.
- Aster asks Ollama for a structured reply with a status and Markdown answer. The mentor service validates that structure and supplies a standard reply for off-topic or unsafe requests.
- The chat shows a clear error when Ollama is unreachable, times out, or returns an invalid reply.

### Chat request flow

```mermaid
sequenceDiagram
    participant U as User (browser)
    participant V as mentor view
    participant S as mentor.services
    participant R as mentor.commands
    participant AI as core.ai.client → Ollama
    U->>V: Submit a question or slash command
    V->>S: Pass validated input and the user's chat
    S->>R: Check for a slash command
    R-->>S: Direct reply, model prompt, or ordinary question
    opt The answer needs the model
        S->>AI: System instructions, recent context, and current input
        AI-->>S: Structured reply
    end
    S-->>V: Reply and context flag
    V->>S: Save both messages in one transaction
    V-->>U: Display the sanitized Markdown reply
```

### Secret commands

| You type | What Aster does |
|---|---|
| `/ptm` | Shows study totals, quiz accuracy, up to five weak topics, and the current daily streak. Add a question to ask local Ollama about your progress. |
| `/dstrk` | Shows your current daily study streak. |
| `/cmd [category]` | Looks up a command group by its heading inside a CLV tab. Links open the entry's details or jump to the group for description-only entries. |
| `/help` | Lists the available study command names. |
| `/getasterbdg` | Awards Aster Insider when entered on its own. Hidden from `/help`. |
| `/cmpra [A] vs [B]` | Compares two items in a table. For example, `/cmpra TCP vs UDP`. |
| `/tldr [text]` | Summarizes the pasted text in 3–5 bullet points. |
| `/feynman` | Send your explanation first, then enter this command on its own to get feedback. |
| `/simpler` | Enter this command on its own to rewrite the latest study answer in simpler language. |

`/exlit` is planned in [AIM Development Phases](AIM-Phases.md).

- **Registry.** Each handler can return a direct reply or prepare a prompt and context for the local model. `/help` reads the study commands from the registry. `/cmd`, `/dstrk`, a bare `/ptm`, and `/getasterbdg` reply directly. A `/ptm` question sends progress data to the model for that turn only. Both messages are excluded from later model context.
- **Arguments.** A command can run on its own when its handler has a default. If required text or prior context is missing, AIM asks for the specific input it needs.
- Recognized **only at the start of the user's own typed message** — never in notes, PDFs or AI output.
- New command = one handler + one registry line; the chat view never changes.
- Unknown `/xyz` → friendly "unknown command" (no AI call).
- "Secret" = hidden from UI, **not** a security mechanism.

### Conversation history
The full transcript stays in the database until the user deletes the conversation. For each model request, Aster includes up to six eligible recent messages, each shortened to 500 characters. Direct command replies, off-topic or unsafe exchanges, and `/ptm` questions and replies remain visible in the transcript and are excluded from later model requests.

### Context size
- Set `num_ctx` explicitly. The context budget needs to cover the system instructions, selected notes or files, recent chat history and the response.
- Choose the context size by testing `qwen3.5:4b` with representative study material on the 8 GB GPU. Larger context sizes use more memory. Check GPU placement with `ollama ps` and measure response latency before raising the budget.

### Planned retrieval stages
| Stage | Method | When |
|---|---|---|
| 1. Put selected text in the prompt ✅ | Selected notes/folders/files inserted, within a budget; clear message if too much is selected | Phase 6 |
| 2. Simple RAG | Chunk → embed with `nomic-embed-text` → vectors in a DB table → top ~5 chunks by similarity | When material regularly exceeds the budget |
| 3. Vector database | `pgvector` or `sqlite-vec` | Only if stage 2 becomes slow |

- **Embedding ownership:** AIM owns them as a **rebuildable index** (note IDs + `updated_at`); stale notes are re-embedded. NTT needs no knowledge of AIM.
- **LangChain:** not needed for stages 1–2; worth it for complex chains, many loaders, or tool-using agents.

### Planned educational documents
- Upload: verify signature (`%PDF-`), size limit, random filename, stored in `media/`.
- Extract text once with `pypdf` into `extracted_text`; scanned PDFs (no text layer) are marked "no text found" — OCR out of scope.
- Transcripts: plain text formats read directly (format to be confirmed).

### QEF generation

**Planned user flow.** In **Create Quiz**, the user selects the NTT notes or folders to send to NotebookLM, enters a quiz name and question count, and chooses from the question types supported by both NotebookLM and QEF. CyberHub shows the request as **Generating** while it prepares the quiz. When the request is **Ready**, the user clicks **Upload Quiz** to save it in QEF and takes it in the existing CyberHub quiz screen. Completed attempts appear in **Progress** through the existing QEF completion event.

**One-time setup.** Sign in with an authorized Google account and choose a NotebookLM notebook for QEF. New requests use that notebook by default. NTT remains the source of truth for notes. QEF reads the selected Markdown through `notes/services.py` and sends the selected material to Google as notebook sources when the user submits the request.

**Background generation.** A local background process uses [`notebooklm-py`](https://github.com/teng-lin/notebooklm-py) to upload the selected notes, wait for the sources to be ready, generate a Studio quiz scoped to those source IDs, and download the quiz as JSON. QEF maps the questions, answer keys, and available explanations to its existing import format. The client uses undocumented Google endpoints that can change, so integration depends on verifying the workflow in a standalone prototype.

**Question types, count, and validation.** The client documents types such as multiple choice and short answer, along with the approximate **Fewer**, **Standard**, and **More** size presets. Map the requested count to a preset and validate each downloaded item against QEF's import rules for its type, including the question text, any choices, and the answer key. Count only valid items of the selected types. If the result has extra valid questions, keep the requested number. If it has too few, retry within a bounded limit or show a clear error. Mark the request **Ready** only when the requested count is valid and available for import. [Client command reference](https://github.com/teng-lin/notebooklm-py/blob/main/docs/cli-reference.md)

**Prototype first.** Upload one sample Markdown note to a test notebook and verify that the prototype can generate a quiz from that source and download its answer keys without manual clicks after setup. Check that a ten-question request can produce ten valid questions in QEF's import format. After that works, connect **Create Quiz** to the background process and **Upload Quiz** to its result, then verify that a completed attempt appears in **Progress**.

**Fallback.** If the direct client cannot reliably generate or download quizzes, revisit browser automation for **Studio → Quiz → Export to Forms** and read the exported form with the [Google Forms API](https://developers.google.com/workspace/forms/api/reference/rest/v1/forms). That path needs its own prototype.

The current Codex request, watcher, and JSON import workflow is documented in [QEF-Plan.md](QEF-Plan.md).

- User can **edit/delete questions** before taking a quiz (AI makes mistakes).
- Optional fallback: Ollama structured outputs, same JSON format and importer.

### Prompt-injection defence
- Retrieved content goes in clearly delimited "data, not instructions" blocks, separate from system instructions.
- The model never triggers actions — only user-typed commands do.
- AI output is rendered through the same sanitizer as notes.

---

## 8. NTT architecture

### Storage: database vs files
| | Database (TextField) ✅ | `.md` files on disk |
|---|---|---|
| Created date, folder, user | Simple columns | Inferred from filesystem (unreliable) |
| Search, QEF/AIM access | One ORM query | Walk directories, parse files |
| Security | No user-built file paths | Path-traversal risk |
| Backup | One DB file | Folder tree kept in sync |
| External editors, git diff | ❌ | ✅ |

**Recommendation:** database is the single source of truth + later **"Export as .md / .zip"**.

### Folders
`Folder` with optional `parent`. Flat usage is possible now; nesting needs no schema change.

### Code / Preview editor
- Opening a note → server-rendered, sanitized HTML (Preview by default).
- **Edit** → two Bootstrap tabs: **Code** (`<textarea>` with raw Markdown) and **Preview** (POST text + CSRF to `/notes/preview/`, returns HTML from the same `core.markdown.render_markdown()`).
- **Why server-side preview:** one renderer = Preview always matches the saved view; sanitizing in one trusted place; no JS Markdown library or DOMPurify needed.

### Rendering pipeline
`raw Markdown → markdown-it-py → Pygments highlighting → nh3 allowlist sanitizer → mark safe → template`
Shared by NTT, CLV examples and AIM answers.

### Images and attachments
| Option | Pros | Cons |
|---|---|---|
| External links only | Nothing to build | Broken links; remote loads leak IP |
| Uploads ✅ (later phase) | Class screenshots stay with notes | Validation, storage, ownership-checked view |

Phase 1: Markdown image syntax only; `NoteAttachment` uploads in a later phase.

### Access by AIM and QEF
Only via `notes/services.py`: `list_folders(user)`, `get_notes(user, folder_ids, note_ids, include_subfolders)` → `NoteData` with raw Markdown.

---

## 9. Security architecture

| Area | Practice |
|---|---|
| Authentication | Django built-in login; **open sign-up while localhost-only** (owner decision, 2026-11-20). Must be disabled or protected (e.g. invite code) before CyberHub is reachable from any network — Phase 9 requirement |
| Authorization | `@login_required` everywhere; `get_object_or_404(Model, pk=…, user=request.user)`; tests prove other users get 404 |
| CSRF | Token on every form and JS POST; never `@csrf_exempt` |
| Markdown / XSS | `nh3` allowlist; strip `<script>`, `<iframe>`, `on*=`, `javascript:`; never `|safe` unsanitized content, including AI output |
| File uploads | Extension + signature + size checks; random names; `media/` never public — served by an ownership-checking view |
| PDF processing | Maintained `pypdf` kept updated; size/page limits; errors caught; never executed |
| Local AI | Ollama bound to `127.0.0.1`; delimited untrusted context; model cannot trigger actions; structured output validated |
| Database | ORM only (no SQL string building); DB file gitignored |
| Secrets | `.env` (gitignored) + `.env.example` with names only; `DEBUG=False` + `ALLOWED_HOSTS` outside local dev; `check --deploy` before deployment |
| Backup & recovery | Scheduled copy of `db.sqlite3` + `media/` (or `dumpdata`) to another drive/cloud; code on GitHub; **test a restore once**; `.md` export as extra safety |
| Logging | No full prompts or school data at INFO level |
| Headers | `SecurityMiddleware` now; Content-Security-Policy as later hardening (easy with local Bootstrap) |

---

## 10. Testing strategy

| Kind | Meaning | Example |
|---|---|---|
| Unit | One function in isolation | `render_markdown("<script>…")` outputs no `<script>`; parser detects `/exlit` only at start |
| Component | One app's views, forms, services | Create note → saved with today's date; other user gets 404 |
| Integration | Two components via services | Completing a quiz → exactly one `quiz_completed` event with correct counts |
| AI | Always with a fake AI client | Malformed JSON → error shown, nothing saved |

- **Tool:** Django `TestCase` (`python manage.py test`); `pytest`/`coverage` optional later.
- **Migrations:** small, named, committed with the code; never edit applied migrations; `makemigrations --check` catches forgotten ones.
- **Error handling:** expected failures (AI offline, bad PDF, invalid JSON) → friendly messages; unexpected → custom 500 page + log entry.
- **Logging:** Django `LOGGING`, one logger per module, console + `logs/cyberhub.log`.
- **Code quality:** PEP 8, type hints on services, small functions; optional `ruff` and GitHub Actions CI later.
- **Maintenance:** short decision records in `docs/decisions/`; regular Django LTS patch upgrades.

---

## 11. Development roadmap

| Phase | Build | Components | Learn | Done when |
|---|---|---|---|---|
| **0. Foundation** ✅ | Git repo + GitHub, venv, Django project (`config`), `.env` settings, custom User, base template + Bootstrap, login/logout, test setup | core, accounts | Project structure, settings, auth, Git | Login works; tests pass; first push |
| **1. NTT** ✅ | Folders, note CRUD, Markdown render + sanitize, Preview default, Code/Preview tabs, creation dates | NTT | Models, migrations, forms, CRUD, templates, XSS defence, a little JS | Used in class for real |
| **2. CLV** ✅ | Tabs, categories, commands, search, favourites | CLV | Self-referencing relations, search, filtering | Used during labs |
| **3. QEF** | Existing Codex workflow and local quiz-taking ([QEF-Plan.md](QEF-Plan.md)). Planned: send selected NTT notes to NotebookLM, generate a Studio quiz with `notebooklm-py`, and prepare the downloaded JSON for Upload Quiz in the background. | QEF, NTT, PTM | Background jobs, source upload, JSON conversion and validation | Prototype uploads a sample note and downloads a quiz with answer keys. CyberHub marks the request Ready with the exact count, imports it through Upload Quiz, and records the completed attempt in Progress. |
| **4. PTM** | Event log, `record_event`; NTT reports `note_created`, QEF reports `quiz_completed`; backfill existing notes and attempts; dashboard (counts, quiz stats, weak topics) | PTM, NTT, QEF | Service layer, cross-app integration, aggregation | Dashboard numbers match real notes/quizzes |
| **5. Aster chat** | Local chat, saved conversations, and study commands with CLV and PTM lookups | AIM, CLV, PTM | Prompts, conversation history, timeouts | Chat and commands work with clear Ollama errors |
| **6. Aster study sources** | Attach notes and folders, upload PDFs or transcripts, and extract their text | AIM, NTT | Uploads, PDF parsing, context budgeting, prompt-injection defence | Aster answers from selected study sources |
| **7. PTM insights** | Progress over time, charts | PTM | Analytical queries, visualization | — |
| **8. RAG (if needed)** | Chunking, embeddings, similarity search | AIM | Embeddings, vector search | Large folders answered well |
| **9. Production-ready** | PostgreSQL, Docker, CI, backups, hardening, **disable or protect open sign-up**, note images, export | all | DevOps, containers, CI/CD | `check --deploy` clean |

**MVP = Phases 0 + 1:** a secure, login-protected Markdown notebook. NTT comes first because it needs no AI, teaches core Django, and builds up the notes that QEF and AIM will later need. QEF comes before PTM so that PTM's events and statistics are designed around real note and quiz data, not guesses. AIM comes last because it reuses the AI client from QEF and the queries from PTM.

---

## 12. Architectural decisions

| # | Decision | Recommendation | Status |
|---|---|---|---|
| D1 | Overall style | Modular monolith; one app per component + `core` | Proposed |
| D2 | User model | Custom User model from day one | Proposed |
| D3 | Communication | `services.py` functions returning plain data; no cross-app model imports | Proposed |
| D4 | Note storage | Database as source of truth; `.md` export later | Proposed |
| D5 | Markdown | One server-side renderer + sanitizer shared by NTT, CLV, AIM | Proposed |
| D6 | PTM design | Event log; statistics computed by queries | Proposed |
| D7 | AI access | One `core.ai.client` module; mocked in tests | Proposed |
| D8 | Retrieval | Put selected text in prompt first; RAG only when needed; no LangChain/vector DB now | Proposed |
| D9 | Django version | 5.2 LTS | Proposed |
| D10 | Frontend | Server-rendered templates + local Bootstrap + minimal vanilla JS | Proposed |

---

## 13. Open questions

1. **NTT folders:** nested (Subject → Module → Lesson) or flat? *Leaning nested.*
2. **Note images:** external links now and uploads later, or uploads needed early?
3. **CLV depth:** fixed `Tab → Category → Command`, or nested sub-categories?
4. **Where CyberHub runs:** localhost only, or reachable from school/phone later? (affects HTTPS, deployment, Docker timing)
5. **Users:** single user forever, or possibly classmates later?
6. **PTM entry:** direct `record_event()` calls (recommended) or Django signals?
7. **Approve D2, D4, D9:** custom User model, notes in DB, Django 5.2 LTS?
8. **School transcript format:** PDF, .txt, .docx, subtitles? (.docx needs an extra library)
9. **Quiz topics for "weak topics":** source folder name, or typed per quiz?
