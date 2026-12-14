from dataclasses import dataclass


@dataclass(frozen=True)
class BadgeDefinition:
    slug: str
    name: str
    description: str
    requirement: str

    @property
    def image_path(self) -> str:
        return f"badges/images/{self.slug}.png"


BADGE_CATALOG = (
    BadgeDefinition(
        "bicentury-cipher",
        "Bicentury Cipher",
        "A milestone for all the quiz practice you’ve put in.",
        "Answer 200 quiz questions correctly across completed attempts, including retakes.",
    ),
    BadgeDefinition(
        "aster-insider",
        "Aster Insider",
        "You discovered one of Aster’s hidden features.",
        "Successfully complete any registered Aster slash command, including /help, and save the exchange.",
    ),
    BadgeDefinition(
        "clean-sweep",
        "Clean Sweep",
        "You got every answer right.",
        "Get every question right on a completed quiz with at least 10 questions.",
    ),
    BadgeDefinition(
        "comeback",
        "Comeback",
        "You learned from your mistakes and came back stronger.",
        "Score below 70%, then at least 90% on a later completed attempt of the same quiz. "
        "Scores are compared before rounding.",
    ),
    BadgeDefinition(
        "vault-explorer",
        "Vault Explorer",
        "You explored different parts of the Command Library.",
        "Open command details in 3 distinct library tabs. Details opened from a search result count.",
    ),
    BadgeDefinition(
        "quick-reference",
        "Quick Reference",
        "You built a shortlist of commands worth keeping handy.",
        "Have 5 distinct commands favorited at the same time. Available when command favorites launch.",
    ),
    BadgeDefinition(
        "teach-it-back",
        "Teach It Back",
        "You practiced explaining a concept in your own words.",
        "Receive and save successful feedback from /feynman. The same exchange can also earn Aster Insider.",
    ),
    BadgeDefinition(
        "unbroken-orbit",
        "Unbroken Orbit",
        "A full month of showing up to study.",
        "Record qualifying study activity on 31 consecutive days. Past streaks count.",
    ),
    BadgeDefinition(
        "field-notes",
        "Field Notes",
        "You built an organized collection of study notes.",
        "Create at least 3 distinct notes directly in each of 5 distinct folders. Nested folders count "
        "separately. Notes count in their original folder even if they are later moved or deleted.",
    ),
    BadgeDefinition(
        "perfect-at-full-power",
        "Perfect at Full Power",
        "You aced a full-length quiz.",
        "Get 15 out of 15 on a completed quiz.",
    ),
)
