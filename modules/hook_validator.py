from __future__ import annotations

import json
import os
import base64
import re
import subprocess
import time
import random
from pathlib import Path
from typing import Any, Dict

from modules.policy_resolver import resolve_retry_policy


LEADING_FILLERS = {
    "dan",
    "jadi",
    "kayak",
    "kaya",
    "gitu",
    "nih",
    "kan",
    "deh",
    "dong",
    "sih",
    "ya",
    "oh",
    "nah",
    "iya",
    "terus",
    "tapi",
}

DISCOURSE_WORDS = {
    "gue",
    "gua",
    "lu",
    "loh",
    "bro",
    "nih",
    "dong",
}

QUESTION_WORDS = {
    "apa",
    "kenapa",
    "gimana",
    "bagaimana",
    "siapa",
    "kapan",
    "dimana",
    "berapa",
}

TOPIC_STOPWORDS = {
    "play",
    "stop",
    "lanjut",
    "podcast",
    "official",
    "episode",
    "ft",
    "feat",
    "with",
    "kenapa",
    "apa",
    "atau",
    "kalau",
    "misalnya",
    "ternyata",
    "banyak",
    "disitu",
    "situ",
    "dia",
    "ini",
    "itu",
    "yang",
    "dan",
    "dari",
    "untuk",
    "ada",
    "kalo",
    "gitu",
}

LOW_QUALITY_MARKERS = {
    "share",
    "screen",
    "any",
    "time",
    "at",
    "official",
    "episode",
}

BMAD_ROOT = Path(__file__).resolve().parents[1]
LEARNING_REFS_PATH = BMAD_ROOT / "runtime" / "research" / "learning_references.json"

VAGUE_TOKENS = {
    "dia",
    "itu",
    "ini",
    "begitu",
    "gitu",
    "situ",
    "disitu",
    "ternyata",
}

SAFE_TOPIC_KEYWORDS = {
    "cashback",
    "kartu",
    "kredit",
    "bunga",
    "bonus",
    "miles",
    "iphone",
    "bank",
    "dealer",
    "edc",
    "poin",
    "spending",
    "sultan",
    "penipuan",
    "telepon",
    "ai",
    "msci",
    "ihsg",
    "fed",
    "jci",
    "investor",
    "inflow",
    "outflow",
    "pasar",
    "ekonomi",
    "izin",
    "perusahaan",
    "jepang",
    "indeks",
    "dolar",
    "rupiah",
    "resesi",
    "ekspor",
    "impor",
    "saham",
    "obligasi",
    "inflasi",
}

KEYWORD_STOPWORDS = {
    "ternyata",
    "misalnya",
    "karena",
    "soalnya",
    "cuma",
    "juga",
    "udah",
    "sudah",
    "kalau",
    "kalo",
    "banget",
    "banyak",
    "sekali",
    "kayak",
    "gimana",
    "apakah",
    "berarti",
    "hingga",
    "sampai",
    "dengan",
    "untuk",
    "dalam",
    "tentang",
    "langsung",
    "sendiri",
    "statement",
    "maka",
    "mereka",
    "akan",
    "ngeritik",
}

HOOK_RULES_TEXT = """HOOK ACCEPTANCE RULES (WAJIB):
1) Kontekstual: hook harus nyambung langsung dengan isi potongan video.
2) Jelas untuk awam: hindari jargon teknis tanpa konteks.
3) Pancing penasaran: ada curiosity gap yang spesifik, bukan clickbait kosong.
4) Tidak membingungkan: jangan pakai referensi ngambang seperti 'dia/itu/ini' tanpa subjek.
5) Natural bahasa Indonesia: enak dibaca, bukan terjemahan kaku.
6) Ringkas: tidak bertele-tele.
7) Awali dengan nada tanya (question-led opening), bukan pernyataan datar.
"""

MEANING_STOPWORDS = LEADING_FILLERS | {
    "yang",
    "itu",
    "ini",
    "aja",
    "juga",
    "udah",
    "sudah",
    "kayak",
    "kalo",
    "kalau",
    "misalnya",
    "cuma",
}


def _clean_text(text: str) -> str:
    s = str(text or "").strip()
    s = re.sub(r"\s+", " ", s)
    return s


def _word_count(text: str) -> int:
    return len([w for w in _clean_text(text).split(" ") if w])


def _dedupe_adjacent_words(text: str) -> str:
    out: list[str] = []
    prev = ""
    for w in _clean_text(text).split(" "):
        key = re.sub(r"[^a-z0-9]", "", w.lower())
        if key and key == prev:
            continue
        out.append(w)
        prev = key
    return _clean_text(" ".join(out))


def _strip_leading_fillers(text: str) -> str:
    words = [w for w in _clean_text(text).split(" ") if w]
    while words:
        head = re.sub(r"[^a-z0-9]", "", words[0].lower())
        if head in LEADING_FILLERS:
            words.pop(0)
        else:
            break
    return _clean_text(" ".join(words))


def _limit_words(text: str, max_words: int) -> str:
    words = [w for w in _clean_text(text).split(" ") if w]
    if len(words) <= max_words:
        return _clean_text(" ".join(words))
    return _clean_text(" ".join(words[:max_words]))


def _force_question_opening(text: str, max_words: int) -> str:
    t = _clean_text(text)
    if not t:
        return ""

    head = re.sub(r"[^a-zA-Z]", "", t.split(" ", 1)[0]).lower()
    if head in QUESTION_WORDS:
        out = t
    else:
        out = f"Kenapa {t[0].lower() + t[1:] if len(t) > 1 else t.lower()}"

    out = _limit_words(out, max_words=max_words)
    if not out.endswith(("?", "!")):
        out = out.rstrip(".") + "?"
    return _clean_text(out)


