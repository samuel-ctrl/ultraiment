import pytest

from app.services.topic import validate_and_clean_content
from app.utils.notes_markdown import markdown_to_notes, notes_to_markdown

SAMPLE = """# Motion

Speed is **distance** over *time*, see [here](https://example.com).

- First
- Second
  - Nested

3. Three
4. Four

> A quote

```python
v = d / t
```

---

![Graph](https://example.com/g.png)"""


def test_round_trip_keeps_everything():
    notes = markdown_to_notes(SAMPLE)
    assert notes_to_markdown(notes) == SAMPLE
    # Nothing in it is stripped by the check that saving applies.
    assert notes_to_markdown(validate_and_clean_content(notes)) == SAMPLE


def test_list_items_hold_paragraphs():
    item = markdown_to_notes("- One")["content"][0]["content"][0]
    assert item == {"type": "listItem", "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": "One"}]}]}


def test_image_inside_text_becomes_its_own_block():
    kinds = [n["type"] for n in markdown_to_notes("Look ![x](https://e.com/x.png) there")["content"]]
    assert kinds == ["paragraph", "image", "paragraph"]


def test_html_stays_as_text():
    notes = markdown_to_notes("<script>alert(1)</script>")
    assert notes["content"][0]["content"][0] == {"type": "text", "text": "<script>alert(1)</script>"}


@pytest.mark.parametrize("bad", ["| a | b |\n|---|---|\n| 1 | 2 |", "![x](/local.png)", "[x](mailto:a@b.c)", "  \n "])
def test_unsupported_content_is_refused(bad):
    with pytest.raises(ValueError):
        markdown_to_notes(bad)
