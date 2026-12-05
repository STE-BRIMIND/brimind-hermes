// BRIMIND edition — desktop UI (no build step; loaded by the Hermes desktop app).
//  · status bar: "BRIMIND x.y" + update notice ("BRIMIND x.y disponible → mettre à jour")
//  · composer card: "BRIMIND is busy" while a BRIMIND turn hits 429 / runs long
//  · session rows: an "Agent" badge on delegated sub-sessions (stock builds keep them hidden or flat)
import { host, useQuery, useValue, COMPOSER_AREAS, SESSION_ROW_AREAS } from '@hermes/plugin-sdk'
import { useEffect, useState } from 'react'
import { jsx, jsxs } from 'react/jsx-runtime'

const GOLD = '#d4af37'

function Version({ ctx }) {
  const q = useQuery({ queryKey: ['brimind-edition-status'], queryFn: () => ctx.rest('/status'), refetchInterval: 6 * 3600 * 1000, staleTime: 3600 * 1000, retry: 0 })
  const d = q.data || {}
  if (!d.installed) return null
  const title = d.notice || `BRIMIND edition ${d.installed} · router ${d.router_up ? 'up' : 'unreachable'} · ${d.skills ?? '?'} skills`
  return jsx('span', {
    title, style: { color: d.notice ? GOLD : 'var(--ui-text-secondary)', whiteSpace: 'nowrap', padding: '0 6px', cursor: d.notice ? 'pointer' : 'default' },
    onClick: () => d.notice && host.notify?.({ title: 'BRIMIND', message: d.notice + '  —  hermes brimind update' }),
    children: d.notice ? `BRIMIND ${d.latest} disponible → mettre à jour` : `BRIMIND ${d.installed}`,
  })
}

function Busy() {
  const busy = useValue(host.state.busy)
  const model = useValue(host.state.model)
  const [err, setErr] = useState('')
  const [since, setSince] = useState(0)
  useEffect(() => {
    const off = host.onEvent('*', (ev) => {
      const t = String(ev?.type || ''), p = ev?.payload || {}
      const msg = String(p.message || p.error || p.text || '')
      if (/429|rate.?limit|busy|occup/i.test(msg) && /brimind|429/i.test(msg + JSON.stringify(p).slice(0, 400))) setErr(msg.slice(0, 160))
      if (t === 'message.complete' || t === 'message.done') setErr('')
    })
    return off
  }, [])
  useEffect(() => { setSince(busy ? Date.now() : 0); if (!busy) setErr('') }, [busy])
  const [, tick] = useState(0)
  useEffect(() => { if (!busy) return; const id = setInterval(() => tick((x) => x + 1), 1000); return () => clearInterval(id) }, [busy])
  const isBrimind = /brimind|codex:|claude:|^(fast|medium|smart|vision|auto)(\+search)?$/i.test(String(model?.provider || model?.id || model || ''))
  const slow = busy && since && Date.now() - since > 45000
  if (!err && !(slow && isBrimind)) return null
  return jsxs('div', {
    role: 'status',
    style: { margin: '4px 8px', padding: '8px 12px', borderRadius: 10, border: `1px solid ${GOLD}66`, background: '#d4af3712', fontSize: 12.5, display: 'flex', gap: 10, alignItems: 'center' },
    children: [
      jsx('span', { style: { color: GOLD, fontWeight: 600 }, children: 'BRIMIND is busy' }),
      jsx('span', { style: { opacity: 0.8 }, children: err ? `BRIMIND est occupé (429) — nouvel essai automatique. ${err}` : `Réponse en cours depuis ${Math.round((Date.now() - since) / 1000)} s — BRIMIND travaille (les longues tâches CLI peuvent prendre quelques minutes).` }),
    ],
  })
}

function AgentBadge({ sessionId, ctx }) {
  const q = useQuery({ queryKey: ['brimind-kind', sessionId], queryFn: () => ctx.rest('/kind?session_id=' + encodeURIComponent(sessionId)), staleTime: 600000, retry: 0 })
  if (!q.data?.subagent) return null
  return jsx('span', { title: 'Sub-agent (delegate_task) of ' + (q.data.parent || 'the main chat'), style: { fontSize: 10, padding: '0 5px', borderRadius: 6, border: `1px solid ${GOLD}88`, color: GOLD, marginLeft: 4 }, children: 'Agent' })
}

export default {
  id: 'brimind-edition',
  name: 'BRIMIND edition',
  register(ctx) {
    ctx.register({ id: 'brimind-version', area: 'statusBar.right', order: 5, render: () => jsx(Version, { ctx }) })
    ctx.register({ id: 'brimind-busy', area: COMPOSER_AREAS.top, order: 1, render: () => jsx(Busy, {}) })
    if (SESSION_ROW_AREAS) ctx.register({ id: 'brimind-agent-badge', area: SESSION_ROW_AREAS.trailing, data: { render: ({ sessionId }) => jsx(AgentBadge, { sessionId, ctx }) } })
  },
}
