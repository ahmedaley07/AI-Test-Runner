import { useEffect, useState } from 'react'
import { Navigate, Route, Routes, useNavigate, useParams } from 'react-router-dom'
import { api, session } from './api.js'
import Layout from './components/Layout.jsx'
import { Empty } from './components/Common.jsx'
import Login from './pages/Login.jsx'
import Projects from './pages/Projects.jsx'
import TestCases from './pages/TestCases.jsx'
import RunSettings from './pages/RunSettings.jsx'
import LiveRun from './pages/LiveRun.jsx'
import Report from './pages/Report.jsx'
import History from './pages/History.jsx'

function RequireAuth({ children }) {
  return session.token ? children : <Navigate to="/login" replace />
}

/** /projects/:pid/report -> newest finished run of the project. */
function LatestReport() {
  const { pid } = useParams()
  const nav = useNavigate()
  const [none, setNone] = useState(false)
  useEffect(() => {
    api(`/projects/${pid}/runs`).then((runs) => {
      const r = runs.find((x) => ['done', 'stopped', 'error'].includes(x.status)) || runs[0]
      if (!r) return setNone(true)
      nav(r.status === 'running' || r.status === 'queued' ? `/runs/${r.id}/live` : `/runs/${r.id}/report`, { replace: true })
    }).catch(() => setNone(true))
  }, [pid, nav])
  if (!none) return null
  return (
    <div className="page">
      <h1 className="title">Test Report</h1>
      <Empty title="No runs yet">Start a run from the Run screen and the report appears here.</Empty>
    </div>
  )
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<RequireAuth><Layout /></RequireAuth>}>
        <Route path="/projects" element={<Projects />} />
        <Route path="/projects/:pid/cases" element={<TestCases />} />
        <Route path="/projects/:pid/run" element={<RunSettings />} />
        <Route path="/projects/:pid/report" element={<LatestReport />} />
        <Route path="/projects/:pid/history" element={<History />} />
        <Route path="/runs/:rid/live" element={<LiveRun />} />
        <Route path="/runs/:rid/report" element={<Report />} />
      </Route>
      <Route path="*" element={<Navigate to={session.token ? '/projects' : '/login'} replace />} />
    </Routes>
  )
}
