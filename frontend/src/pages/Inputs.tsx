import { useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Camera, Check, Info, Mic, Pause, Play, ScanText, Square, Undo2, Upload, X } from 'lucide-react'
import { api, ApiError } from '../api/client'
import type { MissingIntegration } from '../api/types'
import { useApp } from '../state/AppContext'
import { Bi, Loading, MissingNotice, Sheet, SpeakButton, TopBar } from '../components/ui'
import { LangBar } from './Home'
import { useTranslate } from '../lib/useTranslate'

/* ============================================================ VOICE */
type SR = { lang: string; interimResults: boolean; onresult: (e: any) => void; onerror: (e: any) => void; onend: () => void; start: () => void; stop: () => void }

export function Voice() {
  const { t, settings, source } = useApp()
  const { run, busy, stage } = useTranslate()
  const [state, setState] = useState<'idle' | 'rec' | 'sending' | 'done'>('idle')
  const [levels, setLevels] = useState<number[]>(Array(16).fill(4))
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [missing, setMissing] = useState<MissingIntegration | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [playing, setPlaying] = useState(false)
  const rec = useRef<MediaRecorder | null>(null)
  const chunks = useRef<Blob[]>([])
  const stream = useRef<MediaStream | null>(null)
  const raf = useRef<number>(0)
  const audio = useRef<HTMLAudioElement | null>(null)
  const browserSR = useRef<SR | null>(null)
  const browserText = useRef('')
  const SRClass = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition

  useEffect(() => () => { cancelAnimationFrame(raf.current); stream.current?.getTracks().forEach((x) => x.stop()) }, [])

  const start = async () => {
    setError(null); setMissing(null); setText(''); setAudioUrl(null)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') { setError(t('micUnsupported')); return }
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (e) {
      const n = (e as DOMException).name
      setError(n === 'NotAllowedError' || n === 'SecurityError' ? t('micDenied') : n === 'NotFoundError' ? t('noMic') : (e as Error).message)
      return
    }
    const ctx = new AudioContext()
    const an = ctx.createAnalyser()
    an.fftSize = 64
    ctx.createMediaStreamSource(stream.current).connect(an)
    const buf = new Uint8Array(an.frequencyBinCount)
    const tick = () => {
      an.getByteFrequencyData(buf)
      setLevels(Array.from({ length: 16 }, (_, i) => 4 + (buf[i + 2] / 255) * 36))
      raf.current = requestAnimationFrame(tick)
    }
    tick()
    chunks.current = []
    const mr = new MediaRecorder(stream.current)
    mr.ondataavailable = (e) => e.data.size && chunks.current.push(e.data)
    mr.onstop = async () => {
      cancelAnimationFrame(raf.current)
      setLevels(Array(16).fill(4))
      stream.current?.getTracks().forEach((x) => x.stop())
      ctx.close()
      const blob = new Blob(chunks.current, { type: mr.mimeType || 'audio/webm' })
      setAudioUrl(URL.createObjectURL(blob))
      setState('sending')
      try {
        const out = await api.asr(blob, source.language === 'ar' ? 'ar' : source.language)
        setText(out.text)
      } catch (e) {
        if (e instanceof ApiError && e.missing) {
          setMissing(e.missing)
          if (browserText.current) setText(browserText.current)
        } else setError((e as Error).message)
      }
      setState('done')
    }
    rec.current = mr
    mr.start()
    // optional prototype fallback: the browser's own recognizer (sends audio to the browser vendor)
    browserText.current = ''
    if (settings.browserAsr && SRClass) {
      const sr: SR = new SRClass()
      sr.lang = source.language === 'ar' ? 'ar-SA' : 'en-US'
      sr.interimResults = false
      sr.onresult = (e: any) => { browserText.current = Array.from(e.results).map((r: any) => r[0].transcript).join(' ') }
      sr.onerror = () => {}
      sr.onend = () => {}
      try { sr.start(); browserSR.current = sr } catch { /* ignore */ }
    }
    setState('rec')
  }

  const stop = () => { rec.current?.state === 'recording' && rec.current.stop(); browserSR.current?.stop() }

  const play = () => {
    if (!audioUrl) return
    if (playing) { audio.current?.pause(); setPlaying(false); return }
    audio.current = new Audio(audioUrl)
    audio.current.onended = () => setPlaying(false)
    audio.current.play()
    setPlaying(true)
  }

  return (
    <div className="phone">
      <TopBar title="voiceTranslation" />
      <main className="screen no-nav">
        <LangBar />
        <button className={`mic-big ${state === 'rec' ? 'rec' : ''}`} aria-label={state === 'rec' ? t('recording') : t('record')}
          onClick={state === 'rec' ? stop : start} disabled={state === 'sending'}>
          {state === 'rec' ? <Square size={44} fill="#fff" /> : <Mic size={54} />}
        </button>
        <div className="level" aria-hidden="true">{levels.map((h, i) => <span key={i} style={{ height: h }} />)}</div>
        <p className="center"><Bi k={state === 'rec' ? 'recording' : 'record'} /></p>
        {error && <div className="notice err" role="alert"><X size={16} style={{ flex: 'none' }} />{error}</div>}
        {state === 'sending' && <Loading k="recognizedText" />}
        {missing && <MissingNotice info={missing} />}
        {missing && settings.browserAsr && browserText.current && (
          <div className="notice demo small"><Info size={16} style={{ flex: 'none' }} /><span className="ltr">Text below comes from the browser's own speech recognizer (prototype fallback, not ArabLingo ASR).</span></div>
        )}
        {missing && !settings.browserAsr && SRClass && (
          <div className="tiny muted">{t('useBrowserAsr')}: {settings.ui === 'ar' ? 'من الإعدادات' : 'see Settings'}</div>
        )}
        {audioUrl && (
          <button className="btn soft sm" onClick={play}>{playing ? <Pause size={16} /> : <Play size={16} />}{t('playRecording')}</button>
        )}
        {state === 'done' && (
          <div className="card">
            <label className="small" htmlFor="asr-text"><strong>{t('recognizedText')}</strong>{missing && <span className="muted"> — {t('typeWhatYouSaid')}</span>}</label>
            <textarea id="asr-text" className="textarea ar" dir="auto" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
            <div className="row mt">
              {text && <SpeakButton text={text} lang={source.language === 'ar' ? 'ar' : source.language} />}
              <button className="btn" style={{ marginInlineStart: 'auto' }} disabled={!text.trim() || busy} onClick={() => run(text, 'voice')}>{t('translate')}</button>
            </div>
          </div>
        )}
        {busy && <Loading k={stage === 'checking' ? 'checkingInput' : 'translating'} />}
      </main>
    </div>
  )
}

