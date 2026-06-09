from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from modules.telegram_notifier import send_message


BMAD_ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = BMAD_ROOT / "runtime" / "research"
RUNS_DIR = RUNTIME_DIR / "runs"
PROPOSALS_DIR = RUNTIME_DIR / "proposals"
AUDIT_DIR = RUNTIME_DIR / "audit"
SNAPSHOT_DIR = RUNTIME_DIR / "snapshots"
ACTIVE_POLICY_FILE = RUNTIME_DIR / "active_policy.json"
APPLY_LOCK_FILE = RUNTIME_DIR / ".apply.lock"
INGEST_LOCK_FILE = RUNTIME_DIR / ".ingest.lock"
NOTIFY_STATE_FILE = RUNTIME_DIR / "notify_state.json"
SUPPORTED_RUN_SCHEMAS = {"research_run_payload.v1"}

STATUSES = {
    "DRAFT",
    "PENDING_APPROVAL",
    "APPROVED",
    "REJECTED",
    "APPLIED",
    "ROLLED_BACK",
    "FAILED_APPLY",
    "EXPIRED",
}


def _now_iso() -> str:
    return datetime.now().isoformat()


def _read_yaml(path: Path) -> dict:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _write_yaml_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", dir=str(path.parent), suffix=".tmp") as tf:
        yaml.safe_dump(data, tf, allow_unicode=False, sort_keys=False)
        temp_name = tf.name
    os.replace(temp_name, str(path))


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", dir=str(path.parent), suffix=".tmp") as tf:
        tf.write(json.dumps(data, ensure_ascii=False, indent=2))
        temp_name = tf.name
    os.replace(temp_name, str(path))


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha256_text(s: str) -> str:
    return _sha256_bytes(s.encode("utf-8", errors="ignore"))


def _canonical_json_hash(obj: Any) -> str:
    return _sha256_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def _hash_file(path: Path) -> str:
    if not path.exists() or not path.is_file():
        return ""
    return _sha256_bytes(path.read_bytes())


def _hash_files(paths: list[Path]) -> str:
    parts = []
    for p in sorted(paths, key=lambda x: str(x).lower()):
        parts.append(str(p).lower())
        parts.append(_hash_file(p))
    return _sha256_text("\n".join(parts))


def _hash_dir(path: Path) -> str:
    if not path.exists() or not path.is_dir():
        return ""
    parts: list[str] = []
    for fp in sorted([x for x in path.rglob("*") if x.is_file()], key=lambda x: str(x).lower()):
        rel = str(fp.relative_to(path)).replace("\\", "/")
        parts.append(rel)
        parts.append(_hash_file(fp))
    return _sha256_text("\n".join(parts))


def _cfg() -> dict:
    return _read_yaml(BMAD_ROOT / "config" / "app_config.yaml")


def _research_cfg() -> dict:
    s = (_cfg().get("settings") or {}) if isinstance(_cfg(), dict) else {}
    g = (s.get("research_governance") or {}) if isinstance(s.get("research_governance"), dict) else {}
    return g


def _telegram_cfg() -> tuple[bool, str, str]:
    # Ensure placeholders like ${TELEGRAM_BOT_TOKEN} can resolve in CLI context.
    try:
        load_dotenv(BMAD_ROOT / ".env", override=False)
    except Exception:
        pass
    cfg = _research_cfg()
    t = (cfg.get("telegram") or {}) if isinstance(cfg.get("telegram"), dict) else {}
    enabled = bool(t.get("enabled", True))
    token = str(t.get("bot_token") or ((_cfg().get("telegram") or {}).get("bot_token") or "")).strip()
    chat_id = str(t.get("chat_id") or ((_cfg().get("telegram") or {}).get("chat_id") or "")).strip()
    return enabled, token, chat_id


def _should_send_pending_summary(proposal: dict) -> bool:
    cfg = _research_cfg()
    t = (cfg.get("telegram") or {}) if isinstance(cfg.get("telegram"), dict) else {}
    high_only = bool(t.get("high_confidence_only", True))
    high_thr = float(t.get("high_confidence_threshold", 0.85) or 0.85)
    max_per = int(t.get("max_summary_per_run_per_niche", 1) or 1)

    confidence = float(proposal.get("confidence") or 0.0)
    if high_only and confidence < high_thr:
        return False

    run_id = str(proposal.get("research_run_id") or "").strip()
    niche = str(proposal.get("niche") or "general").strip() or "general"
    if not run_id:
        return True

    key = f"{run_id}::{niche}"
    st = _read_json(NOTIFY_STATE_FILE)
    counts = st.get("pending_summary_counts", {}) if isinstance(st.get("pending_summary_counts"), dict) else {}
    used = int(counts.get(key) or 0)
    if used >= max(1, max_per):
        return False

    counts[key] = used + 1
    st["pending_summary_counts"] = counts
    _write_json(NOTIFY_STATE_FILE, st)
    return True


def _notify(text: str) -> None:
    try:
        enabled, token, chat_id = _telegram_cfg()
        if not enabled:
            return
        send_message(token, chat_id, text)
    except Exception:
        # fail-open
        return


def _actor() -> str:
    return str(os.environ.get("USERNAME") or os.environ.get("USER") or "unknown")


