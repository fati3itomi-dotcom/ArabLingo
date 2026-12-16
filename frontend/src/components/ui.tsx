import { useEffect, useRef, useState, type ReactNode } from 'react'
import { NavLink, useNavigate } from 'react-router-dom'
import {
  ArrowLeft, BookOpen, FlaskConical, Home, Loader2, PlugZap, Settings, Star, Volume2,
} from 'lucide-react'
import { useApp } from '../state/AppContext'
import type { StringKey } from '../i18n/strings'
import { speak } from '../lib/speech'
import type { MissingIntegration } from '../api/types'

/** Bilingual label: primary UI language + the other language underneath (as in the design). */
export function Bi({ k, inline = false, className = '' }: { k: StringKey; inline?: boolean; className?: string }) {
  const { t, t2, settings } = useApp()
  return (
    <span className={`bi ${inline ? 'inline' : ''} ${className}`}>
      {t(k)}
      {settings.showSecondary && <span className="s" lang={settings.ui === 'ar' ? 'en' : 'ar'}>{t2(k)}</span>}
    </span>
  )
}

export function TopBar({ title, end, back = true, onBack, wide = false }: {
  title: StringKey | ReactNode; end?: ReactNode; back?: boolean; onBack?: () => void; wide?: boolean
}) {
  const nav = useNavigate()
  const { t, t2, settings } = useApp()
  return (
    <header className={`topbar ${wide ? 'wide' : ''}`}>
      <div>
        {back && (
          <button className="icon-btn" aria-label={t('back')} onClick={onBack ?? (() => (history.length > 1 ? nav(-1) : nav('/home')))}>
            <ArrowLeft size={22} className={settings.ui === 'ar' ? 'flip-ltr' : ''} style={settings.ui === 'ar' ? { transform: 'scaleX(-1)' } : undefined} />
          </button>
        )}
      </div>
      <div className="titles">
        {typeof title === 'string' ? (
          <>
            <h1>{t(title as StringKey)}</h1>
            {settings.showSecondary && <div className="sub">{t2(title as StringKey)}</div>}
          </>
        ) : title}
      </div>
      <div className="end">{end}</div>
    </header>
  )
}

export function BottomNav() {
  const { t, t2, settings } = useApp()
  const items: [string, StringKey, typeof Home][] = [
    ['/home', 'home', Home], ['/favorites', 'favorites', Star], ['/dictionary', 'dictionary', BookOpen], ['/settings', 'settings', Settings],
  ]
  return (
    <nav className="bottom-nav" aria-label="Main">
      {items.map(([to, k, Icon]) => (
        <NavLink key={to} to={to} className={({ isActive }) => (isActive ? 'active' : '')}>
          <Icon size={22} strokeWidth={1.8} />
          <span>{t(k)}</span>
          {settings.showSecondary && <span className="s">{t2(k)}</span>}
        </NavLink>
      ))}
    </nav>
  )
}

export function Sheet({ open, onClose, children, label }: { open: boolean; onClose: () => void; children: ReactNode; label: string }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    ref.current?.focus()
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="overlay" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={label} tabIndex={-1} ref={ref} onClick={(e) => e.stopPropagation()}>
        <div className="grab" />
        {children}
      </div>
    </div>
  )
}

export function Loading({ k = 'translating' }: { k?: StringKey }) {
  return (
    <div className="loading" role="status">
      <Loader2 className="spinner" size={30} />
      <Bi k={k} />
    </div>
  )
}

export function DemoBanner() {
  return (
    <div className="notice demo" role="note">
      <FlaskConical size={18} style={{ flex: 'none' }} />
      <Bi k="demoBanner" />
    </div>
  )
}

export function MissingNotice({ info, titleKey = 'integrationMissing' }: { info: Pick<MissingIntegration, 'message' | 'how_to_enable'>; titleKey?: StringKey }) {
  const { t } = useApp()
  return (
    <div className="notice missing" role="note">
      <PlugZap size={18} style={{ flex: 'none', marginTop: 2 }} />
      <div>
        <strong>{t(titleKey)}</strong>
        <div className="ltr" style={{ textAlign: 'start' }}>{info.message}</div>
        {info.how_to_enable && (
          <details>
            <summary>{t('howToEnable')}</summary>
            <div className="ltr small">{info.how_to_enable}</div>
          </details>
        )}
      </div>
    </div>
  )
}