def _extract_candidate_title(clip_data: Dict[str, Any]) -> str:
    moment = (clip_data or {}).get("moment") if isinstance(clip_data, dict) else {}
    if not isinstance(moment, dict):
        return ""
    return _clean_text(str(moment.get("candidate_title") or ""))


def _extract_transcript_text(clip_data: Dict[str, Any]) -> str:
    moment = (clip_data or {}).get("moment") if isinstance(clip_data, dict) else {}
    if not isinstance(moment, dict):
        return ""
    return _clean_text(str(moment.get("transcript") or ""))


def _extract_first_clause(text: str, max_words: int = 12) -> str:
    t = _clean_text(text)
    if not t:
        return ""
    # Prefer short clause before strong punctuation.
    clause = re.split(r"[.!?]", t, maxsplit=1)[0]
    clause = _strip_leading_fillers(_dedupe_adjacent_words(clause))
    return _limit_words(clause, max_words=max_words)


def _extract_subject(source_title: str, clip_title: str) -> str:
    merged = _clean_text(f"{source_title} {clip_title}")
    if not merged:
        return ""
    # Grab 1-2 capitalized words as rough subject name/entity.
    tokens = re.findall(r"\b[A-Z][a-zA-Z]{2,}\b", merged)
    if not tokens:
        return ""
    if len(tokens) >= 2:
        return f"{tokens[0]} {tokens[1]}"
    return tokens[0]


def _extract_topic_label(source_title: str, clip_title: str, transcript_text: str) -> str:
    merged = _clean_text(f"{source_title} {clip_title} {transcript_text}")
    if not merged:
        return ""

    # Prefer known finance/media acronyms and strong entities.
    for key in ("MSCI", "IHSG", "FED", "BI", "JCI"):
        if re.search(rf"\b{re.escape(key)}\b", merged, flags=re.IGNORECASE):
            return key

    # Fallback: first clean token from title-like strings.
    tokens = re.findall(r"\b[A-Za-z][A-Za-z0-9]{2,}\b", _clean_text(f"{source_title} {clip_title}"))
    for tok in tokens:
        t = tok.strip()
        if not t:
            continue
        tl = t.lower()
        if tl in TOPIC_STOPWORDS or tl in QUESTION_WORDS or tl in VAGUE_TOKENS:
            continue
        return t
    return ""


def _simplify_for_awam(text: str) -> str:
    t = _clean_text(text)
    if not t:
        return ""
    replacements = {
        "probabilitas": "peluang",
        "trigger": "pemicu",
        "second wave": "gelombang kedua",
        "frontier": "level bawah",
        "concern": "kekhawatiran",
        "make sense": "masuk akal",
    }
    out = t
    for src, dst in replacements.items():
        out = re.sub(re.escape(src), dst, out, flags=re.IGNORECASE)
    return _clean_text(out)


def _has_meaning_tokens(text: str, min_count: int = 2) -> bool:
    tokens = re.findall(r"\b[a-zA-Z]{3,}\b", _clean_text(text).lower())
    strong = [t for t in tokens if t not in MEANING_STOPWORDS]
    return len(strong) >= min_count


def _extract_local_keyword(local_ctx: str) -> str:
    text = _clean_text(local_ctx).lower()
    if not text:
        return ""

    tokens = re.findall(r"\b[a-zA-Z][a-zA-Z0-9-]{3,}\b", text)
    if not tokens:
        return ""

    filtered = [
        t
        for t in tokens
        if t not in TOPIC_STOPWORDS
        and t not in VAGUE_TOKENS
        and t not in DISCOURSE_WORDS
        and t not in KEYWORD_STOPWORDS
        and t not in LOW_QUALITY_MARKERS
    ]
    if not filtered:
        return ""

    # Prefer known safe business/finance keywords when present.
    for t in filtered:
        if t in SAFE_TOPIC_KEYWORDS:
            return t

    return ""


def _awam_template_from_context(source_title: str, candidate_title: str, transcript_text: str) -> str:
    local_ctx = _clean_text(f"{candidate_title} {transcript_text}").lower()
    full_ctx = _clean_text(f"{source_title} {candidate_title} {transcript_text}").lower()
    if not full_ctx:
        return ""

    if "bunga" in local_ctx and ("20" in local_ctx or "puluhan" in local_ctx):
        return "Kok bunga kartu kredit bisa sampai 20%?"
    if "dealer" in local_ctx and ("loyal" in local_ctx or "merek" in local_ctx):
        return "Kenapa dealer bisa pindah merek kalau lebih cuan?"
    if "semi-sultan" in local_ctx or "sultan" in local_ctx:
        return "Berapa pengeluaran biar masuk level kartu sultan?"
    if "iphone" in local_ctx and ("cashback" in local_ctx or "miles" in local_ctx):
        return "Belanja iPhone pakai kartu ini beneran lebih untung?"
    if "bank" in local_ctx and ("ngasih" in local_ctx or "cashback" in local_ctx):
        return "Bank kasih cashback besar, mereka untungnya dari mana?"
    if ("gak dapet" in local_ctx or "tidak dapet" in local_ctx or "nggak dapet" in local_ctx) and (
        "bonus" in local_ctx or "batas" in local_ctx or "batasan" in local_ctx
    ):
        return "Kenapa pengeluaran besar tetap bisa gagal dapat bonus?"
    if "miles" in local_ctx and ("singapore" in local_ctx or "airlines" in local_ctx):
        return "Kenapa banyak orang kejar miles Singapore Airlines?"
    if "edc" in local_ctx and "cashback" in local_ctx:
        return "Biaya EDC itu ngaruh ke cashback kita seberapa besar?"
    if ("penipu" in local_ctx or "ditipu" in local_ctx or "ai" in local_ctx) and ("telepon" in local_ctx or "suara" in local_ctx):
        return "Penipuan AI lewat telepon bisa nguras rekening gimana caranya?"
    if "spending" in local_ctx and ("jut" in local_ctx or "miliar" in local_ctx):
        return "Spending segini per bulan sebenarnya dapet benefit apa?"
    if "kartu kredit" in local_ctx:
        return "Di kartu kredit ini, untung-ruginya paling besar di mana?"
    if "bonus" in local_ctx and "batas" in local_ctx:
        return "Kenapa bonus kartu sering mentok walau transaksi besar?"
    if "poin" in local_ctx and "batas" in local_ctx:
        return "Kok poin kartu bisa mentok walau pemakaian terus naik?"

    local_keyword = _extract_local_keyword(local_ctx)
    if local_keyword:
        return f"Sebenarnya isu {local_keyword} ini dampaknya ke kita apa?"
    if "cashback" in local_ctx and ("5%" in local_ctx or "5 persen" in local_ctx):
        return "Kok cashback bisa sampai 5%, untungnya dari mana?"

    topic = _extract_topic_label("", candidate_title, transcript_text)
    if not topic:
        topic = _extract_topic_label(source_title, candidate_title, transcript_text)
    topic_l = topic.lower() if topic else ""
    topic_safe = bool(
        topic
        and topic_l not in TOPIC_STOPWORDS
        and topic_l not in VAGUE_TOKENS
        and (topic.isupper() or topic_l in SAFE_TOPIC_KEYWORDS)
    )
    if topic_safe:
        return f"Kenapa {topic} ini bisa kejadian, dan dampaknya ke kita apa?"
    return "Sebenarnya inti pembahasan ini apa, dan dampaknya ke kita apa?"


