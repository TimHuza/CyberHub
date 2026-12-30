---
name: django-dev
description: Django and Python conventions for CyberHub — project layout, models, migrations, views, templates/Bootstrap, forms, code style, and testing. Use when writing, changing, or testing Django/Python code.
---

# Django development conventions

## Private secrets
- Never enter, list, search, or probe the private secrets folder named in the root `AGENTS.md`, access its contents, or run commands that access it indirectly (including Django checks or tests that load the real `.env`). Only the owner's explicit permission for that specific action can authorize folder access. Never read `.env` or `.env.*`.

## Layout
- One app per component (`notes`, `quizzes`, `commands`, `mentor`, `progress`) + `core` for shared things (base template, Markdown renderer, Ollama helper). Names are proposals until approved.
- Per app: `models.py`, `views.py`, `urls.py` (with `app_name`), `forms.py`, `services.py` (public API for other apps), `admin.py`, `tests/`, `templates/<app>/`.
- Django loads the external `.env` with `python-dotenv`. Keep `DEBUG` off in production.
- Dependencies pinned in `requirements.txt`; always inside `venv/`.

## Models & migrations
- Every model: `__str__`, `Meta.ordering` where a natural order exists, `created_at`/`updated_at` where useful.
- Per-user data has `user = ForeignKey(settings.AUTH_USER_MODEL, on_delete=CASCADE)`; always filter by `request.user`.
- Use `ForeignKey`/`ManyToMany` instead of storing IDs in text. Use `on_delete` deliberately.
- Migrations: small, named, committed. Never edit an applied migration. Running `migrate` needs owner approval.

## Views & templates
- Start with function-based views (easier to learn); class-based generic views when they clearly simplify.
- Keep views thin: validation in forms, business logic in `services.py`.
- `@login_required` on all user views; use `get_object_or_404(Model, pk=..., user=request.user)`.
- Templates extend `core/base.html`; Bootstrap 5 via static files or CDN (decide once). No inline `|safe` except on sanitized output.
- POST for anything that changes data; redirect after successful POST.

## Python style
- PEP 8, 4-space indent, descriptive names, type hints on service functions, short docstrings for non-obvious functions.
- Small functions; avoid premature abstraction. Comments explain *why*, not *what*.

## Testing
- Django `TestCase`; tests in `<app>/tests/`. Run with `python manage.py test [app]`.
- Test: model logic, services (especially cross-component interfaces), views (status, permissions — another user can't see my data), forms.
- Mock Ollama in tests — never call the real model in the test suite.
- Never run real Codex in tests either: fake the `codex exec` subprocess call.
- Run Django checks and relevant tests only with a setup that bypasses the real `.env`. Otherwise ask the owner to run them.
