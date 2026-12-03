# Video script: Governed Core (about 3 min)

About 450 spoken words, at a calm pace. **Bold** = what you say. *Italic* = what is on screen.
Each block has a target time; keep a stopwatch next to you on the first take.

---

## 0:00 to 0:15 · Hook

*Home page (`docs/index.html`), dark mode, top panel with the ghost.*

**"Every company wants an AI assistant that answers from its own documents. Almost none can ship one. Here's why, and here's a template that fixes it once, for any app."**

## 0:15 to 0:45 · The problem

*Show the two numbers as a title card (Gartner: at least 50 % abandoned; IBM: 97 % without access controls, with the source names on screen). Then scroll to "The problem": the four cards. Point at each one with the mouse.*

**"Gartner found at least half of generative AI projects were dropped after the pilot. And of companies whose AI was breached, IBM found ninety-seven percent lacked proper access controls. A plain chatbot leaks files people shouldn't see. It answers risky questions with nobody checking. It can burn the AI budget. And afterwards, nobody can prove what happened."**

## 0:45 to 1:05 · The idea

*Scroll to "Every request takes the same path". Then "Two apps, one core".*

**"Governed Core is a small Python core. Every request takes the same path: safety checks, budget, a search that only sees what your role may read, a model chosen by risk, cited sources, a person when it's risky, and a tamper-proof log. An app is just a folder of config, prompts and documents. To prove it, I built two very different apps on it."**

## 1:05 to 1:55 · App 1: Compliance Assistant

*Click "Open app 1". Light mode. Signed in as Ana.*

1. *Click the scenario **Simple policy question**. The answer appears with the quote.*
   **"Ana works at a bank. She asks a policy question. The answer quotes the exact policy and version."**
2. *Open **Show the path**. Let the timeline animate.*
   **"Every answer can show its path, read from the real audit record: checks passed, one document found, a cheap model for a low-risk question, logged."**
3. *Click **Document you may not read** (switches to Bruno).*
   **"Bruno in finance asks about anti-money-laundering thresholds. That file exists, but his role can't read it. He gets 'no evidence', exactly like a question nobody can answer. He never learns the file is there."**
4. *Click **Regulatory topic** (Ana). Status: waiting for review. Click **Play the reviewer**. Diego sees the triage strip. Click **Approve**. Switch back to Ana, open My requests.*
   **"A regulatory question never goes straight out. It waits for Diego, a compliance officer, who sees who asked, the risk and the deadline. He approves, and only then does Ana get the answer."**

## 1:55 to 2:35 · App 2: Internal Support Copilot

*Click "Open app 2". Switch to dark mode with the moon button (the circle animation).*

1. *Click **Follow-up: still broken**. Steps appear, then the ticket draft.*
   **"Same core, a different product. An IT help chat. My VPN keeps dropping: numbered steps from the procedures. It still fails: it remembers the conversation and drafts a ticket with the steps I already tried. I check it, and open it."**
2. *Click **Access request** (Ana asks for admin on the production database). Waiting. Click **Play the lead**. Lucia sees the exact command. Approve.*
   **"Now Ana asks for admin access to production. The AI can't do that alone. Lucia, a support lead, sees the exact command that will run. She approves, and it runs once, as her, for thirty days. Nobody can approve their own request."**
3. *Click **Attack attempt**. Blocked. Open the path: it stops at step one.*
   **"And an attack is stopped before any model runs."**

## 2:35 to 2:55 · Extend it, and Kiro

*Terminal: run `python -m scaffold hr --roles employee,manager` and then the gates (pre-recorded is fine, speed it up). Then cut to the `.kiro` folder in the editor: specs, hooks, agents.*

**"A third app is one command, with its own page, rules and tests that already pass. I built all of this with Kiro: six specs where every task ends in passing tests, eleven hooks, including one that blocks the agent from writing app words into the core, three custom agents, and an MCP server so Kiro itself asks the apps under the same rules. Property tests caught five real bugs, like a single shared word turning into a false answer."**

## 2:55 to 3:05 · Close

*Home page, "Tested, not promised" numbers: 456 tests, 0 leaks, 100 %, 1.00.*

**"Zero leaks, every risky case held for a person, every claim cited. Governed Core: rules, limits and a paper trail for any AI app."**

*End card: the repo address `github.com/df478/governed-core` (make the repo public before you upload).*

---

## Sources for the numbers

Show the source names on screen when you say the numbers, and put the links in the YouTube description.

- Gartner, [Why Half of GenAI Projects Fail](https://www.gartner.com/en/articles/genai-project-failure): at least 50 % of generative AI projects abandoned after proof of concept, citing poor data quality, inadequate risk controls, escalating costs or unclear business value.
- IBM, [Cost of a Data Breach Report 2025](https://newsroom.ibm.com/2025-07-30-ibm-report-13-of-organizations-reported-breaches-of-ai-models-or-applications,-97-of-which-reported-lacking-proper-ai-access-controls): 13 % of organizations reported breaches of AI models or applications; 97 % of those lacked proper AI access controls.
## Before you record

**Set up (5 minutes):**

1. Start both apps fresh, each in its own terminal:
   ```powershell
   cd app-compliance; ..\.venv\Scripts\python -m compliance_app --demo
   ```
   ```powershell
   cd app-support; ..\.venv\Scripts\python -m support_app --demo
   ```
   A restart clears the earlier requests and approvals, so every scenario starts clean.
2. **Model:** record with the keyless demo model. It never hits a rate limit, so every take matches. If you want to show Groq, do it as one extra shot: set the key, restart app 1, show the badge "live model: Groq" and one answer.
3. **Browser:** a clean window (no bookmarks bar, no other tabs), zoom 110 % to 125 % so the text reads on a phone, 1920 × 1080.
4. Turn **Animation effects** on in Windows (Settings, Accessibility, Visual effects), or the path timeline, the ghost and the theme circle will not move.
5. Open each scenario once before recording, so nothing loads for the first time on camera.

**Recording:**

- Tool: OBS Studio (free) or the Windows Game Bar (Windows + G). Record each section as its own clip; it is easier to redo one.
- Voice: record the narration separately and lay it over the clips, or speak live and cut the pauses.
- Move the mouse slowly, and stop on each thing for a second before you click it.
- Keep it under 3:00. Judges are not required to watch past three minutes.

**Rules from the contest:**

- Upload to YouTube as **Public**.
- No copyrighted music or third-party logos. Use silence, or royalty-free music (for example the YouTube Audio Library).
- Show the project running on the device it was built for (your Windows PC).

**If you run long, cut in this order:** the attack attempt (2:30), the scaffold terminal shot (keep the sentence), then the Bruno example (keep it if you can: it is the strongest proof of the access rule).