def _looks_like_low_quality_seed(text: str) -> bool:
    t = _clean_text(text)
    if not t:
        return True

    tokens = re.findall(r"\b[a-zA-Z0-9%]+\b", t.lower())
    if len(tokens) < 3:
        return True

    # Mostly filler or weak words -> low meaning.
    if not _has_meaning_tokens(t, min_count=2):
        return True

    # Detect obvious mixed/awkward English transcript snippets.
    marker_hits = sum(1 for tok in tokens if tok in LOW_QUALITY_MARKERS)
    if marker_hits >= 2:
        return True

    # Conversational fragments are usually poor as opening hook text.
    discourse_hits = sum(1 for tok in tokens if tok in DISCOURSE_WORDS)
    if discourse_hits >= 2:
        return True

    if tokens and tokens[0] in {"iya", "oke", "nah", "jadi"} and "kenapa" not in tokens and "apa" not in tokens:
        return True

    low = t.lower()
    if "ditutup-tutupin" in low or low.startswith("udah mulai") or low.startswith("sudah mulai"):
        return True

    # Leading numeric fragments usually read awkward as hook.
    if re.match(r"^[0-9%\s.,-]+$", t):
        return True

    return False


def _is_contextless_hook(hook: str, source_title: str, candidate_title: str, transcript_text: str) -> bool:
    t = _clean_text(hook).lower()
    if not t:
        return True

    tokens = re.findall(r"\b[a-zA-Z0-9%]+\b", t)
    if len(tokens) < 4:
        return True

    vague_hits = sum(1 for tok in tokens if tok in VAGUE_TOKENS)
    if vague_hits >= 2:
        return True

    strong_tokens = {
        tok
        for tok in tokens
        if len(tok) >= 4
        and tok not in MEANING_STOPWORDS
        and tok not in DISCOURSE_WORDS
        and tok not in VAGUE_TOKENS
    }
    if not strong_tokens:
        return True

    ctx = _clean_text(f"{source_title} {candidate_title} {transcript_text}").lower()
    ctx_tokens = {
        tok
        for tok in re.findall(r"\b[a-zA-Z0-9%]+\b", ctx)
        if len(tok) >= 4 and tok not in TOPIC_STOPWORDS
    }

    if strong_tokens.isdisjoint(ctx_tokens):
        if not re.search(r"\d+\s*%", t):
            return True

    return False


def evaluate_packaging_seed(text: str, source_title: str = "", candidate_title: str = "", transcript_text: str = "") -> dict:
    """Heuristic packaging/title seed check used before OpenClaw/upload decisions.

    Returns a small diagnostic payload so downstream stages can make a consistent
    keep/block/fallback decision using the same OpenClaw-aligned heuristics.
    """
    cleaned = _clean_text(text)
    low_quality = _looks_like_low_quality_seed(cleaned)
    contextless = _is_contextless_hook(cleaned, source_title, candidate_title, transcript_text)
    return {
        "text": cleaned,
        "low_quality": bool(low_quality),
        "contextless": bool(contextless),
        "ok": bool(cleaned) and not bool(low_quality) and not bool(contextless),
    }


def _normalize_phrase(text: str, max_words: int) -> str:
    t = _clean_text(text)
    if not t:
        return ""
    replacements = {
        "what can go wrong": "apa yang bisa salah",
        "what could go wrong": "apa yang bisa salah",
    }
    low = t.lower()
    for src, dst in replacements.items():
        low = low.replace(src, dst)
    t = low

    t = re.sub(r"\bpasti pertanyaan adalah\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\bjadi pertanyaannya\b", "", t, flags=re.IGNORECASE)
    t = re.sub(r"\s+", " ", t).strip(" ,.-")

    t = _dedupe_adjacent_words(t)
    t = _strip_leading_fillers(t)
    t = _extract_first_clause(t, max_words=max_words)
    return t


def _to_title_case_like(text: str) -> str:
    t = _clean_text(text)
    if not t:
        return ""
    return t[0].upper() + t[1:]


