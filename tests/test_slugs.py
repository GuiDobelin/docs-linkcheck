import pytest

from docs_linkcheck import Slugger, github_slug, mkdocs_slug


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Getting Started", "getting-started"),
        ("What's new in v2.0?", "whats-new-in-v20"),
        ("snake_case and kebab-case", "snake_case-and-kebab-case"),
        ("Café & crème", "café--crème"),
        ("Deploy 🚀 now", "deploy--now"),
        ("API (v1)", "api-v1"),
        ("  padded  ", "padded"),
        ("日本語の見出し", "日本語の見出し"),
    ],
)
def test_github_slug(text, slug):
    assert github_slug(text) == slug


@pytest.mark.parametrize(
    ("text", "slug"),
    [
        ("Getting Started", "getting-started"),
        ("What's new in v2.0?", "whats-new-in-v20"),
        ("Café & crème", "cafe-creme"),
        ("a -- b", "a-b"),
        ("日本語", ""),
    ],
)
def test_mkdocs_slug(text, slug):
    assert mkdocs_slug(text) == slug


def test_github_numbers_duplicates_like_github_slugger():
    slugger = Slugger("github")
    assert [slugger.slug(t) for t in ["Intro", "Intro", "Intro-1", "Intro"]] == [
        "intro",
        "intro-1",
        "intro-1-1",
        "intro-2",
    ]


def test_mkdocs_numbers_duplicates_and_never_returns_empty():
    slugger = Slugger("mkdocs")
    assert [slugger.slug(t) for t in ["Intro", "Intro", "Intro", "日本"]] == [
        "intro",
        "intro_1",
        "intro_2",
        "_1",
    ]


def test_mkdocs_skips_reserved_ids():
    slugger = Slugger("mkdocs")
    slugger.reserve("setup")
    assert slugger.slug("Setup") == "setup_1"


def test_github_ignores_reserved_ids():
    slugger = Slugger("github")
    slugger.reserve("setup")
    assert slugger.slug("Setup") == "setup"


def test_unknown_style():
    with pytest.raises(ValueError, match="unknown slug style"):
        Slugger("sphinx")
