"""Checks on the drawings Claude sends for quiz questions.

These are about quality: they catch what would look broken to a student, and tell
Claude how to fix it. Safety doesn't depend on them, because the portals run every
visual in a sandboxed frame without network access (shared-ui VisualFrame).
"""

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Annotated
from xml.etree import ElementTree

from pydantic import AfterValidator

from app.schemas.quiz import Visual

VISUAL_GUIDE = (Path(__file__).parent / "visual_guide.md").read_text(encoding="utf-8")

THEME = {"ink", "muted", "line", "soft", "surface", "primary", "accent", "good", "bad"}
# Sizes are compared on the 480-wide drawing the guide asks for.
WIDTH = 480
MIN_TEXT = 13
DRAWN = {"path", "rect", "circle", "ellipse", "polygon", "polyline", "line", "use"}
SHAPES = {"path", "rect", "circle", "ellipse", "polygon", "text"}

_VAR = re.compile(r"var\(\s*--([\w-]+)\s*(?:,[^()]*(?:\([^()]*\)[^()]*)*)?\)")
_COLOUR = re.compile(
    r"(?:fill|stroke|color|background(?:-color)?)\s*[:=]\s*[\"']?\s*(#[0-9a-f]{3,8}\b|black\b|white\b|gr[ae]y\b)", re.I)
_EXTERNAL = re.compile(r"https?://|(?:src|href)\s*=\s*[\"']?//|url\(\s*[\"']?(?!#|data:|[\"'])|@import", re.I)
_BLOCKED = re.compile(
    r"<(?:iframe|object|embed|link|base|meta|form)\b|\bfetch\s*\(|XMLHttpRequest|WebSocket|localStorage|"
    r"sessionStorage|indexedDB|document\.cookie|\b(?:alert|confirm|prompt)\s*\(", re.I)
_MERMAID = re.compile(
    r"(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram|erDiagram|gantt|pie|mindmap|timeline|"
    r"quadrantChart|xychart|journey)\b")
# Runs of line, block, square and circle characters: a picture made of text.
_TEXT_ART = re.compile("[\u2500-\u259f\u2796\u25ac]{2,}|[\U0001f7e0-\U0001f7eb\u2b1b\u2b1c\U0001f534\U0001f535]{2,}")


def no_text_art(text: str) -> str:
    if _TEXT_ART.search(text):
        raise ValueError(
            "This text contains a picture made of characters or emojis. Students need a real drawing: "
            "describe the situation in words and put the picture in a visual (see visual_guide)."
        )
    return text


def check_visual(visual: Visual) -> Visual:
    code = visual.code
    if visual.type == "mermaid":
        _check_mermaid(code)
        return visual
    if match := _EXTERNAL.search(re.sub(r"http://www\.w3\.org/[\w/]+", "", code)):
        raise ValueError(f"Nothing can be loaded from the internet ('{match[0]}'). Draw everything in the code.")
    if visual.type == "svg":
        _check_svg(code)
    else:
        _check_html(code)
    _check_colours(code)
    return visual


CheckedVisual = Annotated[Visual, AfterValidator(check_visual)]


def _check_colours(code: str) -> None:
    used = {m[1] for m in _VAR.finditer(code)}
    defined = set(re.findall(r"--([\w-]+)[\"']?\s*[:,]", _VAR.sub("", code)))
    if unknown := used - THEME - defined:
        raise ValueError(f"Unknown colour var(--{sorted(unknown)[0]}). Use only: {', '.join(f'--{c}' for c in sorted(THEME))}.")
    if not used & THEME:
        raise ValueError("Use the theme colours, such as var(--ink) and var(--primary), so it works in light and dark mode.")
    for match in _COLOUR.finditer(_VAR.sub("", code)):
        if _is_grey(match[1]):
            raise ValueError(
                f"'{match[1]}' disappears in light or dark mode. Use var(--ink), var(--muted), var(--line), "
                "var(--soft) or var(--surface).")