def _proposal_path(proposal_id: str) -> Path:
    return PROPOSALS_DIR / f"{proposal_id}.json"


def _run_path(run_id: str) -> Path:
    return RUNS_DIR / f"{run_id}.json"


def _audit_path(proposal_id: str) -> Path:
    return AUDIT_DIR / f"{proposal_id}.json"


def _proposal_exists(proposal_id: str) -> bool:
    return _proposal_path(proposal_id).exists()


def _load_proposal(proposal_id: str) -> dict:
    p = _read_json(_proposal_path(proposal_id))
    if not p:
        raise FileNotFoundError(f"proposal not found: {proposal_id}")
    return p


def _save_proposal(p: dict) -> None:
    proposal_id = str(p.get("proposal_id") or "").strip()
    if not proposal_id:
        raise ValueError("proposal_id is required")
    _write_json(_proposal_path(proposal_id), p)


def _append_audit(proposal_id: str, action: str, detail: dict) -> None:
    path = _audit_path(proposal_id)
    data = _read_json(path)
    events = data.get("events", []) if isinstance(data.get("events"), list) else []
    events.append({
        "ts": _now_iso(),
        "action": action,
        "actor": _actor(),
        "detail": detail or {},
    })
    data["proposal_id"] = proposal_id
    data["events"] = events
    _write_json(path, data)


def _is_expired(p: dict) -> bool:
    if str(p.get("status") or "") == "EXPIRED":
        return True
    expires_at = str(p.get("expires_at") or "").strip()
    if expires_at:
        try:
            return datetime.now() >= datetime.fromisoformat(expires_at)
        except Exception:
            pass
    try:
        created_at = datetime.fromisoformat(str(p.get("created_at")))
        ttl_days = int(p.get("ttl_days") or 14)
        return datetime.now() >= (created_at + timedelta(days=ttl_days))
    except Exception:
        return False


def _touch_expired_status(p: dict) -> dict:
    if _is_expired(p) and str(p.get("status") or "") in {"DRAFT", "PENDING_APPROVAL", "APPROVED"}:
        p["status"] = "EXPIRED"
        p["updated_at"] = _now_iso()
    return p


def _default_allowed_paths() -> list[str]:
    # blast-radius control, only research-safe knobs
    return [
        "config/niches_indonesia.yaml:podcast.",
        "config/niches_indonesia.yaml:comedy.",
        "config/niches_indonesia.yaml:educational.",
        "config/niches_indonesia.yaml:motivational.",
        "config/niches_indonesia.yaml:finance.",
        "config/niches_indonesia.yaml:gaming.",
        "config/app_config.yaml:settings.smart_v2.",
        "config/app_config.yaml:settings.hook_policy.",
        "config/app_config.yaml:settings.upload_gate.",
    ]


def _default_blocked_paths() -> list[str]:
    return [
        "config/app_config.yaml:telegram.",
        "config/app_config.yaml:youtube.credentials_path",
        "config/app_config.yaml:youtube.client_secret_path",
        "config/app_config.yaml:paths.",
        "config/app_config.yaml:settings.youtube_autotrigger.",
        "config/app_config.yaml:settings.tiktok_autotrigger.",
        "config/app_config.yaml:settings.research_governance.telegram.",
        "config/app_config.yaml:youtube.upload_schedule.",
    ]


def _rules() -> dict:
    cfg = _research_cfg()
    return {
        "min_samples": int(cfg.get("min_samples") or 30),
        "min_confidence": float(cfg.get("min_confidence") or 0.70),
        "ttl_days": int(cfg.get("ttl_days") or 14),
        "cooldown_days": int(cfg.get("cooldown_days") or 7),
        "allowed_paths": cfg.get("allowed_paths") or _default_allowed_paths(),
        "blocked_paths": cfg.get("blocked_paths") or _default_blocked_paths(),
    }


def _resolve_file_path(file_rel: str) -> Path:
    rel = str(file_rel or "config/app_config.yaml").replace("\\", "/")
    p = BMAD_ROOT / rel
    return p


def _path_allowed(file_rel: str, key_path: str) -> bool:
    combo = f"{str(file_rel).replace('\\', '/')}:" + str(key_path)
    r = _rules()
    blocked = [str(x) for x in r["blocked_paths"]]
    allowed = [str(x) for x in r["allowed_paths"]]
    for b in blocked:
        if combo.startswith(b):
            return False
    for a in allowed:
        if combo.startswith(a):
            return True
    return False


def _set_nested(d: dict, dotted_path: str, value: Any) -> None:
    parts = [p for p in str(dotted_path).split(".") if p]
    if not parts:
        raise ValueError("empty path")
    cur = d
    for k in parts[:-1]:
        nxt = cur.get(k)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[k] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _get_nested(d: dict, dotted_path: str) -> Any:
    parts = [p for p in str(dotted_path).split(".") if p]
    cur: Any = d
    for k in parts:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _validate_change_item(it: dict) -> tuple[Path, str]:
    if not isinstance(it, dict):
        raise ValueError("change item must be object")
    file_rel = str(it.get("file") or "config/app_config.yaml").replace("\\", "/")
    key_path = str(it.get("path") or "").strip()
    if not key_path:
        raise ValueError("change.path required")
    if not _path_allowed(file_rel, key_path):
        raise ValueError(f"path not allowed: {file_rel}:{key_path}")
    file_path = _resolve_file_path(file_rel)
    return file_path, key_path


