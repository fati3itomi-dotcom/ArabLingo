# Arabic Diacritization (Tashkeel) — Integration and Evaluation

This report answers four questions: which diacritization libraries ArabLingo **actually integrates**, which were **only evaluated**, how they compare on real Arabic examples, and which combination is recommended. All numbers come from `backend/evaluation/run_eval.py` and can be re-run (see the end of this report). Raw per-sentence outputs are in `backend/evaluation/results.md` and `results.json`.

## 1. Summary

| Library / model | Status in ArabLingo | Role |
|---|---|---|
| **CAMeL Tools — BERT unfactored disambiguator, MSA** (`camel_diac -d bert`) | **Integrated, primary engine for MSA** | Vocalizes the sentence and ranks every possible reading of each word |
| **CAMeL Tools — BERT unfactored, Egyptian** | **Integrated, primary engine for Egyptian** | The only dialect model that actually outputs diacritics |
| **CAMeL Tools — morphological analyzer** (calima-msa-r13) | **Integrated** | Lists all readings of a word (lemma, POS, English gloss), e.g. عَلَم / عِلْم / عَلِمَ / عَلَّمَ / عُلِمَ. Powers the homograph lists and the candidate sets |
| **CAMeL Tools — MLE disambiguator** (MSA, Egyptian) (`camel_diac` default) | Integrated, available as an engine; not used in the default pipeline | Fast fallback (≈2 ms/sentence) but clearly less accurate than BERT |
| **CAMeL Tools — dialect identification** (MADAR-26) | **Integrated** | Picks the dialect, together with a dialect-word rule (§5) |
| **Mishkal** 0.4.1 | **Integrated, secondary engine (MSA)** | Independent second opinion. When it picks a reading of a different word than CAMeL, the token is flagged "engines disagree"; its alternatives are added to the candidates |
| **Shakkala** 1.7 (RNN) | Integrated as an **optional** engine (off by default) | Runs, but is the weakest on homographs and the slowest; needs TensorFlow + `tf_keras` |
| CAMeL Tools — BERT Gulf / Levantine | **Evaluated only** | They return morphology but **no diacritics** (output = undiacritized text), so they are not useful for tashkeel |
| CATT (Abjad AI, encoder-decoder transformer) | **Evaluated from its paper only, not run** | The pip package downloads its weights from GitHub Releases at runtime, which this build environment blocks. Strong candidate to test next (§6) |
| Farasa diacritizer (QCRI) | **Evaluated from documentation only, not run** | Web API / JAR; research-only licence for the downloadable package. Not reachable from the build environment |
| Sadeed (1.5B decoder LM) | **Evaluated from its paper only, not run** | Very strong reported scores, but a 1.5B-parameter model needs a GPU for interactive use |

**Recommendation:** CAMeL Tools BERT (primary) + the CAMeL morphological analyzer (candidates) + Mishkal (second opinion), with the **AI model choosing between the candidates whenever the engines cannot decide**. For dialects other than Egyptian, no automatic diacritizer is reliable: ArabLingo vocalizes the **MSA equivalent** with the pipeline, and shows any dialect vocalization proposed by the AI as *unverified*. Details and evidence follow.

## 2. Test set and method

`backend/evaluation/testset.json` contains 28 hand-annotated items:

* **16 homograph sentences.** Each contains a word whose letters allow several readings with different meanings, and the sentence decides which one is right: عَلَم/عِلْم/عَلِمَ/عَلَّمَ, ذَهَبَ/ذَهَب, كَتَبَ/كُتُب, قَدِمَ/قَدَّمَ/قَدَم, عَقْد/عِقْد, شِعْر/شَعْر, حَمَلَ.
* **6 ordinary MSA sentences.**
* **6 dialect sentences:** Saudi/Gulf ×3, Egyptian, Levantine ×2.

Gold vocalizations were written by hand. Inputs are produced by stripping the gold marks, so the letters always match.

