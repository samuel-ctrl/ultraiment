---
name: build-book
description: Build or extend a study book in ultrAIment with topics, notes and quizzes, then assign it to students. Use when a tutor asks to create learning content, a book, chapters, topics or notes for a class or subject.
---

# Build a book in ultrAIment

Content is organised as Subject > Book > Topic. A topic has a video or image link, optional notes and an optional quiz.

## 1. Agree the plan

Find out the subject, class standard, topics, and how many questions per topic. Use what the tutor already said and ask only for what is missing. If they share a syllabus or chapter, work from it.

**Every topic needs a video or image link from the tutor.** Ask for all of them at once. Never invent or guess a link. One long video can serve several topics: ask for the start and end time of each part.

Call `list_subjects` and `list_books` to reuse what exists. Then show the plan as a short table (topic, link, notes, number of questions) and wait for approval.

## 2. Create it

1. `create_subject`, only if it doesn't exist
2. `create_book`
3. `create_topics`, all in one call, in teaching order
4. For each topic: `create_notes`, then `add_questions` (follow the write-quiz skill)

Use a new `request_id` for every create. After an error or timeout, retry with the same `request_id` and the same values.

Notes: pitch them at the class level. Start with the main idea, then short sections with headings and lists, a worked example, and key points to remember. Use no tables or LaTeX, because notes can't show them; write x², √2, H₂O.

## 3. Review and assign

Call `get_book` and tell the tutor what was made and anything missing. Ask them to check the quiz answers before students see them.

Assign only when the tutor asks. Use `list_students` to find the right students, then `assign_book`.

## If the server doesn't answer

It sleeps when nobody has used it for a while, and a request wakes it in about a minute. If a tool times out or fails to connect, tell the tutor it is waking up, wait a minute and retry with the same `request_id`.

## Confirmations

When a tool answers `confirmation_required`, nothing has changed. Show the preview in plain words and wait for a clear yes to that change. An earlier general "go ahead" is not enough. Then call again with the same values and the code.

Deleting, unassigning and reordering are only possible in the tutor portal.
