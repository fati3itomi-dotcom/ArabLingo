import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { ChevronLeft, ChevronRight, ListChecks, Search, Star } from 'lucide-react'
import { api } from '../api/client'
import type { DictEntry, Favorite, Reading } from '../api/types'
import { useApp } from '../state/AppContext'
import { Bi, BottomNav, Loading, SpeakButton, TopBar } from '../components/ui'
import { CorrectionButton } from '../components/CorrectionForm'
import { useTranslate } from '../lib/useTranslate'
import { StatusSheet as StatusSheetLazy } from './Home'

/* ============================================================ FAVORITES */
export function Favorites() {
  const { t, toast } = useApp()
  const nav = useNavigate()
  const [tab, setTab] = useState<'word' | 'phrase'>('word')
  const [items, setItems] = useState<Favorite[] | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const load = () => api.favorites().then(setItems).catch((e) => setErr(e.message))
  useEffect(() => { load() }, [])
  const list = (items ?? []).filter((f) => f.kind === tab)

  const remove = async (f: Favorite) => {
    await api.removeFavorite(f.id)
    setItems((x) => (x ?? []).filter((y) => y.id !== f.id))
    toast(t('removed'))
  }

  return (
    <div className="phone">
      <TopBar title="favorites" back={false} end={<button className="icon-btn" aria-label={t('review')} onClick={() => nav('/review')}><ListChecks size={22} /></button>} />
      <main className="screen">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={tab === 'word'} className={tab === 'word' ? 'on' : ''} onClick={() => setTab('word')}><Bi k="words" /></button>
          <button role="tab" aria-selected={tab === 'phrase'} className={tab === 'phrase' ? 'on' : ''} onClick={() => setTab('phrase')}><Bi k="phrases" /></button>
        </div>
        {err && <div className="notice err">{err}</div>}
        {!items && !err && <Loading k="favorites" />}
        {items && list.length === 0 && <div className="empty">{t('noFavorites')}</div>}
        {list.length > 0 && (
          <div className="list">
            {list.map((f) => (
              <div key={f.id} className="item">
                <button className="icon-btn active" aria-label={t('removed')} onClick={() => remove(f)}><Star size={22} fill="currentColor" /></button>
                <button className="grow" style={{ border: 0, background: 'transparent', textAlign: 'start', padding: 0 }}
                  onClick={() => (f.result_id ? nav(`/result/${f.result_id}`) : nav(`/word?w=${encodeURIComponent(f.expression)}`))}>
                  <div className="ar-md" lang="ar" style={{ lineHeight: 1.6 }}>{f.vocalized || f.expression}</div>
                  <div className="small muted" dir="auto">{f.translation ?? '—'}</div>
                </button>
                <SpeakButton text={f.vocalized || f.expression} lang="ar" dialect={f.dialect} />
              </div>
            ))}
          </div>
        )}
        {items && items.length > 0 && <button className="btn block" onClick={() => nav('/review')}>{t('startReview')}<span className="s">Start Review</span></button>}
      </main>
      <BottomNav />
    </div>
  )
}

