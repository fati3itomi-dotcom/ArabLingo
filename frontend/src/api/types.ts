// Types mirroring backend/app/ai/schemas.py and the API responses.

export type Variety = 'msa' | 'glf' | 'egy' | 'lev' | 'iraqi' | 'maghrebi' | 'yemeni' | 'sudanese'

export interface Candidate {
  id: string
  diac: string
  lemma?: string | null
  pos?: string | null
  gloss?: string | null
  score?: number | null
  sources: string[]
}

export type TokenStatus = 'confident' | 'ambiguous' | 'engines_disagree' | 'unknown_word' | 'not_arabic' | 'no_model'

export interface DiacToken {
  index: number
  word: string
  vocalized: string
  status: TokenStatus
  source: 'engine' | 'ai' | 'ai_unverified' | 'user' | 'none'
  confidence?: number | null
  engine_choice?: string | null
  secondary_choice?: string | null
  candidates: Candidate[]
  note?: string | null
  reason?: string | null
}

export interface Diacritization {
  text: string
  variety: string
  engine: string | null
  secondary_engine: string | null
  vocalized: string | null
  ai_applied: boolean
  notes: string[]
  ambiguous_tokens: number[]
  tokens: DiacToken[]
}

export interface DialectDetection {
  is_msa: boolean
  variety: Variety
  variety_label: string
  variety_score: number
  decision_reason: string
  markers: { word: string; varieties: string[] }[]
  model: { variety: string; variety_label: string; variety_score: number }
  varieties: { variety: string; label: string; score: number }[]
  top: { label: string; city: string; country: string | null; variety: string; score: number }[]
  low_confidence: boolean
  note?: string | null
}

export interface Sense { meaning: string; translation?: string | null; vocalized?: string | null; is_contextual_choice?: boolean; regions?: string[] }
export interface Synonym { word: string; vocalized?: string | null; transliteration?: string | null; difference?: string | null }
export interface Homograph { vocalized: string; transliteration?: string | null; meaning: string; pos?: string | null; example?: string | null; example_translation?: string | null; fits_context?: boolean | null }
export interface RegionalUsage { region: string; variety?: string | null; meaning: string; frequency: 'common' | 'regional' | 'rare' | 'unknown' }
export interface Example { arabic: string; vocalized?: string | null; translation?: string | null; sense?: string | null }
export interface Clarification { needed: boolean; question?: string | null; interpretations: { reading: string; translation: string; when?: string | null }[] }

export interface AIData {
  detected_language?: string | null
  detected_variety?: string | null
  source_vocalized?: string | null
  translation?: string | null
  translation_vocalized?: string | null
  transliteration?: string | null
  msa_equivalent?: string | null
  msa_equivalent_vocalized?: string | null
  meaning_in_context?: string | null
  senses: Sense[]
  synonyms: Synonym[]
  homographs: Homograph[]
  regional_usage: RegionalUsage[]
  examples: Example[]
  clarification: Clarification
  confidence?: number | null
  notes?: string | null
  word?: string | null
}

export interface AIBlock {
  status: 'ok' | 'missing_integration' | 'error' | 'skipped'
  service?: string
  message?: string
  how_to_enable?: string
  data: AIData | null
  rejected_choices?: string[]
}

export interface Reading { diac: string; lemma: string; pos: string; pos_label: string; gloss: string | null; forms: string[] }
export interface HomographGroup { index: number; word: string; chosen: string | null; readings: Reading[]; source: string }

export interface MsaBlock {
  text: string
  vocalized: string | null
  diacritization: Diacritization | null
  ai_vocalized: string | null
  agreement: { comparable: boolean; tokens?: number; disagreements?: number[]; agree_ratio?: number; note?: string } | null
  same_as_input?: boolean
}

