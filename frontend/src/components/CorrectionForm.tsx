import { useEffect, useState } from 'react'
import { Pencil, Send } from 'lucide-react'
import { api, ApiError } from '../api/client'
import { useApp } from '../state/AppContext'
import { Bi, Field, Sheet } from './ui'
import type { StringKey } from '../i18n/strings'

export const CATEGORIES = ['word_recognition', 'translation', 'meaning', 'diacritics', 'dialect_identification', 'synonym',
  'regional_usage', 'example'] as const

export interface CorrectionContext {
  resultId?: string | null
  screen: 'translation_result' | 'word_details' | 'dictionary'
  original: string
  aiOutput: string
  dialect?: string | null
  category?: string
}

/** "Suggest a Correction – اقتراح تصحيح" button + form (testing-prototype feature for linguistic experts). */
export function CorrectionButton({ ctx }: { ctx: CorrectionContext }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <button className="btn correction" onClick={() => setOpen(true)}>
        <Pencil size={17} />
        <Bi k="suggestCorrection" />
      </button>
      <CorrectionSheet open={open} onClose={() => setOpen(false)} ctx={ctx} />
    </>
  )
}

export function CorrectionSheet({ open, onClose, ctx }: { open: boolean; onClose: () => void; ctx: CorrectionContext }) {
  const { t, toast } = useApp()
  const blank = () => ({
    original_expression: ctx.original, ai_output: ctx.aiOutput, suggested_correction: '', category: ctx.category ?? '',
    corrected_expression: '', notes: '', usage_example: '',
    expert_name: localStorage.getItem('al.expertName') ?? '', expert_contact: localStorage.getItem('al.expertContact') ?? '',
  })
  const [f, setF] = useState(blank)
  const [errs, setErrs] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState(false)

  useEffect(() => { if (open) { setF(blank()); setErrs({}) } }, [open, ctx.original, ctx.aiOutput]) // eslint-disable-line

  const set = (k: keyof ReturnType<typeof blank>) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }))

  const validate = () => {
    const e: Record<string, string> = {}
    if (!f.original_expression.trim()) e.original_expression = t('required')
    if (!f.ai_output.trim()) e.ai_output = t('required')
    if (f.suggested_correction.trim().length < 2) e.suggested_correction = t('required')
    if (!f.category) e.category = t('chooseCategory')
    if (f.expert_contact && f.expert_contact.includes('@') && !/^\S+@\S+\.\S+$/.test(f.expert_contact)) e.expert_contact = 'Invalid email'
    setErrs(e)
    return Object.keys(e).length === 0
  }

  const submit = async () => {
    if (!validate()) return
    setBusy(true)
    try {
      localStorage.setItem('al.expertName', f.expert_name)
      localStorage.setItem('al.expertContact', f.expert_contact)
      await api.submitCorrection({
        ...Object.fromEntries(Object.entries(f).map(([k, v]) => [k, typeof v === 'string' && v.trim() === '' ? null : v])),
        result_id: ctx.resultId ?? null, screen: ctx.screen, dialect: ctx.dialect ?? null,
      })
      toast(t('correctionSent'))
      onClose()
    } catch (e) {
      if (e instanceof ApiError && e.status === 422) setErrs(e.fieldErrors)
      toast(e instanceof Error ? e.message : t('errorGeneric'), 'err')
    } finally {
      setBusy(false)
    }
  }

  return (
    <Sheet open={open} onClose={onClose} label={t('correctionTitle')}>
      <h2><Bi k="correctionTitle" /></h2>
      <p className="small muted">{t('correctionIntro')}</p>
      <Field label={<>1. <Bi k="fOriginal" inline /></>} error={errs.original_expression}>
        <input className="input ar" dir="auto" value={f.original_expression} onChange={set('original_expression')} />
      </Field>
      <Field label={<>2. <Bi k="fAiOutput" inline /></>} error={errs.ai_output}>
        <textarea className="textarea" dir="auto" rows={3} value={f.ai_output} onChange={set('ai_output')} />
      </Field>
      <Field label={<>3. <Bi k="fSuggested" inline /> *</>} error={errs.suggested_correction}>
        <textarea className="textarea" dir="auto" rows={3} value={f.suggested_correction} onChange={set('suggested_correction')} />
      </Field>
      <Field label={<>4. <Bi k="fCategory" inline /> *</>} error={errs.category}>
        <select className="select" value={f.category} onChange={set('category')}>
          <option value="">{t('chooseCategory')}</option>
          {CATEGORIES.map((c) => <option key={c} value={c}>{t(`cat_${c}` as StringKey)}</option>)}
        </select>
      </Field>
      <Field label={<>5. <Bi k="fCorrected" inline /></>} error={errs.corrected_expression}>
        <input className="input ar" dir="auto" value={f.corrected_expression} onChange={set('corrected_expression')}
          placeholder="مثال: عَلَم" />
      </Field>
      <Field label={<>6. <Bi k="fNotes" inline /></>} error={errs.notes}>
        <textarea className="textarea" dir="auto" rows={3} value={f.notes} onChange={set('notes')} />
      </Field>
      <Field label={<>7. <Bi k="fExample" inline /></>} error={errs.usage_example}>
        <input className="input" dir="auto" value={f.usage_example} onChange={set('usage_example')} />
      </Field>
      <div className="row" style={{ gap: 10 }}>
        <div className="grow"><Field label={<Bi k="fExpert" inline />}><input className="input" value={f.expert_name} onChange={set('expert_name')} /></Field></div>
        <div className="grow"><Field label={<Bi k="fContact" inline />} error={errs.expert_contact}><input className="input" dir="ltr" value={f.expert_contact} onChange={set('expert_contact')} /></Field></div>
      </div>
      <button className="btn block mt" onClick={submit} disabled={busy}>
        <span className="row" style={{ gap: 8 }}><Send size={18} />{t('submitCorrection')}</span>
      </button>
    </Sheet>
  )
}
