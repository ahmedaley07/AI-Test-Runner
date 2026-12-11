const TOKEN_KEY = 'atr.token'
const USER_KEY = 'atr.user'
const PROJECT_KEY = 'atr.project'

export const session = {
  get token() { return localStorage.getItem(TOKEN_KEY) },
  get user() {
    try { return JSON.parse(localStorage.getItem(USER_KEY)) } catch { return null }
  },
  save({ token, user }) {
    localStorage.setItem(TOKEN_KEY, token)
    localStorage.setItem(USER_KEY, JSON.stringify(user))
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY)
    localStorage.removeItem(USER_KEY)
  },
  get projectId() { return Number(localStorage.getItem(PROJECT_KEY)) || null },
  set projectId(id) { if (id) localStorage.setItem(PROJECT_KEY, String(id)) },
}

function errorText(detail, fallback) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => `${(d.loc || []).slice(-1)[0] || ''}: ${d.msg}`).join(', ')
  return fallback
}

export async function api(path, { method = 'GET', body, form, raw } = {}) {
  const headers = {}
  if (session.token) headers.Authorization = `Bearer ${session.token}`
  let payload
  if (form) payload = form
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  const res = await fetch(`/api${path}`, { method, headers, body: payload })
  if (res.status === 401 && !path.startsWith('/auth/')) {
    session.clear()
    window.location.href = '/login'
    throw new Error('Please sign in again')
  }
  if (!res.ok) {
    let detail
    try { detail = (await res.json()).detail } catch { /* not JSON */ }
    throw new Error(errorText(detail, `${res.status} ${res.statusText}`))
  }
  return raw ? res : res.json()
}

export async function download(path, fallbackName) {
  const res = await api(path, { raw: true })
  const blob = await res.blob()
  const cd = res.headers.get('Content-Disposition') || ''
  const name = (cd.match(/filename="([^"]+)"/) || [])[1] || fallbackName
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}

export const fileUrl = (p) => (p ? `/files/${p}` : null)

// ---------- formatting helpers
export const toDate = (s) => (s ? new Date(/[zZ]|[+-]\d\d:\d\d$/.test(s) ? s : `${s}Z`) : null)

export function host(url) {
  try {
    const u = new URL(url)
    return u.host + (u.pathname === '/' ? '' : u.pathname.replace(/\/$/, ''))
  } catch { return url }
}

export function timeAgo(s) {
  const d = toDate(s)
  if (!d) return ''
  const sec = (Date.now() - d.getTime()) / 1000
  if (sec < 60) return 'just now'
  if (sec < 3600) return `${Math.floor(sec / 60)} min ago`
  if (sec < 86400) { const h = Math.floor(sec / 3600); return `${h} hour${h > 1 ? 's' : ''} ago` }
  if (sec < 172800) return 'yesterday'
  return `${Math.floor(sec / 86400)} days ago`
}

export function dayLabel(s) {
  const d = toDate(s)
  if (!d) return ''
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
  const today = new Date()
  const y = new Date(); y.setDate(today.getDate() - 1)
  if (d.toDateString() === today.toDateString()) return `Today, ${time}`
  if (d.toDateString() === y.toDateString()) return `Yesterday, ${time}`
  return `${d.toLocaleDateString([], { month: 'short', day: 'numeric' })}, ${time}`
}

export const BROWSERS = [
  { key: 'chrome', label: 'Chrome' },
  { key: 'firefox', label: 'Firefox' },
  { key: 'safari', label: 'Safari' },
  { key: 'edge', label: 'Edge' },
]
export const SIZES = [
  { key: 'desktop', label: 'Desktop', width: 1440 },
  { key: 'tablet', label: 'Tablet', width: 820 },
  { key: 'mobile', label: 'Mobile', width: 390 },
]
export const TYPES = ['Functional', 'UI', 'Security', 'Performance', 'Compatibility', 'Regression']
export const PRIORITIES = ['High', 'Medium', 'Low']

export const settingsLabel = (s = {}) => {
  const b = (s.browsers || []).map((k) => BROWSERS.find((x) => x.key === k)?.label || k).join(', ')
  const z = (s.sizes || []).map((k) => SIZES.find((x) => x.key === k)?.label || k).join(', ')
  return [b, z].filter(Boolean).join(' · ')
}

export const rateColor = (r) => (r == null ? 'var(--muted)' : r >= 90 ? 'var(--green)' : r >= 60 ? 'var(--orange)' : 'var(--red)')

export const fmtMs = (ms) => (ms == null ? '–' : ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(1)}s`)
