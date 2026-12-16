import { useEffect, useMemo, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { AlertTriangle, BookText, Copy, Layers, MapPin, MessageSquare, Quote, Share2, Sparkles, Star } from 'lucide-react'
import { api } from '../api/client'
import type { AIData, DiacToken, InputMethod, TranslationResult, WordDetailsResult } from '../api/types'
import { useApp } from '../state/AppContext'
import { Bi, ConfidenceChip, DemoBanner, Loading, MissingNotice, Sheet, SpeakButton, TopBar } from '../components/ui'
import { HomographList, joinTokens, VocalizedText } from '../components/Vocalized'
import { CorrectionButton } from '../components/CorrectionForm'
import { useTranslate } from '../lib/useTranslate'
import type { StringKey } from '../i18n/strings'

export function useResult(id: string | undefined) {
  const { results, remember } = useApp()
  const [r, setR] = useState<TranslationResult | WordDetailsResult | null>(id ? results[id] ?? null : null)
  const [err, setErr] = useState<string | null>(null)
  useEffect(() => {
    if (!id || results[id]) { if (id) setR(results[id]); return }
    api.result(id).then((x) => { remember(x); setR(x) }).catch((e) => setErr(e.message))
  }, [id]) // eslint-disable-line
  return { r, err }
}

export function useFavorite(expression: string | undefined) {
  const [favId, setFavId] = useState<number | null>(null)
  useEffect(() => {
    if (!expression) return
    api.favorites().then((l) => setFavId(l.find((f) => f.expression === expression)?.id ?? null)).catch(() => {})
  }, [expression])
  return { favId, setFavId }
}

export function shareText(title: string, text: string, toast: (s: string) => void, copiedLabel: string) {
  const nav = navigator as Navigator & { share?: (d: ShareData) => Promise<void> }
  if (nav.share) nav.share({ title, text, url: location.href }).catch(() => {})
  else navigator.clipboard?.writeText(`${text}\n${location.href}`).then(() => toast(copiedLabel))
}

export function Section({ icon: Icon, k, children, empty }: { icon?: typeof Star; k: StringKey; children?: React.ReactNode; empty?: boolean }) {
  const { t } = useApp()
  return (
    <div className="sec">
      <div className="head">
        <Bi k={k} />
        {Icon && <Icon size={18} color="var(--green-700)" />}
      </div>
      <div className="body">{empty ? <span className="small muted">{t('noData')}</span> : children}</div>
    </div>
  )
}

export function AiSections({ data, dialect }: { data: AIData; dialect: string | null }) {
  const { t } = useApp()
  return (
    <>
      {data.meaning_in_context && (
        <Section icon={BookText} k="meaningInContext">
          <div dir="auto">{data.meaning_in_context}</div>
          {data.senses.length > 1 && (
            <ul className="small" style={{ paddingInlineStart: 18, margin: '6px 0 0' }}>
              {data.senses.map((s, i) => (
                <li key={i} dir="auto" style={s.is_contextual_choice ? { fontWeight: 700 } : undefined}>
                  {s.vocalized && <span className="ar" lang="ar">{s.vocalized} — </span>}{s.meaning}
                  {s.regions && s.regions.length > 0 && <span className="muted"> ({s.regions.join(', ')})</span>}
                </li>
              ))}
            </ul>
          )}
        </Section>
      )}
      {data.synonyms.length > 0 && (
        <Section icon={Layers} k="synonyms">
          {data.synonyms.map((s, i) => (
            <div key={i} className="reading" style={{ gridTemplateColumns: 'auto 1fr auto' }}>
              <span className="ar-md" lang="ar">{s.vocalized || s.word}</span>
              <span className="small" dir="auto">{s.difference}{s.transliteration && <span className="muted ltr"> · {s.transliteration}</span>}</span>
              <SpeakButton text={s.vocalized || s.word} lang="ar" dialect={dialect} size={18} />
            </div>
          ))}
        </Section>
      )}
      {data.regional_usage.length > 0 && (
        <Section icon={MapPin} k="usageRegions">
          {data.regional_usage.map((u, i) => (
            <div key={i} className="row between small" style={{ padding: '4px 0' }}>
              <span dir="auto"><strong>{u.region}</strong> — {u.meaning}</span>
              <span className={`pill ${u.frequency === 'common' ? 'green' : u.frequency === 'regional' ? 'gold' : ''}`}>{t(`frequency_${u.frequency}` as StringKey)}</span>
            </div>
          ))}
        </Section>
      )}
      {data.examples.length > 0 && (
        <Section icon={Quote} k="examples">
          {data.examples.map((e, i) => (
            <div key={i} className="row" style={{ padding: '4px 0', alignItems: 'flex-start' }}>
              <div className="grow">
                <div className="ar-md" lang="ar">{e.vocalized || e.arabic}</div>
                {e.translation && <div className="small muted" dir="auto">{e.translation}</div>}
              </div>
              <SpeakButton text={e.vocalized || e.arabic} lang="ar" dialect={dialect} size={18} />
            </div>
          ))}
        </Section>
      )}
    </>
  )
}

export function DialectChip({ r, onChange }: { r: TranslationResult | WordDetailsResult; onChange?: () => void }) {
  const { t, settings } = useApp()
  const [open, setOpen] = useState(false)
  const d = r.detection.dialect
  const variety = r.detection.variety
  if (!variety) return null
  const label = d?.variety_label ?? variety
  return (
    <>
      <button className={`chip ${d?.low_confidence ? 'warn' : ''}`} onClick={() => setOpen(true)}>
        {d?.low_confidence && <AlertTriangle size={14} />}
        {t('dialect')}: {label}
        {r.detection.user_override && <span className="s">({settings.ui === 'ar' ? 'يدوي' : 'manual'})</span>}
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} label={t('dialect')}>
        <h2>{t('detectedAs')}: {label}</h2>
        {d && (
          <>
            {d.low_confidence && <div className="notice warn"><AlertTriangle size={16} style={{ flex: 'none' }} /><Bi k="lowConfidence" inline /></div>}
            <div className="small"><strong>{t('dialectDecision')}:</strong> <span className="ltr">{d.decision_reason}</span></div>
            <div className="small mt"><strong>{t('modelSuggestion')}:</strong></div>
            {d.varieties.slice(0, 5).map((v) => (
              <div key={v.variety} className="row small" style={{ margin: '4px 0' }}>
                <span style={{ width: 150 }} className="ltr">{v.label}</span>
                <div className="meter grow"><span style={{ width: `${Math.round(v.score * 100)}%` }} /></div>
                <span className="tiny" style={{ width: 38 }}>{Math.round(v.score * 100)}%</span>
              </div>
            ))}
            <div className="tiny muted ltr">Top cities: {d.top.slice(0, 3).map((c) => `${c.city} ${Math.round(c.score * 100)}%`).join(' · ')}</div>
          </>
        )}
        {onChange && <button className="btn block mt" onClick={() => { setOpen(false); onChange() }}><Bi k="changeDialect" /></button>}
      </Sheet>
    </>
  )
}

