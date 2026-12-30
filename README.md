# docs-linkcheck

**Offline checker for relative links and heading anchors in Markdown docs**

[![CI](https://github.com/GuiDobelin/docs-linkcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/GuiDobelin/docs-linkcheck/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Docs rot quietly: a heading gets renamed and every `guide.md#install` link now lands at the top of
the page; a file moves to `docs/` and the README still points at the old path; `Images/logo.png`
works on a Mac and is a broken image on GitHub. `docs-linkcheck` finds these in a few milliseconds,
without a network connection and without any dependency. It reads your Markdown, works out the anchors
GitHub or MkDocs would generate for every heading, and checks every relative link and `#fragment`
against them. Code blocks, inline code, HTML comments and front matter are skipped, so example
snippets never cause false alarms.

It is meant for README files and `docs/` folders in CI or a pre-commit hook. External URLs are
skipped on purpose: they need the network, they are slow, and they fail for reasons that have
nothing to do with your change.

## What it reports

| Code | Example |
|---|---|
| `missing-file` | `[Changelog](CHANGELOG.md)` but there is no such file |
| `missing-anchor` | `[Install](guide.md#instal)`: no heading produces that anchor (with a "did you mean" hint) |
| `case-mismatch` | `Images/logo.svg` exists only as `images/logo.svg`: works on macOS and Windows, breaks on GitHub and Linux |
| `outside-root` | `../../other-repo/README.md` escapes the repository |
| `undefined-reference` | `[API reference][api]` with no `[api]: ...` definition |
| `unreadable` | a Markdown file that is not valid UTF-8 or cannot be read |

Links are found in inline links and images, reference definitions, and HTML `href`/`src`
attributes. Anchors are found in ATX and setext headings (duplicates numbered the way the renderer
numbers them), MkDocs `{#custom-id}` attribute lists, and HTML `id`/`name` attributes.

## Install

```bash
pip install "git+https://github.com/GuiDobelin/docs-linkcheck"
```

## Usage

### CLI

[`examples/broken-docs`](examples/broken-docs) contains deliberate mistakes:

```text
$ docs-linkcheck examples/broken-docs
examples/broken-docs/README.md:5:19: missing-anchor: no heading or id #instal in guide.md (did you mean #install?)
examples/broken-docs/README.md:7:15: missing-file: CHANGELOG.md does not exist
examples/broken-docs/README.md:8:19: undefined-reference: no link definition for reference [api]
examples/broken-docs/README.md:9:11: case-mismatch: Images/logo.svg differs in case from the file on disk, which breaks on GitHub and other case-sensitive systems (did you mean images/logo.svg?)
4 problems in 1 file (checked 7 links in 2 files)
```

The exit status is 0 when every link resolves, 1 when something is broken and 2 on usage errors.
With no arguments it checks every `*.md` / `*.markdown` file under the current directory, skipping
hidden directories (`.git`, `.venv`, ...), `node_modules` and `venv`.

```text
docs-linkcheck [PATH ...] [--root DIR] [--style {github,mkdocs}]
               [--ignore PATTERN] [--format {text,json,github}] [-q]
```

- `--style mkdocs` uses Python-Markdown's anchor rules (`Café` → `#cafe`, duplicates `#setup_1`)
  instead of GitHub's (`#café`, `#setup-1`). A typical repo checks its README with the default
  and its MkDocs site with `docs-linkcheck --style mkdocs docs`.
- `--root DIR` is where `/absolute/links.md` start and the boundary that links may not cross. By
  default it is the git checkout that contains each file, or the current directory.
- `--ignore PATTERN` skips link targets that match a glob (`'api/*'`, `'#generated-*'`). It can be
  repeated.
- `--format json` prints a machine-readable report. `--format github` prints
  [workflow annotations](https://docs.github.com/en/actions/using-workflows/workflow-commands-for-github-actions#setting-an-error-message),
  so broken links show up inline on the pull request diff.

### In CI

```yaml
- run: pip install "git+https://github.com/GuiDobelin/docs-linkcheck@v0.1.0"
- run: docs-linkcheck --format github README.md docs
```

### pre-commit

```yaml
repos:
  - repo: https://github.com/GuiDobelin/docs-linkcheck
    rev: v0.1.0
    hooks:
      - id: docs-linkcheck
```

The hook checks the Markdown files that a commit changes. A heading renamed in one file can break a
link in another, so CI should still check the whole tree.

### Python

```python
from docs_linkcheck import check

report = check(["README.md", "docs"], style="github")
for problem in report.problems:
    print(problem.path, problem.line, problem.code, problem.target, problem.suggestion)
print(report.ok, report.links_checked, len(report.files))
```

`Checker` caches every parsed file and directory listing, so one instance can check many files
cheaply. `parse(text)` returns the headings, ids and links of a single Markdown string, and
`github_slug` / `mkdocs_slug` expose the anchor rules on their own.

## Limits

- It is a careful scanner, not a full CommonMark parser. Unusual nesting, such as links inside
  multi-line HTML blocks, can be missed. It errs towards missing a link rather than reporting a
  link that is fine.
- Shortcut references (`[label]` on its own) are not checked, because they look like task list
  boxes and other bracketed prose.
- Anchors are checked only in Markdown targets. `src/app.py#L10` and `page.html#top` are checked
  for existence only.
- In GitHub style a fragment also matches through its lower-case form (`#Install` is accepted for
  `#install`). In MkDocs style matching is exact.
- MkDocs sites that set a custom `toc.slugify` (for example `pymdownx.slugs`) can produce anchors
  that differ from the default rules.

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## Ecosystem

Part of a set of small tools around [citerag](https://github.com/GuiDobelin/citerag), a self-hostable
RAG API that answers questions about your documents with verifiable citations. Its docs site
(MkDocs) and README are the reason this tool exists.

## License

[MIT](LICENSE)
