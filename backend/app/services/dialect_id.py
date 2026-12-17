"""Dialect identification with the CAMeL Tools MADAR-26 model (25 cities + MSA).

The model is a statistical classifier. Short inputs (1–3 words) are often misclassified,
so every response carries the full ranked list and a `low_confidence` flag; the UI lets
the user override the detected dialect.
"""
from __future__ import annotations

import threading

CITY = {
    "ALE": ("Aleppo", "Syria", "lev"), "ALG": ("Algiers", "Algeria", "maghrebi"), "ALX": ("Alexandria", "Egypt", "egy"),
    "AMM": ("Amman", "Jordan", "lev"), "ASW": ("Aswan", "Egypt", "egy"), "BAG": ("Baghdad", "Iraq", "iraqi"),
    "BAS": ("Basra", "Iraq", "iraqi"), "BEI": ("Beirut", "Lebanon", "lev"), "BEN": ("Benghazi", "Libya", "maghrebi"),
    "CAI": ("Cairo", "Egypt", "egy"), "DAM": ("Damascus", "Syria", "lev"), "DOH": ("Doha", "Qatar", "glf"),
    "FES": ("Fes", "Morocco", "maghrebi"), "JED": ("Jeddah", "Saudi Arabia", "glf"), "JER": ("Jerusalem", "Palestine", "lev"),
    "KHA": ("Khartoum", "Sudan", "sudanese"), "MOS": ("Mosul", "Iraq", "iraqi"), "MSA": ("Modern Standard Arabic", None, "msa"),
    "MUS": ("Muscat", "Oman", "glf"), "RAB": ("Rabat", "Morocco", "maghrebi"), "RIY": ("Riyadh", "Saudi Arabia", "glf"),
    "SAL": ("Salt", "Jordan", "lev"), "SAN": ("Sana'a", "Yemen", "yemeni"), "SFX": ("Sfax", "Tunisia", "maghrebi"),
    "TRI": ("Tripoli", "Libya", "maghrebi"), "TUN": ("Tunis", "Tunisia", "maghrebi"),
}
VARIETY_LABEL = {"msa": "Modern Standard Arabic", "glf": "Gulf (incl. Saudi)", "egy": "Egyptian", "lev": "Levantine",
                 "iraqi": "Iraqi", "maghrebi": "Maghrebi", "yemeni": "Yemeni", "sudanese": "Sudanese"}
# Which diacritization model to use per variety (CAMeL only ships MSA/GLF/EGY/LEV models)
DIAC_VARIETY = {"msa": "msa", "glf": "glf", "egy": "egy", "lev": "lev", "iraqi": "glf", "yemeni": "glf",
                "sudanese": "egy", "maghrebi": "msa"}


# High-frequency words that do not occur (with that meaning) in MSA. Used to decide MSA vs dialect,
# because the MADAR model labels most short MSA sentences as a dialect (see DIACRITIZATION_EVALUATION.md).
# Normalized (no hamza on alif, ى -> ي, ة -> ه). Extend this list from approved expert corrections.
DIALECT_MARKERS = {
    "glf": "وش ايش ليش وين ابغي ابي يبغي يبي تبي تبغي نبي نبغي زين حيل واجد الحين ذحين عساك هلا شلونك وشلون "
           "مبسوط مبسوطه ياخي يالله ودي",
    "egy": "ازيك ازاي ايه النهارده ده دي دول عايز عاوز عايزه مش كده بتاع اوي فين ليه امتي كويس بقي خالص "
           "ماتقلقش مبسوط",
    "lev": "شو بدي بدك بده بدها بدنا هيك كتير هلق هلا منيح كيفك كيفكم وين ليش هاد هاي تبع لسا مبسوط شلونك",
    "iraqi": "شلون اكو ماكو هوايه شكو شلونك",
    "maghrebi": "واش بزاف كيداير شنو دابا مزيان بغيت",
}
_MARKER_INDEX: dict[str, set[str]] = {}
for _v, _words in DIALECT_MARKERS.items():
    for _w in _words.split():
        _MARKER_INDEX.setdefault(_w, set()).add(_v)


def _norm_word(w: str) -> str:
    import re
    w = re.sub(r"[\u064b-\u0652\u0670\u0640]", "", w)
    w = re.sub(r"[^\u0621-\u064a]", "", w)
    w = w.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    if w.startswith("و") and w[1:] in _MARKER_INDEX:   # proclitic wa-
        w = w[1:]
    return w


