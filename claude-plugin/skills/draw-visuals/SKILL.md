---
name: draw-visuals
description: Draw the visuals (animated SVG, interactive HTML, diagrams) of ultrAIment quiz questions, options and explanations, for new or existing questions. Use whenever writing a quiz, and when a tutor asks for visuals, drawings, animations, diagrams or pictures, or says a quiz has only text or emojis.
---

# Draw visuals for ultrAIment questions

Call `visual_guide` first. It holds the rules, colours and worked examples, and saving fails if a rule is broken.

## For each question

1. **Find the one picture that makes the answer obvious.** Ask what a good teacher would sketch on the board. Not a decoration, an icon, or a box repeating the text.
2. **Choose the slots.**
   - `explanation_visual`: always. Shows why the answer is right.
   - `question_visual`: when there is a situation, object, graph or structure to picture. Must not give the answer away: no highlighted answer, no result, no label that names it.
   - `option_visuals`: only when the options are themselves pictures. All four, same style.
3. **Choose the type.** `svg` for most. `html` when changing a value teaches it; aim for one or two in a quiz where that fits. `mermaid` for cycles and flows.
4. **Lay it out before writing code.** Place the drawing first, then labels in empty space beside it. Work out coordinates, so nothing overlaps or leaves the 480 × 300 area.
5. **Check it as a strict teacher.** Do arrows, sizes, numbers and labels agree with the question and the answer? Is the end of the animation complete? Would it still make sense without the text?

## Existing questions

1. `list_questions` shows which slots each question has. Use `get_visuals` before changing a drawing.
2. Save with `set_visuals`, 3 to 5 questions per call, until every question has its explanation visual.
3. If the question text or options contain emojis or pictures made of characters, offer to clean them up with `change_question`. It needs the tutor's yes for each question.

If the tutor asks for "visuals" without saying which topic, find the topics with `questions_without_explanation_visual` above 0 in `get_book`, and suggest those.

Finish by giving the tutor the `review_url` to see the drawings as students will. If they dislike one, ask what should be different, and redraw it.
