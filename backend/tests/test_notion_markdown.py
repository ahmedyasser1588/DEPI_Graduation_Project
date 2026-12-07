"""
Markdown -> Notion blocks (shared by every agent's "save to Notion" and the Deliverables sync).
Tables must become real Notion tables and **bold** / *italic* real formatting, not literal symbols.
"""

from app.services.external_execution import _markdown_to_notion_blocks as convert


def _text(rich):
    return "".join(r["text"]["content"] for r in rich)


def test_table_becomes_a_notion_table():
    blocks = convert("| Input | Value |\n| --- | --- |\n| Cash | 120,000 EGP |\n| Burn | **25,100** |")
    assert [b["type"] for b in blocks] == ["table"]
    table = blocks[0]["table"]
    assert table["table_width"] == 2 and table["has_column_header"] is True
    rows = [[_text(cell) for cell in row["table_row"]["cells"]] for row in table["children"]]
    assert rows == [["Input", "Value"], ["Cash", "120,000 EGP"], ["Burn", "25,100"]]
    assert table["children"][2]["table_row"]["cells"][1][0]["annotations"] == {"bold": True}


def test_short_rows_are_padded_to_the_table_width():
    table = convert("| a | b | c |\n|---|---|---|\n| 1 | 2 |")[0]["table"]
    assert all(len(r["table_row"]["cells"]) == 3 for r in table["children"])


def test_inline_formatting_and_lists():
    bullet = convert("- **Net burn:** 25,100 EGP per month")[0]
    assert bullet["type"] == "bulleted_list_item"
    rich = bullet["bulleted_list_item"]["rich_text"]
    assert rich[0] == {"type": "text", "text": {"content": "Net burn:"}, "annotations": {"bold": True}}
    assert _text(rich) == "Net burn: 25,100 EGP per month"

    footer = convert("*Every number above comes from Salma's engine.*")[0]["paragraph"]["rich_text"]
    assert footer[0]["annotations"] == {"italic": True}

    numbered = convert("2. Read the [guide](https://example.com)")[0]
    assert numbered["type"] == "numbered_list_item"
    assert numbered["numbered_list_item"]["rich_text"][1]["text"]["link"] == {"url": "https://example.com"}


def test_plain_text_is_left_alone():
    for line in ("Spend x0.95 and 5 * 3 = 15", "Price 450 | cost 150", "Use 2*x here"):
        block = convert(line)[0]
        assert block["type"] == "paragraph" and _text(block["paragraph"]["rich_text"]) == line


def test_headings_and_long_text():
    blocks = convert("# Title\n## Section\n### Sub\n" + "x" * 4000)
    assert [b["type"] for b in blocks] == ["heading_1", "heading_2", "heading_3", "paragraph"]
    assert all(len(r["text"]["content"]) <= 1800 for r in blocks[3]["paragraph"]["rich_text"])