Metrics (standard in the diacritization literature):
* **DER**: share of letters with the wrong marks.
* **WER**: share of words with at least one wrong mark.
* Each is reported **with and without the case ending** (the last letter's vowel, which depends on grammar rather than word identity).
* **Homograph accuracy**: the ambiguous word got the right reading (ignoring the case ending).
* **Gold reading offered**: the right reading is in the engine's list of alternatives.

Spelling conventions that differ between tools are normalized before scoring, so a tool is not penalized for style rather than reading. These are: sukun, the article's lam, shadda on a sun letter after the article, helper vowels before long vowels, and tanween on a final alif.

**Caveat.** 22 scored sentences is a small, targeted set, built to stress homographs. It shows *where* each tool fails; it is not a substitute for a large benchmark. Expert corrections collected through the app (`reviewed_dataset`) are meant to grow it.

## 3. Results — MSA

| Engine | DER | DER (no case ending) | WER | WER (no case ending) | Homograph accuracy | Right reading offered |
|---|---|---|---|---|---|---|
| **CAMeL BERT (MSA)** | **6.2%** | **4.6%** | **25.5%** | **14.3%** | **11/16** | 16/16 |
| Mishkal | 11.6% | 8.3% | 33.7% | 18.4% | 10/16 | 16/16 |
| Shakkala | 11.8% | 8.5% | 40.8% | 24.5% | 8/16 | 8/16 |
| CAMeL MLE (MSA) | 14.7% | 6.3% | 59.2% | 19.4% | 9/16 | 16/16 |

The CAMeL morphological analyzer listed the correct reading for **16/16** ambiguous words.

Speed on the 2-core build machine (excluding model loading): CAMeL BERT ≈ 60–80 ms per sentence, Mishkal ≈ 20–60 ms, CAMeL MLE ≈ 2 ms, Shakkala ≈ 0.8–1 s.

### Where they fail: real examples

| Sentence (gold) | CAMeL BERT | Mishkal | Shakkala |
|---|---|---|---|
| رَفَعَ الطُّلَّابُ **الْعَلَمَ** … (flag) | الْعِلْمَ ❌ (knowledge) | الْعُلْمِ ❌ | الْعِلْمُ ❌ |
| طَلَبُ **الْعِلْمِ** فَرِيضَةٌ (knowledge) | ✅ | ✅ (but طَلَبَ as a verb) | ✅ |
| **عَلَّمَ** الْمُعَلِّمُ الطُّلَّابَ (taught) | عَلِمَ ❌ (knew) | عِلْمُ ❌ | عِلْمَ ❌ |
| **قَدِمَ** الضَّيْفُ مِنَ السَّفَرِ (arrived) | قَدَّمَ ❌ (presented) | قَدَّمَ ❌ | قَدَّمَ ❌ |
| كَسَرَ اللَّاعِبُ **قَدَمَهُ** (his foot) | ✅ | قَدَّمَهُ ❌ | قَدَّمَهُ ❌ |
| لَبِسَتِ الْفَتَاةُ **عِقْدًا** (necklace) | عَقْدًا ❌ (contract) | عَقَدَا ❌ | عَقْدًا ❌ |
| قَصَّتِ الْفَتَاةُ **شَعْرَهَا** (her hair) | شِعْرَهَا ❌ (her poetry) | شَعَرَهَا ❌ | ✅ |

Full outputs for every sentence and engine: `backend/evaluation/results.md`.

### The key finding

Every homograph error made by CAMeL BERT (**5/5**) happened on a word where **two different lemmas tied for the top score**. The model's features (POS, case, gender…) were identical for both readings, so only *meaning* could separate them. In every case the correct reading was among its candidates (16/16).

This is what drives the design:

1. A **score tie between different lemmas** is a reliable "I don't know" signal. ArabLingo marks such tokens `ambiguous`, which flagged 13 of 16 targets, including all 5 errors.
2. Ambiguous tokens are sent to the **AI model with the candidate readings attached** (lemma, POS, English gloss). The AI chooses by meaning ("raised … on National Day" → flag).
3. The AI's choice is **validated**: it must be one of the candidates, or exactly the same letters (then it is marked *unverified*). Choices that change the letters are rejected.
4. The user and the experts always see the alternatives and can pick another reading. Expert corrections go to review.

So diacritization is not a formatting step. The engines generate and rank readings, the morphology database guarantees the readings are real Arabic words, the AI decides by context, and the expert workflow catches what all of them miss.

## 4. Results — dialects

No gold standard is used for dialects: dialect pronunciation varies by region and speaker, and there is no agreed written vocalization. Qualitative results:

| Input | CAMeL BERT MSA | CAMeL BERT GLF / LEV | CAMeL BERT/MLE EGY | Mishkal |
|---|---|---|---|---|
| وش رأيك في الفكرة (Saudi) | leaves وش bare (unknown word) | no diacritics at all | وِشّ ← the Egyptian word "face" ❌ | وَشِّ ❌ |
| أبغى أروح السوق بكرة (Gulf) | أَبْغِي … بَكْرَةً (MSA reading of dialect words) ❌ | no diacritics | بُكْرَة (Egyptian pronunciation) | بِكُرَةٍ ("with a ball") ❌ |
| إزيك عامل إيه النهارده (Egyptian) | most words unknown | no diacritics | اِزَّيَّك عامِل … النَّهارْدَه ✅ plausible Egyptian | unknown words left bare |
| شو بدك تاكل اليوم (Levantine) | شُو بِدَكّ ❌ | no diacritics | شُو بُدّكَ تاكُل (Egyptian-style) | شَوِّ بِدَكِّ ❌ |

Conclusions:
* **MSA tools must not be applied to dialect text.** They produce confident but wrong readings: Mishkal turns بكرة "tomorrow" into بِكُرَةٍ "with a ball".
* **Egyptian** is the only dialect with a working diacritizer (CAMeL CALIMA-EGY). ArabLingo uses it for Egyptian input.
* **Gulf, Saudi, Levantine, Iraqi, Maghrebi:** ArabLingo does not invent vocalization. It shows the text undiacritized with a clear note, asks the AI for a proposed vocalization (validated: same letters, shown as *AI proposal — unverified*), and produces a **fully vocalized MSA equivalent** through the MSA pipeline.

## 5. Dialect identification (decides which engine runs)

The MADAR-26 model alone labeled **only 4 of 22 MSA sentences as MSA**. It mostly called them Gulf or Levantine (e.g. "رفع الطلاب العلم في اليوم الوطني" → Gulf 83%). Trusting it would have skipped diacritization for most MSA input.

ArabLingo therefore decides with a rule. The text is treated as dialect only if it contains **dialect-specific words** (e.g. وش، أبغى، شو، بدك، إزيك، النهارده، شلون، بزاف; list in `app/services/dialect_id.py`). The model then picks among the dialects those words point to. Otherwise the text is treated as MSA, and flagged low-confidence if the model disagreed.

On this set the result went from **10/28 (model alone) to 28/28 (rule)**. This is **in-sample** — the word list was written while looking at these sentences — so it must be validated on new data. Every result shows the decision and its reason, and the user can override the dialect. The word list should grow from approved "incorrect dialect identification" corrections.

## 6. Models evaluated but not run, and next steps

* **CATT** (Abjad AI, ArabicNLP 2024). Character-based encoder-only and encoder-decoder transformers trained with Noisy-Student. The paper reports state-of-the-art DER on WikiNews and on the CATT benchmark, and a relative DER 9.36% better than GPT-4-turbo on CATT. The licence is now Apache 2.0. The `catt-tashkeel` package is tiny because the checkpoints are downloaded separately from the project's GitHub Releases, which were not reachable from this build environment. **Next step:** add a `CattEngine` adapter (same interface as `engines.py`) and run `evaluation/run_eval.py`. It is the most likely upgrade for the primary engine. Note that it returns one vocalization without alternatives, so CAMeL's analyzer would still supply the candidates.
* **Farasa** (QCRI). Offers diacritization through a REST API (`/msa/webapi/diacritizeV2`) and downloadable JARs. The package is for research use; non-research use requires contacting QCRI. QCRI has also published dialectal (Moroccan) diacritization work. Worth testing for Maghrebi input if licensing fits.
* **Sadeed** (Misraj, 2025). Fine-tuned from the 1.5B-parameter Kuwain model. Reports 1.2% DER / 2.4% WER on its own benchmark, and introduces the SadeedDiac-25 benchmark (CA + MSA). Too heavy for CPU-only interactive use. If your AI provider runs on GPUs, it could serve as the engine behind the AI's diacritic choices.
* **Your AI model.** The contract (`/api/ai/schema`) already asks the AI for `diacritic_choices`, `msa_diacritic_choices`, `source_vocalized` and `msa_equivalent_vocalized`. ArabLingo compares the AI's own vocalization with the pipeline's and reports the token-level agreement on every result, so disagreements are visible instead of silently overwritten.

## 7. Re-running the evaluation

```bash
cd backend
python -m evaluation.run_eval                     # CAMeL BERT/MLE + Mishkal
ENABLE_SHAKKALA=1 TF_USE_LEGACY_KERAS=1 python -m evaluation.run_eval   # + Shakkala (requirements-optional.txt)
```

Add sentences to `evaluation/testset.json`. Each item needs a fully vocalized `gold` and, for homographs, the 0-based `target` index of the ambiguous word.

### Sources
* CAMeL Tools — https://github.com/CAMeL-Lab/camel_tools ; camel_diac — https://camel-tools.readthedocs.io/en/latest/cli/camel_diac.html
* Mishkal — https://github.com/linuxscout/mishkal
* Shakkala — https://github.com/Barqawiz/Shakkala
* CATT — Alasmary et al., ArabicNLP 2024, https://aclanthology.org/2024.arabicnlp-1.21 ; https://pypi.org/project/catt-tashkeel/
* Farasa — https://alt.qcri.org/farasa/ ; https://farasa.qcri.org
* Sadeed — Aldallal et al., 2025, https://arxiv.org/abs/2504.21635 ; https://github.com/misraj-ai/Sadeed