export interface ResultBase {
  id: string
  created_at: string
  kind: 'translation' | 'word_details'
  demo: boolean
  provider: { name: string; mode: 'live' | 'demo' | 'none' }
  detection: { script: string; language: string | null; dialect: DialectDetection | null; user_override: string | null; variety?: string }
  source_diacritization: Diacritization | null
  ai: AIBlock
  msa: MsaBlock | null
  homographs: HomographGroup[]
}

export interface TranslationResult extends ResultBase {
  kind: 'translation'
  input: { text: string; method: string; source_language: string; source_dialect: string; target_language: string; target_dialect: string | null }
  target_diacritization: Diacritization | null
  pipeline_error?: string | null
  input_check?: InputCheckLink | null
}

// ---- input error detection ("Did you mean…?")
export type InputMethod = 'text' | 'voice' | 'image' | 'handwriting'
export interface InputSuggestion {
  index: number
  span: number                 // tokens covered (2 = join), 0 = whole text (keyboard layout)
  start: number                // character offsets in the original text
  end: number
  original: string
  suggestion: string
  alternatives: string[]
  error_type: string
  confidence: number
  source: 'local' | 'ai' | 'local+ai'
  verified: boolean
  reason: string
}
export interface InputCheckResult {
  id: string | null
  status: 'ok' | 'suggestions' | 'uncertain' | 'disabled'
  original_text: string
  suggested_text: string | null
  suggestions: InputSuggestion[]
  input_method: InputMethod
  ai: { status: string; provider: string; message?: string; rejected?: string[]; valid_tokens?: unknown[] }
  local: { analyzer_available?: boolean; databases?: string[]; words?: number; suspicious?: number; variety?: string | null }
  thresholds: { min_confidence: number; realword_min_confidence: number }
}
export interface InputCheckLink {
  id: string
  decision: 'accepted' | 'partially_accepted' | 'kept_original' | 'user_edited' | 'pending'
  original_text: string
  suggested_text: string | null
  final_text: string | null
  input_method?: InputMethod
  applied: { original: string; suggestion: string; error_type: string; source?: string }[]
}

export interface WordDetailsResult extends ResultBase {
  kind: 'word_details'
  input: { word: string; sentence: string | null; dialect: string | null; target_language: string }
}

export interface MissingIntegration { status: 'missing_integration'; service: string; message: string; how_to_enable: string }

export interface Favorite {
  id: number
  kind: 'word' | 'phrase'
  expression: string
  vocalized: string | null
  translation: string | null
  dialect: string | null
  details: Record<string, unknown>
  result_id: string | null
  review_count: number
  created_at: string
}

export interface DictEntry {
  id: number
  expression: string
  vocalized: string | null
  dialect: string
  dialect_label: string
  language: string
  translation_en: string | null
  msa_equivalent: string | null
  data: {
    meanings?: string[]
    regions?: { region: string; meaning: string; frequency?: string }[]
    examples?: { arabic: string; translation: string }[]
    synonyms?: string[]
    homograph?: boolean
    readings?: { vocalized: string; meaning: string; example?: string; example_translation?: string }[]
  }
  source: string
  verified: boolean
}

export interface Meta {
  languages: { code: string; name: string; native: string }[]
  dialects: { code: string; name: string; native: string; diacritizer: boolean }[]
  correction_categories: string[]
  ai: { name: string; mode: 'live' | 'demo' | 'none' }
  max_text_chars: number
}

export interface Correction {
  id: string
  result_id: string | null
  screen: string
  original_expression: string
  ai_output: string
  suggested_correction: string
  category: string
  corrected_expression: string | null
  notes: string | null
  usage_example: string | null
  expert_name: string | null
  expert_contact: string | null
  dialect: string | null
  status: 'new' | 'under_review' | 'approved' | 'rejected'
  reviewer_note: string | null
  created_at: string
  updated_at: string
  events?: { from: string | null; to: string; reviewer: string | null; note: string | null; at: string }[]
  result?: TranslationResult | WordDetailsResult | null
}
