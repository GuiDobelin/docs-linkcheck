"""Extract headings, explicit anchors and link targets from Markdown source.

This is not a full CommonMark parser. It finds what a link checker needs and, above all, ignores
everything inside fenced or indented code blocks, inline code, HTML comments and front matter,
so example snippets in docs never produce false alarms. Positions are 1-based line and column
numbers in the original text.
"""

from __future__ import annotations

import bisect
import html
import re
from dataclasses import dataclass, field
from typing import Literal

LinkKind = Literal["inline", "image", "definition", "html"]

_FENCE_RE = re.compile(r"^[ \t]*(?:>[ \t]?)*[ \t]*(`{3,}|~{3,})(.*)$")
_LIST_ITEM_RE = re.compile(r"^[ \t]*(?:>[ \t]?)*[ \t]*(?:[-*+]|\d{1,9}[.)])(?:[ \t]|$)")
# At most 3 spaces of indentation (after any ``>`` markers): more is code or a continuation.
_ATX_RE = re.compile(r"^ {0,3}(?:> ?[ ]{0,3})*(#{1,6})(?:[ \t]+(.*?))?[ \t]*$")
_ATX_CLOSING_RE = re.compile(r"(?:^|[ \t]+)#+[ \t]*$")
_SETEXT_RE = re.compile(r"^ {0,3}(=+|-+)[ \t]*$")
_ATTR_LIST_RE = re.compile(r"[ \t]*\{:?[ \t]*([^{}]*)\}[ \t]*$")
_ATTR_ID_RE = re.compile(r"(?:^|\s)#([^\s#.{}]+)")
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
# A code span never crosses a blank line, so a stray backtick cannot hide the rest of the file.
_CODE_SPAN_RE = re.compile(r"(?<!`)(`+)(?!`)((?:(?!\n[ \t]*\n).)+?)(?<!`)\1(?!`)", re.DOTALL)
# Escaped brackets are not link syntax; ``\\`` is consumed first so ``\\[`` still opens one.
_ESCAPED_RE = re.compile(r"\\[\\\[\]`]")
_DEFINITION_RE = re.compile(
    r"^ {0,3}(?:> ?[ ]{0,3})*\[((?:[^\[\]\\]|\\.)+)\]:[ \t]*(?:<([^<>\n]*)>|(\S+))", re.MULTILINE
)
_HTML_ID_RE = re.compile(
    r"<[a-zA-Z][a-zA-Z0-9-]*\b[^>]*?\s(?:id|name)\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+))",
    re.IGNORECASE,
)
_HTML_LINK_RE = re.compile(
    r"<(?:a|img|source|link|video|audio|iframe)\b[^>]*?\s(href|src)\s*=\s*"
    r"(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'>]+))",
    re.IGNORECASE,
)
# Inline markup removed when turning heading source into the text a renderer would show.
_PARENS = r"\((?:[^()]|\([^()]*\))*\)"  # a destination with one level of nested parentheses
_IMAGE_RE = re.compile(r"!\[[^\]]*\]" + _PARENS)
_LINK_TEXT_RE = re.compile(r"\[([^\]]*)\](?:" + _PARENS + r"|\[[^\]]*\])")
_TAG_RE = re.compile(r"</?[a-zA-Z][^>]*>")
# ``*`` and ``~`` never survive either slug rule, so dropping them all is safe. ``_`` does, so
# only a matched pair that opens and closes outside a word (``_em_``, ``__init__``) is markup.
_MARKUP_CHARS_RE = re.compile(r"\*+|~~")
_UNDERSCORE_EMPHASIS_RE = re.compile(r"(?<![^\W_])(_+)(?=[^_\s])(.*?[^_\s])\1(?![^\W_])")
_BACKSLASH_RE = re.compile(r"\\([!-/:-@\[-`{-~])")


@dataclass(frozen=True)
class Heading:
    """A heading and the text a renderer would show for it."""

    text: str
    level: int
    line: int
    custom_id: str | None = None


@dataclass(frozen=True)
class Link:
    """A link target as written in the source (before any URL decoding)."""

    target: str
    line: int
    column: int
    kind: LinkKind


@dataclass(frozen=True)
class Reference:
    """A ``[text][label]`` or ``[label][]`` reference whose definition was not found."""

    label: str
    line: int
    column: int


@dataclass
class Document:
    headings: list[Heading] = field(default_factory=list)
    html_ids: list[str] = field(default_factory=list)
    links: list[Link] = field(default_factory=list)
    undefined_references: list[Reference] = field(default_factory=list)


