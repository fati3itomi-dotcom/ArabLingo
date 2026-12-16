import { useState } from 'react'
import { Check, Info } from 'lucide-react'
import type { Candidate, Diacritization, DiacToken, HomographGroup } from '../api/types'
import { useApp } from '../state/AppContext'
import { Bi, Sheet, SpeakButton } from './ui'

const AMBIG = new Set(['ambiguous', 'engines_disagree'])

/** Rebuild the sentence from (possibly user-modified) tokens, keeping spacing/punctuation. */
export function joinTokens(text: string, tokens: DiacToken[]): string {
  let out = ''
  let pos = 0
  for (const t of tokens) {
    const i = text.indexOf(t.word, pos)
    if (i < 0) continue
    out += text.slice(pos, i) + t.vocalized
    pos = i + t.word.length
  }
  return out + text.slice(pos)
}

/**
 * Fully vocalized text where every word is a button. Ambiguous words (several readings the
 * engines could not separate) are underlined; tapping any word shows all candidate readings
 * with their meaning and lets the user pick one.
 */
export function VocalizedText({ diac, big = false, onChange, onOpenWord }: {
  diac: Diacritization; big?: boolean; onChange?: (tokens: DiacToken[]) => void; onOpenWord?: (word: string) => void
}) {
  const { t } = useApp()
  const [tokens, setTokens] = useState<DiacToken[]>(diac.tokens)
  const [open, setOpen] = useState<DiacToken | null>(null)
  const hasAmb = tokens.some((x) => AMBIG.has(x.status) && x.source === 'engine')

  const choose = (tok: DiacToken, c: Candidate) => {
    const next = tokens.map((x) => (x.index === tok.index ? { ...x, vocalized: c.diac, source: 'user' as const } : x))
    setTokens(next)
    onChange?.(next)
    setOpen(null)
  }

  const cls = (x: DiacToken) => {
    if (x.status === 'not_arabic') return 'tok'
    if (x.source === 'user') return 'tok user'
    if (x.source === 'ai') return 'tok ai'
    if (x.source === 'ai_unverified') return 'tok ai_unverified'
    if (AMBIG.has(x.status)) return 'tok amb'
    if (x.status === 'unknown_word' || x.status === 'no_model') return 'tok unk'
    return 'tok'
  }

  let pos = 0
  const parts: React.ReactNode[] = []
  tokens.forEach((x) => {
    const i = diac.text.indexOf(x.word, pos)
    if (i < 0) return
    if (i > pos) parts.push(diac.text.slice(pos, i))
    parts.push(
      x.status === 'not_arabic'
        ? <span key={x.index}>{x.vocalized}</span>
        : <button key={x.index} className={cls(x)} onClick={() => setOpen(x)} aria-label={`${x.vocalized} — ${t('chooseReading')}`}>{x.vocalized}</button>,
    )
    pos = i + x.word.length
  })
  if (pos < diac.text.length) parts.push(diac.text.slice(pos))

  return (
    <div>
      <div className={`tokens ${big ? 'big' : ''}`} lang="ar">{parts}</div>
      <div className="legend">
        {hasAmb && <span><i style={{ background: 'var(--gold)' }} />{t('tapAmbiguous')}</span>}
        {tokens.some((x) => x.source === 'ai') && <span><i style={{ background: 'var(--green-500)' }} />{t('aiChoice')}</span>}
        {tokens.some((x) => x.source === 'user') && <span><i style={{ background: '#6b56d6' }} />{t('userChoice')}</span>}
        {tokens.some((x) => x.source === 'ai_unverified') && <span><i style={{ background: '#c0892a' }} />{t('aiUnverified')}</span>}
      </div>
      <Sheet open={!!open} onClose={() => setOpen(null)} label={t('chooseReading')}>
        {open && (
          <ReadingPicker tok={open} onPick={(c) => choose(open, c)} onOpenWord={onOpenWord ? () => { setOpen(null); onOpenWord(open.word) } : undefined} />
        )}
      </Sheet>
    </div>
  )
}

function sourceLabel(src: string) {
  return { camel: 'CAMeL BERT', mishkal: 'Mishkal', analyzer: 'CAMeL analyzer' }[src] ?? src
}

