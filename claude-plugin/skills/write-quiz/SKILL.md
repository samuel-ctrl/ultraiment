---
name: write-quiz
description: Write or fix multiple-choice quiz questions for an ultrAIment topic. Use when a tutor asks for a quiz, MCQs or practice questions, or wants to check or correct existing ones.
---

# Write a quiz for an ultrAIment topic

1. Find the topic with `list_subjects`, `list_books` and `get_book`. Read `get_notes` and `list_questions`, so the quiz matches what was taught and repeats nothing.
2. Write the questions. Each has exactly four different options and one correct answer.
   - Test understanding, not just recall. Go from easier to harder.
   - Wrong options should be mistakes students really make. Avoid "all of the above".
   - Keep options similar in length, and spread the correct answers across A, B, C and D.
   - Explain why the answer is right, in a sentence or two.
   - Maths can use LaTeX between dollar signs, such as `$x^2$`. Don't use `$` for money.
   - Allow 60 seconds by default, and up to 300 for calculations.
3. **Solve every question again from scratch** before saving, and check that the correct option matches. Fix or drop any that don't.
4. Save with `add_questions`, then ask the tutor to check the answers. Point out any you are less sure of.

To correct a saved question use `change_question`. For the explanation alone use `update_explanation`. Scores of students who already took the quiz don't change.

If a tool answers `confirmation_required`, show the preview and wait for the tutor's yes before sending the code. Deleting questions is only possible in the tutor portal.
