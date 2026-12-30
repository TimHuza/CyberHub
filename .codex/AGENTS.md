# Claude Code history for Codex

The owner also works on CyberHub with Claude Code. Its memory and past session transcripts are stored outside this repo. Use them to learn what was already discussed and decided.

## Rules
- Never enter, list, search, or probe the private secrets folder named in the root `AGENTS.md`, access its contents, or run commands that access it indirectly (including Django checks or tests that load the real `.env`). Only the owner's explicit permission for that specific action can authorize folder access. Never read `.env` or `.env.*`.
- **Read-only.** Never create, edit, move or delete anything under `C:\Users\tim_c\.claude\`.
- Read `MEMORY.md` first. It is small, and each line links to one memory file.
- Do not read session files whole. They are large (up to ~3 MB). Search them by keyword, or pick one from the table below.
- Treat sessions as history. If a session disagrees with the current code or docs in this repo, the repo wins. When two sessions disagree, the newer one wins.
- Session files may contain command output. If you find something that looks like a secret, do not repeat it.

## Memory
Folder: `C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\memory\`
- `MEMORY.md` — index
- `one-line-commit-messages.md`
- `one-line-html-tags.md`
- `owner-creates-apps.md`
- `qef-take-quiz-design.md`
- `no-changelog-notes-in-docs.md`

## Sessions
Folder: `C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\`
Each session is `<id>.jsonl`, with one JSON record per line. The conversation is in records with `"type":"user"` and `"type":"assistant"`, in the `message.content` field. The title the owner gave a session is in records like `"customTitle":"<title>"`. If a session was renamed, the last title counts.

Find sessions with PowerShell:
```powershell
# newest sessions first
Get-ChildItem "C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\*.jsonl" | Sort-Object LastWriteTime -Descending | Select-Object -First 10 Name, LastWriteTime
# find a session by its title
Select-String -Path "C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\*.jsonl" -Pattern '"customTitle":"Step 7' -List | Select-Object Filename
```

**Latest work:** PTM (Step 7) is the newest finished component. See session `f153b659-5ad2-4d46-917e-8a69ede2b16a` and the code in `cyberhub/progress/`.

Newest first. "Last active" is the date the file last changed.

| Last active | Owner's title | Session ID | Topic |
|---|---|---|---|
| 2026-12-04 | Codex session context update and PTM | e77ee319-07a0-46e4-ac77-a280639c41bd | Updating this file |
| 2026-12-04 | Step 7 - PTM App | f153b659-5ad2-4d46-917e-8a69ede2b16a | Building PTM: `ActivityEvent` log, `record_event` / `record_event_once`, events `note_created` / `quiz_completed` / `quiz_imported` / `tab_viewed`, backfill commands, dashboard, home widgets, QEF Progress tab |
| 2026-12-04 | GITHUB PULL REQUESTS: Creating Pull Requests | bf94b3b0-e26a-45ac-a82c-e87c7effe35a | Pull requests |
| 2026-12-04 | GITHUB TAGS: Create GitHub Tags | ba2311ca-bf8b-4dbc-b4fc-e1e07fc88d0d | Git tags |
| 2026-12-04 | GITHUB COMMITS: Commiting | 82a83648-9e34-4690-9750-d7f559088faa | Commits |
| 2026-12-03 | (none) | c5b6c8ce-e29f-49c6-bcc4-a1720b1e8107 | QEF showed "coming soon" on home/search (`url_name` in core views) |
| 2026-12-02 | temporary - V2 | 222f217c-fa58-43f7-a03e-8ba42dfb2a8b | What prompt to give Codex when it makes a quiz |
| 2026-12-02 | Step 6 QEF App: 8a - Home & Settings Pages Quiz | e0cbe8de-f4be-42fd-97e1-c13d55a137c3 | QEF Home + Settings pages |
| 2026-12-02 | Step 6 QEF App: 7a - Quiz | 6de2f46a-c917-4056-9aff-0c00337aa872 | Taking a quiz |
| 2026-12-02 | Codex quiz generation for CyberHub (fork) | f1369541-c3f0-42ac-b055-0cdf1568b366 | Llama vs Codex for quizzes (fork) |
| 2026-12-02 | (none) | 2f9be69b-4619-425e-8c9c-39db59faad9e | Codex access to this history; ARCHITECTURE.md moved to docs/ |
| 2026-12-02 | temporary | 8cf59183-06b2-4cdb-9e84-e0bca094dd1d | venv and packages |
| 2026-12-01 | Step 6 QEF App: 5a & 5b - Uplaud Quiz | 338844fe-d60d-4557-872d-09e8a9fce055 | Upload Quiz |
| 2026-12-01 | Step 6 - 4b: the screen | eb5c4eaf-bf43-44e7-a5ec-a1346e58e882 | Create Quiz screen |
| 2026-11-30 | (none) | 63a67253-fc95-4bfb-8acb-a724783f2883 | Thank-you note |
| 2026-11-30 | (none) | 16d0dd1d-b862-4db3-b49a-1de7470cb7a9 | Llama vs Codex for quiz generation |
| 2026-11-30 | Step 6 - 4a: the engine | 9db4f9aa-8741-49c0-a526-37ebf5ddb491 | Create Quiz engine |
| 2026-11-30 | Step 6 - QEF App | c9ae4dc4-f60c-4dc5-bf48-42077444a712 | QEF plan (`docs/QEF-Plan.md`), NTT read services |
| 2026-11-30 | (none) | e81a9347-4f42-414f-b790-5c89e7357b7e | Renaming the misspelled `quizzes` app |
| 2026-11-30 | TEMPORARY: Step 6 - QEF App | c188deac-1ba9-4645-b13f-8f5495c6d3ee | First QEF step list (superseded by c9ae4dc4) |
| 2026-11-30 | (none) | c06699cd-dea2-49ec-b92d-bc54de3f51c6 | Porting skills and agents to Codex |
| 2026-11-28 | Step 5.1 - Explaining CLV code | fb6810b0-9bd7-49dc-831b-e4515f1a23ed | Explaining the CLV code |
| 2026-11-27 | (none) | e91ec046-ef8e-4aea-9b1c-b0093b82936a | Empty |
| 2026-11-26 | Step 4.2 - NTT App Back Forward Buttons | 7e6c82a7-86de-442d-939f-6f995876f32d | Folder ← → navigation |
| 2026-11-26 | GITHUB COMMITS: Commiting | e9283c90-01e9-4588-a2b2-5f4b564b289b | gt-msg agent and skill |
| 2026-11-26 | (none) | 2dcd8bba-7d44-4ec2-b100-81ae45a89c28 | Next step after CLV |
| 2026-11-25 | (none) | d9fe0857-e369-40a4-be23-2c8ee88d40ca | Missing files after the NTT merge |
| 2026-11-25 | Step 5 - CLV App | bbf38435-f225-49c6-8c90-114c2349fc4c | Building CLV |
| 2026-11-23 | GITHUB ISSUES: Making Issues messages/titles | 266ad2cf-dc41-437b-980e-87dc1aec45e0 | GitHub issues |
| 2026-11-23 | Step 4.1 - NTT App making Notes | 8c7ad7f4-8d3b-41e4-b4e4-f84db7e88def | NTT notes |
| 2026-11-23 | Step 4 - NTT App | 05496000-9d25-4e52-9df2-64f13c33649c | NTT folders |
| 2026-11-23 | 4.01 - Code Explanation | 07fd7284-94a7-4834-8d5e-26f0e81e6383 | Explaining the NTT/folders code |
| 2026-11-22 | Step 3 - Accounts | f5a8ea40-0950-4896-8f3d-aea9935677f4 | Accounts app |
| 2026-11-20 | 3.2 - Accounts Appearnace Color Mode | 37d0c03d-eb2a-492a-b474-8507aa13c087 | Color mode and font size |
| 2026-11-20 | Step 2 - Core App | 39820185-154f-4748-a03f-a285c39a9453 | Core app |
| 2026-11-20 | (none) | 084c4285-fce9-4364-903d-048fee511527 | components.md |
| 2026-11-20 | Step 3.1 - Accounts Menu | 36a73d1c-96cd-4738-b272-ee547632894a | Settings page |
| 2026-11-20 | Step 1 | f776b5b1-8fda-433f-a8a1-7e3ec9b3dcad | First step: project setup |
| 2026-11-20 | Architecture | 13ed780a-78da-4506-aab8-b3d59bc2f3e4 | ARCHITECTURE.md |
| 2026-11-20 | Created Skills, Agents, Claude.md file | beacbfdc-d018-4e83-b21b-0c0a1bfed445 | Claude Code config setup |

Sessions newer than this table are also `.jsonl` files in the same folder. Check the file dates and `customTitle` records to find them.