def _validate_semantics(file_path: Path, cfg_obj: dict) -> None:
    # Lightweight semantic guards.
    if file_path.name == "app_config.yaml":
        try:
            ug = (((cfg_obj.get("settings") or {}).get("upload_gate") or {}))
            mn = float(ug.get("min_duration_sec") or 0)
            mx = float(ug.get("max_duration_sec") or 0)
            if mn <= 0 or mx <= 0 or mn > mx:
                raise ValueError("upload_gate duration contract invalid")
        except Exception as e:
            raise ValueError(f"semantic validation failed: {e}")


def _normalize_local_path(raw: str) -> Path:
    p = Path(str(raw).strip())
    if not p.is_absolute():
        p = BMAD_ROOT / p
    return p


def _iter_dataset_paths(obj: Any, prefix: str = "") -> list[tuple[str, Path]]:
    rows: list[tuple[str, Path]] = []
    if isinstance(obj, dict):
        for k in sorted(obj.keys(), key=lambda x: str(x)):
            key = f"{prefix}.{k}" if prefix else str(k)
            rows.extend(_iter_dataset_paths(obj.get(k), key))
        return rows
    if isinstance(obj, list):
        for i, v in enumerate(obj):
            key = f"{prefix}[{i}]" if prefix else f"[{i}]"
            rows.extend(_iter_dataset_paths(v, key))
        return rows
    if isinstance(obj, str) and obj.strip():
        rows.append((prefix or "path", _normalize_local_path(obj)))
    return rows


def _validate_and_hash_dataset_paths(dataset_paths: dict) -> dict:
    if not isinstance(dataset_paths, dict):
        raise ValueError("dataset_paths required")
    refs = _iter_dataset_paths(dataset_paths)
    if not refs:
        raise ValueError("dataset_paths must include at least one path")

    manifest_items: list[dict] = []
    for key, p in refs:
        if not p.exists():
            raise ValueError(f"dataset path not found: {key}={p}")
        if p.is_file():
            try:
                with p.open("rb") as fh:
                    _ = fh.read(1)
            except Exception as e:
                raise ValueError(f"dataset path not readable: {key}={p} ({e})")
            manifest_items.append({
                "key": key,
                "path": str(p),
                "type": "file",
                "hash": _hash_file(p),
            })
        elif p.is_dir():
            try:
                _ = [x.name for x in p.iterdir()]
            except Exception as e:
                raise ValueError(f"dataset dir not readable: {key}={p} ({e})")
            manifest_items.append({
                "key": key,
                "path": str(p),
                "type": "dir",
                "hash": _hash_dir(p),
            })
        else:
            raise ValueError(f"dataset path invalid type: {key}={p}")

    manifest_items = sorted(manifest_items, key=lambda x: (x.get("key", ""), x.get("path", "")))
    manifest_hash = _canonical_json_hash(manifest_items)
    return {
        "items": manifest_items,
        "dataset_manifest_hash": manifest_hash,
    }


def _validate_run_metadata(payload: dict) -> tuple[str, str, Any]:
    schema_version = str(payload.get("schema_version") or "").strip()
    if schema_version not in SUPPORTED_RUN_SCHEMAS:
        raise ValueError(f"unsupported schema_version: {schema_version}")

    created_at = str(payload.get("created_at") or "").strip()
    if not created_at:
        raise ValueError("created_at required")
    try:
        datetime.fromisoformat(created_at)
    except Exception:
        raise ValueError("created_at must be ISO datetime")

    generated_by = payload.get("generated_by")
    if isinstance(generated_by, dict):
        agent_id = str(generated_by.get("agent_id") or "").strip()
        machine_id = str(generated_by.get("machine_id") or "").strip()
        if not agent_id or not machine_id:
            raise ValueError("generated_by.agent_id and generated_by.machine_id required")
    elif isinstance(generated_by, str):
        if not generated_by.strip():
            raise ValueError("generated_by required")
    else:
        raise ValueError("generated_by required")

    return schema_version, created_at, generated_by


def _proposal_change_signature(changes: list[dict]) -> str:
    if not isinstance(changes, list):
        raise ValueError("changes must be list")
    for i, x in enumerate(changes):
        if not isinstance(x, dict):
            raise ValueError(f"changes[{i}] must be object")
    return _canonical_json_hash([
        {
            "file": str((x.get("file") or "config/app_config.yaml")).replace("\\", "/"),
            "path": x.get("path"),
            "to": x.get("to"),
        }
        for x in changes
    ])


def _deterministic_proposal_id(run_id: str, niche: str, changes: list[dict], idx: int) -> str:
    sig = _proposal_change_signature(changes)
    safe_niche = "".join(ch for ch in str(niche or "general").lower() if ch.isalnum() or ch in {"-", "_"}) or "general"
    return f"RP-{run_id}-{safe_niche}-{sig[:12]}-{idx + 1:02d}"