export default function Result() {
  const { id } = useParams()
  const { r, err } = useResult(id)
  const { t, toast, setSource } = useApp()
  const nav = useNavigate()
  const { run, busy } = useTranslate()
  const [srcTokens, setSrcTokens] = useState<DiacToken[] | null>(null)
  const result = r as TranslationResult | null
  const { favId, setFavId } = useFavorite(result?.input.text)

  const data = result?.ai.data ?? null
  const src = result?.source_diacritization ?? null
  const srcVocalized = useMemo(() => (src && srcTokens ? joinTokens(src.text, srcTokens) : src?.vocalized ?? null), [src, srcTokens])
  if (err) return <div className="phone"><TopBar title="translationResult" /><div className="screen"><div className="notice err">{err}</div></div></div>
  if (!result) return <div className="phone"><TopBar title="translationResult" /><Loading /></div>

  const inputText = result.input.text
  const isArabicInput = result.detection.language === 'ar'
  const dialect = result.detection.variety ?? null
  const single = !!src && src.tokens.filter((x) => x.status !== 'not_arabic').length === 1
  const translation = data?.translation ?? ''
  const aiOutputSummary = [
    translation && `Translation: ${translation}`,
    srcVocalized && `Vocalized: ${srcVocalized}`,
    result.msa?.vocalized && `MSA: ${result.msa.vocalized}`,
    data?.meaning_in_context && `Meaning: ${data.meaning_in_context}`,
    result.detection.dialect && `Dialect: ${result.detection.dialect.variety_label}`,
  ].filter(Boolean).join('\n') || '(no AI output — local analysis only)'

  const toggleFav = async () => {
    try {
      if (favId) {
        await api.removeFavorite(favId)
        setFavId(null)
        toast(t('removed'))
      } else {
        const f = await api.addFavorite({
          expression: inputText, vocalized: srcVocalized ?? data?.source_vocalized ?? null, translation: translation || null,
          dialect, result_id: result.id,
          details: { meaning: data?.meaning_in_context, msa: result.msa?.vocalized, examples: data?.examples ?? [], regions: data?.regional_usage ?? [], synonyms: data?.synonyms ?? [] },
        })
        setFavId(f.id)
        toast(t('saved'))
      }
    } catch (e) { toast((e as Error).message, 'err') }
  }

  const openWord = (word: string) =>
    nav(`/word?w=${encodeURIComponent(word)}&s=${encodeURIComponent(single ? '' : inputText)}&d=${dialect ?? ''}`)

  const changeDialect = () => {
    setSource({ language: 'ar', dialect: dialect ?? 'auto' })
    nav(`/select/source?return=${encodeURIComponent(`/rerun?text=${encodeURIComponent(inputText)}`)}`)
  }

  return (
    <div className="phone">
      <TopBar title="translationResult" end={<>
        <button className={`icon-btn ${favId ? 'active' : ''}`} aria-label={t('save')} aria-pressed={!!favId} onClick={toggleFav}>
          <Star size={22} fill={favId ? 'currentColor' : 'none'} />
        </button>
        <button className="icon-btn" aria-label={t('share')} onClick={() => shareText('ArabLingo', `${inputText} → ${translation}`, toast, t('copied'))}><Share2 size={21} /></button>
      </>} />
      <main className="screen no-nav">
        {result.demo && <DemoBanner />}
        {result.input_check && ['accepted', 'partially_accepted'].includes(result.input_check.decision) && (
          <div className="notice corrected" role="note" data-testid="corrected-banner">
            <strong><Bi k="correctedInput" inline /></strong>
            <div className="small">
              {t('originalWas')}: <span className="ar" dir="auto">{result.input_check.original_text}</span>
            </div>
            <div className="row wrap" style={{ gap: 6 }}>
              {result.input_check.applied.map((a, i) => (
                <span key={i} className="chip white ar" dir="auto">{a.original} ← {a.suggestion}</span>
              ))}
            </div>
            <button className="btn sm ghost" disabled={busy} style={{ alignSelf: 'flex-start' }}
              onClick={() => run(result.input_check!.original_text, (result.input_check!.input_method ?? result.input.method) as InputMethod, undefined, { skipCheck: true })}>
              {t('translateOriginal')}
            </button>
          </div>
        )}
        <div className="row wrap" style={{ gap: 8 }}>
          {isArabicInput && <DialectChip r={result} onChange={changeDialect} />}
          {data && <ConfidenceChip value={data.confidence} />}
        </div>

        {/* source */}
        <div className="card">
          {src && src.engine ? (
            <div className="row" style={{ alignItems: 'flex-start' }}>
              <div className="grow"><VocalizedText diac={src} big={single} onChange={setSrcTokens} onOpenWord={openWord} /></div>
              <SpeakButton text={srcVocalized || inputText} lang="ar" dialect={dialect} />
            </div>
          ) : (
            <div className="word-hero">
              <div className={isArabicInput ? (single ? 'ar-xl' : 'ar-lg') : 'trans'} dir="auto" lang={isArabicInput ? 'ar' : undefined}>
                {isArabicInput && src ? <VocalizedText diac={src} big={single} onOpenWord={openWord} /> : inputText}
              </div>
              <SpeakButton text={inputText} lang={isArabicInput ? 'ar' : (result.detection.language ?? 'en')} dialect={dialect} />
            </div>
          )}
          {src && (!src.engine || src.engine === 'ai-proposed') && src.notes.length > 0 && (
            <div className="notice warn small"><AlertTriangle size={16} style={{ flex: 'none' }} />
              <details><summary style={{ fontWeight: 400 }}>{src.engine === 'ai-proposed' ? t('aiUnverified') : t('noDiacritizer')}</summary>
                {src.notes.map((n, i) => <div key={i} className="ltr tiny">{n}</div>)}</details></div>
          )}
          {data?.transliteration && <div className="small muted ltr"><Bi k="writtenPronunciation" inline />: {data.transliteration}</div>}
        </div>

        {/* translation */}
        {result.ai.status === 'ok' && data ? (
          <div className="card soft">
            {result.target_diacritization?.vocalized ? (
              <div className="row"><div className="grow"><VocalizedText diac={result.target_diacritization} /></div>
                <SpeakButton text={result.target_diacritization.vocalized} lang="ar" dialect={result.input.target_dialect} /></div>
            ) : (
              <div className="row between">
                <div className="trans" dir="auto">{data.translation_vocalized || translation || '—'}</div>
                <SpeakButton text={data.translation_vocalized || translation} lang={result.input.target_language} dialect={result.input.target_dialect} />
              </div>
            )}
          </div>
        ) : (
          <MissingNotice info={{ message: result.ai.message ?? '', how_to_enable: result.ai.how_to_enable ?? '' }} titleKey={result.ai.status === 'error' ? 'errorGeneric' : 'aiMissingTitle'} />
        )}

        <div className="actions">
          <button className={`icon-btn ${favId ? 'active' : ''}`} aria-label={t('save')} onClick={toggleFav}><Star size={21} fill={favId ? 'currentColor' : 'none'} /></button>
          <button className="icon-btn" aria-label={t('share')} onClick={() => shareText('ArabLingo', `${inputText} → ${translation}`, toast, t('copied'))}><Share2 size={20} /></button>
          <button className="icon-btn" aria-label={t('copy')} onClick={() => navigator.clipboard?.writeText([srcVocalized || inputText, translation].filter(Boolean).join('\n')).then(() => toast(t('copied')))}><Copy size={20} /></button>
          <span className="spacer" />
          <CorrectionButton ctx={{ resultId: result.id, screen: 'translation_result', original: inputText, aiOutput: aiOutputSummary, dialect }} />
        </div>

        {data?.clarification?.needed && (
          <div className="notice warn" role="alert">
            <MessageSquare size={18} style={{ flex: 'none' }} />
            <div>
              <strong>{t('clarifyTitle')}</strong>
              <div dir="auto">{data.clarification.question}</div>
              {data.clarification.interpretations.map((x, i) => (
                <div key={i} className="small" style={{ marginTop: 4 }}>
                  <span className="ar" lang="ar">{x.reading}</span> — <span dir="auto">{x.translation}</span>{x.when && <span className="muted" dir="auto"> ({x.when})</span>}
                </div>
              ))}
            </div>
          </div>
        )}

        {result.msa && result.msa.same_as_input && (
          <Section icon={Sparkles} k="formalArabic">
            <div className="small muted">{t('sameAsInput')}</div>
          </Section>
        )}
        {result.msa && !result.msa.same_as_input && (
          <Section icon={Sparkles} k="formalArabic">
            <div className="row">
              <div className="grow">
                {result.msa.diacritization ? <VocalizedText diac={result.msa.diacritization} /> : <div className="ar-md" lang="ar">{result.msa.vocalized}</div>}
              </div>
              <SpeakButton text={result.msa.vocalized ?? result.msa.text} lang="ar" dialect="msa" />
            </div>
            {result.msa.agreement?.comparable && (
              <div className="tiny muted">
                {t('agreement')}: {Math.round((result.msa.agreement.agree_ratio ?? 0) * 100)}%
                {result.msa.ai_vocalized && result.msa.agreement.agree_ratio !== 1 && <span> · AI: <span className="ar" lang="ar">{result.msa.ai_vocalized}</span></span>}
              </div>
            )}
          </Section>
        )}

        {data && <AiSections data={data} dialect={dialect} />}

        <HomographList groups={result.homographs} aiHomographs={data?.homographs} />

        {single && <button className="btn ghost block mt" onClick={() => openWord(inputText)}><Bi k="openDetails" /></button>}

        <details className="sec">
          <summary className="head" style={{ cursor: 'pointer' }}><Bi k="localAnalysis" /></summary>
          <div className="body small">
            <p className="muted">{t('localAnalysisHint')}</p>
            {src ? (
              <>
                <div className="ltr"><strong>{t('engine')}:</strong> {src.engine ?? '—'}{src.secondary_engine && ` + ${src.secondary_engine}`} · variety: {src.variety}</div>
                <div className="ltr">ambiguous tokens: {src.ambiguous_tokens.length} · AI applied: {String(src.ai_applied)}</div>
                {src.notes.map((n, i) => <div key={i} className="ltr tiny muted">{n}</div>)}
              </>
            ) : <div className="ltr">Non-Arabic input — no Arabic analysis.</div>}
            {result.ai.rejected_choices && result.ai.rejected_choices.length > 0 && (
              <div className="notice warn ltr tiny">Rejected AI choices: {result.ai.rejected_choices.join('; ')}</div>
            )}
            {result.pipeline_error && <div className="notice err ltr tiny">{result.pipeline_error}</div>}
          </div>
        </details>
        {busy && <Loading />}
        <button className="btn soft block mt" disabled={busy} onClick={() => run(inputText, 'text', undefined, { skipCheck: true })}>↻ {t('retry')}</button>
      </main>
    </div>
  )
}
