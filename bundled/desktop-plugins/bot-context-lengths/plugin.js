/**
 * Bot Context Lengths — shows each Bot's context-window fill % next to its
 * name, in a dedicated pane (the core Bots roster has no per-row injection
 * point, so this ships as its own list rather than modifying the native one).
 *
 * $HERMES_HOME/desktop-plugins/bot-context-lengths/plugin.js
 */

import { host, useQuery, useValue, cn } from '@hermes/plugin-sdk'
import { jsx, jsxs } from 'react/jsx-runtime'

const ID = 'bot-context-lengths'
const REFRESH_MS = 15000

function colorFor(pct) {
  if (pct == null) return 'var(--ui-text-quaternary)'
  if (pct >= 85) return '#ef4444' // red
  if (pct >= 60) return '#eab308' // yellow
  return '#22c55e' // green
}

async function fetchRows() {
  let profiles = []
  try {
    const res = await host.request('profiles.list', { include_sessions: true })
    profiles = Array.isArray(res) ? res : res?.profiles || []
  } catch (e) {
    return { error: `profiles.list failed: ${e?.message || e}`, rows: [] }
  }

  let routes = []
  try {
    const result = await host.profileRoutes?.()
    if (Array.isArray(result)) routes = result
  } catch {
    // Older builds can still request a profile by name.
  }
  const routeFor = name => routes.find(r => r.profile === name) || name

  const rows = await Promise.all(
    profiles.map(async p => {
      const name = p.name || p.profile || p.id
      const sessionId = p.last_session?.id || p.last_session?.session_id
      if (!sessionId) {
        return { name, pct: null, used: null, max: null, note: 'no session' }
      }
      try {
        const route = routeFor(name)
        const params = { session_id: sessionId }
        let usage
        try {
          usage = await host.requestProfile(route, 'session.stats', params)
        } catch (error) {
          if (!/unknown method|method not found|unsupported rpc|-32601/i.test(String(error))) throw error
          usage = await host.requestProfile(route, 'session.usage', params)
        }
        const used = usage?.context_tokens ?? usage?.context_used ?? null
        const max = usage?.context_length ?? usage?.context_max ?? null
        const pct = usage?.context_percent ?? (used !== null && max > 0 ? 100 * used / max : null)
        return { name, pct, used, max }
      } catch (e) {
        const msg = String(e?.message || e).slice(0, 40)
        return { name, pct: null, used: null, max: null, note: msg }
      }
    })
  )

  rows.sort((a, b) => (b.pct ?? -1) - (a.pct ?? -1))
  return { error: null, rows }
}

function Row({ row }) {
  const pct = row.pct
  const label = pct == null ? (row.note || '—') : `${Math.round(pct)}%`
  return jsxs('div', {
    className: 'flex items-center gap-2 px-2 py-1.5 text-xs border-b border-(--ui-stroke-secondary)',
    children: [
      jsx('div', {
        className: 'flex-1 truncate text-(--ui-text-primary)',
        children: row.name
      }),
      row.used != null && row.max != null
        ? jsx('div', {
            className: 'text-(--ui-text-tertiary) tabular-nums',
            children: `${Math.round(row.used / 1000)}k/${Math.round(row.max / 1000)}k`
          })
        : null,
      jsx('div', {
        className: 'w-20 text-right font-medium tabular-nums whitespace-normal leading-tight',
        style: { color: colorFor(pct) },
        children: label
      })
    ]
  })
}

function Pane() {
  const gateway = useValue(host.state.gateway)
  const { data, isLoading, error } = useQuery({
    queryKey: ['bot-context-lengths', gateway],
    queryFn: fetchRows,
    refetchInterval: REFRESH_MS,
    refetchOnWindowFocus: true
  })

  return jsxs('div', {
    className: 'flex h-full flex-col overflow-hidden',
    children: [
      jsx('div', {
        className: 'px-2 py-1.5 text-[0.6875rem] font-medium uppercase tracking-wide text-(--ui-text-tertiary)',
        children: 'Context % per bot'
      }),
      jsx('div', {
        className: 'flex-1 overflow-y-auto',
        children: isLoading
          ? jsx('div', { className: 'p-2 text-xs text-(--ui-text-tertiary)', children: 'Loading…' })
          : data?.error
            ? jsx('div', { className: 'p-2 text-xs text-(--ui-text-tertiary)', children: data.error })
            : (data?.rows || []).map(row => jsx(Row, { row, key: row.name }))
      })
    ]
  })
}

export default {
  id: ID,
  name: 'Bot Context Lengths',
  register(ctx) {
    ctx.register({
      id: 'pane',
      area: 'panes',
      title: 'Context %',
      data: { placement: 'left', dock: { pane: 'sessions', pos: 'bottom' }, width: '260px', height: '240px' },
      render: () => jsx(Pane, {})
    })
  }
}
