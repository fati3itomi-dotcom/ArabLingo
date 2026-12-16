import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { STRINGS, type StringKey } from '../i18n/strings'
import { api } from '../api/client'
import type { Meta, TranslationResult, WordDetailsResult } from '../api/types'

export type UiLang = 'ar' | 'en'

export interface LangSel {
  language: string        // 'ar' | 'en' | 'fr' ... | 'auto'
  dialect: string | null  // for Arabic: 'auto' | 'msa' | 'glf' ...
}

interface Settings {
  ui: UiLang
  showSecondary: boolean
  speechRate: number
  browserAsr: boolean
}

interface Toast { id: number; text: string; tone: 'ok' | 'warn' | 'err' }

interface Ctx {
  settings: Settings
  setSettings: (s: Partial<Settings>) => void
  t: (k: StringKey) => string
  t2: (k: StringKey) => string           // the other language
  dir: 'rtl' | 'ltr'
  source: LangSel
  target: LangSel
  setSource: (l: LangSel) => void
  setTarget: (l: LangSel) => void
  swap: () => void
  meta: Meta | null
  results: Record<string, TranslationResult | WordDetailsResult>
  remember: (r: TranslationResult | WordDetailsResult) => void
  toast: (text: string, tone?: Toast['tone']) => void
  toasts: Toast[]
  pendingText: string
  setPendingText: (s: string) => void
}

const AppCtx = createContext<Ctx | null>(null)

function load<T>(key: string, fallback: T): T {
  try {
    const v = localStorage.getItem(key)
    return v ? { ...fallback, ...JSON.parse(v) } : fallback
  } catch {
    return fallback
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const [settings, setS] = useState<Settings>(() =>
    load('al.settings', { ui: 'ar', showSecondary: true, speechRate: 0.9, browserAsr: false }))
  const [source, setSourceS] = useState<LangSel>(() => load('al.source', { language: 'ar', dialect: 'auto' }))
  const [target, setTargetS] = useState<LangSel>(() => load('al.target', { language: 'en', dialect: null }))
  const [meta, setMeta] = useState<Meta | null>(null)
  const [results, setResults] = useState<Record<string, TranslationResult | WordDetailsResult>>({})
  const [toasts, setToasts] = useState<Toast[]>([])
  const [pendingText, setPendingText] = useState('')
  const tid = useRef(0)

  useEffect(() => { api.meta().then(setMeta).catch(() => setMeta(null)) }, [])
  useEffect(() => {
    document.documentElement.lang = settings.ui
    document.documentElement.dir = settings.ui === 'ar' ? 'rtl' : 'ltr'
    localStorage.setItem('al.settings', JSON.stringify(settings))
  }, [settings])
  useEffect(() => { localStorage.setItem('al.source', JSON.stringify(source)) }, [source])
  useEffect(() => { localStorage.setItem('al.target', JSON.stringify(target)) }, [target])

  const setSettings = useCallback((s: Partial<Settings>) => setS((p) => ({ ...p, ...s })), [])
  const t = useCallback((k: StringKey) => STRINGS[k][settings.ui], [settings.ui])
  const t2 = useCallback((k: StringKey) => STRINGS[k][settings.ui === 'ar' ? 'en' : 'ar'], [settings.ui])
  const toast = useCallback((text: string, tone: Toast['tone'] = 'ok') => {
    const id = ++tid.current
    setToasts((x) => [...x, { id, text, tone }])
    setTimeout(() => setToasts((x) => x.filter((y) => y.id !== id)), 3200)
  }, [])
  const remember = useCallback((r: TranslationResult | WordDetailsResult) => setResults((x) => ({ ...x, [r.id]: r })), [])
  const swap = useCallback(() => {
    setSourceS(target.language === 'ar' ? { language: 'ar', dialect: target.dialect || 'auto' } : { ...target })
    setTargetS(source.language === 'ar'
      ? { language: 'ar', dialect: source.dialect && source.dialect !== 'auto' ? source.dialect : 'msa' }
      : { ...source })
  }, [source, target])

  const value = useMemo<Ctx>(() => ({
    settings, setSettings, t, t2, dir: settings.ui === 'ar' ? 'rtl' : 'ltr',
    source, target, setSource: setSourceS, setTarget: setTargetS, swap, meta, results, remember, toast, toasts,
    pendingText, setPendingText,
  }), [settings, setSettings, t, t2, source, target, swap, meta, results, remember, toast, toasts, pendingText])

  return <AppCtx.Provider value={value}>{children}</AppCtx.Provider>
}

export function useApp() {
  const c = useContext(AppCtx)
  if (!c) throw new Error('useApp outside provider')
  return c
}
