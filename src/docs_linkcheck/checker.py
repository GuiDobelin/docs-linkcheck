"""Resolve the links of Markdown files against the file tree and the headings they point to."""

from __future__ import annotations

import difflib
import fnmatch
import os
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from urllib.parse import unquote

from .markdown import Document, parse
from .slugs import STYLES, Slugger, Style

ProblemCode = Literal[
    "missing-file",
    "missing-anchor",
    "case-mismatch",
    "outside-root",
    "undefined-reference",
    "unreadable",
]

MARKDOWN_SUFFIXES = (".md", ".markdown")
DEFAULT_EXCLUDED_DIRS = frozenset({"node_modules", "venv", "__pycache__", "site-packages"})
INDEX_FILES = ("README.md", "index.md", "readme.md", "README.markdown", "index.markdown")

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


@dataclass(frozen=True)
class Problem:
    """One broken link. ``path`` is the Markdown file that contains it."""

    path: Path
    line: int
    column: int
    target: str
    code: ProblemCode
    message: str
    suggestion: str | None = None


@dataclass
class Report:
    files: list[Path] = field(default_factory=list)
    links_checked: int = 0
    problems: list[Problem] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def find_root(start: str | os.PathLike[str] = ".") -> Path:
    """The nearest ancestor of ``start`` that holds a ``.git`` entry, else ``start`` itself."""
    start_path = Path(start).absolute()
    if start_path.is_file():
        start_path = start_path.parent
    return _git_root(start_path) or start_path


