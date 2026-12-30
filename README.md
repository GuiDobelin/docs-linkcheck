# docs-linkcheck

**Offline checker for relative links and heading anchors in Markdown docs**

[![CI](https://github.com/GuiDobelin/docs-linkcheck/actions/workflows/ci.yml/badge.svg)](https://github.com/GuiDobelin/docs-linkcheck/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

<!-- TODO: one paragraph on the problem this solves and who it is for. -->

```text
$ docs-linkcheck --help
```

## Install

```bash
pip install "git+https://github.com/GuiDobelin/docs-linkcheck"
```

## Usage

### CLI

```bash
docs-linkcheck ...
```

### Python

```python
import docs_linkcheck
```

## Development

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

## Ecosystem

Part of a set of small tools around [citerag](https://github.com/GuiDobelin/citerag), a self-hostable
RAG API that answers questions about your documents with verifiable citations.

## License

[MIT](LICENSE)
