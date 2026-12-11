import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { PRIORITIES, TYPES, api, download, host, session } from '../api.js'
import { Empty, ErrorNote, Modal, Priority, TypeBadge } from '../components/Common.jsx'
import { ChevronLeft, Download, PlayFill, Plus, Trash, Upload } from '../components/Icons.jsx'

const COLS = [
  { key: 'case_id', label: 'ID', w: '9%' },
  { key: 'scenario', label: 'Scenario', w: '16%' },
  { key: 'steps', label: 'Steps', w: '29%' },
  { key: 'expected', label: 'Expected result', w: '22%' },
  { key: 'type', label: 'Type', w: '11%', options: TYPES },
  { key: 'priority', label: 'Priority', w: '9%', options: PRIORITIES },
]
const FIELD_LABELS = { case_id: 'ID', scenario: 'Scenario', steps: 'Steps', expected: 'Expected result', type: 'Type', priority: 'Priority' }

function Cell({ row, col, onSave }) {
  const [editing, setEditing] = useState(false)
  const [val, setVal] = useState(row[col.key])
  const ref = useRef(null)
  useEffect(() => setVal(row[col.key]), [row, col.key])
  useEffect(() => { if (editing && ref.current) { ref.current.focus(); ref.current.select?.() } }, [editing])

  const commit = () => {
    setEditing(false)
    if (val !== row[col.key]) onSave({ [col.key]: val })
  }
  if (editing) {
    if (col.options) {
      return (
        <select ref={ref} className="cell-input" value={val} onChange={(e) => { setVal(e.target.value); setEditing(false); onSave({ [col.key]: e.target.value }) }}
          onBlur={() => setEditing(false)}>
          {col.options.map((o) => <option key={o}>{o}</option>)}
        </select>
      )
    }
    return (
      <textarea ref={ref} className="cell-input" value={val} rows={Math.max(2, Math.ceil((val || '').length / 34))}
        onChange={(e) => setVal(e.target.value)} onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); commit() }
          if (e.key === 'Escape') { setVal(row[col.key]); setEditing(false) }
        }} />
    )
  }
  const content = col.key === 'type' ? <TypeBadge type={row.type} />
    : col.key === 'priority' ? <Priority value={row.priority} />
      : row[col.key] || <span className="placeholder">Click to add</span>
  return <div className={`cell cell-${col.key}`} onClick={() => setEditing(true)} title="Click to edit">{content}</div>
}