def _is_grey(colour: str) -> bool:
    if not colour.startswith("#"):
        return True
    digits = colour[1:]
    if len(digits) < 6:
        digits = "".join(c * 2 for c in digits[:3])
    rgb = [int(digits[i:i + 2], 16) for i in (0, 2, 4)]
    return max(rgb) - min(rgb) < 24


# --- SVG -------------------------------------------------------------------


def _check_svg(code: str) -> None:
    if re.search(r"<!(?:DOCTYPE|ENTITY)", code, re.I):
        raise ValueError("Leave out DOCTYPE and ENTITY.")
    try:
        root = ElementTree.fromstring(code)
    except ElementTree.ParseError as e:
        raise ValueError(
            f"The SVG is not well-formed: {e}. Close every tag, write &lt; and &amp;, "
            "and use characters such as × instead of &times;.") from None
    if _tag(root) != "svg":
        raise ValueError("The code must be a single <svg> element.")
    _check_svg_elements(root)
    try:
        box = [float(n) for n in re.split(r"[\s,]+", root.get("viewBox", "").strip())]
        if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
            raise ValueError
    except ValueError:
        raise ValueError('The <svg> needs viewBox="0 0 480 300".') from None
    if box[3] > box[2] * 1.5:
        raise ValueError('The drawing is too tall for a phone. Use viewBox="0 0 480 300".')
    words = sum(len("".join(e.itertext()).strip()) for e in root.iter() if _tag(e) == "text")
    if words > 40 and sum(_tag(e) in DRAWN for e in root.iter()) < 2:
        raise ValueError(
            "This is only text. Draw the thing the question is about, and put its values and a short working beside it.")
    rules = _css_rules("".join(e.text or "" for e in root.iter() if _tag(e) == "style"))
    _walk(root, {}, False, box, rules)


def _tag(element: ElementTree.Element) -> str:
    return element.tag.rpartition("}")[2] if isinstance(element.tag, str) else ""


def _check_svg_elements(root: ElementTree.Element) -> None:
    ids = {e.get("id") for e in root.iter()}
    for e in root.iter():
        if _tag(e) in ("script", "foreignObject", "image", "a"):
            raise ValueError(f"<{_tag(e)}> doesn't work in an svg visual. Use type html for scripts and controls.")
        for name, value in e.attrib.items():
            name = name.rpartition("}")[2]
            if name.lower().startswith("on"):
                raise ValueError(f"Scripts such as {name} don't run in an svg visual. Use type html.")
            targets = re.findall(r"url\(\s*[\"']?#([^\"')\s]+)", value)
            if name == "href":
                targets.append(value.removeprefix("#"))
            for target in targets:
                if target not in ids:
                    raise ValueError(f"Nothing in the SVG has the id '{target}', which <{_tag(e)}> refers to.")


def _css_rules(css: str) -> list[tuple[str, dict]]:
    """(simple selector, declarations), judging each selector by its last part."""
    css = re.sub(r"/\*.*?\*/|@keyframes[^{]*\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}", "", css, flags=re.S)
    return [
        (selector.split()[-1], _declarations(body))
        for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
        for selector in selectors.split(",") if selector.strip()
    ]


def _declarations(style: str) -> dict:
    pairs = (part.split(":", 1) for part in style.split(";") if ":" in part)
    return {k.strip(): v.strip() for k, v in pairs}


def _walk(e: ElementTree.Element, inherited: dict, moved: bool, box: list[float], rules: list) -> None:
    tag = _tag(e)
    if tag in ("defs", "clipPath", "mask", "symbol", "pattern", "style"):
        return
    names = {tag, "*", f"#{e.get('id')}", *(f".{c}" for c in e.get("class", "").split())}
    names |= {f"{tag}{n}" for n in names if n[0] in ".#"}
    own = {k: e.get(k) for k in ("fill", "font-size", "text-anchor") if e.get(k)}
    for selector, declarations in rules:
        if selector in names:
            own.update(declarations)
    own.update(_declarations(e.get("style", "")))
    look = {**inherited, **{k: own[k] for k in ("fill", "font-size", "text-anchor") if k in own}}
    # Positions under a transform aren't worked out here.
    moved = moved or bool(e.get("transform") or "transform" in own) or (tag == "svg" and bool(inherited))

    if tag in SHAPES and "fill" not in look:
        raise ValueError(
            f"A <{tag}> has no fill, so it is black and disappears in dark mode. "
            'Set style="fill:var(--ink)", or fill:none for an outline.')
    if tag == "text":
        _check_text(e, look, moved, box)
    for child in e:
        _walk(child, look, moved, box, rules)


