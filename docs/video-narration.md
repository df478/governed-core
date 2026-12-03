# Narration (about 3 min)

**0:00**

Every company wants an AI assistant that answers from its own documents. Almost none can ship one. Here's why, and here's a template that fixes it once, for any app.

**0:15**

Gartner found at least half of generative AI projects were dropped after the pilot. And of companies whose AI was breached, IBM found ninety-seven percent lacked proper access controls.

A plain chatbot leaks files people shouldn't see. It answers risky questions with nobody checking. It can burn the AI budget. And afterwards, nobody can prove what happened.

**0:45**

Governed Core is a small Python core. Every request takes the same path: safety checks, budget, a search that only sees what your role may read, a model chosen by risk, cited sources, a person when it's risky, and a tamper-proof log. An app is just a folder of config, prompts and documents. To prove it, I built two very different apps on it.

**1:05**

Ana works at a bank. She asks a policy question. The answer quotes the exact policy and version.

Every answer can show its path, read from the real audit record: checks passed, one document found, a cheap model for a low-risk question, logged.

Bruno in finance asks about anti-money-laundering thresholds. That file exists, but his role can't read it. He gets "no evidence", exactly like a question nobody can answer. He never learns the file is there.

A regulatory question never goes straight out. It waits for Diego, a compliance officer, who sees who asked, the risk and the deadline. He approves, and only then does Ana get the answer.

**1:55**

Same core, a different product. An IT help chat. My VPN keeps dropping: numbered steps from the procedures. It still fails: it remembers the conversation and drafts a ticket with the steps I already tried. I check it, and open it.

Now Ana asks for admin access to production. The AI can't do that alone. Lucia, a support lead, sees the exact command that will run. She approves, and it runs once, as her, for thirty days. Nobody can approve their own request.

And an attack is stopped before any model runs.

**2:35**

A third app is one command, with its own page, rules and tests that already pass. I built all of this with Kiro: six specs where every task ends in passing tests, eleven hooks, including one that blocks the agent from writing app words into the core, three custom agents, and an MCP server so Kiro itself asks the apps under the same rules. Property tests caught five real bugs, like a single shared word turning into a false answer.

**2:55**

Zero leaks, every risky case held for a person, every claim cited. Governed Core: rules, limits and a paper trail for any AI app.

---

Sources for the numbers (for the description, not to read aloud):

- Gartner, [Why Half of GenAI Projects Fail](https://www.gartner.com/en/articles/genai-project-failure): at least 50% abandoned after proof of concept, citing poor data quality, inadequate risk controls, escalating costs or unclear value.
- IBM, [Cost of a Data Breach Report 2025](https://newsroom.ibm.com/2025-07-30-ibm-report-13-of-organizations-reported-breaches-of-ai-models-or-applications,-97-of-which-reported-lacking-proper-ai-access-controls): 13% of organizations reported breaches of AI models or apps; 97% of those lacked proper AI access controls.
