import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  ArrowLeftRight, ArrowRight, Bell, Camera, FileText, Image as ImageIcon, Menu, Mic, PenLine, Sparkles, Type,
} from 'lucide-react'
import { useApp } from '../state/AppContext'
import { Bi, BottomNav, Skyline, LogoMark, Sheet, Loading } from '../components/ui'
import { langLabel, useTranslate } from '../lib/useTranslate'
import { api } from '../api/client'
import type { StringKey } from '../i18n/strings'

export function Splash() {
  const nav = useNavigate()
  const { t, settings } = useApp()
  return (
    <div className="phone">
      <div className="splash">
        <LogoMark />
        <h1>ArabLingo</h1>
        <div className="ar-tag" lang="ar">ترجمة وتعلّم العربية ولهجاتها</div>
        <p className="en-tag" lang="en">Translate and Learn<br />Arabic &amp; Its Dialects</p>
        <Skyline />
        <div className="cta" style={{ marginTop: 'auto', paddingTop: 220 }}>
          <button className="btn" onClick={() => { localStorage.setItem('al.started', '1'); nav('/home') }}>
            {t('getStarted')}
            <ArrowRight size={20} style={settings.ui === 'ar' ? { transform: 'scaleX(-1)' } : undefined} />
          </button>
          <span className="muted">{settings.ui === 'ar' ? 'Get Started' : 'ابدأ الاستخدام'}</span>
        </div>
      </div>
    </div>
  )
}

export function LangBar() {
  const { source, target, swap, settings, meta, t } = useApp()
  const nav = useNavigate()
  const [s1, s2] = langLabel(source.language, source.dialect, settings.ui, meta)
  const [d1, d2] = langLabel(target.language, target.dialect, settings.ui, meta)
  return (
    <div className="langbar">
      <button className="langbtn" onClick={() => nav('/select/source')}><span>{s1}<span className="s">{s2}</span></span></button>
      <button className="swapbtn" aria-label={t('swap')} onClick={swap}><ArrowLeftRight size={20} /></button>
      <button className="langbtn" onClick={() => nav('/select/target')}><span>{d1}<span className="s">{d2}</span></span></button>
    </div>
  )
}

export function MenuDrawer({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t, t2 } = useApp()
  if (!open) return null
  const links: [string, StringKey][] = [['/home', 'home'], ['/favorites', 'favorites'], ['/review', 'review'], ['/dictionary', 'dictionary'],
    ['/settings', 'settings'], ['/dashboard', 'expertDashboard']]
  return (
    <div className="overlay drawer-overlay" onClick={onClose}>
      <nav className="drawer" onClick={(e) => e.stopPropagation()} aria-label={t('menu')}>
        <div className="row" style={{ marginBottom: 16 }}><LogoMark size={40} /><span className="logo" style={{ fontSize: 26 }}>ArabLingo</span></div>
        <div className="list">
          {links.map(([to, k]) => (
            <Link key={to} to={to} className="item" onClick={onClose}>
              <span className="grow">{t(k)}<span className="tiny muted" style={{ display: 'block' }}>{t2(k)}</span></span>
            </Link>
          ))}
        </div>
      </nav>
    </div>
  )
}

export function StatusSheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useApp()
  const [h, setH] = useState<Record<string, any> | null>(null)
  useEffect(() => { if (open) api.health().then(setH).catch(() => setH({ error: true })) }, [open])
  const rows: [string, boolean, string][] = h && !h.error ? [
    ['AI model', h.ai.mode === 'live', h.ai.mode === 'demo' ? t('demoMode') : h.ai.mode === 'live' ? `${t('connected')} (${h.ai.name})` : t('notConnected')],
    ['Dialect identification (CAMeL)', h.dialect_id.available, h.dialect_id.available ? t('connected') : t('notConnected')],
    ['Diacritization — CAMeL BERT (MSA)', h.engines['camel-bert-msa']?.available, h.engines['camel-bert-msa']?.available ? t('connected') : t('notConnected')],
    ['Diacritization — CAMeL BERT (Egyptian)', h.engines['camel-bert-egy']?.available, h.engines['camel-bert-egy']?.available ? t('connected') : t('notConnected')],
    ['Diacritization — Mishkal', h.engines.mishkal?.available, h.engines.mishkal?.available ? t('connected') : t('notConnected')],
    ['OCR', h.ocr.available, h.ocr.available ? `${t('connected')} (${h.ocr.provider})` : t('notConnected')],
    ['Speech recognition (ASR)', h.asr.available, h.asr.available ? t('connected') : t('notConnected')],
    ['Text-to-speech (server)', h.tts.available, h.tts.available ? t('connected') : `${t('notConnected')} — ${t('deviceVoice')}`],
    ['Handwriting recognition', h.handwriting.available, h.handwriting.available ? t('connected') : t('notConnected')],
  ] : []
  return (
    <Sheet open={open} onClose={onClose} label={t('systemStatus')}>
      <h2><Bi k="systemStatus" /></h2>
      {!h && <Loading k="systemStatus" />}
      {h?.error && <div className="notice err">{t('errorGeneric')}</div>}
      <div className="list">
        {rows.map(([name, ok, label]) => (
          <div key={name} className="item">
            <span className="grow ltr small" style={{ textAlign: 'start' }}>{name}</span>
            <span className={`status ${ok ? 'approved' : label.includes(t('demoMode')) ? 'under_review' : 'new'}`}>{label}</span>
          </div>
        ))}
      </div>
    </Sheet>
  )
}