def _git_root(directory: Path) -> Path | None:
    for candidate in (directory, *directory.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def iter_markdown_files(
    paths: Iterable[str | os.PathLike[str]],
    excluded_dirs: Iterable[str] = DEFAULT_EXCLUDED_DIRS,
    on_error: Callable[[OSError], None] | None = None,
) -> Iterator[Path]:
    """Markdown files under ``paths``, sorted per directory and without duplicates.

    Files named explicitly are always included; directory walks skip hidden directories (``.git``,
    ``.venv``, ...) and ``excluded_dirs``, and follow symlinked directories once each. A directory
    that cannot be listed is passed to ``on_error``, or raises when there is none.
    """
    excluded = set(excluded_dirs)
    seen: set[Path] = set()

    def walk_error(error: OSError) -> None:
        if on_error is None:
            raise error
        on_error(error)

    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            found = []
            visited: set[str] = set()
            for dirpath, dirnames, filenames in os.walk(path, onerror=walk_error, followlinks=True):
                real = os.path.realpath(dirpath)
                if real in visited:  # a symlink loop or a second link to the same folder
                    dirnames[:] = []
                    continue
                visited.add(real)
                dirnames[:] = sorted(
                    d for d in dirnames if not d.startswith(".") and d not in excluded
                )
                found.extend(
                    Path(dirpath, name)
                    for name in sorted(filenames)
                    if name.lower().endswith(MARKDOWN_SUFFIXES)
                )
            candidates = found
        elif path.exists():
            candidates = [path]
        else:
            raise FileNotFoundError(f"no such file or directory: {raw}")
        for candidate in candidates:
            key = candidate.absolute()
            if key not in seen:
                seen.add(key)
                yield candidate


class Checker:
    """Check links offline. Results for each target file are cached, so reuse one instance.

    ``root`` is where root-relative links (``/docs/x.md``) start and the boundary links may not
    cross. Without one, each file uses the git checkout that contains it, or the working
    directory for files outside any checkout.
    """

    def __init__(
        self,
        root: str | os.PathLike[str] | None = None,
        *,
        style: Style = "github",
        ignore: Iterable[str] = (),
    ) -> None:
        if style not in STYLES:
            raise ValueError(f"unknown slug style {style!r}; expected one of {', '.join(STYLES)}")
        self.root = Path(root).absolute() if root is not None else None
        self.style: Style = style
        self.ignore = tuple(ignore)
        self._documents: dict[Path, Document] = {}
        self._anchors: dict[Path, set[str]] = {}
        self._listings: dict[Path, list[str] | None] = {}
        self._roots: dict[Path, Path] = {}

    def check(self, paths: Iterable[str | os.PathLike[str]]) -> Report:
        report = Report()

        def unlistable(error: OSError) -> None:
            reason = error.strerror or str(error)
            report.problems.append(
                Problem(
                    Path(error.filename or "."),
                    1,
                    1,
                    "",
                    "unreadable",
                    f"cannot list this directory, its files were not checked: {reason}",
                )
            )

        for path in iter_markdown_files(paths, on_error=unlistable):
            report.files.append(path)
            try:
                doc = self.document(path)
            except (OSError, UnicodeDecodeError) as exc:
                report.problems.append(_unreadable(path, exc))
                continue
            report.links_checked += len(doc.links)
            report.problems.extend(self.check_document(path, doc))
        return report

    def check_file(self, path: str | os.PathLike[str]) -> list[Problem]:
        path = Path(path)
        try:
            doc = self.document(path)
        except (OSError, UnicodeDecodeError) as exc:
            return [_unreadable(path, exc)]
        return self.check_document(path, doc)

    def check_document(self, path: Path, doc: Document) -> list[Problem]:
        problems = [
            Problem(
                path,
                ref.line,
                ref.column,
                ref.label,
                "undefined-reference",
                f"no link definition for reference [{ref.label}]",
            )
            for ref in doc.undefined_references
        ]
        for link in doc.links:
            problem = self._check_link(path, link.target)
            if problem is not None:
                code, message, suggestion = problem
                problems.append(
                    Problem(path, link.line, link.column, link.target, code, message, suggestion)
                )
        problems.sort(key=lambda p: (p.line, p.column))
        return problems

    def document(self, path: Path) -> Document:
        key = path.absolute()
        if key not in self._documents:
            self._documents[key] = parse(key.read_text(encoding="utf-8-sig"))
        return self._documents[key]

    def anchors(self, path: Path) -> set[str]:
        """Every anchor a link can point to in the Markdown file ``path``."""
        key = path.absolute()
        if key not in self._anchors:
            doc = self.document(key)
            slugger = Slugger(self.style)
            anchors = set(doc.html_ids)
            if self.style == "mkdocs":
                for heading in doc.headings:
                    if heading.custom_id:
                        slugger.reserve(heading.custom_id)
                for html_id in doc.html_ids:
                    slugger.reserve(html_id)
            for heading in doc.headings:
                if self.style == "mkdocs" and heading.custom_id:
                    anchors.add(heading.custom_id)
                else:
                    anchors.add(slugger.slug(heading.text))
            self._anchors[key] = anchors
        return self._anchors[key]

    def _check_link(self, source: Path, target: str) -> tuple[ProblemCode, str, str | None] | None:
        target = target.strip()
        if any(fnmatch.fnmatchcase(target, pattern) for pattern in self.ignore):
            return None
        if _SCHEME_RE.match(target) or target.startswith("//"):
            return None  # external: this tool never touches the network

        path_part, _, fragment = target.partition("#")
        path_part = unquote(path_part.split("?", 1)[0])
        fragment = unquote(fragment)

        source_path, root = self._locate(source)
        if not path_part:
            resolved = source_path
        elif path_part.startswith("/"):
            resolved = Path(os.path.normpath(root / path_part.lstrip("/")))
        else:
            resolved = Path(os.path.normpath(source_path.parent / path_part))

        if path_part:
            if not _is_relative_to(resolved, root):
                return "outside-root", f"{path_part} points outside the root {root}", None
            exact, actual = self._exact_case(resolved, root)
            if actual is None:
                return "missing-file", f"{path_part} does not exist", None
            if not exact:
                hint = os.path.relpath(actual, source_path.parent)
                return (
                    "case-mismatch",
                    f"{path_part} differs in case from the file on disk, "
                    "which breaks on GitHub and other case-sensitive systems",
                    Path(hint).as_posix(),
                )
            resolved = actual

        if not fragment:
            return None
        markdown_file = self._markdown_target(resolved)
        if markdown_file is None:
            return None  # anchors in non-Markdown files (code lines, HTML) are not checked
        try:
            anchors = self.anchors(markdown_file)
        except (OSError, UnicodeDecodeError) as exc:
            return "unreadable", f"cannot read {path_part} to check #{fragment}: {exc}", None
        if fragment in anchors or (self.style == "github" and fragment.lower() in anchors):
            return None
        close = difflib.get_close_matches(fragment, sorted(anchors), n=1, cutoff=0.6)
        where = path_part if path_part else "this file"
        return (
            "missing-anchor",
            f"no heading or id #{fragment} in {where}",
            f"#{close[0]}" if close else None,
        )

    def _markdown_target(self, resolved: Path) -> Path | None:
        if resolved.is_file():
            return resolved if resolved.name.lower().endswith(MARKDOWN_SUFFIXES) else None
        if resolved.is_dir():
            listing = self._listing(resolved) or []
            for name in INDEX_FILES:
                if name in listing:
                    return resolved / name
        return None

    def _locate(self, source: Path) -> tuple[Path, Path]:
        """Absolute path of ``source`` and the root that applies to it.

        If the root was given through a symlink (or the working directory is one), the two
        spellings are compared by their real paths instead.
        """
        source_path = source.absolute()
        root = self.root
        if root is None:
            parent = source_path.parent
            if parent not in self._roots:
                cwd = Path.cwd()
                fallback = cwd if _is_relative_to(parent, cwd) else parent
                self._roots[parent] = _git_root(parent) or fallback
            root = self._roots[parent]
        if not _is_relative_to(source_path, root):
            real_source = Path(os.path.realpath(source_path))
            real_root = Path(os.path.realpath(root))
            if _is_relative_to(real_source, real_root):
                return real_source, real_root
        return source_path, root

    def _exact_case(self, resolved: Path, root: Path) -> tuple[bool, Path | None]:
        """Whether ``resolved`` exists with exactly this spelling, and its on-disk spelling."""
        parts = resolved.relative_to(root).parts
        current = root
        exact = True
        for part in parts:
            listing = self._listing(current)
            if listing is None:
                return exact, None
            if part in listing:
                current = current / part
                continue
            folded = [name for name in listing if name.casefold() == part.casefold()]
            if not folded:
                return exact, None
            exact = False
            current = current / folded[0]
        return exact, current

    def _listing(self, directory: Path) -> list[str] | None:
        if directory not in self._listings:
            try:
                self._listings[directory] = os.listdir(directory)
            except (NotADirectoryError, FileNotFoundError, PermissionError):
                self._listings[directory] = None
        return self._listings[directory]


def check(
    paths: Iterable[str | os.PathLike[str]],
    *,
    root: str | os.PathLike[str] | None = None,
    style: Style = "github",
    ignore: Iterable[str] = (),
) -> Report:
    """Check every Markdown file under ``paths``; see :class:`Checker`."""
    return Checker(root, style=style, ignore=ignore).check(paths)


def _unreadable(path: Path, exc: Exception) -> Problem:
    return Problem(path, 1, 1, "", "unreadable", f"cannot read this file: {exc}")


def _is_relative_to(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
    except ValueError:
        return False
    return True