/* ============================================================ IMAGE */
export function ImagePage() {
  const { t } = useApp()
  const [sp] = useSearchParams()
  const { run, busy, stage } = useTranslate()
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [info, setInfo] = useState<{ engine?: string; confidence?: number | null; note?: string; words?: { text: string; confidence: number | null }[] } | null>(null)
  const [missing, setMissing] = useState<MissingIntegration | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const upload = useRef<HTMLInputElement>(null)
  const camera = useRef<HTMLInputElement>(null)

  useEffect(() => { if (sp.get('camera')) setTimeout(() => camera.current?.click(), 50) }, [sp])

  const pick = (f: File | undefined) => {
    setError(null); setMissing(null); setText(''); setInfo(null)
    if (!f) return
    if (!f.type.startsWith('image/')) { setError(t('notImage')); return }
    if (f.size > 8 * 1024 * 1024) { setError(t('imageTooBig')); return }
    setFile(f)
    setPreview(URL.createObjectURL(f))
  }

  const extract = async () => {
    if (!file) return
    setLoading(true); setError(null)
    try {
      const out = await api.ocr(file)
      setText(out.text)
      setInfo(out)
    } catch (e) {
      if (e instanceof ApiError && e.missing) setMissing(e.missing)
      else setError((e as Error).message)
    } finally { setLoading(false) }
  }

  return (
    <div className="phone">
      <TopBar title="imageTranslation" />
      <main className="screen no-nav">
        <LangBar />
        <div className="row" style={{ gap: 10 }}>
          <button className="btn soft grow" onClick={() => upload.current?.click()}><Upload size={18} /><Bi k="uploadImage" inline /></button>
          <button className="btn soft grow" onClick={() => camera.current?.click()}><Camera size={18} /><Bi k="takePhoto" inline /></button>
        </div>
        <input ref={upload} type="file" accept="image/*" hidden onChange={(e) => pick(e.target.files?.[0])} />
        <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={(e) => pick(e.target.files?.[0])} />
        {error && <div className="notice err" role="alert">{error}</div>}
        {preview && (
          <div className="card">
            <img src={preview} alt="" style={{ width: '100%', borderRadius: 12, maxHeight: 320, objectFit: 'contain' }} />
            <button className="btn block mt" onClick={extract} disabled={loading}><span className="row"><ScanText size={18} />{t('extractText')}</span></button>
          </div>
        )}
        {loading && <Loading k="extractText" />}
        {missing && <MissingNotice info={missing} />}
        {(info || missing) && (
          <div className="card">
            <label className="small" htmlFor="ocr-text"><strong>{t('extractedText')}</strong></label>
            <textarea id="ocr-text" className="textarea ar" dir="auto" rows={5} value={text} onChange={(e) => setText(e.target.value)} />
            {info && <div className="tiny muted ltr">{info.engine}{info.confidence != null && ` · confidence ${Math.round(info.confidence * 100)}%`}{info.note && ` · ${info.note}`}</div>}
            <button className="btn block mt" disabled={!text.trim() || busy} onClick={() => run(text, 'image', undefined, { ocrWords: info?.words ?? null, ocrConfidence: info?.confidence ?? null })}>{t('translate')}</button>
          </div>
        )}
        {busy && <Loading k={stage === 'checking' ? 'checkingInput' : 'translating'} />}
      </main>
    </div>
  )
}

