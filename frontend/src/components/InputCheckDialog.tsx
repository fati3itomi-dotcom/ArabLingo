import { useCallback, useEffect, useMemo, useState } from 'react'
import { SpellCheck2 } from 'lucide-react'
import type { InputCheckResult } from '../api/types'
import { STRINGS, type StringKey } from '../i18n/strings'
import { applySuggestions, onCorrectionRequest, segments, type InputDecision } from '../lib/inputCheck'
import { useApp } from '../state/AppContext'
import { Bi, Sheet } from './ui'

/** "Did you mean…?" — shows the original input next to the suggested correction.
 *  The user accepts (all or some suggestions, or an alternative) or keeps the original text.
 *  Closing the dialog goes back to editing; nothing is ever changed without an explicit choice. */
export default function InputCheckDialog() {
  const { t, settings } = useApp()
  const [check, setCheck] = useState<InputCheckResult | null>(null)
  const [resolver, setResolver] = useState<((d: InputDecision) => void) | null>(null)
  const [chosen, setChosen] = useState<Set<number>>(new Set())
  const [repl, setRepl] = useState<Record<number, string>>({})

  useEffect(() => {
    onCorrectionRequest((c, resolve) => {
      setCheck(c)
      setChosen(new Set(c.suggestions.map((s) => s.index)))
      setRepl({})
      setResolver(() => resolve)
    })
    return () => onCorrectionRequest(null)
  }, [])

  const finish = useCallback((d: InputDecision) => {
    resolver?.(d)
    setCheck(null)
    setResolver(null)
  }, [resolver])

  const corrected = useMemo(
    () => (check ? applySuggestions(check.original_text, check.suggestions, chosen, repl) : ''),
    [check, chosen, repl])
  if (!check) return null
  const many = check.suggestions.length > 1
  const arText = /[؀-ۿ]/.test(check.original_text + corrected)
  const srcKey = (s: string): StringKey => (s === 'ai' ? 'srcAi' : s === 'local+ai' ? 'srcBoth' : 'srcLocal')

  const toggle = (i: number) => setChosen((x) => {
    const n = new Set(x)
    if (n.has(i)) n.delete(i)
    else n.add(i)
    return n
  })

  return (
    <Sheet open onClose={() => finish({ action: 'cancel' })} label={t('didYouMean')}>
      <div className="icheck">
        <h2 className="row" style={{ gap: 8 }}><SpellCheck2 size={20} className="icon" /><Bi k="didYouMean" inline /></h2>
        <p className="small muted" style={{ margin: '2px 0 10px' }}>{t('inputUnchanged')}</p>

        <div className="icheck-compare">
          <div className="icheck-box orig">
            <div className="tiny muted"><Bi k="yourInput" inline /></div>
            <p className={arText ? 'ar' : ''} dir="auto" data-testid="icheck-original">
              {segments(check.original_text, check.suggestions).map((g, i) =>
                g.sug ? <mark key={i} className="bad">{g.text}</mark> : <span key={i}>{g.text}</span>)}
            </p>
          </div>
          <div className="icheck-box sugg">
            <div className="tiny muted"><Bi k="suggestedInput" inline /></div>
            <p className={arText ? 'ar' : ''} dir="auto" data-testid="icheck-suggested">{corrected}</p>
          </div>
        </div>

        <ul className="icheck-list">
          {check.suggestions.map((s) => {
            const on = chosen.has(s.index)
            const current = repl[s.index] ?? s.suggestion
            return (
              <li key={s.index} className={on ? 'on' : ''}>
                <div className="row wrap" style={{ gap: 8, alignItems: 'center' }}>
                  {many && (
                    <label className="row" style={{ gap: 6 }}>
                      <input type="checkbox" checked={on} onChange={() => toggle(s.index)} aria-label={t('applyThis')} />
                    </label>
                  )}
                  <span className="ar strike" dir="auto">{s.original}</span>
                  <span aria-hidden>{settings.ui === 'ar' ? '←' : '→'}</span>
                  <strong className="ar ok" dir="auto">{current}</strong>
                  <span className="chip white">{`errType_${s.error_type}` in STRINGS ? t(`errType_${s.error_type}` as StringKey) : s.error_type}</span>
                </div>
                {s.reason && <div className="small" style={{ marginTop: 4 }}>{s.reason}</div>}
                <div className="tiny muted" style={{ marginTop: 2 }}>
                  {t('confidenceLabel')}: {Math.round(s.confidence * 100)}% · {t(srcKey(s.source))}
                </div>
                {s.alternatives.length > 0 && (
                  <div className="row wrap" style={{ gap: 6, marginTop: 6 }}>
                    <span className="tiny muted">{t('otherOptions')}:</span>
                    {[s.suggestion, ...s.alternatives].filter((a) => a !== current).map((a) => (
                      <button key={a} className="chip white ar" dir="auto"
                        onClick={() => { setRepl((r) => ({ ...r, [s.index]: a })); setChosen((x) => new Set(x).add(s.index)) }}>{a}</button>
                    ))}
                  </div>
                )}
              </li>
            )
          })}
        </ul>

        <button className="btn block" disabled={chosen.size === 0} data-testid="icheck-accept"
          onClick={() => finish({ action: 'accept', indices: [...chosen], replacements: repl, text: corrected })}>
          <Bi k="useCorrection" />
        </button>
        <button className="btn ghost block mt" data-testid="icheck-keep"
          onClick={() => finish({ action: 'keep', text: check.original_text })}>
          <Bi k="keepOriginal" />
        </button>
        <button className="btn sm" style={{ background: 'transparent', color: 'var(--ink-2)', margin: '8px auto 0', display: 'flex' }}
          onClick={() => finish({ action: 'cancel' })}>{t('backToEditing')}</button>
      </div>
    </Sheet>
  )
}
