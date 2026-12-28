---
name: build-book
description: Build or extend a study book in ultrAIment with topics, videos, notes and illustrated quizzes, then assign it to students. Use when a tutor asks to create learning content, a book, chapters, topics or notes for a class or subject, even if the request is short or unclear.
---

# Build a book in ultrAIment

Content is Subject > Book > Topic. A topic has a video or image link, notes, and a quiz with drawings.

## 1. Understand the request

Tutors are busy: requests are often one line, and sometimes wrong. Work out as much as you can yourself. Call `list_subjects` and `list_books` first, because the class or subject is often clear from what exists.

**You need these from the tutor.** Ask only for what is missing:

| Needed | If missing |
|---|---|
| Class standard | Ask, suggesting the likeliest one from `list_subjects` |
| What to teach | Ask, suggesting topics that fit the class |
| A video or image link for each topic | Ask for all of them at once. Never invent or search for one and present it as theirs |

**Choose these yourself** and say what you chose: titles, order, description, icon, notes, 10 questions per topic, difficulty from easy to hard, time limits, and drawings on every question.

**Check what they gave you:**

- Run `check_videos` on the links. If a title doesn't match its topic, subject or class, or the video doesn't exist, say what the title is and ask.
- If one video covers several topics, ask for the start and end time of each part. Never give two topics the same whole video.
- If a fact, formula or answer is wrong, say so with the correct version and ask before using it. Never save something you know is wrong.
- If a topic doesn't belong to the class or subject, or two instructions contradict each other, point it out and suggest the fix.
- If the book or topic already exists, ask whether to add to it.

**Ask once.** Put everything in one short, numbered message, each with your suggested answer, so the tutor can reply "yes to all, links are ...". While you wait for an answer that blocks part of the work, don't create anything. When nothing is missing or doubtful, don't ask for approval: students can't see a book until it is assigned, so go ahead.

## 2. Create it

1. `create_subject`, only if it doesn't exist
2. `create_book`
3. `create_topics`, all in one call, in teaching order
4. For each topic: `create_notes`, then the quiz with its drawings, following the **write-quiz** skill

Finish every topic, including all its questions and drawings, without stopping to ask whether to continue. Use a new `request_id` for every create. After an error or timeout, retry with the same `request_id` and the same values.

Notes: pitch them at the class level. Start with the main idea, then short sections with headings and lists, a worked example, and key points to remember. No tables, LaTeX, decorative emojis or pictures made of characters, because notes can't show them well; write x², √2, H₂O.

## 3. Check and hand over

Call `get_book`. Every topic must have notes, the planned number of questions, and `questions_without_explanation_visual` at 0. Fix what isn't.

Then tell the tutor briefly what was made, what you chose for them, any answer you are less sure of, and the `review_url` of each topic, where they can see the questions and drawings as students will.

Assign only when the tutor asks. Use `list_students` to find the right students, then `assign_book`.

## If the server doesn't answer

It sleeps when nobody has used it for a while, and a request wakes it in about a minute. If a tool times out or fails to connect, tell the tutor it is waking up, wait a minute and retry with the same `request_id`.

## Confirmations

When a tool answers `confirmation_required`, nothing has changed. Show the preview in plain words and wait for a clear yes to that change. An earlier general "go ahead" is not enough. Then call again with the same values and the code.

Deleting, unassigning and reordering are only possible in the tutor portal.
