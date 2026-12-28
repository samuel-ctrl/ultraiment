---
name: write-quiz
description: Write, illustrate or correct multiple-choice quiz questions for an ultrAIment topic. Use when a tutor asks for a quiz, MCQs or practice questions, or wants to check or fix existing ones.
---

# Write a quiz for an ultrAIment topic

Every question gets a real drawing, whether or not the tutor asks for it. Students remember the picture.

## 1. Prepare

Find the topic with `list_subjects`, `list_books` and `get_book`. If several could be meant, ask which. Read `get_notes` and `list_questions`, so the quiz matches what was taught and repeats nothing. Read `visual_guide` once.

If the tutor gives no number, write 10. If they give their own questions, keep their wording and check each answer: when one is wrong or two options are right, show the problem and your correction, and ask before saving that question.

## 2. Write

- Exactly four different options, one correct.
- Test understanding, not just recall. Go from easier to harder.
- Wrong options should be mistakes students really make. Avoid "all of the above".
- Keep options similar in length, and spread the correct answers across A, B, C and D.
- Explain why the answer is right, in a sentence or two.
- Plain wording. No decorative emojis unless the tutor asks, and never a picture made of emojis or characters: draw it instead.
- Maths can use LaTeX between dollar signs, such as `$x^2$`. Don't use `$` for money.
- 60 seconds by default, up to 300 for calculations.

**Solve every question again from scratch** and check that the correct option matches. Fix or drop any that don't.

## 3. Draw and save

Follow the **draw-visuals** skill. Send 3 to 5 questions with their visuals in each `add_questions` call, and continue until all are saved.

If students already have the book, `add_questions` asks for confirmation. Send all the questions there without visuals, get the tutor's yes, then draw them with `set_visuals`.

## 4. Check and hand over

Call `list_questions`. Each question must list `explanation` in `visuals`. Then give the tutor the `review_url`, and point out any answer you are less sure of.

## Fixing saved questions

Use `change_question`, or `update_explanation` for the explanation alone. If the drawing no longer matches, redraw it with `set_visuals`. Scores of students who already took the quiz don't change.

If a tool answers `confirmation_required`, show the preview and wait for the tutor's yes before sending the code. Deleting questions or drawings is only possible in the tutor portal.
