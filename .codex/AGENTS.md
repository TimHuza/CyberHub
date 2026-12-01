# Claude Code history for Codex

The owner also works on CyberHub with Claude Code. Its memory and past session transcripts are stored outside this repo. Use them to learn what was already discussed and decided.

## Rules
- **Read-only.** Never create, edit, move or delete anything under `C:\Users\tim_c\.claude\`.
- Read `MEMORY.md` first. It is small, and each line links to one memory file.
- Do not read session files whole. They are large (up to ~3 MB). Search them by keyword, or pick one from the table below.
- Treat sessions as history. If a session disagrees with the current code or docs in this repo, the repo wins.
- Session files may contain command output. If you find something that looks like a secret, do not repeat it.

## Memory
Folder: `C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\memory\`
- `MEMORY.md` — index
- `one-line-commit-messages.md`
- `one-line-html-tags.md`
- `owner-creates-apps.md`
- `no-changelog-notes-in-docs.md`

## Sessions
Folder: `C:\Users\tim_c\.claude\projects\e--Projects-CyberHub\`
Each session is `<id>.jsonl`, with one JSON record per line. The conversation is in records with `"type":"user"` and `"type":"assistant"`, in the `message.content` field.

| Date | Session ID | Topic |
|---|---|---|
| 2026-11-20 | beacbfdc-d018-4e83-b21b-0c0a1bfed445 | Claude Code config setup |
| 2026-11-20 | 13ed780a-78da-4506-aab8-b3d59bc2f3e4 | ARCHITECTURE.md |
| 2026-11-20 | 084c4285-fce9-4364-903d-048fee511527 | components.md |
| 2026-11-20 | f776b5b1-8fda-433f-a8a1-7e3ec9b3dcad | First step |
| 2026-11-20 | 39820185-154f-4748-a03f-a285c39a9453 | Step 2: core app |
| 2026-11-20 | 36a73d1c-96cd-4738-b272-ee547632894a | Settings page |
| 2026-11-20 | 37d0c03d-eb2a-492a-b474-8507aa13c087 | Appearance: color mode and font size |
| 2026-11-22 | f5a8ea40-0950-4896-8f3d-aea9935677f4 | Step 3 (after core) |
| 2026-11-23 | 05496000-9d25-4e52-9df2-64f13c33649c | After accounts → step 4 |
| 2026-11-23 | 8c7ad7f4-8d3b-41e4-b4e4-f84db7e88def | After creating folders |
| 2026-11-23 | 07fd7284-94a7-4834-8d5e-26f0e81e6383 | Explaining the NTT/folders code |
| 2026-11-23 | 266ad2cf-dc41-437b-980e-87dc1aec45e0 | Folder ← → navigation |
| 2026-11-25 | bf94b3b0-e26a-45ac-a82c-e87c7effe35a | PR for appearance color mode |
| 2026-11-25 | bbf38435-f225-49c6-8c90-114c2349fc4c | Next step after NTT |
| 2026-11-25 | ba2311ca-bf8b-4dbc-b4fc-e1e07fc88d0d | Tag v0.2.0 |
| 2026-11-25 | d9fe0857-e369-40a4-be23-2c8ee88d40ca | Missing files after the NTT merge |
| 2026-11-26 | e9283c90-01e9-4588-a2b2-5f4b564b289b | git-commit agent files |
| 2026-11-26 | 7e6c82a7-86de-442d-939f-6f995876f32d | Prompts / CLV requirements |
| 2026-11-26 | 2dcd8bba-7d44-4ec2-b100-81ae45a89c28 | Next step after CLV |
| 2026-11-28 | fb6810b0-9bd7-49dc-831b-e4515f1a23ed | Explaining the CLV code |
| 2026-11-30 | 8cf59183-06b2-4cdb-9e84-e0bca094dd1d | venv and packages |
| 2026-11-30 | c06699cd-dea2-49ec-b92d-bc54de3f51c6 | Porting skills and agents to Codex |
| 2026-11-30 | 16d0dd1d-b862-4db3-b49a-1de7470cb7a9 | Codex quiz generation (Llama vs Codex) |
| 2026-11-30 | c188deac-1ba9-4645-b13f-8f5495c6d3ee | QEF steps |
| 2026-11-30 | c9ae4dc4-f60c-4dc5-bf48-42077444a712 | QEF first step planning |
| 2026-11-30 | 2f9be69b-4619-425e-8c9c-39db59faad9e | Giving Codex access to this history |

New sessions added after this list are also `.jsonl` files in the same folder. Check the file dates to find them.