def _craft_contextual_curiosity_hook(
    seed_text: str,
    clip_data: Dict[str, Any],
    source_title: str,
    min_words: int,
    max_words: int,
) -> str:
    candidate_title = _extract_candidate_title(clip_data)
    transcript_text = _extract_transcript_text(clip_data)

    phrase = _normalize_phrase(seed_text, max_words=max_words)
    if _looks_like_low_quality_seed(phrase):
        phrase = ""
    if _word_count(phrase) < max(2, min_words - 1):
        phrase = _normalize_phrase(candidate_title, max_words=max_words)
    if _looks_like_low_quality_seed(phrase):
        phrase = ""
    if _word_count(phrase) < max(2, min_words - 1):
        phrase = _normalize_phrase(_extract_first_clause(transcript_text, max_words=max_words), max_words=max_words)
    if _looks_like_low_quality_seed(phrase):
        phrase = ""

    if not phrase or not _has_meaning_tokens(phrase, min_count=2):
        phrase = _awam_template_from_context(source_title, candidate_title, transcript_text)

    phrase = _simplify_for_awam(phrase)
    low = phrase.lower()
    subject = _extract_subject(source_title, candidate_title)
    topic = _extract_topic_label(source_title, candidate_title, transcript_text)

    if "apa yang bisa salah" in low:
        if topic:
            hook = f"Kalau {topic} ini gagal, dampaknya ke kita apa?"
        else:
            hook = "Kalau ini gagal, dampaknya ke kita apa?"
    elif "panik" in low and subject:
        hook = f"Inilah yang bikin {subject} panik banget!"
    elif "peluang" in low and ("gagal" in low or "turun" in low):
        hook = f"Sebenarnya, seberapa besar peluang {topic or 'ini'} gagal?"
    elif any(low.startswith(q + " ") for q in QUESTION_WORDS) or low in QUESTION_WORDS:
        hook = _to_title_case_like(phrase).rstrip(".!?") + "?"
    elif "kenapa" in low:
        hook = _to_title_case_like(phrase).rstrip(".!?") + "?"
    else:
        hook = _awam_template_from_context(source_title, candidate_title, transcript_text)
        if not hook:
            hook = f"Sebenarnya, {_to_title_case_like(phrase).rstrip('.!?')}?"

    hook = _limit_words(_clean_text(hook), max_words=max_words)
    if not hook.endswith(("?", "!")):
        hook = hook.rstrip(".") + "?"

    if _word_count(hook) < min_words:
        hook = _awam_template_from_context(source_title, candidate_title, transcript_text)

    if _looks_like_low_quality_seed(hook) or _is_contextless_hook(hook, source_title, candidate_title, transcript_text):
        hook = _awam_template_from_context(source_title, candidate_title, transcript_text)

    hook = _force_question_opening(_limit_words(_clean_text(hook), max_words=max_words), max_words=max_words)

    return _clean_text(hook)


def _extract_transcript_fallback(transcript_path: Path, max_words: int = 14) -> str:
    if not transcript_path.exists():
        return ""
    try:
        import json

        data = json.loads(transcript_path.read_text(encoding="utf-8"))
    except Exception:
        return ""

    words: list[str] = []
    segments = data.get("segments") if isinstance(data, dict) else []
    if not isinstance(segments, list):
        return ""

    for seg in segments:
        if not isinstance(seg, dict):
            continue

        seg_words = seg.get("words")
        if isinstance(seg_words, list) and seg_words:
            for w in seg_words:
                if not isinstance(w, dict):
                    continue
                token = _clean_text(str(w.get("word") or ""))
                if token:
                    words.append(token)
                if len(words) >= max_words:
                    break
        else:
            seg_text = _clean_text(str(seg.get("text") or ""))
            if seg_text:
                words.extend([w for w in seg_text.split(" ") if w])

        if len(words) >= max_words:
            break

    return _clean_text(" ".join(words[:max_words]))


def _read_transcript_excerpt(transcript_path: Path, max_chars: int = 1200) -> str:
    if not transcript_path.exists():
        return ""
    try:
        data = json.loads(transcript_path.read_text(encoding="utf-8"))
    except Exception:
        return ""

    segments = data.get("segments") if isinstance(data, dict) else []
    if not isinstance(segments, list):
        return ""

    out: list[str] = []
    total = 0
    for seg in segments:
        if not isinstance(seg, dict):
            continue
        txt = _clean_text(str(seg.get("text") or ""))
        if not txt:
            continue
        if total + len(txt) + 1 > max_chars:
            remain = max(0, max_chars - total)
            if remain > 0:
                out.append(txt[:remain].rstrip())
            break
        out.append(txt)
        total += len(txt) + 1
        if total >= max_chars:
            break
    return _clean_text(" ".join(out))


def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except Exception:
        return int(default)


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except Exception:
        return float(default)


def _resolve_gemini_model(config: Dict[str, Any], llm_cfg: Dict[str, Any]) -> str:
    model = _clean_text(str((llm_cfg or {}).get("model") or ""))
    if model:
        return model

    settings = (config or {}).get("settings", {}) if isinstance(config, dict) else {}
    ms = settings.get("moment_selection", {}) if isinstance(settings, dict) else {}
    gcli = ms.get("gemini_cli", {}) if isinstance(ms, dict) else {}
    model = _clean_text(str(gcli.get("model") or ""))
    return model or "gemini-2.5-flash"


def _extract_json_object(raw: str) -> Dict[str, Any]:
    s = str(raw or "").strip()
    if not s:
        raise ValueError("EMPTY_LLM_RESPONSE")

    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", s, re.DOTALL)
    if m:
        s = m.group(1).strip()
    else:
        start = s.find("{")
        end = s.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("LLM_JSON_NOT_FOUND")
        s = s[start : end + 1]

    s = re.sub(r",\s*([}\]])", r"\1", s)
    obj = json.loads(s)
    if not isinstance(obj, dict):
        raise ValueError("LLM_JSON_NOT_OBJECT")
    return obj