def dialect_markers(text: str) -> list[dict]:
    out = []
    for raw in text.split():
        w = _norm_word(raw)
        if w in _MARKER_INDEX:
            out.append({"word": raw, "varieties": sorted(_MARKER_INDEX[w])})
    return out


class DialectService:
    _lock = threading.Lock()
    _model = None

    def _m(self):
        with self._lock:
            if DialectService._model is None:
                from camel_tools.dialectid import DialectIdentifier
                DialectService._model = DialectIdentifier.pretrained()
            return DialectService._model

    def available(self):
        from ..diacritization.engines import LOW_MEMORY_REASON, low_memory
        if low_memory():                       # MADAR-26 needs ~250 MB of RAM
            return False, LOW_MEMORY_REASON
        try:
            from camel_tools.data import CATALOGUE
            path = CATALOGUE.get_dataset("DialectID").path
            if path.exists() and any(path.iterdir()):
                return True, None
        except Exception:
            pass
        return False, "CAMeL dialect-ID model missing — run: camel_data -i dialectid-model26"

    def identify(self, text: str) -> dict:
        """Model prediction (MADAR-26) + decision rule:
        dialect only when dialect-specific words are present; the model then chooses among the
        varieties those words point to. Otherwise MSA (flagged low-confidence if the model disagrees)."""
        model = self._predict(text)
        markers = dialect_markers(text)
        if markers:
            allowed = set().union(*(set(m["varieties"]) for m in markers))
            ranked = [v for v in model["varieties"] if v["variety"] in allowed]
            if ranked and ranked[0]["score"] > 0.05:
                best = ranked[0]["variety"]
            else:   # model gives them ~0: majority vote of the markers
                counts: dict[str, int] = {}
                for m in markers:
                    for v in m["varieties"]:
                        counts[v] = counts.get(v, 0) + 1
                best = max(counts, key=counts.get)
            low = len(allowed) > 1 and (len(text.split()) < 3 or not ranked or ranked[0]["score"] < 0.5)
            reason = (f"Dialect words found ({', '.join(m['word'] for m in markers)}); "
                      f"the model ranks {VARIETY_LABEL[best]} highest among the matching dialects.")
            score = next((v["score"] for v in model["varieties"] if v["variety"] == best), 0.0)
        else:
            best = "msa"
            score = next((v["score"] for v in model["varieties"] if v["variety"] == "msa"), 0.0)
            low = model["variety"] != "msa"
            reason = ("No dialect-specific words found, so the text is treated as MSA." +
                      (f" The dialect model suggested {model['variety_label']} ({model['variety_score']:.0%}); "
                       "it often mislabels short MSA sentences." if low else ""))
        return {
            "is_msa": best == "msa", "variety": best, "variety_label": VARIETY_LABEL[best],
            "variety_score": round(score, 4), "decision_reason": reason, "markers": markers,
            "model": model, "varieties": model["varieties"], "top": model["top"],
            "diacritization_variety": DIAC_VARIETY[best], "low_confidence": low,
            "note": "Please confirm or choose the dialect manually." if low else None,
            "source": "decision rule (dialect word list) + camel_tools.dialectid MADAR-26",
        }

    def _predict(self, text: str) -> dict:
        pred = self._m().predict([text])[0]
        cities = sorted(pred.scores.items(), key=lambda kv: -kv[1])
        top = [{"label": c, "city": CITY[c][0], "country": CITY[c][1], "variety": CITY[c][2],
                "variety_label": VARIETY_LABEL[CITY[c][2]], "score": round(float(s), 4)} for c, s in cities]
        varieties: dict[str, float] = {}
        for t in top:
            varieties[t["variety"]] = varieties.get(t["variety"], 0) + t["score"]
        var_rank = sorted(varieties.items(), key=lambda kv: -kv[1])
        return {"variety": var_rank[0][0], "variety_label": VARIETY_LABEL[var_rank[0][0]],
                "variety_score": round(var_rank[0][1], 4),
                "varieties": [{"variety": v, "label": VARIETY_LABEL[v], "score": round(sc, 4)} for v, sc in var_rank[:6]],
                "top": top[:8]}
