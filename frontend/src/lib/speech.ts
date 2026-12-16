import { api, ApiError } from '../api/client'

let serverTts: 'unknown' | 'yes' | 'no' = 'unknown'
let currentAudio: HTMLAudioElement | null = null

const BCP47: Record<string, string> = {
  ar: 'ar-SA', en: 'en-US', fr: 'fr-FR', es: 'es-ES', de: 'de-DE', tr: 'tr-TR', ur: 'ur-PK', id: 'id-ID', zh: 'zh-CN',
}

function pickVoice(lang: string): SpeechSynthesisVoice | null {
  const voices = window.speechSynthesis?.getVoices() ?? []
  const want = BCP47[lang] ?? lang
  return voices.find((v) => v.lang === want) || voices.find((v) => v.lang.startsWith(lang)) || null
}

if (typeof window !== 'undefined' && window.speechSynthesis) {
  window.speechSynthesis.getVoices()
  window.speechSynthesis.onvoiceschanged = () => window.speechSynthesis.getVoices()
}

export type SpeakMode = 'server' | 'device' | 'none'

/**
 * Speak text. Uses the server TTS provider when connected (it can do dialect pronunciation);
 * otherwise the device's built-in voice — which only knows MSA-style pronunciation.
 */
export async function speak(text: string, lang: string, dialect: string | null, rate = 0.9): Promise<SpeakMode> {
  stopSpeaking()
  if (serverTts !== 'no') {
    try {
      const blob = await api.tts(text, lang, dialect)
      serverTts = 'yes'
      currentAudio = new Audio(URL.createObjectURL(blob))
      currentAudio.playbackRate = rate
      await currentAudio.play()
      return 'server'
    } catch (e) {
      if (e instanceof ApiError && e.status === 501) serverTts = 'no'
    }
  }
  const synth = window.speechSynthesis
  if (!synth) return 'none'
  const voice = pickVoice(lang)
  if (!voice && lang === 'ar') return 'none'
  const u = new SpeechSynthesisUtterance(text)
  u.lang = voice?.lang ?? BCP47[lang] ?? lang
  if (voice) u.voice = voice
  u.rate = rate
  synth.speak(u)
  return 'device'
}

export function stopSpeaking() {
  currentAudio?.pause()
  currentAudio = null
  window.speechSynthesis?.cancel()
}
