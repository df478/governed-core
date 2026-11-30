---
version: 1
owner: example-team
models: [fake-small, fake-large]
variables: [question, context]
---
Answer only from the sources below. Cite them as [S1], [S2]. If they do not answer, say so.

{context}

Question: {question}
