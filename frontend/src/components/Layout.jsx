import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { session } from '../api.js'
import { Chart, Check, Clock, Doc, Globe, Logout, Play } from './Icons.jsx'

export function Logo({ size = 32 }) {
  return (
    <div className="logo">
      <span className="logo-mark" style={{ width: size, height: size }}><Check size={size * 0.55} strokeWidth={2.6} /></span>
      <span>AI Test Runner</span>
    </div>
  )
}

export default function Layout() {
  const nav = useNavigate()
  const loc = useLocation()
  const pid = session.projectId
  const user = session.user || { name: 'Tester', email: '' }
  const items = [
    { to: '/projects', label: 'Projects', icon: Globe, match: (p) => p === '/projects' },
    { to: pid ? `/projects/${pid}/cases` : '/projects', label: 'Test Cases', icon: Doc, match: (p) => p.endsWith('/cases') },
    { to: pid ? `/projects/${pid}/run` : '/projects', label: 'Run', icon: Play, match: (p) => p.endsWith('/run') || p.endsWith('/live') },
    { to: pid ? `/projects/${pid}/report` : '/projects', label: 'Reports', icon: Chart, match: (p) => p.endsWith('/report') },
    { to: pid ? `/projects/${pid}/history` : '/projects', label: 'History', icon: Clock, match: (p) => p.endsWith('/history') },
  ]
  return (
    <div className="app">
      <aside className="sidebar">
        <Logo />
        <nav>
          {items.map(({ to, label, icon: Icon, match }) => (
            <NavLink key={label} to={to} className={() => `nav-item${match(loc.pathname) ? ' active' : ''}`}>
              <Icon /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="user-card">
          <span className="avatar">{(user.name || '?')[0].toUpperCase()}</span>
          <div className="user-meta">
            <b>{user.name}</b>
            <span>{user.email || 'Free plan'}</span>
          </div>
          <button className="icon-btn" title="Sign out" aria-label="Sign out"
            onClick={() => { session.clear(); nav('/login') }}><Logout size={16} /></button>
        </div>
      </aside>
      <main className="content">
        <Outlet />
      </main>
    </div>
  )
}
