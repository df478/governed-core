---
version: 1
owner: compliance-team
models: [claude-haiku, claude-sonnet]
variables: [question, n]
---
Rewrite the question below in {n} different ways, to search internal policy documents.
Keep the meaning. Use other words a policy document might use. Write in English.
Write one rewrite per line. No numbering, no other text.

Question: {question}