def _gemini_cli_call(prompt: str, model: str, timeout_sec: int) -> str:
    cmd0 = "gemini.cmd" if os.name == "nt" else "gemini"
    run_cmd = [cmd0, "--prompt", "-"]
    if model:
        run_cmd.extend(["--model", model])

    try:
        p = subprocess.run(
            run_cmd,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=float(timeout_sec or 30),
        )
    except FileNotFoundError:
        # Windows fallback if .cmd is not resolved
        run_cmd[0] = "gemini"
        p = subprocess.run(
            run_cmd,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=float(timeout_sec or 30),
        )

    rc = getattr(p, "returncode", 1)
    try:
        rc = int(1 if rc is None else rc)
    except Exception:
        rc = 1
    if rc != 0:
        raise RuntimeError((p.stderr or p.stdout or "gemini_cli_failed").strip())

    out = (p.stdout or "").strip()
    if not out:
        raise RuntimeError("gemini_cli_empty_output")
    return out


def _openclaw_glm_call(prompt: str, grader_cfg: Dict[str, Any], timeout_sec: int) -> str:
    model_raw = _clean_text(str((grader_cfg or {}).get("model") or "zai/glm-4.7")) or "zai/glm-4.7"
    model_name = model_raw.split("/", 1)[1] if "/" in model_raw else model_raw
    endpoint = _clean_text(str((grader_cfg or {}).get("endpoint") or ""))
    max_tokens = _safe_int((grader_cfg or {}).get("max_tokens"), 900)
    temperature = _safe_float((grader_cfg or {}).get("temperature"), 0.1)

    prompt_b64 = base64.b64encode(str(prompt or "").encode("utf-8")).decode("ascii")
    endpoint_final = endpoint or "https://api.z.ai/api/coding/paas/v4/chat/completions"
    script_tpl = """python3 - <<'PY'
import os, json, base64, urllib.request, urllib.error

env_file = os.path.expanduser('~/.openclaw/.env')
if os.path.exists(env_file):
    try:
        with open(env_file, 'r', encoding='utf-8', errors='ignore') as f:
            for raw in f:
                line = raw.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue
                key, val = line.split('=', 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and key not in os.environ:
                    os.environ[key] = val
    except Exception:
        pass

prompt = base64.b64decode('__PROMPT_B64__').decode('utf-8','replace')
model = '__MODEL__'
endpoint = '__ENDPOINT__'
max_tokens = __MAX_TOKENS__
temperature = __TEMPERATURE__

api_key = os.environ.get('GLM_API_KEY') or os.environ.get('ZAI_API_KEY') or os.environ.get('OPENAI_API_KEY')
if not api_key:
    raise SystemExit('MISSING_OPENCLAW_GLM_API_KEY')

payload = {
    'model': model,
    'messages': [
        {'role': 'user', 'content': prompt}
    ],
    'thinking': {'type': 'disabled'},
    'temperature': temperature,
    'max_tokens': max_tokens,
}

req = urllib.request.Request(
    endpoint,
    data=json.dumps(payload).encode('utf-8'),
    headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + api_key,
    },
)
try:
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode('utf-8','replace'))
except urllib.error.HTTPError as e:
    try:
        body = e.read().decode('utf-8','replace')
    except Exception:
        body = str(e)
    raise SystemExit(f'OPENCLAW_GLM_HTTP_{e.code}:{body[:500]}')

choices = data.get('choices') if isinstance(data, dict) else []
if not isinstance(choices, list) or not choices:
    raise SystemExit('OPENCLAW_GLM_EMPTY_CHOICES')
msg = choices[0].get('message') if isinstance(choices[0], dict) else {}
text = msg.get('content') if isinstance(msg, dict) else ''
text = str(text or '').strip()
if not text:
    raise SystemExit('OPENCLAW_GLM_EMPTY_CONTENT')
print(text)
PY"""
    cmd_script = (
        script_tpl
        .replace("__PROMPT_B64__", prompt_b64)
        .replace("__MODEL__", model_name)
        .replace("__ENDPOINT__", endpoint_final)
        .replace("__MAX_TOKENS__", str(int(max_tokens)))
        .replace("__TEMPERATURE__", str(float(temperature)))
    )

    p = subprocess.run(
        ["wsl", "bash", "-lc", cmd_script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=float(max(20, timeout_sec or 180)),
    )

    rc = getattr(p, "returncode", 1)
    try:
        rc = int(1 if rc is None else rc)
    except Exception:
        rc = 1
    if rc != 0:
        raise RuntimeError(_clean_text((p.stderr or p.stdout or "openclaw_glm_failed")))

    out = (p.stdout or "").strip()
    if not out:
        raise RuntimeError("openclaw_glm_empty_output")
    return out


def _9router_grade(prompt: str, model: str = "flash", timeout_sec: int = 90) -> Dict[str, Any]:
    """Call 9Router for hook grading via OpenAI-compatible API."""
    import requests
    import logging
    logger = logging.getLogger(__name__)
    api_key = os.environ.get("NINEROUTER_API_KEY")
    if not api_key:
        raise RuntimeError(
            "NINEROUTER_API_KEY not set. "
            "Set it in env or .env file. Do not hardcode."
        )
    logger.info(f"9Router call: model={model}, prompt_len={len(prompt)}")
    try:
        r = requests.post(
            "http://127.0.0.1:20128/v1/chat/completions",
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": "You are a hook quality grader. Respond with JSON only."},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 500,
                "temperature": 0.1,
            },
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=float(max(20, timeout_sec or 90)),
        )
        r.raise_for_status()
        raw_text = r.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        if not raw_text:
            raise RuntimeError("9router_empty_output")
        return _extract_json_object(raw_text)
    except requests.RequestException as e:
        raise RuntimeError(f"9router_failed: {e}")