/* ============================================================ REVIEW (flashcards) */
export function Review() {
  const { t, toast } = useApp()
  const nav = useNavigate()
  const [items, setItems] = useState<Favorite[] | null>(null)
  const [i, setI] = useState(0)
  const [flip, setFlip] = useState(false)
  const [started, setStarted] = useState(false)
  useEffect(() => { api.favorites().then(setItems).catch(() => setItems([])) }, [])
  if (!items) return <div className="phone"><TopBar title="review" /><Loading k="review" /></div>
  const cur = items[i]
  const go = (d: number) => { setFlip(false); setI((x) => (x + d + items.length) % items.length) }
  const knew = async () => {
    if (cur) await api.reviewed(cur.id).catch(() => {})
    if (i === items.length - 1) { toast(t('reviewDone')); setStarted(false); setI(0); setFlip(false) } else go(1)
  }
  return (
    <div className="phone">
      <TopBar title="review" />
      <main className="screen no-nav">
        {items.length === 0 ? <div className="empty">{t('noFavorites')}<br /><button className="btn mt" onClick={() => nav('/home')}>{t('home')}</button></div> : (
          <>
            <div className="review-nav">
              <button className="icon-btn" aria-label="previous" onClick={() => go(-1)}><ChevronRight size={28} /></button>
              <button className="flashcard" onClick={() => setFlip((x) => !x)} aria-label={t('tapToFlip')}>
                <div style={{ position: 'absolute', top: 10, insetInlineEnd: 10 }} onClick={(e) => e.stopPropagation()}>
                  <SpeakButton text={cur.vocalized || cur.expression} lang="ar" dialect={cur.dialect} />
                </div>
                {!flip ? (
                  <>
                    <div className="ar-xl" lang="ar">{cur.vocalized || cur.expression}</div>
                    <div className="tiny muted">{t('tapToFlip')}</div>
                  </>
                ) : (
                  <>
                    <div className="trans" dir="auto">{cur.translation ?? '—'}</div>
                    {typeof cur.details.meaning === 'string' && <div className="small muted mt" dir="auto">{cur.details.meaning}</div>}
                    {typeof cur.details.msa === 'string' && <div className="ar-md mt" lang="ar">{cur.details.msa}</div>}
                  </>
                )}
              </button>
              <button className="icon-btn" aria-label="next" onClick={() => go(1)}><ChevronLeft size={28} /></button>
            </div>
            <div className="center small muted">{i + 1} / {items.length}</div>
            {started
              ? <button className="btn block mt" onClick={knew}>{t('iKnewIt')}</button>
              : <button className="btn block mt" onClick={() => setStarted(true)}>{t('startReview')}<span className="s">Start Review</span></button>}
          </>
        )}
      </main>
    </div>
  )
}

/* ============================================================ DICTIONARY */
export function ReadingsCard({ word, readings }: { word: string; readings: Reading[] }) {
  const { t } = useApp()
  return (
    <div className="sec white">
      <div className="head"><span>{t('morphReadings')}: <span className="ar" lang="ar">{word}</span></span></div>
      {readings.slice(0, 10).map((r, i) => (
        <div key={i} className="reading">
          <span className="ar-md" lang="ar">{r.diac}</span>
          <span className="ltr small">{r.gloss || '—'}<span className="tiny muted" style={{ display: 'block' }}>{r.pos_label}</span></span>
          <SpeakButton text={r.diac} lang="ar" size={18} />
        </div>
      ))}
      <div className="tiny muted ltr">CAMeL Tools morphological analyzer</div>
    </div>
  )
}

export function Dictionary() {
  const { t, meta, settings } = useApp()
  const [sp, setSp] = useSearchParams()
  const [q, setQ] = useState(sp.get('q') ?? '')
  const [dialect, setDialect] = useState<string>('')
  const [res, setRes] = useState<Awaited<ReturnType<typeof api.dictionary>> | null>(null)
  const [err, setErr] = useState<string | null>(null)

  useEffect(() => {
    const h = setTimeout(() => {
      setSp(q ? { q } : {}, { replace: true })
      api.dictionary(q, dialect || undefined).then(setRes).catch((e) => setErr(e.message))
    }, 250)
    return () => clearTimeout(h)
  }, [q, dialect]) // eslint-disable-line

  return (
    <div className="phone">
      <TopBar title="dictionary" back={false} />
      <main className="screen">
        <div className="searchbox">
          <input className="input" dir="auto" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('searchDictionary')} aria-label={t('searchDictionary')} />
          <Search size={18} />
        </div>
        <div className="row wrap mt" style={{ gap: 6 }}>
          <button className={`chip ${dialect === '' ? '' : 'white'}`} onClick={() => setDialect('')}>{t('allDialects')}</button>
          {meta?.dialects.slice(0, 4).map((d) => (
            <button key={d.code} className={`chip ${dialect === d.code ? '' : 'white'}`} onClick={() => setDialect(d.code)}>{settings.ui === 'ar' ? d.native.replace('اللهجة ', '') : d.name}</button>
          ))}
        </div>
        {err && <div className="notice err">{err}</div>}
        {!res && !err && <Loading k="dictionary" />}
        {res && res.entries.length > 0 && (
          <div className="list">
            {res.entries.map((e) => (
              <Link key={e.id} to={`/dictionary/${e.id}`} className="item">
                <span className="grow">
                  <span className="ar-md" lang="ar" style={{ display: 'block', lineHeight: 1.5 }}>{e.vocalized || e.expression}</span>
                  <span className="small muted">{e.translation_en}</span>
                </span>
                <span className="pill">{e.dialect_label.split(' (')[0]}</span>
                {settings.ui === 'ar' ? <ChevronLeft size={18} /> : <ChevronRight size={18} />}
              </Link>
            ))}
          </div>
        )}
        {res && res.entries.length === 0 && !res.morphology && <div className="empty">{t('noResults')}</div>}
        {res?.morphology && <ReadingsCard word={res.morphology.word} readings={res.morphology.readings} />}
        {res?.morphology && <Link className="btn ghost block" to={`/word?w=${encodeURIComponent(res.morphology.word)}`}><Bi k="openDetails" /></Link>}
      </main>
      <BottomNav />
    </div>
  )
}

