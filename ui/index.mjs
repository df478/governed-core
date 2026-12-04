// Governed Core: the app's page in the Kiro Crew dashboard.
// Loaded by the Kiro Crew app host; React and the icons come from the host, no build step.
// Server text is only ever passed as React children (text), never as markup.

const React = window.__kirocrew_modules.react
const Icons = window.__kirocrew_modules['lucide-react'] || {}
const { useState, useEffect, createElement: h } = React

const LIVE = {
  home: 'https://governed-home.onrender.com',
  compliance: 'https://governed-compliance.onrender.com',
  support: 'https://governed-support.onrender.com',
}
const REPO = 'https://github.com/df478/governed-core'

const TOOLS = [
  ['ask_compliance', 'Ask a bank policy question as a demo user'],
  ['ask_support', 'Send an IT support message; keeps a thread'],
  ['open_ticket', 'Open a ticket from a draft'],
  ['check_request', 'Status of an earlier request'],
  ['list_approvals', 'What waits for a reviewer'],
  ['decide', 'Approve, rewrite or reject a held item'],
  ['explain_request', 'The path one request took'],
  ['audit_verify', 'Check the audit hash chain'],
  ['list_users', 'Demo people and their roles'],
]

const PROMPTS = [
  'As Ana, how many hours do I have to report a suspected breach? Then explain the request.',
  'As Bruno, what are the AML transaction monitoring thresholds?',
  'As Ana in support: give me admin access on the production database. Then approve it as Lucia.',
  'As Pablo: my VPN keeps disconnecting. Then: it still fails. Open the ticket.',
]

const icon = (name, size = 16, cls = '') => (Icons[name] ? h(Icons[name], { size, className: cls }) : null)

function Status({ url }) {
  const [state, setState] = useState('checking')
  useEffect(() => {
    let alive = true
    const ctl = new AbortController()
    const t = setTimeout(() => ctl.abort(), 20000)
    fetch(url + '/health', { mode: 'no-cors', cache: 'no-store', signal: ctl.signal })
      .then(() => alive && setState('up'))
      .catch(() => alive && setState('waking'))
      .finally(() => clearTimeout(t))
    return () => { alive = false; ctl.abort() }
  }, [url])
  const label = { checking: 'checking…', up: 'online', waking: 'waking up (free plan, up to a minute)' }[state]
  const dot = { checking: 'bg-muted', up: 'bg-ok', waking: 'bg-warn' }[state]
  return h('span', { className: 'inline-flex items-center gap-1.5 text-[12px] text-muted' },
    h('span', { className: `inline-block w-2 h-2 rounded-full ${dot}` }), label)
}

function Card({ title, iconName, children, accent }) {
  return h('div', { className: `border border-border bg-card rounded-lg p-5 shadow-sm ${accent ? 'border-t-4' : ''}`, style: accent ? { borderTopColor: accent } : null },
    h('h3', { className: 'text-sm font-semibold tracking-tight text-text-strong mb-3 flex items-center gap-2' }, icon(iconName), title),
    children)
}

function LinkButton({ href, children, primary }) {
  return h('a', {
    href, target: '_blank', rel: 'noopener noreferrer',
    className: `inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-[13px] font-medium no-underline transition-all ${primary
      ? 'bg-accent text-white hover:opacity-90'
      : 'border border-border text-text hover:border-border-strong'}`,
  }, children, icon('ExternalLink', 13))
}

function CopyLine({ text }) {
  const [done, setDone] = useState(false)
  return h('div', { className: 'flex items-start gap-2 py-2 px-3 rounded-md bg-bg-elevated border border-border' },
    h('span', { className: 'text-sm text-text flex-1' }, text),
    h('button', {
      type: 'button',
      className: 'text-[12px] px-2 py-0.5 rounded border border-border text-muted hover:text-text cursor-pointer bg-transparent',
      onClick: () => navigator.clipboard?.writeText(text).then(() => { setDone(true); setTimeout(() => setDone(false), 1500) }),
    }, done ? 'Copied' : 'Copy'))
}

function GovernedCore() {
  return h('div', { className: 'px-6 pt-4 pb-10 max-w-5xl' },
    h('div', { className: 'pb-4' },
      h('div', { className: 'text-2xl font-bold tracking-tight text-text-strong flex items-center gap-2' }, icon('ShieldCheck', 22), 'Governed Core'),
      h('div', { className: 'text-muted text-sm mt-1 max-w-3xl' },
        'Rules, limits and a paper trail for any AI app. Two governed apps on one small core: answers only from documents your role may read, risky answers and actions wait for a person, a budget caps spend, and every request writes a hash-chained audit record.')),

    h('div', { className: 'grid gap-4 grid-cols-[repeat(auto-fit,minmax(260px,1fr))] mb-4' },
      h(Card, { title: 'Compliance Assistant', iconName: 'Scale', accent: '#0D6E5C' },
        h('p', { className: 'text-sm text-muted mb-3' }, 'Bank staff ask policy questions and get the exact quote. Regulatory questions wait for a compliance officer.'),
        h('div', { className: 'flex items-center gap-3 flex-wrap' }, h(LinkButton, { href: LIVE.compliance, primary: true }, 'Open live demo'), h(Status, { url: LIVE.compliance }))),
      h(Card, { title: 'Support Copilot', iconName: 'Headphones', accent: '#0B5CAD' },
        h('p', { className: 'text-sm text-muted mb-3' }, 'An IT help chat: steps from procedures, a ticket draft when they fail, access requests approved by a support lead.'),
        h('div', { className: 'flex items-center gap-3 flex-wrap' }, h(LinkButton, { href: LIVE.support, primary: true }, 'Open live demo'), h(Status, { url: LIVE.support }))),
      h(Card, { title: 'Project', iconName: 'BookOpen' },
        h('p', { className: 'text-sm text-muted mb-3' }, 'The home page, the code, the specs, hooks, steering and agents built with Kiro.'),
        h('div', { className: 'flex gap-2 flex-wrap' }, h(LinkButton, { href: LIVE.home }, 'Home page'), h(LinkButton, { href: REPO }, 'GitHub')))),

    h('div', { className: 'grid gap-4 grid-cols-[repeat(auto-fit,minmax(340px,1fr))]' },
      h(Card, { title: 'Try it in chat', iconName: 'MessageSquare' },
        h('p', { className: 'text-sm text-muted mb-3' }, 'Start a chat with the governed-assistant agent (it has only these tools, so it cannot answer from memory), then paste one of these:'),
        h('div', { className: 'space-y-2' }, ...PROMPTS.map((p) => h(CopyLine, { key: p, text: p })))),
      h(Card, { title: 'MCP tools', iconName: 'Wrench' },
        h('div', { className: 'space-y-1.5' }, ...TOOLS.map(([name, what]) =>
          h('div', { key: name, className: 'flex items-baseline gap-3 text-sm' },
            h('code', { className: 'text-[12px] px-1.5 py-0.5 rounded bg-bg-elevated border border-border text-text shrink-0' }, name),
            h('span', { className: 'text-muted' }, what)))),
        h('p', { className: 'text-[12px] text-muted mt-3' }, 'Each tool calls the app\u2019s own routes in process, so an agent gets exactly the rules a person on the page gets.'))),

    h('div', { className: 'mt-6 text-[12px] text-muted text-center' },
      'Demo. The bank, the people and all documents are invented. Runs with no API keys; a free Groq key switches on a real model.'))
}

export default GovernedCore