/* ============================================================ HANDWRITING */
export function Handwriting() {
  const { t, toast } = useApp()
  const nav = useNavigate()
  const canvas = useRef<HTMLCanvasElement>(null)
  const strokes = useRef<number[][][]>([])
  const drawing = useRef(false)
  const t0 = useRef(0)
  const [count, setCount] = useState(0)
  const [busy, setBusy] = useState(false)
  const [info, setInfo] = useState(false)

  const redraw = () => {
    const c = canvas.current!
    const g = c.getContext('2d')!
    g.clearRect(0, 0, c.width, c.height)
    g.strokeStyle = '#ffffff'
    g.lineWidth = Math.max(6, c.width / 70)
    g.lineCap = 'round'
    g.lineJoin = 'round'
    for (const s of strokes.current) {
      g.beginPath()
      s.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)))
      if (s.length === 1) g.lineTo(s[0][0] + 0.1, s[0][1])
      g.stroke()
    }
  }

  useEffect(() => {
    const c = canvas.current!
    const fit = () => {
      const r = c.getBoundingClientRect()
      c.width = Math.round(r.width * devicePixelRatio)
      c.height = Math.round(r.height * devicePixelRatio)
      redraw()
    }
    fit()
    window.addEventListener('resize', fit)
    return () => window.removeEventListener('resize', fit)
  }, [])

  const pt = (e: React.PointerEvent) => {
    const r = canvas.current!.getBoundingClientRect()
    return [(e.clientX - r.left) * devicePixelRatio, (e.clientY - r.top) * devicePixelRatio, Date.now() - t0.current]
  }
  const down = (e: React.PointerEvent) => {
    canvas.current!.setPointerCapture(e.pointerId)
    if (!strokes.current.length) t0.current = Date.now()
    drawing.current = true
    strokes.current.push([pt(e)])
    redraw()
  }
  const move = (e: React.PointerEvent) => {
    if (!drawing.current) return
    strokes.current[strokes.current.length - 1].push(pt(e))
    redraw()
  }
  const up = () => { if (drawing.current) { drawing.current = false; setCount(strokes.current.length) } }

  const clear = () => { strokes.current = []; setCount(0); redraw() }
  const undo = () => { strokes.current.pop(); setCount(strokes.current.length); redraw() }
  const done = async () => {
    if (!strokes.current.length) { toast(t('canvasEmpty'), 'warn'); return }
    // export white-on-black drawing as black-on-white PNG (what recognizers expect)
    const c = canvas.current!
    const out = document.createElement('canvas')
    out.width = c.width; out.height = c.height
    const g = out.getContext('2d')!
    g.fillStyle = '#fff'; g.fillRect(0, 0, out.width, out.height)
    g.filter = 'invert(1)'
    g.drawImage(c, 0, 0)
    const png = out.toDataURL('image/png')
    setBusy(true)
    try {
      const res = await api.handwriting(png, strokes.current)
      sessionStorage.setItem('al.hw', JSON.stringify({ png, candidates: res.candidates, missing: null }))
    } catch (e) {
      if (e instanceof ApiError && e.missing) sessionStorage.setItem('al.hw', JSON.stringify({ png, candidates: [], missing: e.missing }))
      else { toast((e as Error).message, 'err'); setBusy(false); return }
    }
    setBusy(false)
    nav('/handwriting/result')
  }

  return (
    <div className="phone">
      <TopBar title="handwriting" end={<button className="icon-btn" aria-label="info" onClick={() => setInfo(true)}><Info size={22} /></button>} />
      <main className="screen no-nav">
        <LangBar />
        <div className="canvas-wrap">
          <canvas ref={canvas} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onPointerLeave={up}
            aria-label={t('drawHere')} role="img" />
          {count === 0 && <div className="ph">{t('drawHere')}</div>}
        </div>
        <div className="hw-actions">
          <button onClick={clear} disabled={!count}><X size={22} /><Bi k="clear" /></button>
          <button onClick={undo} disabled={!count}><Undo2 size={22} /><Bi k="undo" /></button>
          <button className="primary" onClick={done} disabled={busy}><Check size={22} /><Bi k="done" /></button>
        </div>
        {busy && <Loading k="handwritingResult" />}
      </main>
      <Sheet open={info} onClose={() => setInfo(false)} label={t('handwriting')}>
        <h2><Bi k="handwriting" /></h2>
        <p className="small ltr">Write with your finger, a stylus or the mouse. ArabLingo sends both the image and the pen strokes (with timing)
          to the handwriting-recognition provider. When the writing is ambiguous, several candidate words are shown so you can pick or correct the right one.</p>
      </Sheet>
    </div>
  )
}

