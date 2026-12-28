"""Checks on the drawings Claude sends: good ones pass, broken ones are explained."""

import re

import pytest

from app.mcp_server.visuals import VISUAL_GUIDE, check_visual, no_text_art
from app.schemas.quiz import Visual

T = '<text x="20" y="40" style="fill:var(--ink)">Hi</text>'


def svg(inner, attributes='viewBox="0 0 480 300"'):
    return check_visual(Visual(type="svg", code=f"<svg {attributes}>{inner}</svg>"))


def html(code):
    return check_visual(Visual(type="html", code=code))


def mermaid(code):
    return check_visual(Visual(type="mermaid", code=code))


def test_every_example_in_the_guide_passes():
    examples = re.findall(r"```(svg|html|mermaid)\n(.*?)```", VISUAL_GUIDE, re.S)
    assert [kind for kind, _ in examples] == ["svg", "html", "mermaid"]
    for kind, code in examples:
        check_visual(Visual(type=kind, code=code))


@pytest.mark.parametrize("inner", [
    T,
    '<style>.a{fill:var(--good);font-size:18px}</style><g class="a"><text x="10" y="20">Inherited</text></g>',
    '<g style="fill:var(--ink)" transform="translate(400 0)"><text x="-300" y="20">Moved text is not measured</text></g>',
    f'<circle cx="9" cy="9" r="5" style="fill:#e11d48"/>{T}',
    f'<defs><path id="p" d="M0 0"/></defs><use href="#p"/>{T}',
    '<path d="M0 90h99" style="fill:none"/><path d="M9 0v99" style="fill:none"/>'
    '<text y="40" style="fill:var(--ink)"><tspan x="20">A long first line of words here</tspan><tspan x="20" dy="20">and a second line of words</tspan></text>',
])
def test_good_svg(inner):
    svg(inner)


@pytest.mark.parametrize("inner,problem", [
    ('<rect x="9" y="50" width="99" height="30" style="fill:none"/><text x="20" y="40" style="fill:var(--ink)">F = mv² / r</text>'
     '<text x="20" y="90" style="fill:var(--ink)">F = (0.5 × 16) / 2 = 4 N, square it first</text>', "only text"),
    ("<g>", "not well-formed"),
    (f"{T}<text>a &times; b</text>", "not well-formed"),
    (f"{T}<script>x()</script>", "<script>"),
    (f'{T}<rect onclick="x()" style="fill:none"/>', "onclick"),
    (f'{T}<image href="data:image/png;base64,xx"/>', "<image>"),
    (f'{T}<path d="M0 0" style="fill:none;stroke:url(https://x.y/z)"/>', "internet"),
    (f'{T}<path d="M0 0" fill="none" marker-end="url(#arrow)"/>', "id 'arrow'"),
    (f'{T}<rect width="9" height="9"/>', "no fill"),
    (f'{T}<rect width="9" height="9" fill="#ffffff"/>', "disappears"),
    (f'{T}<rect width="9" height="9" fill="black"/>', "disappears"),
    ('<rect width="9" height="9" fill="#e11d48"/>', "theme colours"),
    ('<rect width="9" height="9" style="fill:var(--red)"/>', "Unknown colour"),
    ('<text x="20" y="40" style="fill:var(--ink);font-size:9px">Tiny</text>', "too small"),
    ('<text x="400" y="40" style="fill:var(--ink)">This runs out on the right</text>', "outside the drawing"),
    ('<text x="20" y="340" style="fill:var(--ink)">Below</text>', "outside the drawing"),
])
def test_broken_svg(inner, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        svg(inner)


def test_svg_needs_a_viewbox_and_no_entities():
    with pytest.raises(ValueError, match="viewBox"):
        svg(T, 'width="480" height="300"')
    with pytest.raises(ValueError, match="DOCTYPE"):
        check_visual(Visual(type="svg", code='<!DOCTYPE svg [<!ENTITY a "aa">]><svg viewBox="0 0 480 300">&a;</svg>'))


def test_html_may_define_its_own_names_for_theme_colours():
    html('<div id="q"><style>#q{--i:var(--ink,#111827);color:var(--i)}</style><p>One<br>two<input></div>'
         '<script>document.createElementNS("http://www.w3.org/2000/svg","g")</script>')


@pytest.mark.parametrize("code,problem", [
    ('<div style="color:var(--ink)"><b>x</div>', "doesn't match"),
    ('<div style="color:var(--ink)">x', "cut off"),
    ('<div style="color:var(--ink);height:50vh">x</div>', "vh"),
    ('<div style="color:var(--ink)">x</div><script src="//cdn.x/y.js"></script>', "internet"),
    ('<div style="color:var(--ink)">x</div><script>localStorage.a=1</script>', "localStorage"),
    ('<style>a{color:var(--ink)}</style>', "nothing to show"),
])
def test_broken_html(code, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        html(code)


@pytest.mark.parametrize("code,problem", [
    ("A --> B", "diagram type"),
    ("```mermaid\nflowchart TD\nA-->B\n```", "diagram type"),
    ("flowchart LR\nA-->B", "top to bottom"),
    ("flowchart TD\nA-->B\nstyle A fill:#fff", "style"),
    ("flowchart TD\nA[Heat (energy)]-->B", "in quotes"),
])
def test_broken_mermaid(code, problem):
    with pytest.raises(ValueError, match=re.escape(problem)):
        mermaid(code)


def test_text_art_is_refused_but_normal_text_is_not():
    for text in ("🔴━━━🔺━🔵", "Which is stable? ➖➖➖🟫🟫", "⬛⬜⬛"):
        with pytest.raises(ValueError, match="picture made of characters"):
            no_text_art(text)
    for text in ("5 − 3 → 2", "Well done 🎉", "a — b", "$x^2$ ≤ 4", "Traffic light: 🔴"):
        assert no_text_art(text) == text