export function DictionaryEntry() {
  const { id } = useParams()
  const { t } = useApp()
  const nav = useNavigate()
  const [e, setE] = useState<DictEntry | null>(null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => { api.entry(Number(id)).then(setE).catch((x) => setErr(x.message)) }, [id])
  if (err) return <div className="phone"><TopBar title="dictionary" /><div className="screen"><div className="notice err">{err}</div></div></div>
  if (!e) return <div className="phone"><TopBar title="dictionary" /><Loading k="dictionary" /></div>
  return (
    <div className="phone">
      <TopBar title="wordDetails" />
      <main className="screen no-nav">
        <div className="card soft center">
          <div className="row" style={{ justifyContent: 'center' }}><span className="ar-xl" lang="ar">{e.vocalized || e.expression}</span><SpeakButton text={e.vocalized || e.expression} lang="ar" dialect={e.dialect} /></div>
          <div className="trans">{e.translation_en}</div>
          <div className="row wrap" style={{ justifyContent: 'center', gap: 6, marginTop: 6 }}>
            <span className="chip">{e.dialect_label}</span>
            {!e.verified && <span className="chip gold">{t('unverified')}</span>}
          </div>
        </div>
        {e.msa_equivalent && <div className="sec"><div className="head"><Bi k="formalArabic" /></div><div className="ar-md" lang="ar">{e.msa_equivalent}</div></div>}
        {e.data.meanings && <div className="sec"><div className="head"><Bi k="meaning" /></div><ul className="small" style={{ margin: 0, paddingInlineStart: 18 }}>{e.data.meanings.map((m, i) => <li key={i}>{m}</li>)}</ul></div>}
        {e.data.readings && (
          <div className="sec white">
            <div className="head"><Bi k="homographs" /></div>
            {e.data.readings.map((r, i) => (
              <div key={i} className="reading">
                <span className="ar-md" lang="ar">{r.vocalized}</span>
                <span className="small">{r.meaning}{r.example && <span style={{ display: 'block' }}><span className="ar" lang="ar">{r.example}</span> <span className="muted">— {r.example_translation}</span></span>}</span>
                <SpeakButton text={r.vocalized} lang="ar" size={18} />
              </div>
            ))}
          </div>
        )}
        {e.data.synonyms && <div className="sec"><div className="head"><Bi k="synonyms" /></div><div className="small">{e.data.synonyms.join(' · ')}</div></div>}
        {e.data.regions && <div className="sec"><div className="head"><Bi k="usageRegions" /></div>{e.data.regions.map((r, i) => <div key={i} className="small">{r.region} — {r.meaning}</div>)}</div>}
        {e.data.examples && <div className="sec"><div className="head"><Bi k="examples" /></div>{e.data.examples.map((x, i) => <div key={i}><div className="ar-md" lang="ar">{x.arabic}</div><div className="small muted">{x.translation}</div></div>)}</div>}
        <div className="row mt" style={{ justifyContent: 'space-between' }}>
          <button className="btn ghost sm" onClick={() => nav(`/word?w=${encodeURIComponent(e.expression)}&d=${e.dialect}`)}><Bi k="openDetails" inline /></button>
          <CorrectionButton ctx={{ screen: 'dictionary', original: e.expression, dialect: e.dialect,
            aiOutput: [e.vocalized, e.translation_en, e.msa_equivalent && `MSA: ${e.msa_equivalent}`].filter(Boolean).join(' · ') || e.expression }} />
        </div>
      </main>
    </div>
  )
}

