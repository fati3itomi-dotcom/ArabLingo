import { useMemo, useState } from 'react'
import { useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { Search } from 'lucide-react'
import { useApp } from '../state/AppContext'
import { Bi, TopBar } from '../components/ui'

export default function LanguageSelect() {
  const { which = 'source' } = useParams()
  const [sp] = useSearchParams()
  const returnTo = sp.get('return')
  const { meta, source, target, setSource, setTarget, t, settings } = useApp()
  const nav = useNavigate()
  const cur = which === 'source' ? source : target
  const [tab, setTab] = useState<'ar' | 'other'>(cur.language === 'ar' ? 'ar' : 'other')
  const [q, setQ] = useState('')
  const [sel, setSel] = useState<{ language: string; dialect: string | null }>(cur)

  const dialects = useMemo(() => {
    const list = [...(which === 'source' ? [{ code: 'auto', name: 'Auto-detect dialect', native: 'اكتشاف تلقائي للهجة', diacritizer: true }] : []),
      ...(meta?.dialects ?? [])]
    return list.filter((d) => !q || d.name.toLowerCase().includes(q.toLowerCase()) || d.native.includes(q))
  }, [meta, q, which])
  const langs = useMemo(() => (meta?.languages ?? []).filter((l) => l.code !== 'ar')
    .filter((l) => !q || l.name.toLowerCase().includes(q.toLowerCase()) || l.native.includes(q)), [meta, q])

  const confirm = () => {
    const v = { language: sel.language, dialect: sel.language === 'ar' ? sel.dialect || (which === 'source' ? 'auto' : 'msa') : null }
    if (which === 'source') setSource(v)
    else setTarget(v)
    if (returnTo) nav(returnTo, { replace: true })
    else nav(-1)
  }

  return (
    <div className="phone">
      <TopBar title="selectLanguage" />
      <main className="screen no-nav">
        <div className="searchbox">
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('searchLanguage')} aria-label={t('searchLanguage')} />
          <Search size={18} />
        </div>
        <div className="tabs mt" role="tablist">
          <button role="tab" aria-selected={tab === 'ar'} className={tab === 'ar' ? 'on' : ''} onClick={() => setTab('ar')}><Bi k="arabicDialects" /></button>
          <button role="tab" aria-selected={tab === 'other'} className={tab === 'other' ? 'on' : ''} onClick={() => setTab('other')}><Bi k="otherLanguages" /></button>
        </div>
        <div className="list" role="radiogroup">
          {tab === 'ar' && dialects.map((d) => {
            const on = sel.language === 'ar' && (sel.dialect || 'auto') === d.code
            return (
              <button key={d.code} role="radio" aria-checked={on} className={`radio-item ${on ? 'on' : ''}`} onClick={() => setSel({ language: 'ar', dialect: d.code })}>
                <span className="radio-dot" />
                <span className="grow">
                  <strong>{settings.ui === 'ar' ? d.native : d.name}</strong>
                  <span className="tiny muted" style={{ display: 'block' }}>{settings.ui === 'ar' ? d.name : d.native}</span>
                </span>
                {d.code !== 'auto' && !d.diacritizer && <span className="pill" title={t('noDiacritizer')}>no auto-tashkeel</span>}
              </button>
            )
          })}
          {tab === 'other' && langs.map((l) => {
            const on = sel.language === l.code
            return (
              <button key={l.code} role="radio" aria-checked={on} className={`radio-item ${on ? 'on' : ''}`} onClick={() => setSel({ language: l.code, dialect: null })}>
                <span className="radio-dot" />
                <span className="grow"><strong>{l.native}</strong><span className="tiny muted" style={{ display: 'block' }}>{l.name}</span></span>
              </button>
            )
          })}
        </div>
        <button className="btn block" onClick={confirm}>{t('confirm')}<span className="s">{settings.ui === 'ar' ? 'Confirm' : 'تأكيد'}</span></button>
      </main>
    </div>
  )
}