def _grade_with_provider(
    prompt: str,
    provider: str,
    model: str,
    timeout_sec: int,
    grader_cfg: Dict[str, Any],
) -> Dict[str, Any]:
    p = str(provider or "").strip().lower()
    if p == "gemini_cli":
        raw = _gemini_cli_call(prompt, model=model or "gemini-2.5-flash", timeout_sec=timeout_sec)
        return _extract_json_object(raw)

    if p in {"openclaw_glm47", "openclaw_glm", "openclaw"}:
        raw = _openclaw_glm_call(prompt, grader_cfg=grader_cfg, timeout_sec=timeout_sec)
        return _extract_json_object(raw)

    if p == "9router":
        return _9router_grade(prompt, model=model or "gaspol", timeout_sec=timeout_sec)

    raise RuntimeError(f"HOOK_GRADE_PROVIDER_UNSUPPORTED:{provider}")

def _extract_context_keywords(text: str, max_keywords: int = 8) -> list[str]:
    tokens = re.findall(r"\b[a-zA-Z][a-zA-Z0-9%-]{3,}\b", _clean_text(text).lower())
    if not tokens:
        return []

    filtered = [
        t
        for t in tokens
        if t not in TOPIC_STOPWORDS
        and t not in MEANING_STOPWORDS
        and t not in DISCOURSE_WORDS
        and t not in VAGUE_TOKENS
        and t not in KEYWORD_STOPWORDS
        and t not in LOW_QUALITY_MARKERS
    ]
    if not filtered:
        return []

    counts: Dict[str, int] = {}
    for t in filtered:
        counts[t] = counts.get(t, 0) + 1

    ranked = sorted(counts.items(), key=lambda x: (0 if x[0] in SAFE_TOPIC_KEYWORDS else 1, -x[1], x[0]))
    return [k for k, _ in ranked[:max_keywords]]


def _normalize_generated_hook(text: str, min_words: int, max_words: int) -> str:
    t = _clean_text(text).strip('"\'`')
    t = _dedupe_adjacent_words(t)
    t = _strip_leading_fillers(t)
    t = _limit_words(t, max_words=max_words)
    if not t:
        return ""
    t = _force_question_opening(t, max_words=max_words)
    if t:
        t = t[0].upper() + t[1:]
    if _word_count(t) < min_words:
        return ""
    return _clean_text(t)


def _load_learning_reference_block(max_items: int = 3) -> str:
    try:
        if not LEARNING_REFS_PATH.exists():
            return ""
        raw = json.loads(LEARNING_REFS_PATH.read_text(encoding="utf-8"))
        items = raw if isinstance(raw, list) else raw.get("items", [])
        if not isinstance(items, list) or not items:
            return ""

        rows = []
        for idx, it in enumerate(items[:max_items], start=1):
            if not isinstance(it, dict):
                continue
            title = str(it.get("title") or "").strip()
            pattern = str(it.get("pattern") or "").strip()
            do_use = str(it.get("do") or "").strip()
            avoid = str(it.get("avoid") or "").strip()
            if not title and not pattern:
                continue
            rows.append(
                "\n".join(
                    [
                        f"{idx}) {title or '-'}",
                        f"   - Pattern: {pattern or '-'}",
                        f"   - Pakai: {do_use or '-'}",
                        f"   - Hindari: {avoid or '-'}",
                    ]
                )
            )

        if not rows:
            return ""
        return "\nREFERENSI GAYA TERBARU (jadikan inspirasi, jangan copas):\n" + "\n".join(rows) + "\n"
    except Exception:
        return ""


def _build_generation_prompt(
    source_title: str,
    candidate_title: str,
    transcript_excerpt: str,
    context_keywords: list[str],
    min_words: int,
    max_words: int,
    previous_feedback: str = "",
) -> str:
    keywords_txt = ", ".join(context_keywords) if context_keywords else "(tidak ada)"
    feedback_block = ""
    if previous_feedback:
        feedback_block = f"\nCATATAN PERBAIKAN DARI VALIDATOR (wajib dipatuhi):\n{previous_feedback}\n"
    refs_block = _load_learning_reference_block(max_items=3)

    return f"""Kamu adalah OpenClaw Hook Generator untuk video shorts bahasa Indonesia.

{HOOK_RULES_TEXT}

KONTEKS VIDEO:
- Judul sumber: {source_title or '-'}
- Candidate title: {candidate_title or '-'}
- Potongan transcript: {transcript_excerpt or '-'}
- Kata kunci konteks: {keywords_txt}
{feedback_block}
{refs_block}
TUGAS:
- Buat tepat 1 hook pembuka.
- Panjang hook: {min_words}-{max_words} kata.
- Hook wajib diawali pertanyaan yang natural (nada tanya), bukan statement datar.
- Hook wajib spesifik terhadap konteks di atas.
- Hindari kalimat template umum yang bisa dipakai ke video lain.

Output WAJIB valid JSON saja:
{{
  "hook_text": "...",
  "reason": "maks 20 kata",
  "context_anchor": ["keyword1", "keyword2"]
}}
"""


def _build_grading_prompt(
    source_title: str,
    candidate_title: str,
    transcript_excerpt: str,
    hook_text: str,
) -> str:
    return f"""Kamu adalah OpenClaw Hook Validator.

{HOOK_RULES_TEXT}

Nilai hook berikut berdasarkan konteks video.

KONTEKS:
- Judul sumber: {source_title or '-'}
- Candidate title: {candidate_title or '-'}
- Potongan transcript: {transcript_excerpt or '-'}

HOOK YANG DINILAI:
{hook_text}

Skor 0-10 untuk:
- question_opening
- context_relevance
- awam_clarity
- curiosity_strength
- naturalness
- specificity
- confusion_risk (10 = sangat membingungkan, 0 = sangat jelas)

Putuskan ACCEPT hanya jika hook benar-benar kontekstual, jelas, dan dibuka dengan nada tanya.

Output WAJIB valid JSON saja:
{{
  "verdict": "ACCEPT|REJECT",
  "overall": 0,
  "scores": {{
    "question_opening": 0,
    "context_relevance": 0,
    "awam_clarity": 0,
    "curiosity_strength": 0,
    "naturalness": 0,
    "specificity": 0,
    "confusion_risk": 0
  }},
  "fail_reasons": ["..."],
  "rewrite_hint": "max 20 kata"
}}
"""


