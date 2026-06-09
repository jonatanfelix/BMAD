import re
from dataclasses import dataclass
from pathlib import Path


_WS_RE = re.compile(r"\s+")


def _norm_text(s: str) -> str:
    s = (s or "").replace("\n", " ")
    s = _WS_RE.sub(" ", s).strip()
    return s


def _words(s: str) -> list[str]:
    s = _norm_text(s).lower()
    if not s:
        return []
    return [w for w in re.split(r"\s+", s) if w]


def _clamp01(x: float) -> float:
    if x < 0.0:
        return 0.0
    if x > 1.0:
        return 1.0
    return x


@dataclass
class WordTime:
    word: str
    start: float
    end: float


def load_transcript_words(transcript_path: Path) -> list[WordTime]:
    """Load per-clip transcript JSON and return word timings.

    Expected format (Whisper-like): {segments:[{words:[{word,start,end},...]}]}
    Returns empty list if missing or unparseable.
    """
    try:
        p = Path(transcript_path)
        if not p.exists():
            return []
        import json

        obj = json.loads(p.read_text(encoding="utf-8"))
        out: list[WordTime] = []
        for seg in obj.get("segments") or []:
            for w in (seg.get("words") or []):
                try:
                    out.append(
                        WordTime(
                            word=str(w.get("word") or "").strip(),
                            start=float(w.get("start") or 0.0),
                            end=float(w.get("end") or 0.0),
                        )
                    )
                except Exception:
                    continue
        # Ensure monotonic ordering
        out.sort(key=lambda x: (x.start, x.end))
        return out
    except Exception:
        return []


def join_transcript_text(transcript_path: Path) -> str:
    try:
        import json

        p = Path(transcript_path)
        if not p.exists():
            return ""
        obj = json.loads(p.read_text(encoding="utf-8"))
        parts = []
        for seg in obj.get("segments") or []:
            t = (seg.get("text") or "").strip()
            if t:
                parts.append(t)
        return _norm_text(" ".join(parts))
    except Exception:
        return ""


def compute_initial_silence(words: list[WordTime], clip_start: float = 0.0) -> float:
    if not words:
        return 3.0
    try:
        return max(0.0, float(words[0].start) - float(clip_start))
    except Exception:
        return 3.0


def count_words_in_window(words: list[WordTime], start: float, end: float) -> int:
    if not words:
        return 0
    c = 0
    for w in words:
        if w.start >= end:
            break
        if w.end <= start:
            continue
        c += 1
    return c


def compute_dead_air_ratio(words: list[WordTime], duration: float, gap_min: float = 0.45) -> float:
    if not words or not duration or duration <= 0:
        return 0.0

    dead = 0.0
    prev = words[0]
    for w in words[1:]:
        gap = float(w.start) - float(prev.end)
        if gap > gap_min:
            dead += (gap - gap_min)
        prev = w

    return max(0.0, dead / float(duration))


def duration_fit_score(duration: float, target_lo: float = 20.0, target_hi: float = 40.0, hard_min: float = 12.0, hard_max: float = 65.0) -> float:
    """0..1 score; prefers target range, penalizes outside; near-zero beyond hard bounds."""
    try:
        d = float(duration)
    except Exception:
        return 0.0

    if d <= 0:
        return 0.0
    if d < hard_min or d > hard_max:
        return 0.05

    if target_lo <= d <= target_hi:
        return 1.0
    if d < target_lo:
        # ramp up from hard_min..target_lo
        return _clamp01((d - hard_min) / max(0.001, (target_lo - hard_min)))
    # d > target_hi: ramp down target_hi..hard_max
    return _clamp01(1.0 - ((d - target_hi) / max(0.001, (hard_max - target_hi))))


def hook_proxy_score(text: str, words_timing: list[WordTime] | None = None) -> tuple[float, dict]:
    """Hook proxy 0..1 using text + optional timing (first ~3s)."""
    t = _norm_text(text)
    toks = _words(t)

    # Timing-derived signals
    initial_silence = None
    wps_3s = None
    if words_timing is not None:
        initial_silence = compute_initial_silence(words_timing, 0.0)
        wc3 = count_words_in_window(words_timing, 0.0, 3.0)
        wps_3s = wc3 / 3.0

    # Text-only filler/greeting penalty
    early = " ".join(toks[:16])
    filler_hit = False
    filler_patterns = [
        r"\bhalo\b", r"\bguys\b", r"\bwelcome\b", r"\bselamat\b", r"\bassalamualaikum\b",
        r"\bjangan lupa\b", r"\bsubscribe\b", r"\blik(e)?\b", r"\bfollow\b",
        r"\bsebelum\b.*\bmulai\b",
    ]
    for pat in filler_patterns:
        if re.search(pat, early, flags=re.IGNORECASE):
            filler_hit = True
            break

    filler_pen = 1.0 if filler_hit else 0.0

    # Hook cues
    cue = 0.0
    cue_patterns = [
        r"\bini\s+dia\b", r"\brahasia\b", r"\bternyata\b", r"\bkesalahan\b", r"\bkuncinya\b",
        r"\bcara\b", r"\btips\b", r"\bgimana\b", r"\bkenapa\b", r"\bapa\s+yang\b",
        r"\bkalau\s+kamu\b", r"\bjangan\b",
    ]
    low = t.lower()
    if any(re.search(p, low) for p in cue_patterns):
        cue += 0.12
    if "?" in t:
        cue += 0.08
    if re.search(r"\b\d+\b", t):
        cue += 0.06
    cue = min(0.2, cue)

    # Density proxy
    if wps_3s is None:
        # Approx from text (first 12 words)
        wps_3s = min(6.0, len(toks[:12]) / 3.0)
    density_score = _clamp01((wps_3s - 1.6) / (3.2 - 1.6))

    if initial_silence is None:
        initial_silence = 0.0
    silence_pen = _clamp01((initial_silence - 0.25) / 0.75)

    score = _clamp01(0.55 * density_score + 0.35 * (1.0 - silence_pen) + cue - 0.6 * filler_pen)
    details = {
        "initial_silence": float(initial_silence),
        "wps_3s": float(wps_3s),
        "early_filler": bool(filler_hit),
    }
    return score, details


