import os
import sys
from pathlib import Path

import pytest

from docs_linkcheck import Checker, check, find_root, iter_markdown_files


def write(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def codes(report):
    return [(p.path.name, p.line, p.code, p.target) for p in report.problems]


def test_valid_tree_has_no_problems(tmp_path):
    write(
        tmp_path,
        {
            "README.md": "# Project\n\n[Guide](docs/guide.md#install) [img](docs/logo.png) "
            "[docs](docs/) [top](#project) [root](/docs/guide.md) [ext](https://example.com)\n"
            "[mail](mailto:a@b.c) [proto](//cdn.example.com/x.js) [query](docs/guide.md?x=1)\n",
            "docs/guide.md": "# Guide\n## Install\n[back](../README.md#project)\n",
            "docs/logo.png": "",
        },
    )
    report = check([tmp_path], root=tmp_path)
    assert report.ok, codes(report)
    assert [p.name for p in report.files] == ["README.md", "guide.md"]
    assert report.links_checked == 10


def test_missing_file_and_anchor_with_suggestion(tmp_path):
    write(
        tmp_path,
        {
            "README.md": "[a](docs/nope.md)\n[b](docs/guide.md#instal)\n[c](#nothing-like-it)\n",
            "docs/guide.md": "# Guide\n## Install\n",
        },
    )
    report = check([tmp_path / "README.md"], root=tmp_path)
    assert codes(report) == [
        ("README.md", 1, "missing-file", "docs/nope.md"),
        ("README.md", 2, "missing-anchor", "docs/guide.md#instal"),
        ("README.md", 3, "missing-anchor", "#nothing-like-it"),
    ]
    assert report.problems[1].suggestion == "#install"
    assert report.problems[1].message == "no heading or id #instal in docs/guide.md"
    assert report.problems[2].suggestion is None
    assert report.problems[2].message == "no heading or id #nothing-like-it in this file"


def test_duplicate_headings_and_html_ids_are_anchors(tmp_path):
    write(
        tmp_path,
        {
            "a.md": '## Usage\n## Usage\n<a id="custom"></a>\n'
            "[1](#usage) [2](#usage-1) [3](#custom) [4](#usage-2)\n",
        },
    )
    report = check([tmp_path], root=tmp_path)
    assert codes(report) == [("a.md", 4, "missing-anchor", "#usage-2")]


def test_github_style_accepts_uppercase_fragment(tmp_path):
    write(tmp_path, {"a.md": "# Getting Started\n[x](#Getting-Started)\n"})
    assert check([tmp_path], root=tmp_path).ok
    assert not check([tmp_path], root=tmp_path, style="mkdocs").ok


def test_percent_encoded_paths_and_fragments(tmp_path):
    write(
        tmp_path,
        {
            "my file.md": "# Código fonte\n",
            "a.md": "[x](my%20file.md#c%C3%B3digo-fonte) [y](<my file.md>)\n",
        },
    )
    assert check([tmp_path / "a.md"], root=tmp_path).ok


def test_mkdocs_style_slugs_and_custom_ids(tmp_path):
    write(
        tmp_path,
        {
            "docs/index.md": "# Café\n## Setup {#install}\n## Setup\n## Setup\n"
            "[a](#cafe) [b](#install) [c](#setup) [d](#setup_1) [e](#setup-1)\n",
        },
    )
    report = check([tmp_path], root=tmp_path, style="mkdocs")
    assert codes(report) == [("index.md", 5, "missing-anchor", "#setup-1")]
    assert report.problems[0].suggestion == "#setup_1"


def test_github_style_keeps_attribute_list_text(tmp_path):
    write(tmp_path, {"a.md": "## Setup {#install}\n[a](#setup-install) [b](#install)\n"})
    report = check([tmp_path], root=tmp_path)
    assert codes(report) == [("a.md", 2, "missing-anchor", "#install")]


def test_directory_link_checks_anchor_in_its_readme(tmp_path):
    write(
        tmp_path,
        {
            "a.md": "[ok](docs#guide) [bad](docs/#nope) [plain](empty/#x)\n",
            "docs/README.md": "# Guide\n",
            "empty/.keep": "",
        },
    )
    report = check([tmp_path / "a.md"], root=tmp_path)
    assert codes(report) == [("a.md", 1, "missing-anchor", "docs/#nope")]


def test_anchors_in_non_markdown_files_are_not_checked(tmp_path):
    write(
        tmp_path,
        {"a.md": "[x](src/app.py#L10) [y](page.html#top)\n", "src/app.py": "", "page.html": ""},
    )
    assert check([tmp_path], root=tmp_path).ok


def test_case_mismatch(tmp_path):
    write(tmp_path, {"Docs/Guide.md": "# Guide\n", "a.md": "[x](docs/guide.md#guide)\n"})
    report = check([tmp_path / "a.md"], root=tmp_path)
    assert codes(report) == [("a.md", 1, "case-mismatch", "docs/guide.md#guide")]
    assert report.problems[0].suggestion == "Docs/Guide.md"


def test_link_outside_root(tmp_path):
    write(tmp_path, {"repo/a.md": "[x](../outside.md) [y](../repo/a.md)\n", "outside.md": ""})
    report = check([tmp_path / "repo"], root=tmp_path / "repo")
    assert codes(report) == [("a.md", 1, "outside-root", "../outside.md")]


def test_undefined_reference_is_reported(tmp_path):
    write(tmp_path, {"a.md": "[x][guide] [y][docs]\n\n[docs]: docs.md\n", "docs.md": ""})
    report = check([tmp_path], root=tmp_path)
    assert codes(report) == [("a.md", 1, "undefined-reference", "guide")]


def test_ignore_patterns(tmp_path):
    write(tmp_path, {"a.md": "[x](generated/api.md) [y](missing.md) [z](#later)\n"})
    report = check([tmp_path], root=tmp_path, ignore=["generated/*", "#later"])
    assert codes(report) == [("a.md", 1, "missing-file", "missing.md")]


def test_walk_skips_hidden_and_vendor_dirs_but_not_explicit_files(tmp_path):
    write(
        tmp_path,
        {
            "a.md": "",
            "B.MARKDOWN": "",
            ".venv/x.md": "",
            "node_modules/pkg/README.md": "",
            "sub/c.md": "",
            "notes.txt": "",
        },
    )
    walked = [p.relative_to(tmp_path).as_posix() for p in iter_markdown_files([tmp_path])]
    assert walked == ["B.MARKDOWN", "a.md", "sub/c.md"]
    explicit = [tmp_path / ".venv/x.md", tmp_path, tmp_path / "a.md"]
    assert [p.name for p in iter_markdown_files(explicit)] == ["x.md", "B.MARKDOWN", "a.md", "c.md"]


def test_missing_input_path(tmp_path):
    with pytest.raises(FileNotFoundError, match="no such file"):
        list(iter_markdown_files([tmp_path / "nope"]))


def test_utf8_bom_and_crlf(tmp_path):
    (tmp_path / "a.md").write_bytes("﻿# Title\r\n[x](#title)\r\n".encode())
    assert check([tmp_path], root=tmp_path).ok


def test_checker_caches_target_documents(tmp_path):
    write(tmp_path, {"a.md": "[x](b.md#one)\n", "b.md": "# One\n"})
    checker = Checker(tmp_path)
    assert checker.check_file(tmp_path / "a.md") == []
    (tmp_path / "b.md").write_text("# Two\n", encoding="utf-8")
    assert checker.check_file(tmp_path / "a.md") == []
    assert Checker(tmp_path).check_file(tmp_path / "a.md")[0].code == "missing-anchor"


def test_unknown_style_is_rejected(tmp_path):
    with pytest.raises(ValueError, match="unknown slug style"):
        Checker(tmp_path, style="rst")


def test_find_root(tmp_path):
    (tmp_path / ".git").mkdir()
    write(tmp_path, {"docs/deep/a.md": ""})
    assert find_root(tmp_path / "docs/deep") == tmp_path
    assert find_root(tmp_path / "docs/deep/a.md") == tmp_path


def test_find_root_without_git_returns_start(tmp_path):
    start = tmp_path / "project"
    start.mkdir()
    if any((parent / ".git").exists() for parent in (tmp_path, *tmp_path.parents)):
        pytest.skip("temporary directory lives inside a git checkout")
    assert find_root(start) == start


def test_relative_paths_resolve_from_the_working_directory(tmp_path, monkeypatch):
    write(tmp_path, {"docs/a.md": "[x](b.md)\n", "docs/b.md": ""})
    monkeypatch.chdir(tmp_path)
    report = check(["docs"], root=".")
    assert report.ok
    assert report.files == [Path("docs") / "a.md", Path("docs") / "b.md"]


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs POSIX non-root")
def test_unreadable_directory_counts_as_missing(tmp_path):
    write(tmp_path, {"a.md": "[x](locked/b.md)\n", "locked/b.md": ""})
    (tmp_path / "locked").chmod(0)
    try:
        report = check([tmp_path / "a.md"], root=tmp_path)
    finally:
        (tmp_path / "locked").chmod(0o755)
    assert codes(report) == [("a.md", 1, "missing-file", "locked/b.md")]


def test_unreadable_files_are_reported_not_raised(tmp_path):
    write(tmp_path, {"a.md": "[x](latin.md#title) [y](latin.md)\n"})
    (tmp_path / "latin.md").write_bytes("# Título\n".encode("latin-1"))
    report = check([tmp_path], root=tmp_path)
    assert sorted(codes(report)) == [
        ("a.md", 1, "unreadable", "latin.md#title"),
        ("latin.md", 1, "unreadable", ""),
    ]
    assert Checker(tmp_path).check_file(tmp_path / "latin.md")[0].code == "unreadable"


def test_default_root_is_the_checkout_of_each_file(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    write(repo, {"docs/a.md": "[x](../README.md) [y](/README.md)\n", "README.md": ""})
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / ".git").mkdir(parents=True)
    monkeypatch.chdir(elsewhere)
    assert check([repo / "docs"]).ok


def test_default_root_without_git_is_the_working_directory(tmp_path, monkeypatch):
    if any((parent / ".git").exists() for parent in (tmp_path, *tmp_path.parents)):
        pytest.skip("temporary directory lives inside a git checkout")
    write(tmp_path, {"docs/a.md": "[x](../README.md)\n", "README.md": ""})
    monkeypatch.chdir(tmp_path)
    assert check(["docs"]).ok


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_root_given_through_a_symlink(tmp_path, monkeypatch):
    write(tmp_path, {"real/docs/a.md": "[x](../README.md)\n", "real/README.md": ""})
    (tmp_path / "link").symlink_to(tmp_path / "real")
    monkeypatch.chdir(tmp_path / "real")
    assert check(["docs"], root=tmp_path / "link").ok


@pytest.mark.skipif(sys.platform == "win32" or os.geteuid() == 0, reason="needs POSIX non-root")
def test_unlistable_directory_is_reported(tmp_path):
    write(tmp_path, {"a.md": "", "private/b.md": "[x](nope.md)\n"})
    (tmp_path / "private").chmod(0)
    try:
        report = check([tmp_path], root=tmp_path)
        with pytest.raises(PermissionError):
            list(iter_markdown_files([tmp_path]))
    finally:
        (tmp_path / "private").chmod(0o755)
    assert [p.name for p in report.files] == ["a.md"]
    assert [(p.path.name, p.code) for p in report.problems] == [("private", "unreadable")]
    assert "were not checked" in report.problems[0].message


@pytest.mark.skipif(sys.platform == "win32", reason="symlinks need privileges on Windows")
def test_symlinked_directories_are_walked_once(tmp_path):
    write(tmp_path, {"shared/a.md": "", "docs/b.md": ""})
    (tmp_path / "docs" / "shared").symlink_to(tmp_path / "shared")
    (tmp_path / "shared" / "loop").symlink_to(tmp_path / "shared")
    walked = [p.relative_to(tmp_path).as_posix() for p in iter_markdown_files([tmp_path / "docs"])]
    assert walked == ["docs/b.md", "docs/shared/a.md"]