def _grade_is_accepted(grade: Dict[str, Any], min_overall: float, max_confusion: float) -> bool:
    verdict = str(grade.get("verdict") or "").strip().upper()
    overall = _safe_float(grade.get("overall"), 0.0)
    scores = grade.get("scores") if isinstance(grade.get("scores"), dict) else {}
    question_score = _safe_float(scores.get("question_opening"), 0.0)
    context_score = _safe_float(scores.get("context_relevance"), 0.0)
    awam_score = _safe_float(scores.get("awam_clarity"), 0.0)
    curiosity_score = _safe_float(scores.get("curiosity_strength"), 0.0)
    confusion = _safe_float(scores.get("confusion_risk"), 10.0)

    return (
        verdict == "ACCEPT"
        and overall >= float(min_overall)
        and question_score >= 7.0
        and context_score >= 7.0
        and awam_score >= 7.0
        and curiosity_score >= 7.0
        and confusion <= float(max_confusion)
    )


def _generate_hook_with_llm(
    clip_data: Dict[str, Any],
    subtitle_meta: Dict[str, Any] | None,
    transcript_path: Path,
    source_title: str,
    config: Dict[str, Any],
    policy: Dict[str, Any],
    min_words: int,
    max_words: int,
) -> Dict[str, Any]:
    llm_cfg = (policy.get("llm") or {}) if isinstance(policy, dict) else {}
    gen_cfg = (llm_cfg.get("generator") or {}) if isinstance(llm_cfg.get("generator"), dict) else {}
    grade_cfg = (llm_cfg.get("grader") or {}) if isinstance(llm_cfg.get("grader"), dict) else {}

    gen_provider = str(gen_cfg.get("provider") or llm_cfg.get("provider") or "gemini_cli").strip().lower()
    grade_provider = str(grade_cfg.get("provider") or llm_cfg.get("grade_provider") or "openclaw_glm47").strip().lower()

    if gen_provider != "gemini_cli":
        return {
            "ok": False,
            "error": f"HOOK_LLM_GENERATOR_UNSUPPORTED:{gen_provider or 'none'}",
        }

    gen_model = _clean_text(str(gen_cfg.get("model") or "")) or _resolve_gemini_model(config, llm_cfg)
    grade_model = _clean_text(str(grade_cfg.get("model") or "")) or "zai/glm-4.7"

    timeout_sec = _safe_int(llm_cfg.get("timeout_sec"), 90)
    gen_timeout_sec = _safe_int(gen_cfg.get("timeout_sec"), timeout_sec)
    grade_timeout_sec = _safe_int(grade_cfg.get("timeout_sec"), max(timeout_sec, 120))

    policy = resolve_retry_policy(
        config,
        stage="hook_llm",
        default_retries=max(1, _safe_int(llm_cfg.get("max_attempts"), 6)),
        default_backoff_sec=max(1.0, _safe_float(llm_cfg.get("retry_initial_delay_sec"), 2.0)),
        default_max_backoff_sec=max(1.0, _safe_float(llm_cfg.get("retry_max_delay_sec"), 15.0)),
        default_backoff_factor=max(1.1, _safe_float(llm_cfg.get("backoff_factor"), 1.7)),
        default_jitter_sec=0.0,
        default_fail_action="fail",
    )
    max_attempts = int(policy.get("retries") or 1)
    delay_sec = float(policy.get("backoff_sec") or 1.0)
    max_delay_sec = float(policy.get("max_backoff_sec") or delay_sec)
    backoff = float(policy.get("backoff_factor") or 1.7)
    jitter_sec = max(0.0, float(policy.get("jitter_sec") or 0.0))
    min_overall = _safe_float(llm_cfg.get("min_overall_score"), 7.5)
    max_confusion = _safe_float(llm_cfg.get("max_confusion_score"), 3.0)
    context_chars = max(500, _safe_int(llm_cfg.get("max_context_chars"), 1200))

    moment = (clip_data or {}).get("moment") if isinstance(clip_data, dict) else {}
    candidate_title = _clean_text(str((moment or {}).get("candidate_title") or ""))
    transcript_text = _clean_text(str((moment or {}).get("transcript") or ""))
    if not transcript_text:
        transcript_text = _read_transcript_excerpt(transcript_path, max_chars=context_chars)
    if not transcript_text:
        transcript_text = _extract_transcript_fallback(transcript_path, max_words=120)

    subtitle_hint = _clean_text(str((subtitle_meta or {}).get("hook_text") or "")) if isinstance(subtitle_meta, dict) else ""
    context_text = _clean_text(" ".join([source_title, candidate_title, transcript_text, subtitle_hint]))
    context_keywords = _extract_context_keywords(context_text, max_keywords=8)

    previous_feedback = ""
    last_error = "HOOK_LLM_GENERATION_FAILED"
    last_grade: Dict[str, Any] | None = None

    for attempt in range(1, max_attempts + 1):
        try:
            gen_prompt = _build_generation_prompt(
                source_title=source_title,
                candidate_title=candidate_title,
                transcript_excerpt=transcript_text,
                context_keywords=context_keywords,
                min_words=min_words,
                max_words=max_words,
                previous_feedback=previous_feedback,
            )
            gen_raw = _gemini_cli_call(gen_prompt, model=gen_model, timeout_sec=gen_timeout_sec)
            gen_obj = _extract_json_object(gen_raw)

            hook_text = _normalize_generated_hook(str(gen_obj.get("hook_text") or ""), min_words=min_words, max_words=max_words)
            if not hook_text:
                raise ValueError("HOOK_LLM_EMPTY_OR_TOO_SHORT")
            if _looks_like_low_quality_seed(hook_text) or _is_contextless_hook(hook_text, source_title, candidate_title, transcript_text):
                raise ValueError("HOOK_LLM_CONTEXTLESS")

            grade_prompt = _build_grading_prompt(
                source_title=source_title,
                candidate_title=candidate_title,
                transcript_excerpt=transcript_text,
                hook_text=hook_text,
            )
            grade_obj = _grade_with_provider(
                prompt=grade_prompt,
                provider=grade_provider,
                model=grade_model,
                timeout_sec=grade_timeout_sec,
                grader_cfg=grade_cfg,
            )
            last_grade = grade_obj

            if _grade_is_accepted(grade_obj, min_overall=min_overall, max_confusion=max_confusion):
                return {
                    "ok": True,
                    "hook_text": hook_text,
                    "source": f"llm:{gen_provider}|grade:{grade_provider}",
                    "word_count": _word_count(hook_text),
                    "attempts": attempt,
                    "grade": grade_obj,
                }

            fail_reasons = grade_obj.get("fail_reasons") if isinstance(grade_obj.get("fail_reasons"), list) else []
            hint = _clean_text(str(grade_obj.get("rewrite_hint") or ""))
            fail_txt = "; ".join([_clean_text(str(x)) for x in fail_reasons if _clean_text(str(x))])
            previous_feedback = _clean_text(" | ".join([x for x in [fail_txt, hint] if x]))
            last_error = "HOOK_LLM_GRADE_REJECT"

        except Exception as e:
            last_error = _clean_text(str(e)) or "HOOK_LLM_GENERATION_FAILED"

        if attempt < max_attempts:
            sleep_for = delay_sec
            if jitter_sec > 0:
                sleep_for += random.uniform(0.0, jitter_sec)
            time.sleep(max(0.05, sleep_for))
            delay_sec = min(max_delay_sec, delay_sec * backoff)

    return {
        "ok": False,
        "error": last_error,
        "attempts": max_attempts,
        "grade": last_grade or {},
    }