/* ============================================================ SETTINGS */
export function SettingsPage() {
  const { settings, setSettings, t, meta } = useApp()
  const [status, setStatus] = useState(false)
  const hasBrowserAsr = !!((window as any).SpeechRecognition || (window as any).webkitSpeechRecognition)
  return (
    <div className="phone">
      <TopBar title="settings" back={false} />
      <main className="screen">
        <div className="card">
          <div className="section-title"><Bi k="uiLanguage" /></div>
          <div className="tabs">
            <button className={settings.ui === 'ar' ? 'on' : ''} onClick={() => setSettings({ ui: 'ar' })}>العربية</button>
            <button className={settings.ui === 'en' ? 'on' : ''} onClick={() => setSettings({ ui: 'en' })}>English</button>
          </div>
          <label className="row mt small"><input type="checkbox" checked={settings.showSecondary} onChange={(e) => setSettings({ showSecondary: e.target.checked })} /> {t('showSecondary')}</label>
        </div>
        <div className="card">
          <div className="section-title"><Bi k="speechRate" /> <span className="small">{settings.speechRate.toFixed(1)}×</span></div>
          <input type="range" min={0.5} max={1.3} step={0.1} value={settings.speechRate} onChange={(e) => setSettings({ speechRate: Number(e.target.value) })} style={{ width: '100%' }} aria-label={t('speechRate')} />
          <label className="row mt small" style={{ alignItems: 'flex-start' }}>
            <input type="checkbox" disabled={!hasBrowserAsr} checked={settings.browserAsr} onChange={(e) => setSettings({ browserAsr: e.target.checked })} />
            <span>{t('useBrowserAsr')}<span className="tiny muted ltr" style={{ display: 'block' }}>
              Prototype fallback while server ASR is not connected. Chrome/Edge send the audio to the browser vendor's service.{!hasBrowserAsr && ' Not available in this browser.'}</span></span>
          </label>
        </div>
        <div className="list">
          <button className="item" onClick={() => setStatus(true)}><span className="grow"><Bi k="systemStatus" /></span>
            <span className={`status ${meta?.ai.mode === 'live' ? 'approved' : meta?.ai.mode === 'demo' ? 'under_review' : 'new'}`}>AI: {meta?.ai.mode === 'live' ? t('connected') : meta?.ai.mode === 'demo' ? t('demoMode') : t('notConnected')}</span></button>
          <Link className="item" to="/review"><span className="grow"><Bi k="review" /></span></Link>
          <Link className="item" to="/dashboard"><span className="grow"><Bi k="expertDashboard" /></span></Link>
        </div>
        <div className="card small muted">
          <strong><Bi k="about" inline /></strong>
          <p className="ltr" style={{ margin: '6px 0 0' }}>ArabLingo prototype for expert testing. Diacritization: CAMeL Tools (BERT, MLE) + Mishkal; dialect ID: CAMeL Tools MADAR-26;
            OCR: Tesseract. The AI model is integrated by the project team through the backend's AI provider interface.</p>
        </div>
      </main>
      <BottomNav />
      <StatusSheetLazy open={status} onClose={() => setStatus(false)} />
    </div>
  )
}


/* ============================================================ RERUN (after changing dialect) */
export function Rerun() {
  const [sp] = useSearchParams()
  const { run } = useTranslate()
  const { source } = useApp()
  useEffect(() => { run(sp.get('text') ?? '', 'text', source.dialect ?? 'auto', { skipCheck: true }) }, []) // eslint-disable-line
  return <div className="phone"><TopBar title="translationResult" /><Loading /></div>
}