def _check_text(e: ElementTree.Element, look: dict, moved: bool, box: list[float]) -> None:
    text = " ".join("".join(e.itertext()).split())
    size = re.fullmatch(r"([\d.]+)(?:px)?", look.get("font-size", "16"))
    if not text or not size:
        return
    size = float(size[1])
    if size * WIDTH / box[2] < MIN_TEXT:
        raise ValueError(f"The text '{text[:40]}' is too small to read on a phone. Use at least 16 on a 480-wide viewBox.")
    # Lines made of <tspan x=...> are measured one by one.
    lines = [(s.get("x"), s.get("y") or e.get("y"), "".join(s.itertext())) for s in e if s.get("x")] \
        or [(e.get("x", "0"), e.get("y", "0"), text)]
    if moved:
        return
    for x, y, line in lines:
        try:
            x, y = float(x), float(y or 0)
        except ValueError:
            continue
        width = len(" ".join(line.split())) * size * 0.45  # a low estimate, to avoid false alarms
        left = x - width * {"middle": 0.5, "end": 1}.get(look.get("text-anchor", ""), 0)
        if left < box[0] - 2 or left + width > box[0] + box[2] + 2 or not box[1] < y <= box[1] + box[3]:
            raise ValueError(f"The text '{line.strip()[:40]}' runs outside the drawing. Shorten it, move it, or split it into two lines.")


# --- HTML ------------------------------------------------------------------


class _Balance(HTMLParser):
    VOID = {"br", "hr", "img", "input", "wbr", "col", "source"}
    OPTIONAL = {"p", "li", "td", "th", "tr", "option", "tbody", "thead", "dt", "dd"}

    def __init__(self) -> None:
        super().__init__()
        self.open: list[str] = []
        self.tags: set[str] = set()

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag)
        if tag not in self.VOID | self.OPTIONAL:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.tags.add(tag)

    def handle_endtag(self, tag):
        if tag in self.VOID | self.OPTIONAL:
            return
        if not self.open or self.open.pop() != tag:
            raise ValueError(f"The HTML has a </{tag}> that doesn't match the tag before it. Close every tag in order.")


def _check_html(code: str) -> None:
    if match := _BLOCKED.search(code):
        raise ValueError(f"'{match[0].strip()}' doesn't work in a visual: it has no network, storage, pop-ups or forms.")
    if re.search(r"\d\s*d?s?l?vh\b|position\s*:\s*fixed", code, re.I):
        raise ValueError("Don't use vh or position:fixed. The visual sits in a frame that grows with its content.")
    parser = _Balance()
    parser.feed(code)
    parser.close()
    if parser.open:
        raise ValueError(f"The HTML is cut off: <{parser.open[-1]}> is never closed.")
    if not parser.tags - {"script", "style"}:
        raise ValueError("The HTML has nothing to show.")


# --- Mermaid ---------------------------------------------------------------


def _check_mermaid(code: str) -> None:
    if not _MERMAID.match(code):
        raise ValueError("Start the Mermaid code with its diagram type, such as 'flowchart TD', without ``` around it.")
    if re.match(r"(?:flowchart|graph)\s+(?:LR|RL)\b", code):
        raise ValueError("Draw the flowchart top to bottom (flowchart TD). Left to right is too small on a phone.")
    if match := re.search(r"^\s*(style|classDef|linkStyle|click)\b|%%\{", code, re.M):
        raise ValueError(f"Leave '{match[0].strip()}' out of Mermaid. The portal sets the colours.")
    if match := re.search(r"\w\[(?![\"(/\\\[])[^\]\"]*[(){}<>][^\]]*\]", code):
        raise ValueError(f"Put the label in quotes, as in A[\"Heat (energy)\"]: {match[0][:60]}")
