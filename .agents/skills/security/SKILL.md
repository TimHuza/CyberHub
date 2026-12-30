---
name: security
description: CyberHub security checklist — Markdown/XSS sanitization, file uploads, Django auth/CSRF, secrets, and prompt injection for the local LLM. Use when code handles user input, rendered Markdown, uploads, authentication, AI prompts, or settings; and when reviewing code.
---

# Security checklist

## Markdown & XSS (NTT, CLV, AIM output)
- Render Markdown server-side, then **sanitize** the HTML with an allowlist (e.g. `nh3` or `bleach`) before marking it safe. Never `|safe` raw user content or raw LLM output.
- Strip `javascript:` URLs, event handlers (`onerror=`…), `<script>`, `<iframe>`, `<style>`.
- If rendering client-side for Preview, sanitize there too (e.g. DOMPurify) — and keep server-side rendering authoritative.

## File uploads (AIM files, NTT images)
- Validate extension **and** content type; enforce a max size.
- Store outside templates/static, under `MEDIA_ROOT`, with generated filenames (never trust the uploaded name — path traversal).
- Serve only to the owning user. Never execute or `eval` uploaded content.
- Parse PDFs with a maintained library; handle parse failures gracefully.

## Django basics
- Never enter, list, search, or probe the private secrets folder named in the root `AGENTS.md`, access its contents, or run commands that access it indirectly (including Django checks or tests that load the real `.env`). Only the owner's explicit permission for that specific action can authorize folder access. Never read `.env` or `.env.*`.
- CSRF token on every POST form; don't use `@csrf_exempt`.
- `@login_required` + filter by `request.user` on every object lookup (prevents IDOR — seeing others' data by changing an ID).
- Use the ORM; never build SQL with string formatting. If raw SQL is unavoidable, use parameters.
- Store `SECRET_KEY` and database credentials in the external `.env`. `DEBUG=False` and proper `ALLOWED_HOSTS` outside development.
- Run `python manage.py check --deploy` before deployment with a setup that bypasses the real `.env`, or ask the owner to run it.

## LLM / prompt injection (AIM, QEF)
- Note text, PDFs and transcripts are **untrusted data**: put them in clearly delimited context blocks, separate from system instructions.
- The LLM must never trigger actions (DB writes, file access, PTM queries) by itself — only code paths chosen by the user's command (e.g. `/ptm`) do that.
- Validate structured LLM output (QEF JSON) before saving; treat it as user input.
- Keep Ollama bound to localhost; no cloud AI APIs without owner approval.
- Exception: Codex for QEF quiz generation, run only in `CODEX_SOURCES_DIR` (outside the repo), sandboxed to that folder. The watcher calls it with `subprocess` (argument list, `shell=False`, timeout). Every file path written or read is checked to stay inside that folder.
- Don't log full prompts containing personal school data at INFO level.

## Dependencies
- Install only approved packages; pin versions; prefer well-maintained libraries.