export default function Home() {
  const { t, settings, pendingText, setPendingText, meta, source, setSource } = useApp()
  const nav = useNavigate()
  const { run, busy, stage } = useTranslate()
  const [text, setText] = useState(pendingText)
  const [menu, setMenu] = useState(false)
  const [bell, setBell] = useState(false)
  const [dialectInfo, setDialectInfo] = useState(false)
  const max = meta?.max_text_chars ?? 2000
  const arabic = /[؀-ۿ]/.test(text)

  useEffect(() => { setPendingText(text) }, [text, setPendingText])

  const tiles: [StringKey, typeof Type, string, boolean][] = [
    ['textTranslation', Type, '/home', false], ['voiceTranslation', Mic, '/voice', false],
    ['imageTranslation', ImageIcon, '/image', false], ['handwriting', PenLine, '/handwriting', true],
  ]
  const submit = () => { if (text.trim() && !busy) run(text) }

  return (
    <div className="phone">
      <header className="topbar">
        <button className="icon-btn" aria-label={t('menu')} onClick={() => setMenu(true)}><Menu size={24} /></button>
        <div className="titles"><span className="logo" style={{ fontSize: 30 }}>ArabLingo</span></div>
        <div className="end"><button className="icon-btn" aria-label={t('notifications')} onClick={() => setBell(true)}><Bell size={22} /></button></div>
      </header>
      <main className="screen">
        <div className="tiles">
          {tiles.map(([k, Icon, to, isNew]) => (
            <button key={k} className={`tile ${to === '/home' ? 'on' : ''} ${isNew ? 'hl' : ''}`} onClick={() => to !== '/home' && nav(to)}>
              {isNew && <span className="badge-new">{t('newBadge')}</span>}
              <Icon size={24} strokeWidth={1.8} />
              <Bi k={k} />
            </button>
          ))}
        </div>
        <LangBar />
        <div className="composer">
          <label className="sr-only" htmlFor="src">{t('typeHere')}</label>
          <textarea
            id="src" dir="auto" className={arabic ? 'arabic' : ''} value={text} maxLength={max}
            placeholder={`${t('typeHere')}\n${settings.ui === 'ar' ? 'Type something...' : 'اكتب النص هنا...'}`}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit() }}
          />
          <div className="tools">
            <button className="icon-btn" aria-label={t('imageTranslation')} onClick={() => nav('/image')}><FileText size={20} /></button>
            <button className="icon-btn" aria-label={t('voiceTranslation')} onClick={() => nav('/voice')}><Mic size={20} /></button>
            <button className="icon-btn hl" aria-label={t('handwriting')} onClick={() => nav('/handwriting')}>
              <PenLine size={20} />
            </button>
            <button className="icon-btn" aria-label={t('takePhoto')} onClick={() => nav('/image?camera=1')}><Camera size={20} /></button>
            <span className="counter">{text.length}/{max}</span>
            <button className="send" aria-label={t('translate')} disabled={!text.trim() || busy} onClick={submit}>
              {busy ? <span className="spinner" style={{ width: 20, height: 20, border: '3px solid #fff', borderTopColor: 'transparent', borderRadius: '50%', display: 'block' }} /> :
                <ArrowRight size={22} style={settings.ui === 'ar' ? { transform: 'scaleX(-1)' } : undefined} />}
            </button>
          </div>
        </div>
        {busy && <Loading k={stage === 'checking' ? 'checkingInput' : 'translating'} />}
        <button className="dialect-card" onClick={() => setDialectInfo(true)}>
          <Bi k="autoDialect" />
          <Sparkles className="sp" size={24} />
        </button>
      </main>
      <BottomNav />
      <MenuDrawer open={menu} onClose={() => setMenu(false)} />
      <StatusSheet open={bell} onClose={() => setBell(false)} />
      <Sheet open={dialectInfo} onClose={() => setDialectInfo(false)} label={t('autoDialect')}>
        <h2><Bi k="autoDialect" /></h2>
        <p className="small">{t('autoDialectHint')}</p>
        <p className="small muted ltr">
          Dialect identification uses the CAMeL Tools MADAR-26 model (25 Arabic cities + MSA) together with a list of dialect-specific words.
          It is not always right — short inputs are especially hard — so the detected dialect is always shown and can be changed.
        </p>
        <div className="row wrap">
          <button className={`chip ${source.dialect === 'auto' ? '' : 'white'}`} onClick={() => setSource({ language: 'ar', dialect: 'auto' })}>{t('autoDetect')}</button>
          <button className="chip white" onClick={() => { setDialectInfo(false); nav('/select/source') }}>{t('changeDialect')}</button>
        </div>
      </Sheet>
    </div>
  )
}