def _run_hash_payload(payload: dict, dataset_manifest_hash: str, proposals: list[dict], model_contract: dict) -> str:
    run_id = str(payload.get("research_run_id") or payload.get("run_id") or "").strip()
    norm = {
        "schema_version": payload.get("schema_version"),
        "research_run_id": run_id,
        "created_at": payload.get("created_at"),
        "generated_by": payload.get("generated_by"),
        "query": payload.get("query"),
        "niche": payload.get("niche"),
        "run_params": payload.get("run_params") or {},
        "model_contract": model_contract,
        "dataset_manifest_hash": dataset_manifest_hash,
        "proposals": [
            {
                "proposal_id": str(it.get("proposal_id") or "").strip(),
                "niche": str(it.get("niche") or payload.get("niche") or "general").strip() or "general",
                "sample_size": int(it.get("sample_size") or payload.get("sample_size") or 0),
                "confidence": float(it.get("confidence") or payload.get("confidence") or 0.0),
                "changes_signature": _proposal_change_signature(it.get("changes") or []),
                "evidence_hash": _canonical_json_hash(it.get("evidence") or payload.get("evidence") or {}),
            }
            for it in proposals
        ],
    }
    return _canonical_json_hash(norm)


def _human_diff(changes: list[dict]) -> str:
    lines = []
    for it in changes or []:
        f = str(it.get("file") or "config/app_config.yaml")
        p = str(it.get("path") or "")
        a = json.dumps(it.get("from"), ensure_ascii=True)
        b = json.dumps(it.get("to"), ensure_ascii=True)
        lines.append(f"- {f}:{p}\n  from: {a}\n  to:   {b}")
    return "\n".join(lines)


def _format_pending_message(proposal_id: str, proposal: dict) -> str:
    confidence = float(proposal.get("confidence") or 0.0)
    sample_size = int(proposal.get("sample_size") or 0)
    window_days = int(proposal.get("window_days") or 14)

    evidence = proposal.get("evidence") if isinstance(proposal.get("evidence"), dict) else {}
    ev_summary = evidence.get("summary") if isinstance(evidence.get("summary"), dict) else {}
    buckets = ev_summary.get("top_duration_buckets") if isinstance(ev_summary.get("top_duration_buckets"), list) else []
    hook_dist = ev_summary.get("hook_type_distribution") if isinstance(ev_summary.get("hook_type_distribution"), dict) else {}
    delta = ev_summary.get("viral_vs_nonviral_delta") if isinstance(ev_summary.get("viral_vs_nonviral_delta"), dict) else {}

    lines: list[str] = [
        "[RESEARCH] Proposal baru siap direview",
        "",
        f"ID: {proposal_id}",
        "Status: PENDING_APPROVAL (belum diterapkan)",
        f"Confidence: {confidence:.2f}",
        f"Sample: {sample_size}",
        f"Window: {window_days} hari",
    ]

    changes = proposal.get("changes") if isinstance(proposal.get("changes"), list) else []
    if changes:
        lines.append("")
        lines.append("Perubahan yang diusulkan:")
        for idx, ch in enumerate(changes[:3], start=1):
            file_rel = str(ch.get("file") or "config/app_config.yaml")
            key_path = str(ch.get("path") or "")
            before = json.dumps(ch.get("from"), ensure_ascii=True)
            after = json.dumps(ch.get("to"), ensure_ascii=True)
            lines.append(f"{idx}) {file_rel}:{key_path}")
            lines.append(f"   dari {before} -> {after}")
        if len(changes) > 3:
            lines.append(f"... +{len(changes) - 3} perubahan lain")

    if buckets:
        lines.append("")
        lines.append("Ringkasan evidence:")
        top = buckets[:3]
        for b in top:
            if isinstance(b, dict):
                bucket = str(b.get("bucket") or "unknown")
                vr = b.get("viral_rate")
                ss = b.get("sample_size")
                lines.append(f"- Durasi {bucket}: viral_rate={vr}, sample={ss}")

    if hook_dist:
        top_hooks = sorted(hook_dist.items(), key=lambda kv: kv[1], reverse=True)[:3]
        if top_hooks:
            hooks_txt = ", ".join([f"{k}={v}" for k, v in top_hooks])
            lines.append(f"- Distribusi hook: {hooks_txt}")

    if delta:
        med = delta.get("retention_median_delta")
        p75 = delta.get("retention_p75_delta")
        hook_med = delta.get("hook_score_median_delta")
        lines.append(f"- Delta viral vs non-viral: retention_median={med}, retention_p75={p75}, hook_median={hook_med}")

    lines.extend([
        "",
        "Catatan: ini rekomendasi berbasis data, belum tentu terbaik untuk selera channel. Review dulu sebelum ACC.",
        "",
        "Langkah aman:",
        f"1) Detail: python bmad_cli.py research show {proposal_id}",
        f"2) Diff: python bmad_cli.py research diff {proposal_id}",
        f"3) ACC: python bmad_cli.py research acc {proposal_id}",
        f"4) Tolak: python bmad_cli.py research reject {proposal_id} --reason \"alasan\"",
        "",
        "Via Telegram bot:",
        f"- /rshow {proposal_id}",
        f"- /rdiff {proposal_id}",
        f"- /racc {proposal_id}",
        f"- /rreject {proposal_id} alasan",
    ])
    return "\n".join(lines)


