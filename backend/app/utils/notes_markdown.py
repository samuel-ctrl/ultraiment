"""Markdown <-> the Tiptap JSON that topic notes are stored in.

Covers what the notes editor and viewer support. Anything else is refused with
a message the author can act on, rather than silently dropped.
"""

from urllib.parse import urlsplit

from markdown_it import MarkdownIt
from markdown_it.token import Token

MAX_HEADING_LEVEL = 3

_md = MarkdownIt("commonmark", {"html": False}).enable("table")

_CONTAINERS = {
    "paragraph_open": "paragraph",
    "heading_open": "heading",
    "bullet_list_open": "bulletList",
    "ordered_list_open": "orderedList",
    "list_item_open": "listItem",
    "blockquote_open": "blockquote",
}


def _check_url(url: str) -> str:
    if urlsplit(url).scheme not in ("http", "https"):
        raise ValueError(f"Links and images in notes need a full http(s) address, not '{url}'.")
    return url


def _inline(tokens: list[Token]) -> list[dict]:
    """Inline content. Images are returned as nodes for the caller to lift out of the paragraph."""
    out: list[dict] = []
    marks: list[dict] = []

    def add_text(text: str, extra: dict | None = None) -> None:
        if not text:
            return
        # The editor doesn't allow code combined with other marks.
        active = [extra] if extra else list(marks)
        if out and out[-1]["type"] == "text" and out[-1].get("marks", []) == active:
            out[-1]["text"] += text
            return
        node = {"type": "text", "text": text}
        if active:
            node["marks"] = active
        out.append(node)

    for t in tokens:
        if t.type == "text":
            add_text(t.content)
        elif t.type == "softbreak":
            add_text(" ")
        elif t.type == "hardbreak":
            out.append({"type": "hardBreak"})
        elif t.type == "code_inline":
            add_text(t.content, {"type": "code"})
        elif t.type == "strong_open":
            marks.append({"type": "bold"})
        elif t.type == "em_open":
            marks.append({"type": "italic"})
        elif t.type == "link_open":
            marks.append({"type": "link", "attrs": {"href": _check_url(str(t.attrGet("href") or ""))}})
        elif t.type in ("strong_close", "em_close", "link_close"):
            marks.pop()
        elif t.type == "image":
            out.append({"type": "image", "attrs": {"src": _check_url(str(t.attrGet("src") or "")), "alt": t.content}})
    return out


def markdown_to_notes(markdown: str) -> dict:
    root: dict = {"type": "doc", "content": []}
    stack = [root]
    for t in _md.parse(markdown):
        if t.type == "table_open":
            raise ValueError("Notes can't show tables. Rewrite the table as a list or short paragraphs.")
        if t.type in _CONTAINERS:
            node: dict = {"type": _CONTAINERS[t.type], "content": []}
            if t.type == "heading_open":
                node["attrs"] = {"level": min(int(t.tag[1]), MAX_HEADING_LEVEL)}
            elif t.type == "ordered_list_open":
                node["attrs"] = {"start": int(t.attrGet("start") or 1)}
            stack[-1]["content"].append(node)
            stack.append(node)
        elif t.type == "inline":
            stack[-1]["content"] = _inline(t.children or [])
        elif t.type in ("fence", "code_block"):
            block: dict = {"type": "codeBlock", "attrs": {"language": t.info.strip() or None}}
            if t.content.rstrip("\n"):
                block["content"] = [{"type": "text", "text": t.content.rstrip("\n")}]
            stack[-1]["content"].append(block)
        elif t.type == "hr":
            stack[-1]["content"].append({"type": "horizontalRule"})
        elif t.nesting == -1:
            node = stack.pop()
            if node["type"] in ("paragraph", "heading"):
                _lift_images(stack[-1], node)
            elif node["type"] == "listItem" and (
                not node["content"] or node["content"][0]["type"] != "paragraph"
            ):
                # The editor requires every list item to start with a paragraph.
                node["content"].insert(0, {"type": "paragraph"})
    if not root["content"]:
        raise ValueError("The notes are empty.")
    return root


def _lift_images(parent: dict, node: dict) -> None:
    """Images are blocks in the editor, so split the paragraph around them."""
    if not any(c["type"] == "image" for c in node["content"]):
        return
    parent["content"].pop()
    run: list[dict] = []

    def flush() -> None:
        if any(c["type"] != "text" or c["text"].strip() for c in run):
            parent["content"].append({**node, "content": list(run)})
        run.clear()

    for child in node["content"]:
        if child["type"] == "image":
            flush()
            parent["content"].append(child)
        else:
            run.append(child)
    flush()


def notes_to_markdown(content: dict | None) -> str:
    return "\n\n".join(_blocks((content or {}).get("content") or []))


def _blocks(nodes: list[dict]) -> list[str]:
    return [text for text in (_block(n) for n in nodes) if text]


def _indent(text: str, prefix: str) -> str:
    pad = " " * len(prefix)
    return prefix + "\n".join(line if i == 0 or not line else pad + line for i, line in enumerate(text.split("\n")))


def _block(node: dict) -> str:
    kind, children, attrs = node.get("type"), node.get("content") or [], node.get("attrs") or {}
    if kind == "heading":
        return "#" * int(attrs.get("level") or 1) + " " + _text(children)
    if kind == "bulletList":
        return "\n".join(_indent("\n".join(_blocks(i.get("content") or [])), "- ") for i in children)
    if kind == "orderedList":
        start = int(attrs.get("start") or 1)
        return "\n".join(
            _indent("\n".join(_blocks(i.get("content") or [])), f"{n}. ") for n, i in enumerate(children, start)
        )
    if kind == "blockquote":
        return "\n".join(f"> {line}".rstrip() for line in "\n\n".join(_blocks(children)).split("\n"))
    if kind == "codeBlock":
        return f"```{attrs.get('language') or ''}\n{''.join(c.get('text', '') for c in children)}\n```"
    if kind == "horizontalRule":
        return "---"
    if kind == "image":
        return f"![{attrs.get('alt') or ''}]({attrs.get('src') or ''})"
    return _text(children) if children else node.get("text", "")


def _text(nodes: list[dict]) -> str:
    out = ""
    for n in nodes:
        if n.get("type") == "hardBreak":
            out += "  \n"
            continue
        if n.get("type") == "image":
            out += _block(n)
            continue
        text = n.get("text", "")
        for mark in n.get("marks") or []:
            kind = mark.get("type")
            if kind == "bold":
                text = f"**{text}**"
            elif kind == "italic":
                text = f"*{text}*"
            elif kind == "code":
                text = f"`{text}`"
            elif kind == "link":
                text = f"[{text}]({(mark.get('attrs') or {}).get('href', '')})"
        out += text
    return out
