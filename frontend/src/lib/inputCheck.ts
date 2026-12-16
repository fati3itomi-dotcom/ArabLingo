import type { InputCheckResult, InputSuggestion } from '../api/types'

/** What the user chose in the "Did you mean…?" dialog. Nothing is applied without one of these. */
export type InputDecision =
  | { action: 'accept'; indices: number[]; replacements: Record<number, string>; text: string }
  | { action: 'keep'; text: string }
  | { action: 'cancel' }

type Listener = (c: InputCheckResult, resolve: (d: InputDecision) => void) => void
let listener: Listener | null = null

/** Registered by <InputCheckDialog/> (mounted once in App). */
export function onCorrectionRequest(l: Listener | null) { listener = l }

/** Ask the user. If no dialog is mounted, keep the original text (never change input silently). */
export function askCorrection(c: InputCheckResult): Promise<InputDecision> {
  return new Promise((resolve) => {
    if (!listener) resolve({ action: 'keep', text: c.original_text })
    else listener(c, resolve)
  })
}

/** Apply the chosen suggestions (by character span, right to left) to the original text. */
export function applySuggestions(text: string, sugs: InputSuggestion[], chosen: Set<number>, repl: Record<number, string> = {}): string {
  let out = text
  ;[...sugs].filter((s) => chosen.has(s.index)).sort((a, b) => b.start - a.start)
    .forEach((s) => { out = out.slice(0, s.start) + (repl[s.index] ?? s.suggestion) + out.slice(s.end) })
  return out
}

/** Split the original text into plain and flagged segments for highlighting. */
export function segments(text: string, sugs: InputSuggestion[]): { text: string; sug?: InputSuggestion }[] {
  const out: { text: string; sug?: InputSuggestion }[] = []
  let pos = 0
  ;[...sugs].sort((a, b) => a.start - b.start).forEach((s) => {
    if (s.start > pos) out.push({ text: text.slice(pos, s.start) })
    out.push({ text: text.slice(s.start, s.end), sug: s })
    pos = s.end
  })
  if (pos < text.length) out.push({ text: text.slice(pos) })
  return out
}
