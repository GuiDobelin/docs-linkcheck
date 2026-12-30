import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

import docs_linkcheck
from docs_linkcheck import __version__
from docs_linkcheck.cli import main

ROOT = Path(__file__).resolve().parent.parent


def write(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


@pytest.fixture
def tree(tmp_path, monkeypatch):
    (tmp_path / ".git").mkdir()
    write(
        tmp_path,
        {
            "README.md": "# Title\n[ok](docs/a.md#usage) [bad](docs/a.md#usag) [gone](gone.md)\n",
            "docs/a.md": "## Usage\n",
        },
    )
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_help_shows_description(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "docs-linkcheck" in out
    assert docs_linkcheck.__doc__.split()[0] in out


def test_text_output_and_exit_status(tree, capsys):
    assert main([]) == 1
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "README.md:2:29: missing-anchor: no heading or id #usag in docs/a.md "
        "(did you mean #usage?)",
        "README.md:2:52: missing-file: gone.md does not exist",
        "2 problems in 1 file (checked 3 links in 2 files)",
    ]


def test_clean_tree(tree, capsys):
    assert main(["docs"]) == 0
    assert capsys.readouterr().out == "OK: 0 links in 1 file\n"
    assert main(["-q", "docs"]) == 0
    assert capsys.readouterr().out == ""


def test_quiet_still_prints_problems(tree, capsys):
    assert main(["-q"]) == 1
    assert "missing-file" in capsys.readouterr().out


def test_json_output(tree, capsys):
    assert main(["--format", "json", "README.md"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert (data["files"], data["links"]) == (1, 3)
    assert data["problems"][0] == {
        "path": "README.md",
        "line": 2,
        "column": 29,
        "target": "docs/a.md#usag",
        "code": "missing-anchor",
        "message": "no heading or id #usag in docs/a.md",
        "suggestion": "#usage",
    }


def test_github_annotations(tree, capsys):
    write(tree, {"we,ird:name.md": "[x](100%25.md)\n"})
    assert main(["--format", "github", "we,ird:name.md"]) == 1
    captured = capsys.readouterr()
    assert captured.out == (
        "::error file=we%2Cird%3Aname.md,line=1,col=5,title=missing-file::"
        "100%25.md does not exist\n"
    )
    assert "1 problem in 1 file" in captured.err


def test_style_and_ignore(tree, capsys):
    write(tree, {"m.md": "## Café\n[x](#cafe) [y](generated/x.md)\n"})
    assert main(["--style", "mkdocs", "--ignore", "generated/*", "m.md"]) == 0
    assert main(["m.md"]) == 1
    assert "#cafe" in capsys.readouterr().out


def test_root_option(tree, capsys):
    write(tree, {"sub/a.md": "[x](/b.md)\n", "sub/b.md": ""})
    assert main(["--root", "sub", "sub/a.md"]) == 0
    assert main(["sub/a.md"]) == 1


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["nope.md"], "no such file or directory: nope.md"),
        (["--root", "nope", "."], "--root is not a directory: nope"),
        (["--style", "rst"], "invalid choice"),
    ],
)
def test_usage_errors_exit_2(tree, capsys, argv, message):
    with pytest.raises(SystemExit) as exc:
        main(argv)
    assert exc.value.code == 2
    assert message in capsys.readouterr().err


def test_readme_example_output_is_current(monkeypatch, capsys):
    """The CLI session shown in the README is the real output for examples/broken-docs."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    block = re.search(r"```text\n\$ docs-linkcheck examples/broken-docs\n(.*?)```", readme, re.S)
    assert block, "README example block not found"
    monkeypatch.chdir(ROOT)
    assert main(["examples/broken-docs"]) == 1
    assert capsys.readouterr().out == block.group(1)


def test_repository_docs_have_no_broken_links(monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    assert main(["README.md", "CHANGELOG.md", "CONTRIBUTING.md"]) == 0, capsys.readouterr().out


def test_module_entry_point(tree):
    result = subprocess.run(
        [sys.executable, "-m", "docs_linkcheck.cli", "docs"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout.startswith("OK:")


def test_non_utf8_stdout_does_not_crash(tree, monkeypatch):
    import io

    write(tree, {"u.md": "[x](#código)\n"})
    buffer = io.BytesIO()
    stream = io.TextIOWrapper(buffer, encoding="ascii")
    monkeypatch.setattr(sys, "stdout", stream)
    assert main(["u.md"]) == 1
    stream.flush()
    assert b"#c\\xf3digo" in buffer.getvalue()
