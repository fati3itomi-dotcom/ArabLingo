import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import type { InputMethod } from '../api/types'
import { askCorrection } from './inputCheck'
import { useApp } from '../state/AppContext'

export interface RunOptions {
  /** Skip the input check (the user already decided, e.g. "translate my original text instead"). */
  skipCheck?: boolean
  /** OCR word confidences from /api/ocr, so low-confidence words get a closer look. */
  ocrWords?: { text: string; confidence: number | null }[] | null
  ocrConfidence?: number | null
}

/** Check the input ("Did you mean…?"), then run a translation and open the result screen.
 *  The check never changes the text by itself and never blocks translation: if it fails or is
 *  uncertain, the original text is translated. */
export function useTranslate() {
  const { source, target, settings, remember, toast, t } = useApp()
  const nav = useNavigate()
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState<'idle' | 'checking' | 'translating'>('idle')

  const run = async (text: string, method: InputMethod = 'text', dialectOverride?: string, opts: RunOptions = {}) => {
    const clean = text.trim()
    if (!clean) return
    setBusy(true)
    const sourceDialect = dialectOverride ?? (source.language === 'ar' ? source.dialect || 'auto' : 'auto')
    const sourceLanguage = source.language === 'ar' ? 'ar' : source.language
    let finalText = clean
    let checkId: string | null = null
    try {
      if (!opts.skipCheck) {
        setStage('checking')
        try {
          const c = await api.checkInput({
            text: clean, input_method: method, source_language: sourceLanguage, source_dialect: sourceDialect,
            ui_language: settings.ui, ocr_words: opts.ocrWords ?? null, ocr_confidence: opts.ocrConfidence ?? null,
          })
          if (c.status === 'suggestions' && c.id && c.suggestions.length) {
            const d = await askCorrection(c)
            if (d.action === 'cancel') {
              api.inputDecision(c.id, { decision: 'dismiss' }).catch(() => undefined)
              return
            }
            checkId = c.id
            finalText = d.text
            await api.inputDecision(c.id, d.action === 'accept'
              ? { decision: 'accept', accepted_indices: d.indices, replacements: d.replacements }
              : { decision: 'keep_original' }).catch(() => undefined)
          }
        } catch {
          // the checker is an aid, never a gate: translate the original text
        }
      }
      setStage('translating')
      const r = await api.translate({
        text: finalText,
        input_method: method,
        source_language: sourceLanguage,
        source_dialect: sourceDialect,
        target_language: target.language,
        target_dialect: target.language === 'ar' ? target.dialect || 'msa' : null,
        ui_language: settings.ui,
        input_check_id: checkId,
      })
      remember(r)
      nav(`/result/${r.id}`)
      return r
    } catch (e) {
      const msg = e instanceof ApiError && e.status === 422
        ? Object.values(e.fieldErrors).join(' · ') || e.message
        : e instanceof Error ? e.message : t('errorGeneric')
      toast(msg, 'err')
    } finally {
      setBusy(false)
      setStage('idle')
    }
  }
  return { run, busy, stage }
}

export function langLabel(code: string, dialect: string | null, ui: 'ar' | 'en', meta: ReturnType<typeof useApp>['meta']) {
  if (code === 'ar') {
    if (!dialect || dialect === 'auto') return ui === 'ar' ? ['العربية', '(أي لهجة)'] : ['Arabic', '(any dialect)']
    const d = meta?.dialects.find((x) => x.code === dialect)
    return d ? (ui === 'ar' ? [d.native, d.name] : [d.name, d.native]) : ['العربية', dialect]
  }
  const l = meta?.languages.find((x) => x.code === code)
  return l ? (ui === 'ar' ? [l.native === 'English' ? 'الإنجليزية' : l.native, l.name] : [l.name, l.native]) : [code, '']
}