function ImportDialog({ pid, onClose, onDone }) {
  const [preview, setPreview] = useState(null)
  const [mapping, setMapping] = useState({})
  const [replace, setReplace] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [drag, setDrag] = useState(false)

  const upload = async (file) => {
    if (!file) return
    setBusy(true); setError('')
    const form = new FormData()
    form.append('file', file)
    try {
      const p = await api(`/projects/${pid}/import/preview`, { method: 'POST', form })
      setPreview(p); setMapping(p.mapping)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  const commit = async () => {
    setBusy(true); setError('')
    try {
      const created = await api(`/projects/${pid}/import/commit`, { method: 'POST', body: { token: preview.token, mapping, replace } })
      onDone(created.length)
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }
  return (
    <Modal title="Import Excel / CSV" onClose={onClose} width={preview ? 760 : 560}
      footer={preview && <>
        <label className="check"><input type="checkbox" checked={replace} onChange={(e) => setReplace(e.target.checked)} /> Replace existing test cases</label>
        <span className="spacer" />
        <button className="btn btn-soft" onClick={() => setPreview(null)}>Choose another file</button>
        <button className="btn btn-primary" onClick={commit} disabled={busy}>Import {preview.row_count} test cases</button>
      </>}>
      {!preview ? (
        <>
          <label className={`dropzone${drag ? ' drag' : ''}`}
            onDragOver={(e) => { e.preventDefault(); setDrag(true) }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); upload(e.dataTransfer.files[0]) }}>
            <Upload size={26} />
            <b>{busy ? 'Reading file…' : 'Drop your test case sheet here'}</b>
            <span className="muted">or click to choose an .xlsx or .csv file</span>
            <input type="file" accept=".xlsx,.xlsm,.csv" hidden onChange={(e) => upload(e.target.files[0])} />
          </label>
          <p className="muted small">
            Columns: ID, Scenario, Steps, Expected result, Type, Priority. Other names are matched automatically and you can fix the mapping next.{' '}
            <a href="#" onClick={(e) => { e.preventDefault(); download('/template?format=xlsx', 'test_cases_template.xlsx') }}><Download size={13} /> Download template</a>
          </p>
        </>
      ) : (
        <>
          <p className="muted small">{preview.filename} · {preview.row_count} rows. Match each field to a column in your file.</p>
          <div className="map-grid">
            {preview.fields.map((f) => (
              <label key={f} className="field">
                <span>{FIELD_LABELS[f]}</span>
                <select value={mapping[f] || ''} onChange={(e) => setMapping({ ...mapping, [f]: e.target.value || null })}>
                  <option value="">— not in file —</option>
                  {preview.headers.map((h) => <option key={h}>{h}</option>)}
                </select>
              </label>
            ))}
          </div>
          <div className="preview-table">
            <table>
              <thead><tr>{preview.fields.map((f) => <th key={f}>{FIELD_LABELS[f]}</th>)}</tr></thead>
              <tbody>
                {preview.sample.map((r, i) => (
                  <tr key={i}>{preview.fields.map((f) => <td key={f}>{mapping[f] ? r[mapping[f]] : <span className="placeholder">—</span>}</td>)}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <ErrorNote error={error} />
    </Modal>
  )
}

export default function TestCases() {
  const { pid } = useParams()
  const nav = useNavigate()
  const [project, setProject] = useState(null)
  const [cases, setCases] = useState([])
  const [tab, setTab] = useState('All')
  const [error, setError] = useState('')
  const [importing, setImporting] = useState(false)
  const [toast, setToast] = useState('')

  const load = () => api(`/projects/${pid}/cases`).then(setCases).catch((e) => setError(e.message))
  useEffect(() => {
    session.projectId = pid
    api(`/projects/${pid}`).then(setProject).catch((e) => setError(e.message))
    load()
  }, [pid]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (toast) { const t = setTimeout(() => setToast(''), 2500); return () => clearTimeout(t) } }, [toast])

  const save = async (row, patch) => {
    setCases((cs) => cs.map((c) => (c.id === row.id ? { ...c, ...patch } : c)))
    try {
      const updated = await api(`/cases/${row.id}`, { method: 'PATCH', body: patch })
      setCases((cs) => cs.map((c) => (c.id === row.id ? updated : c)))
      setToast('Saved')
    } catch (e) { setError(e.message); load() }
  }
  const add = async () => {
    const type = tab !== 'All' ? tab : 'Functional'
    const c = await api(`/projects/${pid}/cases`, { method: 'POST', body: { scenario: 'New test case', type } })
    setCases((cs) => [...cs, c])
  }
  const remove = async (row) => {
    if (!window.confirm(`Delete ${row.case_id} ${row.scenario}?`)) return
    await api(`/cases/${row.id}`, { method: 'DELETE' })
    setCases((cs) => cs.filter((c) => c.id !== row.id))
  }

  const tabs = ['All', ...TYPES.filter((t) => ['Functional', 'UI', 'Security', 'Performance'].includes(t) || cases.some((c) => c.type === t))]
  const shown = tab === 'All' ? cases : cases.filter((c) => c.type === tab)

  return (
    <div className="page">
      <Link to="/projects" className="crumb"><ChevronLeft size={15} /> Projects</Link>
      <div className="page-head">
        <div>
          <h1 className="title">Test Cases</h1>
          <p className="subtitle">{project ? `${project.name} · ${host(project.url)} · ${cases.length} cases` : ' '}</p>
        </div>
        <div className="head-actions">
          <button className="btn btn-soft" onClick={() => setImporting(true)}><Upload size={16} /> Import Excel / CSV</button>
          <button className="btn btn-primary" onClick={add}><Plus size={16} /> New Test Case</button>
        </div>
      </div>
      <ErrorNote error={error} />
      <div className="segmented">
        {tabs.map((t) => <button key={t} className={tab === t ? 'on' : ''} onClick={() => setTab(t)}>{t}</button>)}
      </div>
      {cases.length === 0 ? (
        <Empty title="No test cases yet">Add one with <b>New Test Case</b> or import your Excel/CSV sheet.</Empty>
      ) : (
        <div className="card table-card">
          <table className="cases">
            <colgroup>{COLS.map((c) => <col key={c.key} style={{ width: c.w }} />)}<col style={{ width: 44 }} /></colgroup>
            <thead><tr>{COLS.map((c) => <th key={c.key}>{c.label}</th>)}<th /></tr></thead>
            <tbody>
              {shown.map((row) => (
                <tr key={row.id}>
                  {COLS.map((col) => <td key={col.key}><Cell row={row} col={col} onSave={(p) => save(row, p)} /></td>)}
                  <td><button className="icon-btn row-del" onClick={() => remove(row)} aria-label="Delete test case"><Trash size={16} /></button></td>
                </tr>
              ))}
              {shown.length === 0 && <tr><td colSpan={7} className="muted center">No {tab} test cases.</td></tr>}
            </tbody>
          </table>
        </div>
      )}
      <div className="page-foot">
        <span className="muted">{toast || 'Click any cell to edit. Changes save automatically.'}</span>
        <button className="btn btn-dark btn-lg" disabled={!cases.length} onClick={() => nav(`/projects/${pid}/run`)}>
          <PlayFill /> Continue to Run Settings
        </button>
      </div>
      {importing && <ImportDialog pid={pid} onClose={() => setImporting(false)}
        onDone={(n) => { setImporting(false); setToast(`Imported ${n} test cases`); load() }} />}
    </div>
  )
}