function ReadingPicker({ tok, onPick, onOpenWord }: { tok: DiacToken; onPick: (c: Candidate) => void; onOpenWord?: () => void }) {
  const { t } = useApp()
  // one row per distinct lemma (the meaning), keep the engine-ranked vocalization
  const seen = new Set<string>()
  const rows = tok.candidates.filter((c) => {
    const k = `${c.lemma}|${c.pos}|${c.lemma ? '' : c.diac}`
    if (seen.has(k)) return false
    seen.add(k)
    return true
  })
  return (
    <div>
      <div className="row between">
        <div>
          <div className="ar-lg" lang="ar">{tok.vocalized}</div>
          <div className="small muted"><Bi k="chooseReading" inline /></div>
        </div>
        <SpeakButton text={tok.vocalized} lang="ar" />
      </div>
      {tok.reason && <div className="notice warn"><Info size={16} style={{ flex: 'none' }} /><span className="ltr">{tok.reason}</span></div>}
      {tok.note && <div className="notice missing"><Info size={16} style={{ flex: 'none' }} /><span className="ltr">{tok.note}</span></div>}
      {rows.length === 0 && <div className="empty">{t('unknownWord')}</div>}
      <div className="list">
        {rows.map((c) => {
          const current = c.diac === tok.vocalized || (tok.source === 'engine' && c.diac === tok.engine_choice)
          return (
            <button key={c.id} className="item" onClick={() => onPick(c)}>
              <span className="ar-md" lang="ar" style={{ minWidth: 70 }}>{c.diac}</span>
              <span className="grow" style={{ textAlign: 'start' }}>
                {c.gloss && <span className="ltr small" style={{ display: 'block' }}>{c.gloss}</span>}
                <span className="tiny muted ltr" style={{ display: 'block' }}>
                  {[c.pos, c.lemma && `lemma ${c.lemma}`].filter(Boolean).join(' · ')}
                </span>
                <span className="tiny muted">{c.sources.map(sourceLabel).join(' + ')}</span>
              </span>
              {current && <Check size={18} color="var(--green-800)" />}
            </button>
          )
        })}
      </div>
      {onOpenWord && <button className="btn ghost block" onClick={onOpenWord}><Bi k="openDetails" /></button>}
    </div>
  )
}

/** Same letters, different pronunciation & meaning — from the morphology DB (+ AI explanations when available). */
export function HomographList({ groups, aiHomographs }: {
  groups: HomographGroup[]; aiHomographs?: { vocalized: string; meaning: string; transliteration?: string | null; example?: string | null; example_translation?: string | null; fits_context?: boolean | null }[]
}) {
  const { t } = useApp()
  if (!groups.length && !aiHomographs?.length) return null
  return (
    <div className="sec white">
      <div className="head"><Bi k="homographs" /></div>
      <div className="tiny muted">{t('homographsHint')}</div>
      {aiHomographs && aiHomographs.length > 0 && (
        <div className="body">
          {aiHomographs.map((h, i) => (
            <div key={i} className={`reading ${h.fits_context ? 'fit' : ''}`}>
              <span className="ar-md" lang="ar">{h.vocalized}</span>
              <span>
                <span className="ltr small" style={{ display: 'block' }}>{h.meaning}{h.transliteration && <span className="muted"> · {h.transliteration}</span>}</span>
                {h.example && <span className="ar small" lang="ar" style={{ display: 'block' }}>{h.example}</span>}
                {h.example_translation && <span className="tiny muted ltr" style={{ display: 'block' }}>{h.example_translation}</span>}
              </span>
              <span>{h.fits_context && <span className="pill green">{t('fitsContext')}</span>}</span>
            </div>
          ))}
        </div>
      )}
      {groups.map((g) => (
        <div key={g.index} className="body">
          <div className="tiny muted">{t('morphReadings')}: <span className="ar" lang="ar">{g.word}</span></div>
          {g.readings.slice(0, 8).map((r, i) => (
            <div key={i} className="reading">
              <span className="ar-md" lang="ar">{r.diac}</span>
              <span className="ltr small">{r.gloss || '—'}<span className="tiny muted" style={{ display: 'block' }}>{r.pos_label}</span></span>
              <SpeakButton text={r.diac} lang="ar" size={18} />
            </div>
          ))}
          <div className="tiny muted ltr">{g.source}</div>
        </div>
      ))}
    </div>
  )
}
