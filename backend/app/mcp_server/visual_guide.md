# Drawing visuals for quiz questions

A visual is a real drawing that students see in the quiz, given as `{"type": "svg" | "mermaid" | "html", "code": "..."}`. Emojis and pictures made of characters (`🔴━━🔵`) are not visuals.

## Which slot

| Slot | Students see it | Use it |
|---|---|---|
| `explanation_visual` | after the quiz, with the answer | **On every question.** Show *why* the answer is right, so they remember it. |
| `question_visual` | while answering | Whenever there is something to picture: a setup, diagram, graph, map, structure, process. It must not show or hint at the answer. |
| `option_visuals` | while answering | Only when the options themselves are pictures, such as four graphs or four shapes. Give all four, in the same size and style, with nothing that marks the right one. |

## What makes it teach

- One idea per visual. Draw the actual thing in the question, with its own numbers and names, not a generic icon or a box repeating the text.
- Think of the picture the student should recall in the exam: a comparison side by side, a before and after, the forces on the object, the steps in order, a number line, a labelled part.
- For a calculation, draw the situation with its values and put the short working beside it. Lines of formula alone are not a drawing.
- Animate only what helps: movement, change, or steps appearing in order. Run it once, within 6 seconds, and end on a complete, readable picture (`fill="freeze"`, or `animation-fill-mode:forwards`).
- Highlight the key thing with one strong colour, and add one short takeaway line.
- Check the science: directions of arrows, relative sizes, labels and numbers must agree with the answer.
- Vary the drawings. Ten questions should not share one template.

## Which type

- `svg`: the default. Drawings, graphs, forces, structures, movement.
- `html`: when moving a slider or pressing a button makes the idea click. HTML, CSS and JavaScript in one piece.
- `mermaid`: only flowcharts, cycles and sequences with short labels.

## Rules

Saving fails if one of these is broken, and the error says which.

- Self-contained: no images, links, fonts, libraries or requests.
- SVG: `viewBox="0 0 480 300"`, no width or height. Text at least 16. Keep all text inside the viewBox: a character is about 9 wide at size 16, so one line holds about 45. No scripts. Well-formed XML: close every tag, write `&lt;` and `&amp;`, and use characters such as × instead of `&times;`.
- HTML: widths in %, no `vh`, no `position:fixed`. Buttons at least 40px high. Total height under 360px on a phone.
- Mermaid: `flowchart TD`, never left to right. No colours or styles. Put labels in quotes: `A["Heat (energy)"]`. An animated arrow is `A e1@--> B`, then `e1@{ animate: true }` on its own line.
- Colours, so it works in light and dark mode: `var(--ink)` for text and outlines, `var(--muted)`, `var(--line)`, `var(--soft)` for filled areas, `var(--surface)` for the background, and `var(--primary)`, `var(--accent)`, `var(--good)`, `var(--bad)` to highlight. In SVG write `style="fill:var(--primary)"`, and give every shape and text a fill, because the default is black. Another colour is fine only when it carries meaning, such as litmus red.
- Maths as plain characters (x², √, Ω, θ), not LaTeX.
- 1,500 to 5,000 characters is usually enough. Don't let labels overlap each other or the drawing.

## Example: `svg`, explanation

"A ball is dropped while another is thrown sideways from the same height. Which lands first?" Answer: both together.

```svg
<svg viewBox="0 0 480 300" xmlns="http://www.w3.org/2000/svg">
  <style>
    .l{stroke:var(--line);stroke-width:2;stroke-dasharray:5 5}
    .g{fill:none;stroke-width:2}
    .t{fill:var(--ink);font-size:16px}
    .s{opacity:0;animation:show .4s forwards}
    @keyframes show{to{opacity:1}}
  </style>
  <text x="90" y="30" text-anchor="middle" class="t">Dropped</text>
  <text x="230" y="30" text-anchor="middle" class="t">Thrown sideways</text>
  <line x1="30" y1="244" x2="450" y2="244" style="stroke:var(--ink);stroke-width:3"/>
  <g class="s" style="animation-delay:.9s">
    <line x1="90" y1="79" x2="247" y2="79" class="l"/>
    <circle cx="90" cy="79" r="12" class="g" style="stroke:var(--primary)"/>
    <circle cx="247" cy="79" r="12" class="g" style="stroke:var(--accent)"/>
  </g>
  <g class="s" style="animation-delay:1.9s">
    <line x1="90" y1="136" x2="323" y2="136" class="l"/>
    <circle cx="90" cy="136" r="12" class="g" style="stroke:var(--primary)"/>
    <circle cx="323" cy="136" r="12" class="g" style="stroke:var(--accent)"/>
    <text x="345" y="112" class="t">same height at</text>
    <text x="345" y="132" class="t">every moment</text>
  </g>
  <circle cx="90" cy="60" r="12" style="fill:var(--primary)">
    <animate attributeName="cy" from="60" to="230" dur="3s" calcMode="spline" keyTimes="0;1" keySplines=".33 0 .67 .33" fill="freeze"/>
  </circle>
  <circle cx="170" cy="60" r="12" style="fill:var(--accent)">
    <animate attributeName="cy" from="60" to="230" dur="3s" calcMode="spline" keyTimes="0;1" keySplines=".33 0 .67 .33" fill="freeze"/>
    <animate attributeName="cx" from="170" to="400" dur="3s" fill="freeze"/>
  </circle>
  <text x="240" y="280" text-anchor="middle" class="s" style="fill:var(--good);font-size:18px;font-weight:bold;animation-delay:3s">Gravity pulls both down equally: they land together</text>
</svg>
```

## Example: `html`, explanation

"A block of density 0.6 g/cm³ is placed in water. What happens?" Answer: it floats with 60% under water.

```html
<div id="v">
  <style>
    #v svg{display:block;width:100%}
    #v label{display:block;font-size:16px}
    #v input{width:100%;height:40px;margin:0;accent-color:var(--primary)}
    #v p{margin:0;padding:8px;border-radius:8px;background:var(--soft);font-size:16px}
  </style>
  <svg viewBox="0 0 480 190">
    <rect x="40" y="70" width="400" height="115" style="fill:var(--primary);opacity:.25"/>
    <line x1="40" y1="70" x2="440" y2="70" style="stroke:var(--primary);stroke-width:3"/>
    <text x="50" y="60" style="fill:var(--ink);font-size:16px">Water: 1.0 g/cm³</text>
    <rect id="b" x="210" width="70" height="70" rx="4" style="fill:var(--accent);transition:y .5s"/>
  </svg>
  <label>Density of the block: <b id="d"></b> g/cm³
    <input id="r" type="range" min="0.1" max="1.5" step="0.1" value="0.6"></label>
  <p id="o"></p>
</div>
<script>
  const $ = id => document.getElementById(id);
  function draw() {
    const d = +$("r").value, floats = d <= 1;
    $("b").setAttribute("y", floats ? 70 - 70 * (1 - d) : 115);
    $("d").textContent = d.toFixed(1);
    $("o").textContent = d < 1 ? "Less dense than water: floats, " + Math.round(d * 100) + "% under the surface."
      : floats ? "Same density as water: floats fully under the surface." : "Denser than water: it sinks.";
  }
  $("r").oninput = draw;
  draw();
</script>
```

## Example: `mermaid`, explanation

```mermaid
flowchart TD
  A["Sun heats the sea"] e1@--> B["Water evaporates"]
  B e2@--> C["Vapour cools into clouds"]
  C e3@--> D["Rain falls"]
  D e4@--> A
  e1@{ animate: true }
  e2@{ animate: true }
  e3@{ animate: true }
  e4@{ animate: true }
```
