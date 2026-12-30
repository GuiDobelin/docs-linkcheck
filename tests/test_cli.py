import pytest

import docs_linkcheck
from docs_linkcheck import __version__
from docs_linkcheck.cli import main


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_runs_without_arguments():
    assert main([]) == 0


def test_help_shows_description(capsys):
    with pytest.raises(SystemExit):
        main(["--help"])
    out = capsys.readouterr().out
    assert "docs-linkcheck" in out
    assert docs_linkcheck.__doc__.split()[0] in out
