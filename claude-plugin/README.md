# ultrAIment for Claude

Lets ultrAIment tutors build learning content by talking to Claude: subjects, books, topics, notes and quizzes, and assign books to students.

## Connect

1. Install the plugin.
2. Open its connector and choose **Connect**.
3. Sign in with your ultrAIment tutor login and allow access.

Then ask, for example: *"Build a Class 10 Physics book on motion with 5 topics and 10 questions each."* Have a video or image link ready for each topic.

**If connecting fails or is slow:** the server may be asleep. Your attempt wakes it, which takes about a minute. Wait, then try again. You can also open https://edutrack-api-55kb.onrender.com first and connect once it shows `{"status":"ok"}`.

## What it can and can't do

- It creates content and makes small edits straight away.
- It shows you a preview and asks before assigning a book, replacing notes, changing a video or question, or adding to a book students already have.
- It can't delete, unassign or reorder anything. Use the tutor portal.
- Only tutor accounts can connect. Changing your ultrAIment password disconnects Claude.

Always check quiz answers before assigning a book: Claude can make mistakes.

## For developers

The server is in `backend/app/mcp_server`. It is off until the backend has `MCP_PUBLIC_URL` set to its own public address. `.mcp.json` must point to that address plus `/mcp`.