def parse(text: str) -> Document:
    """Parse Markdown source into headings, explicit HTML ids and link targets."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    code = _code_lines(lines)
    block_masked = "\n".join(" " * len(line) if code[i] else line for i, line in enumerate(lines))
    masked = _CODE_SPAN_RE.sub(_blank, block_masked)
    # Comments are found after code spans are hidden, so a literal `<!--` in code opens none.
    comments = [match.span() for match in _COMMENT_RE.finditer(masked)]
    masked = _blank_spans(masked, comments)
    block_masked = _blank_spans(block_masked, comments)
    masked = _ESCAPED_RE.sub(_blank, masked)

    doc = Document()
    doc.headings = _headings(block_masked.split("\n"), code)
    positions = _Positions(masked)

    for match in _HTML_ID_RE.finditer(masked):
        doc.html_ids.append(html.unescape(_first(match.groups())))

    definitions: set[str] = set()
    for match in _DEFINITION_RE.finditer(masked):
        if match.group(1).startswith("^"):
            continue  # footnote definition: ``[^1]: text``
        definitions.add(_normalize_label(match.group(1)))
        start = match.start(2) if match.group(2) is not None else match.start(3)
        target = match.group(2) if match.group(2) is not None else match.group(3)
        doc.links.append(Link(_unescape(target), *positions.at(start), "definition"))

    doc.links.extend(_inline_links(masked, positions))

    for match in _HTML_LINK_RE.finditer(masked):
        index = next(i for i in (2, 3, 4) if match.group(i) is not None)
        doc.links.append(
            Link(html.unescape(match.group(index)), *positions.at(match.start(index)), "html")
        )

    doc.undefined_references = [
        ref
        for ref in _references(masked, positions)
        if _normalize_label(ref.label) not in definitions
    ]
    doc.links.sort(key=lambda link: (link.line, link.column))
    return doc


def _blank(match: re.Match[str]) -> str:
    return re.sub(r"[^\n]", " ", match.group(0))


def _blank_spans(text: str, spans: list[tuple[int, int]]) -> str:
    if not spans:
        return text
    pieces = []
    previous = 0
    for start, end in spans:
        pieces.append(text[previous:start])
        pieces.append(re.sub(r"[^\n]", " ", text[start:end]))
        previous = end
    pieces.append(text[previous:])
    return "".join(pieces)


def _first(groups: tuple[str | None, ...]) -> str:
    return next(group for group in groups if group is not None)


def _unescape(target: str) -> str:
    return _BACKSLASH_RE.sub(r"\1", target)


def _normalize_label(label: str) -> str:
    return " ".join(label.split()).casefold()


class _Positions:
    """Map string offsets to 1-based (line, column)."""

    def __init__(self, text: str) -> None:
        self._starts = [0] + [m.end() for m in re.finditer("\n", text)]

    def at(self, offset: int) -> tuple[int, int]:
        index = bisect.bisect_right(self._starts, offset) - 1
        return index + 1, offset - self._starts[index] + 1


def _code_lines(lines: list[str]) -> list[bool]:
    """Flag lines that belong to front matter, fenced code or indented code blocks."""
    code = [False] * len(lines)
    start = 0
    if lines and lines[0].rstrip() == "---":
        for i in range(1, len(lines)):
            if lines[i].rstrip() in ("---", "..."):
                code[: i + 1] = [True] * (i + 1)
                start = i + 1
                break

    fence: str | None = None
    in_list = False
    previous_blank = True
    previous_code = False
    for i in range(start, len(lines)):
        line = lines[i]
        if fence is not None:
            code[i] = True
            match = _FENCE_RE.match(line)
            if (
                match
                and match.group(1)[0] == fence[0]
                and len(match.group(1)) >= len(fence)
                and not match.group(2).strip()
            ):
                fence = None
            continue
        match = _FENCE_RE.match(line)
        if match and not (match.group(1)[0] == "`" and "`" in match.group(2)):
            fence = match.group(1)
            code[i] = True
            previous_blank = previous_code = False
            continue

        blank = not line.strip()
        indented = line.startswith(("    ", "\t"))
        if blank:
            previous_blank = True
            continue
        if indented and not in_list and (previous_blank or previous_code):
            code[i] = previous_code = True
            previous_blank = False
            continue
        if _LIST_ITEM_RE.match(line):
            in_list = True
        elif not line[0].isspace():
            in_list = False
        previous_blank = previous_code = False
    return code


def _headings(lines: list[str], code: list[bool]) -> list[Heading]:
    headings: list[Heading] = []
    paragraph: list[str] = []
    paragraph_start = 0
    for i, line in enumerate(lines):
        if code[i] or not line.strip():
            paragraph = []
            continue
        atx = _ATX_RE.match(line)
        if atx:
            raw = _ATX_CLOSING_RE.sub("", atx.group(2) or "")
            headings.append(_heading(raw, len(atx.group(1)), i + 1))
            paragraph = []
            continue
        setext = _SETEXT_RE.match(line)
        if setext and paragraph:
            level = 1 if setext.group(1)[0] == "=" else 2
            headings.append(
                _heading(" ".join(p.strip() for p in paragraph), level, paragraph_start)
            )
            paragraph = []
            continue
        if _LIST_ITEM_RE.match(line) or line.lstrip().startswith((">", "|")) or setext:
            paragraph = []
            continue
        if not paragraph:
            paragraph_start = i + 1
        paragraph.append(line)
    return headings


def _heading(raw: str, level: int, line: int) -> Heading:
    custom_id = None
    attrs = _ATTR_LIST_RE.search(raw)
    if attrs:
        found = _ATTR_ID_RE.search(attrs.group(1))
        if found:
            custom_id = found.group(1)
    return Heading(rendered_text(raw), level, line, custom_id)


def rendered_text(source: str) -> str:
    """Approximate the plain text a renderer shows for inline Markdown (used for slugs)."""
    text = _CODE_SPAN_RE.sub(lambda m: "\x00" + m.group(2).strip() + "\x00", source)
    parts = text.split("\x00")
    # Odd parts are code span contents and stay literal; the rest loses its markup.
    for i in range(0, len(parts), 2):
        part = _IMAGE_RE.sub("", parts[i])
        part = _LINK_TEXT_RE.sub(r"\1", part)
        part = _TAG_RE.sub("", part)
        part = _MARKUP_CHARS_RE.sub("", part)
        while True:
            stripped = _UNDERSCORE_EMPHASIS_RE.sub(r"\2", part)
            if stripped == part:
                break
            part = stripped
        part = _BACKSLASH_RE.sub(r"\1", part)
        parts[i] = html.unescape(part)
    return "".join(parts).strip()


def _inline_links(text: str, positions: _Positions) -> list[Link]:
    links: list[Link] = []
    for match in re.finditer(r"\]\(", text):
        opening = _matching_bracket(text, match.start())
        if opening is None:
            continue
        parsed = _destination(text, match.end())
        if parsed is None:
            continue
        target, start = parsed
        if not target:
            continue
        kind: LinkKind = "image" if opening > 0 and text[opening - 1] == "!" else "inline"
        links.append(Link(_unescape(target), *positions.at(start), kind))
    return links


def _matching_bracket(text: str, close: int) -> int | None:
    """Index of the ``[`` that opens the bracket closing at ``close``, within one paragraph."""
    depth = 0
    i = close - 1
    while i >= 0:
        ch = text[i]
        if ch == "]":
            depth += 1
        elif ch == "[":
            if depth == 0:
                return i
            depth -= 1
        elif ch == "\n" and text[i - 1 : i] == "\n":
            return None
        i -= 1
    return None


def _destination(text: str, start: int) -> tuple[str, int] | None:
    """Parse a link destination starting right after ``](``; return it and its offset."""
    i = start
    while i < len(text) and text[i] in " \t":
        i += 1
    if i < len(text) and text[i] == "\n":
        i += 1
        while i < len(text) and text[i] in " \t":
            i += 1
    if i < len(text) and text[i] == "<":
        end = text.find(">", i + 1)
        newline = text.find("\n", i + 1)
        if end == -1 or (newline != -1 and newline < end):
            return None
        return text[i + 1 : end], i + 1
    begin = i
    depth = 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            break
        if ch == "\\":
            i += 2
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                break
            depth -= 1
        i += 1
    if depth:
        return None
    return text[begin:i], begin


def _references(text: str, positions: _Positions) -> list[Reference]:
    refs: list[Reference] = []
    for match in re.finditer(r"\]\[((?:[^\[\]\\]|\\.)*)\]", text):
        if text[match.end() : match.end() + 1] in ("(", ":"):
            continue
        opening = _matching_bracket(text, match.start())
        if opening is None:
            continue
        label = match.group(1)
        offset = match.start(1)
        if not label.strip():
            label = text[opening + 1 : match.start()]
            offset = opening + 1
            if not label.strip():
                continue
        refs.append(Reference(label, *positions.at(offset)))
    return refs
