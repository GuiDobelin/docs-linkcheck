import argparse
import json
import os
import sys
from pathlib import Path

import docs_linkcheck
from docs_linkcheck import __version__
from docs_linkcheck.checker import Checker, Problem, Report
from docs_linkcheck.slugs import STYLES

FORMATS = ("text", "json", "github")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="docs-linkcheck",
        description=docs_linkcheck.__doc__,
        epilog="Exit status: 0 if every link resolves, 1 if any is broken, 2 on usage errors.",
    )
    parser.add_argument(
        "paths",
        nargs="*",
        default=["."],
        metavar="PATH",
        help="Markdown files or directories to check (default: the current directory)",
    )
    parser.add_argument(
        "--root",
        metavar="DIR",
        help="where /absolute links start and links may not escape "
        "(default: the git checkout of each file, else the current directory)",
    )
    parser.add_argument(
        "--style",
        choices=STYLES,
        default="github",
        help="heading anchor rules: github (README files on GitHub) or mkdocs "
        "(Python-Markdown toc); default: github",
    )
    parser.add_argument(
        "--ignore",
        action="append",
        default=[],
        metavar="PATTERN",
        help="skip link targets matching this glob, e.g. 'api/*' or '#generated-*' (repeatable)",
    )
    parser.add_argument(
        "--format",
        choices=FORMATS,
        default="text",
        help="text (default), json, or github (workflow annotations on the PR diff)",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true", help="print nothing when every link resolves"
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # Paths and anchors can be any Unicode; never crash on a legacy console encoding.
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(errors="backslashreplace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.root is not None and not Path(args.root).is_dir():
        parser.error(f"--root is not a directory: {args.root}")
    checker = Checker(args.root, style=args.style, ignore=args.ignore)
    try:
        report = checker.check(args.paths)
    except FileNotFoundError as exc:
        parser.error(str(exc))

    if args.format == "json":
        print(json.dumps(_as_json(report), indent=2, ensure_ascii=False))
    else:
        for problem in report.problems:
            print(_github_line(problem) if args.format == "github" else _text_line(problem))
        if report.problems or not args.quiet:
            print(_summary(report), file=sys.stderr if args.format == "github" else sys.stdout)
    return 0 if report.ok else 1


def _display(path: Path) -> str:
    try:
        return Path(os.path.relpath(path)).as_posix()
    except ValueError:  # another drive on Windows
        return path.as_posix()


def _text_line(problem: Problem) -> str:
    location = f"{_display(problem.path)}:{problem.line}:{problem.column}"
    line = f"{location}: {problem.code}: {problem.message}"
    if problem.suggestion:
        line += f" (did you mean {problem.suggestion}?)"
    return line


def _github_line(problem: Problem) -> str:
    message = problem.message
    if problem.suggestion:
        message += f" (did you mean {problem.suggestion}?)"
    properties = (
        f"file={_escape_property(_display(problem.path))},line={problem.line},"
        f"col={problem.column},title={_escape_property(problem.code)}"
    )
    return f"::error {properties}::{_escape_data(message)}"


def _escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _escape_property(value: str) -> str:
    return _escape_data(value).replace(":", "%3A").replace(",", "%2C")


def _summary(report: Report) -> str:
    checked = f"{_plural(report.links_checked, 'link')} in {_plural(len(report.files), 'file')}"
    if report.ok:
        return f"OK: {checked}"
    broken_files = len({problem.path for problem in report.problems})
    return (
        f"{_plural(len(report.problems), 'problem')} in {_plural(broken_files, 'file')} "
        f"(checked {checked})"
    )


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _as_json(report: Report) -> dict[str, object]:
    return {
        "ok": report.ok,
        "files": len(report.files),
        "links": report.links_checked,
        "problems": [
            {
                "path": _display(problem.path),
                "line": problem.line,
                "column": problem.column,
                "target": problem.target,
                "code": problem.code,
                "message": problem.message,
                "suggestion": problem.suggestion,
            }
            for problem in report.problems
        ],
    }


if __name__ == "__main__":
    raise SystemExit(main())