def closure_proxy_score(text: str) -> float:
    toks = _words(text)
    if not toks:
        return 0.0

    bad_end = {"dan", "tapi", "karena", "jadi", "yang", "kalau", "kalo", "atau"}
    filler_end = {"eee", "eh", "anu", "gitu", "kayak"}
    last = toks[-1]
    if last in bad_end or last in filler_end:
        return 0.2

    # Bonus for explicit payoff markers near end
    tail = " ".join(toks[-12:])
    payoff = ["intinya", "kesimpulannya", "jadi", "kuncinya", "pelajarannya", "makanya"]
    if any(p in tail for p in payoff):
        return 1.0
    return 0.65


def focus_proxy_score(text: str) -> float:
    toks = _words(text)
    if len(toks) < 10:
        return 0.6
    mid = toks[3:-3] if len(toks) > 8 else toks
    if not mid:
        return 0.6

    uniq = len(set(mid))
    utr = uniq / max(1, len(mid))
    # Sweet spot ~0.35-0.60
    drift = abs(utr - 0.48)
    base = _clamp01(1.0 - (drift / 0.25))

    markers = ["anyway", "btw", "ngomong-ngomong", "by", "the", "way", "berikutnya"]
    marker_hits = 0
    low = [t.lower() for t in mid]
    for m in markers:
        marker_hits += low.count(m)
    marker_pen = min(0.4, marker_hits * 0.08)
    return _clamp01(base - marker_pen)


def compute_retention_score(text: str, duration: float, words_timing: list[WordTime] | None = None) -> tuple[int, list[str], dict]:
    """Return retention score 0..100, reasons (top few), and metrics."""
    t = _norm_text(text)
    hook, hook_details = hook_proxy_score(t, words_timing=words_timing)
    dur_score = duration_fit_score(duration)
    close = closure_proxy_score(t)
    focus = focus_proxy_score(t)

    dead_air_ratio = 0.0
    if words_timing is not None:
        dead_air_ratio = compute_dead_air_ratio(words_timing, duration)
    dead_air_score = _clamp01(1.0 - (dead_air_ratio / 0.12)) if dead_air_ratio > 0 else 1.0

    # Continuity: compare first 3s vs first 8s density
    cont = 1.0
    if words_timing is not None:
        wps3 = hook_details.get("wps_3s", 0.0)
        wc8 = count_words_in_window(words_timing, 0.0, 8.0)
        wps8 = wc8 / 8.0
        drop = max(0.0, float(wps3) - float(wps8))
        cont = _clamp01(1.0 - drop / 1.0)

    s01 = (0.22 * dur_score) + (0.26 * hook) + (0.10 * cont) + (0.18 * dead_air_score) + (0.14 * focus) + (0.10 * close)
    score = int(round(100.0 * _clamp01(s01)))

    reasons: list[str] = []
    if duration < 15:
        reasons.append(f"DURATION_SHORT:{duration:.1f}s")
    elif duration > 60:
        reasons.append(f"DURATION_LONG:{duration:.1f}s")

    if hook_details.get("initial_silence", 0.0) > 1.0:
        reasons.append(f"HOOK_DEAD_AIR:{hook_details['initial_silence']:.2f}s")
    if hook_details.get("early_filler"):
        reasons.append("HOOK_FILLER")
    if hook < 0.35:
        reasons.append(f"HOOK_WEAK:{hook:.2f}")
    if words_timing is not None and dead_air_ratio > 0.18:
        reasons.append(f"DEAD_AIR_HIGH:{dead_air_ratio:.2f}")
    if close < 0.4:
        reasons.append("NO_CLOSURE")

    metrics = {
        "duration": float(duration),
        "duration_fit": float(dur_score),
        "hook": float(hook),
        "closure": float(close),
        "focus": float(focus),
        "dead_air_ratio": float(dead_air_ratio),
        **hook_details,
    }
    return score, reasons[:4], metrics