def resolve_required_hook(
    clip_data: Dict[str, Any],
    subtitle_meta: Dict[str, Any] | None,
    transcript_path: Path,
    config: Dict[str, Any],
    source_title: str = "",
) -> Dict[str, Any]:
    policy = (((config or {}).get("settings") or {}).get("hook_policy") or {})
    min_words = int(policy.get("min_words") or 4)
    max_words = int(policy.get("max_words") or 14)
    use_transcript_fallback = bool(policy.get("generate_fallback_from_transcript", True))

    llm_cfg = (policy.get("llm") or {}) if isinstance(policy, dict) else {}
    llm_enabled = bool(llm_cfg.get("enabled", True))
    llm_required = bool(llm_cfg.get("required", True))
    allow_heuristic_fallback = bool(llm_cfg.get("allow_heuristic_fallback", False))

    if llm_enabled:
        llm_result = _generate_hook_with_llm(
            clip_data=clip_data,
            subtitle_meta=subtitle_meta,
            transcript_path=transcript_path,
            source_title=source_title,
            config=config,
            policy=policy,
            min_words=min_words,
            max_words=max_words,
        )
        if llm_result.get("ok"):
            out = {
                "ok": True,
                "hook_text": str(llm_result.get("hook_text") or ""),
                "source": str(llm_result.get("source") or "llm:gemini_cli|grade:openclaw_glm47"),
                "word_count": int(llm_result.get("word_count") or 0),
            }
            if llm_result.get("attempts") is not None:
                out["attempts"] = int(llm_result.get("attempts") or 0)
            if isinstance(llm_result.get("grade"), dict):
                out["grade"] = llm_result.get("grade")
            return out

        if llm_required and not allow_heuristic_fallback:
            return {
                "ok": False,
                "hook_text": "",
                "source": "llm:gemini_cli|grade:openclaw_glm47",
                "word_count": 0,
                "error": str(llm_result.get("error") or "HOOK_LLM_REQUIRED_FAILED"),
                "attempts": int(llm_result.get("attempts") or 0),
                "grade": llm_result.get("grade") if isinstance(llm_result.get("grade"), dict) else {},
            }

    candidates: list[tuple[str, str]] = []

    if isinstance(subtitle_meta, dict):
        candidates.append(("subtitle_meta", _clean_text(str(subtitle_meta.get("hook_text") or ""))))

    moment = (clip_data or {}).get("moment") if isinstance(clip_data, dict) else {}
    if isinstance(moment, dict):
        candidates.append(("moment_hook", _clean_text(str(moment.get("hook_text") or ""))))

    if use_transcript_fallback:
        fallback = _extract_transcript_fallback(transcript_path, max_words=max_words)
        candidates.append(("transcript_fallback", _clean_text(fallback)))

    for source, text in candidates:
        if not text:
            continue
        final_text = _craft_contextual_curiosity_hook(
            seed_text=text,
            clip_data=clip_data,
            source_title=source_title,
            min_words=min_words,
            max_words=max_words,
        )
        if _word_count(final_text) < min_words:
            continue

        return {
            "ok": True,
            "hook_text": final_text,
            "source": f"rewritten:{source}",
            "word_count": _word_count(final_text),
        }

    return {
        "ok": False,
        "hook_text": "",
        "source": "none",
        "word_count": 0,
        "error": "HOOK_REQUIRED_NOT_FOUND_OR_TOO_SHORT",
    }
