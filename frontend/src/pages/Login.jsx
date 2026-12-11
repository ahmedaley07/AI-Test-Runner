import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { api, session } from '../api.js'
import { Logo } from '../components/Layout.jsx'
import { ErrorNote, Ring } from '../components/Common.jsx'

export default function Login() {
  const nav = useNavigate()
  const [mode, setMode] = useState('signin')
  const [form, setForm] = useState({ name: '', email: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [forgot, setForgot] = useState(false)
  if (session.token) return <Navigate to="/projects" replace />

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })
  const submit = async (e) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      const body = mode === 'signin' ? { email: form.email, password: form.password } : form
      const data = await api(mode === 'signin' ? '/auth/login' : '/auth/register', { method: 'POST', body })
      session.save(data)
      nav('/projects')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }
  const signin = mode === 'signin'
  return (
    <div className="login-page">
      <div className="login-glow a" /><div className="login-glow b" />
      <div className="login-left">
        <Logo size={40} />
        <div className="hero">
          <h1>Test everything.<br /><span>Touch nothing.</span></h1>
          <p>A robot opens your website, runs every test case, and hands you a clean report.</p>
          <div className="hero-card">
            <Ring value={92} size={62} stroke={6} color="var(--green)" />
            <div>
              <small>Last run</small>
              <b>92% passed</b>
              <span>46 of 50 test cases</span>
            </div>
          </div>
        </div>
        <p className="foot muted">Software Quality Assurance project</p>
      </div>
      <form className="login-card" onSubmit={submit}>
        <h2>{signin ? 'Sign in' : 'Create account'}</h2>
        <p className="muted">{signin ? 'Welcome back. Pick up where you left off.' : 'Start testing your websites in minutes.'}</p>
        {!signin && (
          <label className="field">
            <span>Name</span>
            <input value={form.name} onChange={set('name')} placeholder="Your name" required autoComplete="name" />
          </label>
        )}
        <label className="field">
          <span>Email</span>
          <input type="email" value={form.email} onChange={set('email')} placeholder="you@company.com" required autoComplete="email" />
        </label>
        <label className="field">
          <span className="row-between">Password
            {signin && <a href="#" onClick={(e) => { e.preventDefault(); setForgot(!forgot) }}>Forgot?</a>}
          </span>
          <input type="password" value={form.password} onChange={set('password')} placeholder={signin ? 'Enter your password' : 'At least 6 characters'}
            required minLength={signin ? 1 : 6} autoComplete={signin ? 'current-password' : 'new-password'} />
        </label>
        {forgot && signin && <p className="hint">Passwords are stored only on your server. Ask the admin to create a new account for you, or run <code>python -m app.seed</code> for the demo account.</p>}
        <ErrorNote error={error} />
        <button id="login-submit" className="btn btn-primary btn-lg" disabled={busy}>{busy ? 'Please wait…' : signin ? 'Sign in' : 'Create account'}</button>
        {signin && (
          <button type="button" className="btn btn-soft btn-lg" disabled={busy}
            onClick={() => { setForm({ ...form, email: 'demo@airunner.dev', password: 'demo1234' }); setTimeout(() => document.getElementById('login-submit')?.click(), 0) }}>
            Try the demo account
          </button>
        )}
        <p className="switch muted">
          {signin ? 'New here? ' : 'Already have an account? '}
          <a href="#" onClick={(e) => { e.preventDefault(); setMode(signin ? 'register' : 'signin'); setError('') }}>
            {signin ? 'Create an account' : 'Sign in'}
          </a>
        </p>
      </form>
    </div>
  )
}
