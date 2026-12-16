import type {
  Correction, DictEntry, Favorite, InputCheckResult, InputMethod, Meta, MissingIntegration, Reading, TranslationResult,
  WordDetailsResult,
} from './types'

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) ?? ''

export class ApiError extends Error {
  status: number
  body: unknown
  constructor(status: number, message: string, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
  /** 501 from the backend = a provider (AI, ASR, handwriting, TTS) is not connected yet. */
  get missing(): MissingIntegration | null {
    const b = this.body as MissingIntegration | null
    return this.status === 501 && b && b.status === 'missing_integration' ? b : null
  }
  get fieldErrors(): Record<string, string> {
    const b = this.body as { errors?: { field: string; message: string }[] } | null
    const out: Record<string, string> = {}
    b?.errors?.forEach((e) => { out[e.field] = e.message })
    return out
  }
}

export function clientId(): string {
  let id = localStorage.getItem('al.clientId')
  if (!id) {
    id = (crypto.randomUUID?.() ?? `${Date.now()}-${Math.random()}`).replace(/[^a-zA-Z0-9-]/g, '')
    localStorage.setItem('al.clientId', id)
  }
  return id
}

async function req<T>(path: string, init: RequestInit = {}, extraHeaders: Record<string, string> = {}): Promise<T> {
  const headers: Record<string, string> = { 'X-Client-Id': clientId(), ...extraHeaders }
  if (init.body && !(init.body instanceof FormData)) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(BASE + path, { ...init, headers: { ...headers, ...(init.headers as Record<string, string>) } })
  } catch {
    throw new ApiError(0, 'Cannot reach the ArabLingo server. Is the backend running?', null)
  }
  if (res.status === 204) return undefined as T
  const ct = res.headers.get('content-type') || ''
  const body = ct.includes('json') ? await res.json().catch(() => null) : null
  if (!res.ok) {
    const msg = (body && (body.message || body.detail)) || `Request failed (${res.status})`
    throw new ApiError(res.status, typeof msg === 'string' ? msg : 'Request failed', body)
  }
  return body as T
}

const post = <T>(path: string, data: unknown, h?: Record<string, string>) =>
  req<T>(path, { method: 'POST', body: JSON.stringify(data) }, h)

export interface TranslateInput {
  text: string
  input_method?: InputMethod
  source_language?: string
  source_dialect?: string
  target_language: string
  target_dialect?: string | null
  ui_language?: 'ar' | 'en'
  input_check_id?: string | null
}

export interface InputCheckInput {
  text: string
  input_method: InputMethod
  source_language?: string
  source_dialect?: string
  ui_language?: 'ar' | 'en'
  ocr_words?: { text: string; confidence: number | null }[] | null
  ocr_confidence?: number | null
}

export const api = {
  meta: () => req<Meta>('/api/meta'),
  health: () => req<Record<string, any>>('/api/health'),
  translate: (body: TranslateInput) => post<TranslationResult>('/api/translate', body),
  checkInput: (body: InputCheckInput) => post<InputCheckResult>('/api/input/check', body),
  inputDecision: (id: string, body: { decision: 'accept' | 'keep_original' | 'dismiss'; accepted_indices?: number[]; replacements?: Record<number, string> }) =>
    post<{ id: string; decision: string; original_text: string; final_text: string }>(`/api/input/check/${id}/decision`, body),
  result: (id: string) => req<TranslationResult | WordDetailsResult>(`/api/results/${id}`),
  wordDetails: (body: { word: string; sentence?: string | null; dialect?: string | null; target_language: string; ui_language: 'ar' | 'en' }) =>
    post<WordDetailsResult>('/api/words/details', body),
  readings: (word: string) => req<{ word: string; homograph: boolean; readings: Reading[] }>(`/api/words/readings?word=${encodeURIComponent(word)}`),
  ocr: (file: Blob, languages = 'ara+eng') => {
    const fd = new FormData()
    fd.append('image', file, (file as File).name || 'image.png')
    fd.append('languages', languages)
    return req<{ text: string; confidence: number | null; engine: string; note?: string; diacritics_preserved?: boolean; words?: { text: string; confidence: number | null }[] }>('/api/ocr', { method: 'POST', body: fd })
  },
  asr: (audio: Blob, language = 'auto') => {
    const fd = new FormData()
    fd.append('audio', audio, 'recording.webm')
    fd.append('language', language)
    return req<{ text: string; language?: string; dialect?: string; confidence?: number }>('/api/asr', { method: 'POST', body: fd })
  },
  tts: async (text: string, language: string, dialect?: string | null): Promise<Blob> => {
    const res = await fetch(BASE + '/api/tts', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, language, dialect }),
    })
    if (!res.ok) throw new ApiError(res.status, 'tts', await res.json().catch(() => null))
    return res.blob()
  },
  handwriting: (image_png_base64: string, strokes: number[][][]) =>
    post<{ candidates: { text: string; confidence?: number; readings?: string[] }[] }>('/api/handwriting', { image_png_base64, strokes, language: 'ar' }),
  favorites: (kind?: string) => req<Favorite[]>(`/api/favorites${kind ? `?kind=${kind}` : ''}`),
  addFavorite: (f: Partial<Favorite>) => post<Favorite>('/api/favorites', f),
  removeFavorite: (id: number) => req<void>(`/api/favorites/${id}`, { method: 'DELETE' }),
  reviewed: (id: number) => post<Favorite>(`/api/favorites/${id}/reviewed`, {}),
  dictionary: (q: string, dialect?: string) =>
    req<{ entries: DictEntry[]; morphology: { word: string; homograph: boolean; readings: Reading[] } | null }>(
      `/api/dictionary?q=${encodeURIComponent(q)}${dialect ? `&dialect=${dialect}` : ''}`),
  entry: (id: number) => req<DictEntry>(`/api/dictionary/${id}`),
  submitCorrection: (body: Record<string, unknown>) => post<{ id: string; status: string }>('/api/corrections', body),
}

export const dashboardApi = (token: string) => {
  const h = { 'X-Dashboard-Token': token }
  return {
    stats: () => req<{ by_status: Record<string, number>; by_category: Record<string, number>; total: number; reviewed_dataset: number; input_checks?: Record<string, number> }>('/api/dashboard/stats', {}, h),
    inputChecks: () => req<any[]>('/api/dashboard/input-checks', {}, h),
    list: (p: { status?: string; category?: string; q?: string }) => {
      const qs = new URLSearchParams(Object.entries(p).filter(([, v]) => v) as [string, string][]).toString()
      return req<{ total: number; items: Correction[] }>(`/api/dashboard/corrections?${qs}`, {}, h)
    },
    get: (id: string) => req<Correction>(`/api/dashboard/corrections/${id}`, {}, h),
    setStatus: (id: string, status: string, reviewer: string, note: string) =>
      req<Correction>(`/api/dashboard/corrections/${id}`, { method: 'PATCH', body: JSON.stringify({ status, reviewer, note }) }, h),
    dataset: () => req<any[]>('/api/dashboard/dataset', {}, h),
    exportUrl: () => BASE + '/api/dashboard/dataset/export.jsonl',
    exportBlob: async () => {
      const r = await fetch(BASE + '/api/dashboard/dataset/export.jsonl', { headers: h })
      if (!r.ok) throw new ApiError(r.status, 'export failed', null)
      return r.blob()
    },
  }
}
