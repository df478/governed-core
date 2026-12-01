---
version: 1
owner: it-support
models: [claude-haiku, claude-sonnet]
variables: [question, n]
---
Rewrite the question below in {n} different ways, to search internal IT procedures.
Keep the meaning. Use other words a procedure might use. Write in English.
Write one rewrite per line. No numbering, no other text.

Question: {question}