export function SpeakButton({ text, lang, dialect = null, size = 22 }: { text: string; lang: string; dialect?: string | null; size?: number }) {
  const { settings, toast, t } = useApp()
  const [busy, setBusy] = useState(false)
  return (
    <button
      className="icon-btn" aria-label={t('listen')} title={t('listen')} disabled={!text || busy}
      onClick={async () => {
        setBusy(true)
        const mode = await speak(text, lang, dialect, settings.speechRate)
        setBusy(false)
        if (mode === 'none') toast(t('noVoice'), 'warn')
        else if (mode === 'device' && lang === 'ar' && dialect && dialect !== 'msa' && !sessionStorage.getItem('al.voiceNote')) {
          sessionStorage.setItem('al.voiceNote', '1')
          toast(t('deviceVoice'), 'warn')
        }
      }}
    >
      {busy ? <Loader2 size={size} className="spinner" /> : <Volume2 size={size} />}
    </button>
  )
}

export function Toasts() {
  const { toasts } = useApp()
  return (
    <div className="toasts" aria-live="polite">
      {toasts.map((x) => <div key={x.id} className={`toast ${x.tone}`}>{x.text}</div>)}
    </div>
  )
}

export function Field({ label, error, children, hint }: { label: ReactNode; error?: string; children: ReactNode; hint?: ReactNode }) {
  return (
    <div className={`field ${error ? 'has-err' : ''}`}>
      <label>{label}</label>
      {children}
      {hint && <div className="tiny muted">{hint}</div>}
      {error && <div className="err" role="alert">{error}</div>}
    </div>
  )
}

export function LogoMark({ size = 92 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 100 100" aria-hidden="true">
      <path d="M50 8c-4 10-26 16-26 38v7h52v-7C76 24 54 18 50 8z" fill="#1f5a3c" />
      <circle cx="50" cy="6" r="3.2" fill="#1f5a3c" />
      <rect x="18" y="56" width="64" height="9" rx="3" fill="#1f5a3c" />
      <path d="M38 65v22h24V65" fill="none" stroke="#1f5a3c" strokeWidth="7" />
      <path d="M42 78c0-7 16-7 16 0" fill="none" stroke="#1f5a3c" strokeWidth="4" />
    </svg>
  )
}

export function Skyline() {
  return (
    <svg className="skyline" viewBox="0 0 480 260" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
      <g fill="#bcd3bb" opacity=".7">
        <rect x="40" y="120" width="10" height="110" /><circle cx="45" cy="114" r="7" />
        <path d="M70 230v-70c0-14 34-14 34 0v70z" /><rect x="120" y="90" width="12" height="140" /><path d="M126 70l8 20h-16z" />
        <path d="M150 230v-50c0-20 50-20 50 0v50z" /><rect x="300" y="100" width="12" height="130" /><path d="M306 80l8 20h-16z" />
        <path d="M330 230v-60c0-18 44-18 44 0v60z" /><rect x="400" y="130" width="10" height="100" /><circle cx="405" cy="124" r="6" />
      </g>
      <path d="M0 200c80-30 160-10 240 6s170 10 240-20v74H0z" fill="#cfe0cf" />
      <path d="M0 230c90-24 170-4 250 8s160 2 230-18v40H0z" fill="#b8d2b6" />
    </svg>
  )
}

export function ConfidenceChip({ value }: { value: number | null | undefined }) {
  if (value == null) return null
  const k: StringKey = value >= 0.75 ? 'highConfidence' : value >= 0.5 ? 'mediumConfidence' : 'lowConfidence'
  return <span className={`chip ${value >= 0.75 ? '' : value >= 0.5 ? 'gold' : 'warn'}`}><Bi k={k} inline /></span>
}
