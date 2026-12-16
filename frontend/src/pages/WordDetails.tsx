import { useEffect, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Star } from 'lucide-react'
import { api } from '../api/client'
import type { WordDetailsResult } from '../api/types'
import { useApp } from '../state/AppContext'
import { Bi, ConfidenceChip, DemoBanner, Loading, MissingNotice, SpeakButton, TopBar } from '../components/ui'
import { HomographList, VocalizedText } from '../components/Vocalized'
import { CorrectionButton } from '../components/CorrectionForm'
import { DialectChip, Section, useFavorite } from './Result'
import type { StringKey } from '../i18n/strings'

type Tab = 'meaning' | 'synonyms' | 'region' | 'examples' | 'readings'

export default function WordDetails() {
  const [sp] = useSearchParams()
  const word = sp.get('w') ?? ''
  const sentence = sp.get('s') || null
  const dialect = sp.get('d') || null
  const { target, settings, t, t2, toast, remember } = useApp()
  const nav = useNavigate()
  const [r, setR] = useState<WordDetailsResult | null>(null)
  const [err, setErr] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>('meaning')
  const { favId, setFavId } = useFavorite(word)

  useEffect(() => {
    if (!word) return
    setR(null)
    api.wordDetails({ word, sentence, dialect: dialect && dialect !== 'auto' ? dialect : null, target_language: target.language === 'ar' ? 'en' : target.language, ui_language: settings.ui })
      .then((x) => { setR(x); remember(x) })
      .catch((e) => setErr(e.message))
  }, [word, sentence, dialect]) // eslint-disable-line

  if (!word) return <div className="phone"><TopBar title="wordDetails" /><div className="screen"><div className="empty">{t('noResults')}</div></div></div>
  if (err) return <div className="phone"><TopBar title="wordDetails" /><div className="screen"><div className="notice err">{err}</div></div></div>
  if (!r) return <div className="phone"><TopBar title="wordDetails" /><Loading k="wordDetails" /></div>

  const data = r.ai.data
  const tok = r.source_diacritization?.tokens.find((x) => x.word === word.split(' ')[0])
  const vocal = tok?.vocalized || data?.senses.find((s) => s.is_contextual_choice)?.vocalized || word
  const det = r.detection.variety ?? null
  const tabs: [Tab, StringKey][] = [['meaning', 'meaning'], ['synonyms', 'synonyms'], ['region', 'region'], ['examples', 'examples'], ['readings', 'readings']]

  const toggleFav = async () => {
    if (favId) { await api.removeFavorite(favId); setFavId(null); toast(t('removed')); return }
    const f = await api.addFavorite({
      expression: word, vocalized: vocal, translation: data?.translation ?? null, dialect: det, result_id: r.id,
      details: { meaning: data?.meaning_in_context, msa: r.msa?.vocalized, examples: data?.examples ?? [], regions: data?.regional_usage ?? [], synonyms: data?.synonyms ?? [] },
    })
    setFavId(f.id)
    toast(t('saved'))
  }

  return (
    <div className="phone">
      <TopBar title="wordDetails" end={<button className={`icon-btn ${favId ? 'active' : ''}`} aria-label={t('save')} onClick={toggleFav}><Star size={22} fill={favId ? 'currentColor' : 'none'} /></button>} />
      <main className="screen no-nav">
        {r.demo && <DemoBanner />}
        <div className="card soft center">
          <div className="row" style={{ justifyContent: 'center' }}>
            <span className="ar-xl" lang="ar">{vocal}</span>
            <SpeakButton text={vocal} lang="ar" dialect={det} />
          </div>
          {data?.translation && <div className="trans" dir="auto">{data.translation}</div>}
          {data?.transliteration && <div className="small muted ltr">{data.transliteration}</div>}
          <div className="row wrap" style={{ justifyContent: 'center', gap: 6, marginTop: 6 }}>
            <DialectChip r={r} />
            {data && <ConfidenceChip value={data.confidence} />}
          </div>
          {sentence && (
            <div className="small mt"><span className="muted">{t('sentence')}: </span>
              {r.source_diacritization?.vocalized ? <span className="ar" lang="ar">{r.source_diacritization.vocalized}</span> : <span className="ar" lang="ar">{sentence}</span>}
            </div>
          )}
        </div>
        {r.ai.status !== 'ok' && <MissingNotice info={{ message: r.ai.message ?? '', how_to_enable: r.ai.how_to_enable ?? '' }} titleKey="aiMissingTitle" />}

        <div className="tabs underline" role="tablist">
          {tabs.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'on' : ''} onClick={() => setTab(k)}>
              {t(label)}{settings.showSecondary && <span className="s">{t2(label)}</span>}
            </button>
          ))}
        </div>

        {tab === 'meaning' && (
          <>
            <Section k="meaningInContext" empty={!data?.meaning_in_context && !data?.senses.length}>
              {data?.meaning_in_context && <div dir="auto">{data.meaning_in_context}</div>}
              {data?.senses.map((s, i) => (
                <div key={i} className={`reading ${s.is_contextual_choice ? 'fit' : ''}`} style={{ gridTemplateColumns: 'auto 1fr' }}>
                  <span className="ar-md" lang="ar">{s.vocalized ?? ''}</span>
                  <span className="small" dir="auto">{s.meaning}{s.translation && <span className="muted"> — {s.translation}</span>}</span>
                </div>
              ))}
            </Section>
            {r.msa && (
              <Section k="formalArabic">
                <div className="row"><span className="ar-md grow" lang="ar">{r.msa.vocalized}</span><SpeakButton text={r.msa.vocalized ?? r.msa.text} lang="ar" dialect="msa" /></div>
              </Section>
            )}
            {!data && r.homographs.length > 0 && <p className="small muted">{t('needsAi')} — {t('readings')} ↓</p>}
          </>
        )}
        {tab === 'synonyms' && (
          <Section k="synonyms" empty={!data?.synonyms.length}>
            {data?.synonyms.map((s, i) => (
              <div key={i} className="reading">
                <span className="ar-md" lang="ar">{s.vocalized || s.word}</span>
                <span className="small" dir="auto">{s.difference}{s.transliteration && <span className="muted ltr"> · {s.transliteration}</span>}</span>
                <SpeakButton text={s.vocalized || s.word} lang="ar" dialect={det} size={18} />
              </div>
            ))}
          </Section>
        )}
        {tab === 'region' && (
          <Section k="usageRegions" empty={!data?.regional_usage.length}>
            {data?.regional_usage.map((u, i) => (
              <div key={i} className="row between small" style={{ padding: '6px 0', borderBottom: '1px dashed var(--line)' }}>
                <span dir="auto"><strong>{u.region}</strong><br />{u.meaning}</span>
                <span className={`pill ${u.frequency === 'common' ? 'green' : 'gold'}`}>{t(`frequency_${u.frequency}` as StringKey)}</span>
              </div>
            ))}
          </Section>
        )}
        {tab === 'examples' && (
          <Section k="examples" empty={!data?.examples.length}>
            {data?.examples.map((e, i) => (
              <div key={i} className="row" style={{ padding: '6px 0', alignItems: 'flex-start' }}>
                <div className="grow"><div className="ar-md" lang="ar">{e.vocalized || e.arabic}</div><div className="small muted" dir="auto">{e.translation}</div></div>
                <SpeakButton text={e.vocalized || e.arabic} lang="ar" dialect={det} size={18} />
              </div>
            ))}
          </Section>
        )}
        {tab === 'readings' && (
          <>
            {r.source_diacritization?.engine && <div className="card"><div className="section-title"><Bi k="diacritization" /></div><VocalizedText diac={r.source_diacritization} /></div>}
            <HomographList groups={r.homographs} aiHomographs={data?.homographs} />
            {!r.homographs.length && !data?.homographs.length && <div className="empty">{t('noData')}</div>}
          </>
        )}

        <div className="row mt" style={{ justifyContent: 'space-between' }}>
          <button className="btn soft sm" onClick={() => nav(`/dictionary?q=${encodeURIComponent(word)}`)}><Bi k="dictionary" inline /></button>
          <CorrectionButton ctx={{
            resultId: r.id, screen: 'word_details', original: sentence ? `${word} (${sentence})` : word, dialect: det,
            aiOutput: [data?.translation && `Translation: ${data.translation}`, `Vocalized: ${vocal}`, data?.meaning_in_context && `Meaning: ${data.meaning_in_context}`]
              .filter(Boolean).join('\n'),
          }} />
        </div>
      </main>
    </div>
  )
}
