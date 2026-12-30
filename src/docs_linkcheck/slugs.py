"""Heading anchors as GitHub and MkDocs generate them."""

from __future__ import annotations

import re
import unicodedata
from typing import Literal

Style = Literal["github", "mkdocs"]
STYLES: tuple[Style, ...] = ("github", "mkdocs")

_MKDOCS_COUNT_RE = re.compile(r"^(.*)_([0-9]+)$")


def github_slug(text: str) -> str:
    """Slug of a heading's rendered text, following github-slugger.

    Lowercase, keep letters, numbers, combining marks, ``-``, ``_`` and spaces, drop everything
    else (punctuation, symbols, emoji), then turn each space into ``-``.
    """
    kept = [
        ch for ch in text.strip().lower() if ch in " -_" or unicodedata.category(ch)[0] in "LNM"
    ]
    return "".join(kept).replace(" ", "-")


def mkdocs_slug(text: str) -> str:
    """Slug of a heading's rendered text, following Python-Markdown's default ``toc`` slugify.

    Non-ASCII letters are transliterated where possible (``é`` → ``e``) and dropped otherwise.
    """
    value = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^\w\s-]", "", value).strip().lower()
    return re.sub(r"[-\s]+", "-", value)


class Slugger:
    """Assign unique anchors to the headings of one document, in order.

    GitHub numbers repeated headings ``intro``, ``intro-1``, ``intro-2``; MkDocs uses
    ``intro``, ``intro_1``, ``intro_2`` and never produces an empty anchor.
    """

    def __init__(self, style: Style = "github") -> None:
        if style not in STYLES:
            raise ValueError(f"unknown slug style {style!r}; expected one of {', '.join(STYLES)}")
        self.style: Style = style
        self._github_counts: dict[str, int] = {}
        self._used: set[str] = set()

    def reserve(self, anchor: str) -> None:
        """Mark an explicit id (``{#id}`` or an HTML ``id``) as taken.

        Only MkDocs avoids these when numbering headings; GitHub prefixes raw HTML ids, so they
        never collide with heading anchors there.
        """
        self._used.add(anchor)

    def slug(self, text: str) -> str:
        if self.style == "github":
            return self._github(github_slug(text))
        return self._mkdocs(mkdocs_slug(text))

    def _github(self, slug: str) -> str:
        result = slug
        while result in self._github_counts:
            self._github_counts[slug] += 1
            result = f"{slug}-{self._github_counts[slug]}"
        self._github_counts[result] = 0
        self._used.add(result)
        return result

    def _mkdocs(self, slug: str) -> str:
        while slug in self._used or not slug:
            match = _MKDOCS_COUNT_RE.match(slug)
            slug = f"{match.group(1)}_{int(match.group(2)) + 1}" if match else f"{slug}_1"
        self._used.add(slug)
        return slug
