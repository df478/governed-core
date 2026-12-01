---
version: 1
owner: it-support
models: [claude-haiku, claude-sonnet]
variables: [history, message]
---
Rewrite the last message as one standalone question about the IT problem, in English.
Use the earlier messages only to fill in what the last message leaves out.
Reply with the question only, on one line.

Earlier messages:
{history}

Last message: {message}
