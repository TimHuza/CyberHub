import json
import re
from dataclasses import dataclass

from commands import services as library_services
from progress import services as progress_services


WEAK_TOPICS_LIMIT = 5
ASTER_INSIDER_COMMAND = "/getasterbdg"
FEYNMAN_COMMAND = "/feynman"
FEYNMAN_EXPLANATION_REQUEST = "Send your explanation first, then type `/feynman`."


@dataclass(frozen=True)
class StudyPrompt:
    instructions: str
    content: str
    badge_command: str | None = None


@dataclass(frozen=True)
class ProgressPrompt:
    content: str


@dataclass(frozen=True)
class BadgeReply:
    text: str
    command: str


def _markdown_text(text: str) -> str:
    """Display saved labels as text inside the generated Markdown."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!<>|&~])", r"\\\1", " ".join(text.split()))


def _help(user, arguments: str, history: list[dict[str, str]]) -> str:
    return "\n".join(f"- `{name}`" for name in COMMANDS if name != ASTER_INSIDER_COMMAND)


def _aster_insider(user, arguments: str, history: list[dict[str, str]]) -> BadgeReply | str:
    if arguments:
        return f"Type `{ASTER_INSIDER_COMMAND}` on its own."
    return BadgeReply("You found my special command!", ASTER_INSIDER_COMMAND)


def _compare(user, arguments: str, history: list[dict[str, str]]) -> StudyPrompt | str:
    # Prefer an explicit "vs" so an item can contain a comma.
    parts = re.split(r"(?<!\S)vs(?!\S)", arguments, flags=re.IGNORECASE)
    if len(parts) == 1:
        parts = arguments.split(",")
    items = [part.strip() for part in parts]
    if len(items) != 2 or not all(items):
        return "Enter two items using `/cmpra A vs B` or `/cmpra A, B`."

    first, second = items
    return StudyPrompt(
        "Compare the two items in a Markdown table. Use clear criteria that show how the items differ.",
        f"First item: {first}\nSecond item: {second}",
    )


def _summarize(user, arguments: str, history: list[dict[str, str]]) -> StudyPrompt | str:
    if not arguments:
        return "Paste the text you want summarized after `/tldr`."
    return StudyPrompt("Summarize the supplied text in 3–5 concise Markdown bullets.", arguments)


def _feynman(user, arguments: str, history: list[dict[str, str]]) -> StudyPrompt | str:
    if arguments:
        return "Send your explanation first, then type `/feynman` on its own."

    for message in reversed(history):
        if message["role"] == "user" and _parse(message["content"]) is None:
            return StudyPrompt(
                "Review the learner's explanation. Say what they got right and point out mistakes or gaps. "
                'If the supplied message contains no explanation, use status "needs_explanation" '
                "with an empty answer.",
                message["content"],
                badge_command=FEYNMAN_COMMAND,
            )
    return FEYNMAN_EXPLANATION_REQUEST


def _simplify(user, arguments: str, history: list[dict[str, str]]) -> StudyPrompt | str:
    if arguments:
        return "Type `/simpler` on its own to simplify Aster's latest study answer."

    for message in reversed(history):
        if message["role"] == "assistant":
            return StudyPrompt(
                "Rewrite the supplied answer in simpler language. Keep its meaning and key facts.",
                message["content"],
            )
    return "Ask a study question first, then type `/simpler` to simplify Aster's answer."


def _streak_label(streak: int) -> str:
    return f"Current streak: {streak} {'day' if streak == 1 else 'days'}"


def _daily_streak(user, arguments: str, history: list[dict[str, str]]) -> str:
    if arguments:
        return "Type `/dstrk` on its own to show your current study streak."
    return _streak_label(progress_services.get_day_streak(user))


def _progress(user, arguments: str, history: list[dict[str, str]]) -> ProgressPrompt | str:
    summary = progress_services.get_summary(user)
    streak = progress_services.get_day_streak(user)
    weak_topics = progress_services.get_weak_topics(user)[:WEAK_TOPICS_LIMIT]
    if arguments:
        return ProgressPrompt(json.dumps({
            "question": arguments,
            "summary": summary,
            "study_streak_days": streak,
            "weak_topics_below_percent": progress_services.WEAK_TOPIC_PERCENT,
            "weakest_topics": weak_topics,
        }, ensure_ascii=False))

    accuracy = summary["accuracy_percent"]
    accuracy_label = "No scored answers yet" if accuracy is None else f"{accuracy}%"
    lines = [
        "### Study progress",
        "",
        f"- Notes created: {summary['notes_created']}",
        f"- Quizzes imported: {summary['quizzes_imported']}",
        f"- Quiz attempts completed: {summary['quizzes_completed']}",
        f"- Questions answered: {summary['questions_answered']}",
        f"- Quiz accuracy: {accuracy_label}",
        f"- {_streak_label(streak)}",
        "",
        f"### Topics to review (below {progress_services.WEAK_TOPIC_PERCENT}%)",
        "",
    ]
    for topic in weak_topics:
        name = _markdown_text(topic["topic"]) or "Untitled topic"
        lines.append(f"- {name} ({topic['percent']}%)")
    if not weak_topics:
        lines.append("No weak topics in your quiz results yet.")
    return "\n".join(lines)


def _library(user, arguments: str, history: list[dict[str, str]]) -> str:
    if not arguments:
        return "Enter a Command Library category after `/cmd`. Use a command group heading from inside a library tab."

    categories = library_services.list_category_commands(arguments)
    if not categories:
        return "No Command Library category matches that name."

    sections = []
    for category in categories:
        heading = f"### {_markdown_text(category.tab_name)} / {_markdown_text(category.name)}"
        links = [f"- [{_markdown_text(command.name)}]({command.url})" for command in category.commands]
        sections.append(f"{heading}\n\n" + "\n".join(links or ["This category has no saved commands."]))
    return "\n\n".join(sections)


COMMANDS = {
    "/help": _help,
    "/cmpra": _compare,
    "/tldr": _summarize,
    FEYNMAN_COMMAND: _feynman,
    "/simpler": _simplify,
    "/ptm": _progress,
    "/dstrk": _daily_streak,
    "/cmd": _library,
    ASTER_INSIDER_COMMAND: _aster_insider,
}


def _parse(message: str) -> tuple[str, str] | None:
    parts = message.split(maxsplit=1)
    if not parts or not re.fullmatch(r"/[a-zA-Z][a-zA-Z0-9_-]*", parts[0]):
        return None

    arguments = parts[1].strip() if len(parts) == 2 else ""
    return parts[0].lower(), arguments


def resolve(user, message: str, history: list[dict[str, str]]) -> StudyPrompt | ProgressPrompt | BadgeReply | str | None:
    """Resolve a typed command to a model request or a direct chat reply."""
    command = _parse(message)
    if command is None:
        return None

    name, arguments = command
    handler = COMMANDS.get(name)
    if handler is None:
        return f"Unknown command `{name}`. Type `/help` to see the available commands."
    return handler(user, arguments, history)
