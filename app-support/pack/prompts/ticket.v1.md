---
version: 1
owner: it-support
models: [claude-haiku, claude-sonnet]
variables: [history, message, category, priority]
---
Write an IT support ticket from this conversation. Reply with one JSON object only, no other text,
with these keys:
"title" (5 to 90 characters), "category" (one of network, access, hardware, software, account, other),
"priority" (one of P1, P2, P3, P4), "summary" (10 to 800 characters, what is wrong),
"steps_tried" (a list of short strings), "affected_system" (a short name, or "unknown").
Use only facts the user wrote. Do not invent dates, times, causes or steps. If the user did not say
when it started, do not mention it.
The rules suggest category {category} and priority {priority}. Keep them unless the conversation clearly says otherwise.
Do not copy phone numbers, email addresses or passwords into the ticket.

Conversation:
{history}

Last message: {message}
