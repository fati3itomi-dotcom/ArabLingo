import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Database, Download, LogOut, RefreshCw, Search, Shield, SpellCheck2 } from 'lucide-react'
import { ApiError, dashboardApi } from '../api/client'
import type { Correction } from '../api/types'
import { useApp } from '../state/AppContext'
import { Bi, Field, Loading } from '../components/ui'
import { CATEGORIES } from '../components/CorrectionForm'
import type { StringKey } from '../i18n/strings'

const STATUSES = ['new', 'under_review', 'approved', 'rejected'] as const

function fmt(d: string, ui: string) {
  return new Date(d).toLocaleString(ui === 'ar' ? 'ar-SA-u-nu-latn' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' })
}

export default function Dashboard() {
  const { t, settings, setSettings, toast } = useApp()
  const [token, setToken] = useState(() => sessionStorage.getItem('al.dashToken') ?? '')
  const [input, setInput] = useState('')
  const [authErr, setAuthErr] = useState<string | null>(null)
  const [stats, setStats] = useState<Awaited<ReturnType<ReturnType<typeof dashboardApi>['stats']>> | null>(null)
  const [items, setItems] = useState<Correction[] | null>(null)
  const [filters, setFilters] = useState({ status: '', category: '', q: '' })
  const [selId, setSelId] = useState<string | null>(null)
  const [sel, setSel] = useState<Correction | null>(null)
  const [view, setView] = useState<'corrections' | 'dataset' | 'inputs'>('corrections')
  const [inputs, setInputs] = useState<any[] | null>(null)
  const [dataset, setDataset] = useState<any[] | null>(null)
  const [reviewer, setReviewer] = useState(() => localStorage.getItem('al.reviewer') ?? '')
  const [note, setNote] = useState('')
  const [saving, setSaving] = useState(false)
  const api = dashboardApi(token)

  const load = useCallback(async () => {
    if (!token) return
    try {
      const [s, l] = await Promise.all([api.stats(), api.list(filters)])
      setStats(s); setItems(l.items); setAuthErr(null)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) { setToken(''); sessionStorage.removeItem('al.dashToken'); setAuthErr(e.message) }
      else toast((e as Error).message, 'err')
    }
  }, [token, filters]) // eslint-disable-line

  useEffect(() => { load() }, [load])
  useEffect(() => { if (view === 'dataset' && token) api.dataset().then(setDataset).catch(() => setDataset([])) }, [view, token]) // eslint-disable-line
  useEffect(() => { if (view === 'inputs' && token) api.inputChecks().then(setInputs).catch(() => setInputs([])) }, [view, token]) // eslint-disable-line
  useEffect(() => {
    if (!selId) { setSel(null); return }
    api.get(selId).then((c) => { setSel(c); setNote(c.reviewer_note ?? '') }).catch((e) => toast(e.message, 'err'))
  }, [selId]) // eslint-disable-line

  const login = (e: React.FormEvent) => {
    e.preventDefault()
    sessionStorage.setItem('al.dashToken', input)
    setToken(input)
  }

  const setStatus = async (status: string) => {
    if (!sel) return
    if (status === 'approved' && !reviewer.trim()) { toast(t('reviewer') + ' — ' + t('required'), 'warn'); return }
    setSaving(true)
    try {
      localStorage.setItem('al.reviewer', reviewer)
      const c = await api.setStatus(sel.id, status, reviewer, note)
      setSel(c)
      load()
      toast(`${t(`st_${status}` as StringKey)} ✓`)
    } catch (e) { toast((e as Error).message, 'err') } finally { setSaving(false) }
  }

  const exportJsonl = async () => {
    const blob = await api.exportBlob()
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = 'arablingo_reviewed_dataset.jsonl'
    a.click()
  }

  if (!token) {
    return (
      <div className="dash" style={{ maxWidth: 420 }}>
        <div className="card" style={{ marginTop: 60 }}>
          <div className="row"><Shield color="var(--green-800)" /><h2 style={{ margin: 0 }}><Bi k="dashLogin" /></h2></div>
          <p className="small muted"><Bi k="expertDashboard" inline /></p>
          <form onSubmit={login}>
            <Field label={t('dashToken')} error={authErr ?? undefined}>
              <input className="input" type="password" value={input} onChange={(e) => setInput(e.target.value)} autoFocus dir="ltr" />
            </Field>
            <button className="btn block" disabled={!input}>{t('signIn')}</button>
          </form>
          <p className="tiny muted ltr">The token is DASHBOARD_TOKEN in the backend .env.</p>
          <Link to="/home" className="small">← ArabLingo</Link>
        </div>
      </div>
    )
  }

  return (
    <div className="dash">
      <div className="dash-head">
        <span className="logo" style={{ fontSize: 26 }}>ArabLingo</span>
        <h1 className="grow"><Bi k="expertDashboard" inline /></h1>
        <button className="btn soft sm" onClick={() => setSettings({ ui: settings.ui === 'ar' ? 'en' : 'ar' })}>{settings.ui === 'ar' ? 'English' : 'العربية'}</button>
        <button className="btn soft sm" onClick={load}><RefreshCw size={16} /></button>
        <button className="btn soft sm" onClick={() => { sessionStorage.removeItem('al.dashToken'); setToken('') }}><LogOut size={16} />{t('signOut')}</button>
      </div>

      <div className="stats">
        {STATUSES.map((s) => (
          <button key={s} className={`stat ${filters.status === s ? 'on' : ''}`} onClick={() => { setView('corrections'); setFilters((f) => ({ ...f, status: f.status === s ? '' : s })) }}>
            <div className="n">{stats?.by_status[s] ?? '–'}</div>
            <span className={`status ${s}`}>{t(`st_${s}` as StringKey)}</span>
          </button>
        ))}
        <button className={`stat ${view === 'dataset' ? 'on' : ''}`} onClick={() => setView(view === 'dataset' ? 'corrections' : 'dataset')}>
          <div className="n">{stats?.reviewed_dataset ?? '–'}</div>
          <span className="small"><Database size={14} /> {t('reviewedDataset')}</span>
        </button>
        <button className={`stat ${view === 'inputs' ? 'on' : ''}`} onClick={() => setView(view === 'inputs' ? 'corrections' : 'inputs')}>
          <div className="n">{stats?.input_checks ? Object.values(stats.input_checks).reduce((a, b) => a + b, 0) : '–'}</div>
          <span className="small"><SpellCheck2 size={14} /> {t('inputSuggestionsLog')}</span>
        </button>
      </div>

      {view === 'inputs' && (
        <div className="card">
          <h3 style={{ margin: 0 }}>{t('inputSuggestionsLog')}</h3>
          <p className="small muted">{t('inputSuggestionsNote')}{stats?.input_checks && ` — ${Object.entries(stats.input_checks).map(([k, v]) => `${k}: ${v}`).join(' · ')}`}</p>
          {!inputs ? <Loading k="expertDashboard" /> : inputs.length === 0 ? <div className="empty">{t('noResults')}</div> : (
            <table className="ctable">
              <thead><tr><th>{t('originalInput')}</th><th>{t('suggestedInput')}</th><th>{t('finalInput')}</th><th>{t('decisionLabel')}</th><th></th></tr></thead>
              <tbody>{inputs.map((d) => (
                <tr key={d.id}>
                  <td className="ar" lang="ar">{d.original_text}</td>
                  <td className="ar" lang="ar">{d.suggested_text}
                    <div className="tiny muted ltr">{(d.suggestions ?? []).map((s: any) => `${s.error_type} ${Math.round(s.confidence * 100)}% ${s.source}`).join(' · ')}</div></td>
                  <td className="ar" lang="ar">{d.final_text ?? '—'}</td>
                  <td className="small">{d.decision}{d.user_edited ? ' (edited)' : ''}</td>
                  <td className="tiny">{d.input_method}<div className="muted">{fmt(d.created_at, settings.ui)}</div></td>
                </tr>
              ))}</tbody>
            </table>
          )}
        </div>
      )}

      {view === 'inputs' ? null : view === 'dataset' ? (
        <div className="card">
          <div className="row between"><h3 style={{ margin: 0 }}>{t('reviewedDataset')}</h3>
            <button className="btn sm" onClick={exportJsonl}><Download size={16} />{t('exportJsonl')}</button></div>
          <p className="small muted">{t('approvedNote')}</p>
          {!dataset ? <Loading k="reviewedDataset" /> : dataset.length === 0 ? <div className="empty">{t('noResults')}</div> : (
            <table className="ctable">
              <thead><tr><th>{t('originalInput')}</th><th>{t('aiResult')}</th><th>{t('expertCorrection')}</th><th>{t('fCategory')}</th><th>{t('reviewer')}</th></tr></thead>
              <tbody>{dataset.map((d) => (
                <tr key={d.id}><td className="ar" lang="ar">{d.input_text}</td><td style={{ whiteSpace: 'pre-wrap' }}>{d.original_output}</td>
                  <td dir="auto">{d.corrected_output}</td><td>{t(`cat_${d.category}` as StringKey)}</td><td>{d.approved_by}<div className="tiny muted">{fmt(d.approved_at, settings.ui)}</div></td></tr>
              ))}</tbody>
            </table>
          )}
        </div>
      ) : (
        <div className="dash-grid">
          <div>
            <div className="row wrap" style={{ gap: 8, marginBottom: 10 }}>
              <div className="searchbox grow" style={{ minWidth: 180 }}>
                <input className="input" placeholder="Search…" value={filters.q} onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))} dir="auto" />
                <Search size={16} />
              </div>
              <select className="select" style={{ width: 'auto' }} value={filters.status} onChange={(e) => setFilters((f) => ({ ...f, status: e.target.value }))}>
                <option value="">{t('allStatuses')}</option>
                {STATUSES.map((s) => <option key={s} value={s}>{t(`st_${s}` as StringKey)}</option>)}
              </select>
              <select className="select" style={{ width: 'auto' }} value={filters.category} onChange={(e) => setFilters((f) => ({ ...f, category: e.target.value }))}>
                <option value="">{t('allCategories')}</option>
                {CATEGORIES.map((c) => <option key={c} value={c}>{t(`cat_${c}` as StringKey)}</option>)}
              </select>
            </div>
            {!items ? <Loading k="expertDashboard" /> : items.length === 0 ? <div className="empty card">{t('noResults')}</div> : (
              <table className="ctable">
                <thead><tr><th>{t('originalInput')}</th><th>{t('fCategory')}</th><th>{t('submitted')}</th><th></th></tr></thead>
                <tbody>
                  {items.map((c) => (
                    <tr key={c.id} className={selId === c.id ? 'sel' : ''} onClick={() => setSelId(c.id)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && setSelId(c.id)}>
                      <td><div className="ar" lang="ar" style={{ fontSize: 17 }}>{c.original_expression}</div><div className="tiny muted" dir="auto">{c.suggested_correction.slice(0, 70)}</div></td>
                      <td className="small">{t(`cat_${c.category}` as StringKey)}</td>
                      <td className="tiny">{fmt(c.created_at, settings.ui)}<div className="muted">{c.expert_name ?? ''}</div></td>
                      <td><span className={`status ${c.status}`}>{t(`st_${c.status}` as StringKey)}</span></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
          <div className="detail">
            {!sel ? <div className="card empty">{t('selectCorrection')}</div> : (
              <div className="card">
                <div className="row between">
                  <span className={`status ${sel.status}`}>{t(`st_${sel.status}` as StringKey)}</span>
                  <span className="tiny muted">{t('submitted')}: {fmt(sel.created_at, settings.ui)}</span>
                </div>
                <div className="sec"><div className="head">{t('originalInput')}</div><div className="ar-md" lang="ar">{sel.original_expression}</div>
                  {sel.result && 'input' in sel.result && <div className="tiny muted ltr">method: {(sel.result.input as any).method ?? sel.result.kind} · {(sel.result.input as any).source_dialect ?? ''} → {(sel.result.input as any).target_language ?? ''} · AI: {sel.result.provider.name}{sel.result.demo ? ' (demo)' : ''}</div>}
                </div>
                <div className="sec"><div className="head">{t('aiResult')}</div><div className="small" style={{ whiteSpace: 'pre-wrap' }} dir="auto">{sel.ai_output}</div></div>
                <div className="sec white"><div className="head">{t('expertCorrection')} <span className="pill gold">{t(`cat_${sel.category}` as StringKey)}</span></div>
                  <div dir="auto">{sel.suggested_correction}</div>
                  {sel.corrected_expression && <div className="ar-md" lang="ar">→ {sel.corrected_expression}</div>}
                  {sel.usage_example && <div className="small"><strong>{t('fExample')}:</strong> <span dir="auto">{sel.usage_example}</span></div>}
                </div>
                {sel.notes && <div className="sec"><div className="head">{t('expertComments')}</div><div className="small" dir="auto" style={{ whiteSpace: 'pre-wrap' }}>{sel.notes}</div></div>}
                <div className="tiny muted">{sel.expert_name}{sel.expert_contact && ` · ${sel.expert_contact}`}{sel.dialect && ` · ${sel.dialect}`}</div>
                <hr className="sep" />
                <div className="row" style={{ gap: 8 }}>
                  <div className="grow"><Field label={t('reviewer')}><input className="input" value={reviewer} onChange={(e) => setReviewer(e.target.value)} /></Field></div>
                </div>
                <Field label={t('reviewerNote')}><textarea className="textarea" rows={2} value={note} onChange={(e) => setNote(e.target.value)} dir="auto" /></Field>
                <div className="status-actions">
                  {STATUSES.map((s) => (
                    <button key={s} disabled={saving} className={sel.status === s ? 'on' : ''} onClick={() => setStatus(s)}>{t(`st_${s}` as StringKey)}</button>
                  ))}
                </div>
                <p className="tiny muted">{t('approvedNote')}</p>
                {sel.events && sel.events.length > 0 && (
                  <>
                    <div className="small"><strong>{t('history')}</strong></div>
                    <div className="timeline">{sel.events.map((ev, i) => (
                      <div key={i}>{fmt(ev.at, settings.ui)} — {ev.from ? t(`st_${ev.from}` as StringKey) : '∅'} → <strong>{t(`st_${ev.to}` as StringKey)}</strong>{ev.reviewer && ` · ${ev.reviewer}`}{ev.note && <div className="muted" dir="auto">{ev.note}</div>}</div>
                    ))}</div>
                  </>
                )}
                {sel.result && (
                  <details><summary className="small" style={{ cursor: 'pointer' }}>{t('fullResult')}</summary><pre>{JSON.stringify(sel.result, null, 1)}</pre></details>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
