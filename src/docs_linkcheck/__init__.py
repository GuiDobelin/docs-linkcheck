"""Offline checker for relative links and heading anchors in Markdown docs."""

from .checker import Checker, Problem, Report, check, find_root, iter_markdown_files
from .markdown import Document, Heading, Link, Reference, parse
from .slugs import STYLES, Slugger, github_slug, mkdocs_slug

__version__ = "0.1.0"

__all__ = [
    "STYLES",
    "Checker",
    "Document",
    "Heading",
    "Link",
    "Problem",
    "Reference",
    "Report",
    "Slugger",
    "__version__",
    "check",
    "find_root",
    "github_slug",
    "iter_markdown_files",
    "mkdocs_slug",
    "parse",
]
