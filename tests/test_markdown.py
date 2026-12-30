from docs_linkcheck import parse
from docs_linkcheck.markdown import rendered_text


def targets(text):
    return [link.target for link in parse(text).links]


def test_inline_links_images_and_positions():
    doc = parse("intro\nsee [a](a.md) and ![b](img/b.png 'title')\n")
    assert [(link.target, link.line, link.column, link.kind) for link in doc.links] == [
        ("a.md", 2, 9, "inline"),
        ("img/b.png", 2, 24, "image"),
    ]


def test_angle_brackets_parentheses_and_escapes_in_destinations():
    text = "[a](<my file.md>) [b](page_(1).md) [c](odd\\)name.md) [d]()"
    assert targets(text) == ["my file.md", "page_(1).md", "odd)name.md"]


def test_link_wrapping_image():
    assert targets("[![badge](badge.svg)](docs/index.md)") == ["badge.svg", "docs/index.md"]


def test_code_is_ignored():
    text = """\
```md
[fenced](a.md)
```
~~~~
[tilde](b.md)
~~~~

    [indented](c.md)

Inline `[span](d.md)` and ``[double `tick`](e.md)``.
<!-- [comment](f.md)
over two lines -->
[real](g.md)
"""
    assert targets(text) == ["g.md"]


def test_unclosed_fence_runs_to_end_of_file():
    assert targets("[ok](a.md)\n```\n[no](b.md)\n") == ["a.md"]


def test_fence_closes_only_with_same_char_and_enough_length():
    text = "````\n```\n[no](a.md)\n~~~~\n````\n[yes](b.md)\n"
    assert targets(text) == ["b.md"]


def test_stray_backtick_does_not_hide_following_paragraphs():
    assert targets("a ` b\n\n[link](a.md) c\n") == ["a.md"]


def test_nested_list_items_are_not_indented_code():
    text = "- item\n\n    - nested [a](a.md)\n\n        continued [b](b.md)\n"
    assert targets(text) == ["a.md", "b.md"]


def test_front_matter_is_ignored():
    doc = parse("---\ntitle: [x](a.md)\n---\n# Title\n")
    assert doc.links == []
    assert [h.text for h in doc.headings] == ["Title"]


def test_escaped_brackets_are_not_links():
    assert targets("\\[not](a.md) \\\\[yes](b.md)") == ["b.md"]


def test_reference_definitions_and_undefined_references():
    text = """\
Use [the guide][Guide] and [Guide][], [missing][nope] and [x][y](z).
Shortcut [Guide] and task [x] are ignored.

[guide]: docs/guide.md "Title"
[spaced]: <a b.md>
[^1]: a footnote, not a link
"""
    doc = parse(text)
    assert [(link.target, link.kind) for link in doc.links] == [
        ("z", "inline"),
        ("docs/guide.md", "definition"),
        ("a b.md", "definition"),
    ]
    assert [(ref.label, ref.line, ref.column) for ref in doc.undefined_references] == [
        ("nope", 1, 49)
    ]


def test_reference_labels_are_case_and_space_insensitive():
    doc = parse("[a][The   Guide]\n\n[the guide]: x.md\n")
    assert doc.undefined_references == []


def test_html_links_and_ids():
    text = '<a href="a.md#x">a</a> <img src=\'img.png\' id="logo"> <a name=top></a>'
    doc = parse(text)
    assert targets(text) == ["a.md#x", "img.png"]
    assert doc.html_ids == ["logo", "top"]


def test_html_entities_are_decoded():
    assert targets('<a href="a.md?x=1&amp;y=2">') == ["a.md?x=1&y=2"]


def test_atx_and_setext_headings():
    text = """\
# Title #
##No space is not a heading
### Closing ###   
> ## Quoted
Setext one
==========
Setext
two
---
- item
---
"""
    doc = parse(text)
    assert [(h.text, h.level, h.line) for h in doc.headings] == [
        ("Title", 1, 1),
        ("Closing", 3, 3),
        ("Quoted", 2, 4),
        ("Setext one", 1, 5),
        ("Setext two", 2, 7),
    ]


def test_headings_in_code_are_ignored():
    doc = parse("```\n# not a heading\n```\n<!-- # nor this -->\n# real\n")
    assert [h.text for h in doc.headings] == ["real"]


def test_custom_heading_ids():
    doc = parse("## Install {#setup}\n## Usage { #use .wide }\n## Plain\n")
    assert [(h.text, h.custom_id) for h in doc.headings] == [
        ("Install {#setup}", "setup"),
        ("Usage { #use .wide }", "use"),
        ("Plain", None),
    ]


def test_rendered_text_strips_inline_markup():
    assert rendered_text("The `--fast_mode` **flag**") == "The --fast_mode flag"
    assert rendered_text("[Link](x.md) and ![img](i.png) <em>tag</em>") == "Link and  tag"
    assert rendered_text("_em_ and snake_case and __init__") == "em and snake_case and init"
    assert rendered_text("Q\\&A &amp; more") == "Q&A & more"


def test_crlf_input():
    doc = parse("# Title\r\n\r\n[a](a.md)\r\n")
    assert [(link.target, link.line, link.column) for link in doc.links] == [("a.md", 3, 5)]


def test_indented_hash_lines_are_not_headings():
    text = (
        "# Real\nparagraph\n    # continuation, not a heading\n"
        "- item\n\n        # code in a list\n> ## Quoted\n"
    )
    assert [h.text for h in parse(text).headings] == ["Real", "Quoted"]


def test_unpaired_underscores_are_kept_in_heading_text():
    assert rendered_text("_private helpers") == "_private helpers"
    assert rendered_text("trailing_ and _leading") == "trailing_ and _leading"
    assert rendered_text("__dunder__ and _a_ _b_") == "dunder and a b"


def test_definitions_inside_blockquotes():
    doc = parse("> See [the spec][spec].\n>\n> [spec]: spec.md\n")
    assert doc.undefined_references == []
    assert [(link.target, link.kind) for link in doc.links] == [("spec.md", "definition")]


def test_comment_opener_inside_code_does_not_hide_links():
    text = "Write `<!--` to start.\n\n[a](a.md)\n\nThen `-->` ends it. <!-- [hidden](h.md) -->\n"
    assert targets(text) == ["a.md"]


def test_heading_link_with_parentheses_in_destination():
    assert rendered_text("See [docs](page_(1).md) and ![i](a_(b).png)") == "See docs and"
