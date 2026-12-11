import { useEffect } from 'react'
import { X } from './Icons.jsx'
import { rateColor } from '../api.js'

export function Ring({ value, size = 50, stroke = 5, label, color }) {
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  const v = value == null ? 0 : Math.max(0, Math.min(100, value))
  const col = color || rateColor(value)
  return (
    <div className="ring" style={{ width: size, height: size }}>
      <svg width={size} height={size}>
        <circle cx={size / 2} cy={size / 2} r={r} stroke="var(--track)" strokeWidth={stroke} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={col} strokeWidth={stroke} fill="none"
          strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)} strokeLinecap="round"
          transform={`rotate(-90 ${size / 2} ${size / 2})`} style={{ transition: 'stroke-dashoffset .6s' }} />
      </svg>
      {label !== undefined && <span className="ring-label">{label}</span>}
    </div>
  )
}

export function Modal({ title, children, onClose, width = 560, footer }) {
  useEffect(() => {
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="modal" style={{ width }} role="dialog" aria-label={title}>
        <div className="modal-head">
          <h3>{title}</h3>
          <button className="icon-btn" onClick={onClose} aria-label="Close"><X /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  )
}

export function StatusPill({ status }) {
  return <span className={`pill pill-${(status || '').toLowerCase()}`}>{status}</span>
}

export function TypeBadge({ type }) {
  return <span className={`badge badge-${(type || '').toLowerCase()}`}>{type}</span>
}

export function Priority({ value }) {
  return <span className={`prio prio-${(value || '').toLowerCase()}`}><i />{value}</span>
}

export function ErrorNote({ error }) {
  if (!error) return null
  return <div className="error-note" role="alert">{error}</div>
}

export function Empty({ title, children }) {
  return (
    <div className="empty card">
      <h3>{title}</h3>
      <div className="muted">{children}</div>
    </div>
  )
}

/** Simple SVG line chart for load-test response time. */
export function LineChart({ points, height = 180, yKey = 'avg_ms', y2Key = 'users' }) {
  const w = 640
  const pad = { l: 48, r: 70, t: 12, b: 26 }
  if (!points?.length) return <div className="chart-empty muted">Waiting for the first second of data…</div>
  const maxT = Math.max(...points.map((p) => p.t), 10)
  const maxY = Math.max(...points.map((p) => p[yKey]), 50) * 1.15
  const maxY2 = Math.max(...points.map((p) => p[y2Key] || 0), 1) * 1.15
  const x = (t) => pad.l + (t / maxT) * (w - pad.l - pad.r)
  const y = (v) => pad.t + (1 - v / maxY) * (height - pad.t - pad.b)
  const y2 = (v) => pad.t + (1 - v / maxY2) * (height - pad.t - pad.b)
  const line = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y(p[yKey]).toFixed(1)}`).join('')
  const area = `${line}L${x(points.at(-1).t)},${y(0)}L${x(points[0].t)},${y(0)}Z`
  const users = points.map((p, i) => `${i ? 'L' : 'M'}${x(p.t).toFixed(1)},${y2(p[y2Key] || 0).toFixed(1)}`).join('')
  const ticks = [0, 0.5, 1].map((f) => Math.round(maxY * f / 1.15))
  return (
    <svg className="line-chart" viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pad.l} x2={w - pad.r} y1={y(t)} y2={y(t)} stroke="var(--line)" />
          <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" className="axis">{t} ms</text>
        </g>
      ))}
      <path d={area} fill="rgba(0,113,227,.08)" />
      <path d={users} fill="none" stroke="#c7c7cc" strokeWidth="1.5" strokeDasharray="4 4" />
      <path d={line} fill="none" stroke="var(--blue)" strokeWidth="2" />
      <text x={pad.l} y={height - 6} className="axis">0 s</text>
      <text x={w - pad.r} y={height - 6} textAnchor="end" className="axis">{maxT} s</text>
      <text x={w - pad.r + 4} y={y2(points.at(-1)[y2Key] || 0) + 4} className="axis">{points.at(-1)[y2Key]} users</text>
    </svg>
  )
}