export function HandwritingResult() {
  const { t } = useApp()
  const nav = useNavigate()
  const { run, busy, stage } = useTranslate()
  const saved = JSON.parse(sessionStorage.getItem('al.hw') || '{}') as { png?: string; candidates?: { text: string; confidence?: number; readings?: string[] }[]; missing?: MissingIntegration | null }
  const cands = saved.candidates ?? []
  const [sel, setSel] = useState(cands[0]?.text ?? '')
  const [typed, setTyped] = useState('')
  const [suggest, setSuggest] = useState<string[]>([])

  useEffect(() => {
    const w = typed.trim()
    if (!w || /\s/.test(w)) { setSuggest([]); return }
    const h = setTimeout(() => api.readings(w).then((r) => setSuggest([...new Set(r.readings.map((x) => x.diac))].slice(0, 5))).catch(() => setSuggest([])), 300)
    return () => clearTimeout(h)
  }, [typed])

  const word = typed.trim() ? (suggest.includes(sel) ? sel : typed.trim()) : sel
  return (
    <div className="phone">
      <TopBar title="handwritingResult" />
      <main className="screen no-nav">
        {saved.png && <img src={saved.png} alt="" style={{ width: '100%', maxHeight: 160, objectFit: 'contain', background: '#fff', borderRadius: 16 }} />}
        {saved.missing && <MissingNotice info={saved.missing} />}
        {cands.length > 0 && (
          <>
            <div className="card center"><div className="row" style={{ justifyContent: 'center' }}><span className="ar-xl" lang="ar">{sel}</span><SpeakButton text={sel} lang="ar" /></div></div>
            <div className="section-title"><Bi k="doYouMean" /></div>
            {cands.map((c) => (
              <button key={c.text} className={`option ${sel === c.text ? 'on' : ''}`} onClick={() => setSel(c.text)}>
                <span>{sel === c.text && <Check size={20} />}</span>
                <span lang="ar">{c.text}</span>
                {c.confidence != null && <span className="tiny" style={{ fontFamily: 'var(--ui)' }}>{Math.round(c.confidence * 100)}%</span>}
              </button>
            ))}
          </>
        )}
        <div className="card">
          <label className="small" htmlFor="hw-typed"><strong>{cands.length ? t('fCorrected') : t('typeTheWord')}</strong></label>
          <input id="hw-typed" className="input ar" dir="rtl" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="وش" />
          {suggest.length > 0 && (
            <>
              <div className="section-title mt"><Bi k="doYouMean" /></div>
              {suggest.map((s) => (
                <button key={s} className={`option ${sel === s ? 'on' : ''}`} onClick={() => setSel(s)}>
                  <span>{sel === s && <Check size={20} />}</span><span lang="ar">{s}</span><span />
                </button>
              ))}
            </>
          )}
        </div>
        <button className="btn block" disabled={!word || busy} onClick={() => run(word, 'handwriting')}>
          {t('useThisWord')}<span className="s">{t('translate')}</span>
        </button>
        <button className="btn ghost block mt" onClick={() => nav('/handwriting')}><Bi k="back" /></button>
        {busy && <Loading k={stage === 'checking' ? 'checkingInput' : 'translating'} />}
      </main>
    </div>
  )
}
