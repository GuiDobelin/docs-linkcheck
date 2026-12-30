# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.1.0] - 2026-12-30

### Added

- Offline check of relative links in Markdown: inline links and images, reference definitions and
  HTML `href`/`src`, including percent-encoded and root-relative (`/docs/x.md`) paths and
  directories with a README or index.
- Anchor check for `#fragments` against the headings GitHub or MkDocs would generate (`--style`),
  with duplicate numbering, `{#custom-id}` attribute lists and HTML `id`/`name` anchors, plus a
  "did you mean" suggestion.
- `case-mismatch` (paths that only work on case-insensitive file systems), `outside-root`,
  `undefined-reference` and `unreadable` problems.
- Code blocks, inline code, HTML comments and front matter are never checked.
- CLI with `text`, `json` and `github` (workflow annotation) output, `--ignore` globs, `--root`
  and `--quiet`, exit status 0/1/2, and a pre-commit hook.
- Python API: `check`, `Checker`, `parse`, `github_slug`, `mkdocs_slug`.