@contextmanager
def _file_lock(path: Path, timeout_sec: float = 15.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    start = time.time()
    fd = None
    while True:
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            os.write(fd, str(os.getpid()).encode("ascii", errors="ignore"))
            break
        except FileExistsError:
            if (time.time() - start) > timeout_sec:
                raise TimeoutError("apply lock timeout")
            time.sleep(0.25)
    try:
        yield
    finally:
        try:
            if fd is not None:
                os.close(fd)
        except Exception:
            pass
        try:
            if path.exists():
                path.unlink()
        except Exception:
            pass


def list_proposals(limit: int = 50) -> dict:
    PROPOSALS_DIR.mkdir(parents=True, exist_ok=True)
    rows = []
    for p in sorted(PROPOSALS_DIR.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        obj = _read_json(p)
        if not obj:
            continue
        obj = _touch_expired_status(obj)
        _save_proposal(obj)
        rows.append({
            "proposal_id": obj.get("proposal_id"),
            "research_run_id": obj.get("research_run_id"),
            "status": obj.get("status"),
            "confidence": obj.get("confidence"),
            "sample_size": obj.get("sample_size"),
            "created_at": obj.get("created_at"),
            "expires_at": obj.get("expires_at"),
        })
    return {"count": len(rows[:limit]), "items": rows[:limit]}


def show_proposal(proposal_id: str) -> dict:
    p = _load_proposal(proposal_id)
    p = _touch_expired_status(p)
    _save_proposal(p)
    return p


def create_or_update_proposal(payload: dict, *, force_update: bool = False) -> dict:
    # for research pipeline writer
    if not isinstance(payload, dict):
        raise ValueError("payload must be object")
    proposal_id = str(payload.get("proposal_id") or "").strip()
    if not proposal_id:
        raise ValueError("proposal_id required")

    now = _now_iso()
    existing = _read_json(_proposal_path(proposal_id)) if _proposal_exists(proposal_id) else {}

    existing_status = str(existing.get("status") or "").strip().upper() if existing else ""
    if existing and existing_status in {"APPROVED", "APPLIED"} and not force_update:
        raise ValueError(f"proposal is locked in status={existing_status}; use force_update=true to override")

    sample_size = int(payload.get("sample_size") or 0)
    confidence = float(payload.get("confidence") or 0.0)
    r = _rules()
    min_samples = int(payload.get("min_samples_required") or r["min_samples"])
    min_conf = float(payload.get("min_confidence_required") or r["min_confidence"])

    status = "PENDING_APPROVAL"
    if sample_size < min_samples or confidence < min_conf:
        status = "DRAFT"

    changes = payload.get("changes") or []
    if not isinstance(changes, list):
        raise ValueError("changes must be list")
    for it in changes:
        _validate_change_item(it)

    # confidence/cooldown signature
    change_signature_hash = _proposal_change_signature(changes)

    proposal = {
        **existing,
        **payload,
        "proposal_id": proposal_id,
        "status": status,
        "created_at": existing.get("created_at") or now,
        "updated_at": now,
        "ttl_days": int(payload.get("ttl_days") or r["ttl_days"]),
        "expires_at": payload.get("expires_at") or (datetime.now() + timedelta(days=int(payload.get("ttl_days") or r["ttl_days"]))).isoformat(),
        "sample_size": sample_size,
        "confidence": confidence,
        "min_samples_required": min_samples,
        "min_confidence_required": min_conf,
        "change_signature_hash": change_signature_hash,
    }

    # Must keep reproducibility linkage
    if not proposal.get("research_run_id"):
        raise ValueError("research_run_id required")
    if not isinstance(proposal.get("run_params"), dict):
        raise ValueError("run_params required")
    if not isinstance(proposal.get("dataset_paths"), dict):
        raise ValueError("dataset_paths required")

    # baseline hash for rebase guard
    touched_files = sorted({_resolve_file_path(str((it.get("file") or "config/app_config.yaml")).replace("\\", "/")) for it in changes}, key=lambda x: str(x))
    proposal["baseline_config_hash"] = proposal.get("baseline_config_hash") or _hash_files(touched_files)
    proposal["applied_config_hash"] = proposal.get("applied_config_hash") or ""

    # evidence hash for audit consistency
    proposal["evidence_hash"] = proposal.get("evidence_hash") or _canonical_json_hash(proposal.get("evidence") or {})

    _save_proposal(proposal)
    _append_audit(proposal_id, "CREATE_OR_UPDATE", {"status": status, "force_update": bool(force_update)})

    if status == "PENDING_APPROVAL" and _should_send_pending_summary(proposal):
        _notify(_format_pending_message(proposal_id, proposal))
    return proposal


def _validate_model_contract(model_contract: dict) -> dict:
    if not isinstance(model_contract, dict):
        raise ValueError("model_contract required")

    required_roles = ["generator", "grader"]
    out: dict[str, dict] = {}
    for role in required_roles:
        block = model_contract.get(role)
        if not isinstance(block, dict):
            raise ValueError(f"model_contract.{role} required")
        provider = str(block.get("provider") or "").strip()
        model = str(block.get("model") or "").strip()
        tier = str(block.get("tier") or "").strip()
        if not provider:
            raise ValueError(f"model_contract.{role}.provider required")
        if not model:
            raise ValueError(f"model_contract.{role}.model required")
        if not tier:
            raise ValueError(f"model_contract.{role}.tier required")
        out[role] = {
            **block,
            "provider": provider,
            "model": model,
            "tier": tier,
        }
    return out


def ingest_research_run(payload: dict) -> dict:
    """Ingest OpenClaw research output and emit governance proposals.

    Expected payload shape:
      {
        "research_run_id": "run_...",
        "run_params": {...},
        "dataset_paths": {...},
        "model_contract": {
          "generator": {"provider": "...", "model": "...", "tier": "flash"},
          "grader": {"provider": "...", "model": "...", "tier": "pro"}
        },
        "proposals": [
          {
            "proposal_id": "...",            # optional
            "sample_size": 100,
            "confidence": 0.81,
            "changes": [...],
            "evidence": {...}
          }
        ]
      }
    """
    if not isinstance(payload, dict):
        raise ValueError("payload must be object")

    schema_version, created_at, generated_by = _validate_run_metadata(payload)

    run_id = str(payload.get("research_run_id") or payload.get("run_id") or "").strip()
    if not run_id:
        raise ValueError("research_run_id required")

    run_params = payload.get("run_params")
    if not isinstance(run_params, dict):
        raise ValueError("run_params required")

    dataset_paths = payload.get("dataset_paths")
    if not isinstance(dataset_paths, dict):
        raise ValueError("dataset_paths required")
    dataset_manifest = _validate_and_hash_dataset_paths(dataset_paths)
    dataset_manifest_hash = str(dataset_manifest.get("dataset_manifest_hash") or "")

    model_contract = _validate_model_contract(payload.get("model_contract") or {})

    proposals = payload.get("proposals")
    if not isinstance(proposals, list) or not proposals:
        raise ValueError("proposals[] required")

    run_hash = _run_hash_payload(payload, dataset_manifest_hash, proposals, model_contract)
    force_update = bool(payload.get("force_update", False))

    r = _rules()
    min_samples = int(payload.get("min_samples_required") or r["min_samples"])
    min_conf = float(payload.get("min_confidence_required") or r["min_confidence"])
    ttl_days = int(payload.get("ttl_days") or r["ttl_days"])

    with _file_lock(INGEST_LOCK_FILE, timeout_sec=20.0):
        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        run_file = _run_path(run_id)
        existing_run = _read_json(run_file) if run_file.exists() else {}
        if existing_run:
            existing_hash = str(existing_run.get("run_hash") or "").strip()
            if existing_hash and existing_hash == run_hash:
                return {
                    "research_run_id": run_id,
                    "status": "ALREADY_INGESTED",
                    "proposals_created": 0,
                    "proposals_updated": 0,
                    "proposals_pending": existing_run.get("proposals_pending") or [],
                    "proposals_draft": existing_run.get("proposals_draft") or [],
                    "warnings": [],
                    "run_record": str(run_file),
                }
            raise ValueError("run_id conflict: existing run_id has different run_hash; use new research_run_id")

        emitted: list[dict] = []
        pending_ids: list[str] = []
        draft_ids: list[str] = []
        created_count = 0
        updated_count = 0

        for i, item in enumerate(proposals):
            if not isinstance(item, dict):
                raise ValueError(f"proposals[{i}] must be object")

            changes = item.get("changes") or []
            if not isinstance(changes, list):
                raise ValueError(f"proposals[{i}].changes must be list")
            for it in changes:
                _validate_change_item(it)

            niche = str(item.get("niche") or payload.get("niche") or "general").strip() or "general"
            proposal_id = str(item.get("proposal_id") or "").strip() or _deterministic_proposal_id(run_id, niche, changes, i)
            proposal_exists_before = _proposal_exists(proposal_id)
            proposal_dataset_paths = item.get("dataset_paths") if isinstance(item.get("dataset_paths"), dict) else dataset_paths
            proposal_dataset_manifest = _validate_and_hash_dataset_paths(proposal_dataset_paths)

            merged_payload = {
                **item,
                "proposal_id": proposal_id,
                "research_run_id": run_id,
                "run_params": {
                    **run_params,
                    "model_contract": model_contract,
                },
                "dataset_paths": proposal_dataset_paths,
                "dataset_manifest_hash": proposal_dataset_manifest.get("dataset_manifest_hash"),
                "sample_size": int(item.get("sample_size") or payload.get("sample_size") or 0),
                "confidence": float(item.get("confidence") or payload.get("confidence") or 0.0),
                "window_days": int(item.get("window_days") or payload.get("window_days") or 14),
                "niche": niche,
                "evidence": item.get("evidence") or payload.get("evidence") or {},
                "min_samples_required": int(item.get("min_samples_required") or min_samples),
                "min_confidence_required": float(item.get("min_confidence_required") or min_conf),
                "ttl_days": int(item.get("ttl_days") or ttl_days),
            }
            created = create_or_update_proposal(merged_payload, force_update=force_update)
            if proposal_exists_before:
                updated_count += 1
            else:
                created_count += 1
            status = str(created.get("status") or "")
            if status == "PENDING_APPROVAL":
                pending_ids.append(proposal_id)
            elif status == "DRAFT":
                draft_ids.append(proposal_id)
            emitted.append({
                "proposal_id": created.get("proposal_id"),
                "status": status,
                "confidence": created.get("confidence"),
                "sample_size": created.get("sample_size"),
            })

        run_obj = {
            "schema_version": schema_version,
            "research_run_id": run_id,
            "status": "INGESTED",
            "created_at": created_at,
            "generated_by": generated_by,
            "ingested_at": _now_iso(),
            "source": str(payload.get("source") or "openclaw").strip() or "openclaw",
            "query": str(payload.get("query") or "").strip(),
            "niche": str(payload.get("niche") or "general").strip() or "general",
            "run_params": run_params,
            "dataset_paths": dataset_paths,
            "dataset_manifest": dataset_manifest,
            "dataset_manifest_hash": dataset_manifest_hash,
            "model_contract": model_contract,
            "run_hash": run_hash,
            "proposal_ids": [x.get("proposal_id") for x in emitted],
            "proposals_pending": pending_ids,
            "proposals_draft": draft_ids,
            "proposals_created": created_count,
            "proposals_updated": updated_count,
            "proposal_count": len(emitted),
        }
        _write_json(run_file, run_obj)

        return {
            "research_run_id": run_id,
            "status": "INGESTED",
            "proposals_created": created_count,
            "proposals_updated": updated_count,
            "proposals_pending": pending_ids,
            "proposals_draft": draft_ids,
            "warnings": [],
            "proposal_count": len(emitted),
            "proposals": emitted,
            "run_record": str(run_file),
            "dataset_manifest_hash": dataset_manifest_hash,
        }


def approve_proposal(proposal_id: str) -> dict:
    p = _load_proposal(proposal_id)
    p = _touch_expired_status(p)
    if p.get("status") == "EXPIRED":
        raise ValueError("proposal expired")
    if p.get("status") not in {"PENDING_APPROVAL", "DRAFT"}:
        raise ValueError(f"cannot approve from status={p.get('status')}")
    p["status"] = "APPROVED"
    p["updated_at"] = _now_iso()
    p["approved_at"] = _now_iso()
    p["approved_by"] = _actor()
    _save_proposal(p)
    _append_audit(proposal_id, "APPROVE", {})
    _notify(f"[RESEARCH] APPROVED {proposal_id}")
    return p


def reject_proposal(proposal_id: str, reason: str = "") -> dict:
    p = _load_proposal(proposal_id)
    if p.get("status") in {"APPLIED", "ROLLED_BACK"}:
        raise ValueError("cannot reject after apply")
    p["status"] = "REJECTED"
    p["updated_at"] = _now_iso()
    p["rejected_at"] = _now_iso()
    p["rejected_by"] = _actor()
    p["rejected_reason"] = str(reason or "")
    _save_proposal(p)
    _append_audit(proposal_id, "REJECT", {"reason": reason})
    _notify(f"[RESEARCH] REJECTED {proposal_id}")
    return p


def diff_proposal(proposal_id: str) -> dict:
    p = _load_proposal(proposal_id)
    changes = p.get("changes") or []
    return {
        "proposal_id": proposal_id,
        "status": p.get("status"),
        "diff": _human_diff(changes),
        "changes": changes,
    }


def dry_run_apply(proposal_id: str) -> dict:
    p = _load_proposal(proposal_id)
    p = _touch_expired_status(p)
    _save_proposal(p)
    if p.get("status") != "APPROVED":
        raise ValueError(f"dry-run blocked: status must be APPROVED, got {p.get('status')}")

    changes = p.get("changes") or []
    touched_files = sorted({_resolve_file_path(str((it.get("file") or "config/app_config.yaml")).replace("\\", "/")) for it in changes}, key=lambda x: str(x))
    current_hash = _hash_files(touched_files)
    baseline_hash = str(p.get("baseline_config_hash") or "")
    rebase_required = bool(baseline_hash and current_hash != baseline_hash)

    # validate items + semantic simulation
    per_file_data: dict[str, dict] = {}
    for it in changes:
        file_path, key_path = _validate_change_item(it)
        if str(file_path) not in per_file_data:
            per_file_data[str(file_path)] = _read_yaml(file_path)
        cur = per_file_data[str(file_path)]
        _set_nested(cur, key_path, it.get("to"))

    for fp, obj in per_file_data.items():
        _validate_semantics(Path(fp), obj)

    return {
        "proposal_id": proposal_id,
        "ok": not rebase_required,
        "rebase_required": rebase_required,
        "baseline_config_hash": baseline_hash,
        "current_config_hash": current_hash,
        "touched_files": [str(x) for x in touched_files],
        "diff": _human_diff(changes),
    }


def apply_proposal(proposal_id: str) -> dict:
    p = _load_proposal(proposal_id)
    p = _touch_expired_status(p)
    _save_proposal(p)
    if p.get("status") != "APPROVED":
        raise ValueError(f"apply blocked: status must be APPROVED, got {p.get('status')}")

    with _file_lock(APPLY_LOCK_FILE, timeout_sec=15.0):
        changes = p.get("changes") or []
        touched_files = sorted({_resolve_file_path(str((it.get("file") or "config/app_config.yaml")).replace("\\", "/")) for it in changes}, key=lambda x: str(x))

        baseline_hash = str(p.get("baseline_config_hash") or "")
        current_hash = _hash_files(touched_files)
        if baseline_hash and current_hash != baseline_hash:
            p["status"] = "FAILED_APPLY"
            p["updated_at"] = _now_iso()
            p["failed_apply_reason"] = "BASELINE_HASH_MISMATCH_REBASE_REQUIRED"
            _save_proposal(p)
            _append_audit(proposal_id, "FAILED_APPLY", {"reason": p["failed_apply_reason"], "current_hash": current_hash, "baseline_hash": baseline_hash})
            raise ValueError("rebase required: current config differs from proposal baseline")

        # Idempotent apply guard
        if p.get("status") == "APPLIED" and p.get("applied_config_hash"):
            applied_hash = str(p.get("applied_config_hash"))
            if applied_hash == current_hash:
                return {"proposal_id": proposal_id, "status": "APPLIED", "idempotent": True}

        snap_dir = SNAPSHOT_DIR / proposal_id / datetime.now().strftime("%Y%m%d_%H%M%S")
        snap_dir.mkdir(parents=True, exist_ok=True)
        snapshot_map = {}
        for fp in touched_files:
            dst = snap_dir / fp.name
            if fp.exists():
                shutil.copy2(fp, dst)
            else:
                dst.write_text("", encoding="utf-8")
            snapshot_map[str(fp)] = str(dst)

        try:
            per_file_data: dict[str, dict] = {}
            for it in changes:
                file_path, key_path = _validate_change_item(it)
                k = str(file_path)
                if k not in per_file_data:
                    per_file_data[k] = _read_yaml(file_path)
                cur = per_file_data[k]
                prev = _get_nested(cur, key_path)
                expected_from = it.get("from", prev)
                # deterministic patch semantics; if from provided, keep as metadata only (non-blocking)
                _ = expected_from
                _set_nested(cur, key_path, it.get("to"))

            for k, obj in per_file_data.items():
                _validate_semantics(Path(k), obj)
                _write_yaml_atomic(Path(k), obj)

            after_hash = _hash_files(touched_files)
            p["status"] = "APPLIED"
            p["updated_at"] = _now_iso()
            p["applied_at"] = _now_iso()
            p["applied_by"] = _actor()
            p["snapshot_path"] = str(snap_dir)
            p["applied_config_hash"] = after_hash
            _save_proposal(p)

            _write_json(ACTIVE_POLICY_FILE, {
                "proposal_id": proposal_id,
                "applied_at": p.get("applied_at"),
                "applied_config_hash": after_hash,
            })
            _append_audit(proposal_id, "APPLY", {
                "snapshot_path": str(snap_dir),
                "baseline_config_hash": baseline_hash,
                "applied_config_hash": after_hash,
                "diff": _human_diff(changes),
            })
            _notify(f"[RESEARCH] APPLIED {proposal_id}\nsnapshot={snap_dir}")
            return p
        except Exception as e:
            p["status"] = "FAILED_APPLY"
            p["updated_at"] = _now_iso()
            p["failed_apply_reason"] = str(e)
            _save_proposal(p)
            _append_audit(proposal_id, "FAILED_APPLY", {"reason": str(e), "snapshot_path": str(snap_dir)})
            raise


def rollback_proposal(proposal_id: str) -> dict:
    p = _load_proposal(proposal_id)
    if p.get("status") != "APPLIED":
        raise ValueError("rollback allowed only from APPLIED")
    snap = str(p.get("snapshot_path") or "").strip()
    if not snap:
        raise ValueError("snapshot_path missing")
    snap_dir = Path(snap)
    if not snap_dir.exists():
        raise FileNotFoundError("snapshot path not found")

    with _file_lock(APPLY_LOCK_FILE, timeout_sec=15.0):
        changes = p.get("changes") or []
        touched_files = sorted({_resolve_file_path(str((it.get("file") or "config/app_config.yaml")).replace("\\", "/")) for it in changes}, key=lambda x: str(x))

        for fp in touched_files:
            src = snap_dir / fp.name
            if not src.exists():
                continue
            if src.read_text(encoding="utf-8", errors="ignore") == "":
                if fp.exists():
                    fp.unlink()
            else:
                shutil.copy2(src, fp)

        after_hash = _hash_files(touched_files)
        p["status"] = "ROLLED_BACK"
        p["updated_at"] = _now_iso()
        p["rolled_back_at"] = _now_iso()
        p["rolled_back_by"] = _actor()
        p["rolled_back_config_hash"] = after_hash
        _save_proposal(p)

        active = _read_json(ACTIVE_POLICY_FILE)
        if str(active.get("proposal_id") or "") == proposal_id:
            _write_json(ACTIVE_POLICY_FILE, {
                "proposal_id": None,
                "policy_version": "baseline",
                "rolled_back_at": p.get("rolled_back_at"),
            })

        _append_audit(proposal_id, "ROLLBACK", {
            "snapshot_path": str(snap_dir),
            "rolled_back_config_hash": after_hash,
        })
        _notify(f"[RESEARCH] ROLLED_BACK {proposal_id}")
        return p


def get_active_policy_context() -> dict:
    data = _read_json(ACTIVE_POLICY_FILE)
    if not data:
        return {"policy_version": "baseline", "proposal_id": None}
    return {
        "policy_version": str(data.get("proposal_id") or "baseline"),
        "proposal_id": data.get("proposal_id"),
        "applied_at": data.get("applied_at"),
        "applied_config_hash": data.get("applied_config_hash"),
    }
