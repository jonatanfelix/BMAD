"""
BMAD MCP Server — SQLite Database Layer
Tables: sources, jobs, uploads, daily_quota, locks, gemini_budget,
selection feedback tables.
"""
import sqlite3
import logging
import json
from pathlib import Path
from typing import Optional, Dict, List, Any
from datetime import datetime, timedelta

from bmad_mcp.config import MCP_DB_PATH

logger = logging.getLogger(__name__)

def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(MCP_DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    """Create all tables if they don't exist."""
    conn = get_connection()
    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS sources (
                source_id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                channel_id TEXT,
                title TEXT,
                published_at TEXT,
                status TEXT DEFAULT 'NEW',
                attempts INTEGER DEFAULT 0,
                last_error TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                source_id TEXT,
                status TEXT DEFAULT 'QUEUED',
                decision TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (source_id) REFERENCES sources(source_id)
            );

            CREATE TABLE IF NOT EXISTS uploads (
                upload_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                clip_no INTEGER NOT NULL,
                youtube_video_id TEXT,
                title TEXT,
                privacy TEXT DEFAULT 'private',
                status TEXT DEFAULT 'PENDING',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(job_id, clip_no)
            );

            CREATE TABLE IF NOT EXISTS daily_quota (
                date TEXT PRIMARY KEY,
                target INTEGER DEFAULT 4,
                uploaded_count INTEGER DEFAULT 0,
                last_run_at TEXT
            );

            CREATE TABLE IF NOT EXISTS locks (
                key TEXT PRIMARY KEY,
                owner TEXT,
                expires_at TEXT
            );

            CREATE TABLE IF NOT EXISTS gemini_budget (
                date TEXT PRIMARY KEY,
                calls_made INTEGER DEFAULT 0,
                tokens_used INTEGER DEFAULT 0,
                daily_limit INTEGER DEFAULT 50,
                last_call_at TEXT
            );

            CREATE TABLE IF NOT EXISTS upload_performance_snapshots (
                snapshot_id INTEGER PRIMARY KEY AUTOINCREMENT,
                upload_id INTEGER NOT NULL,
                job_id TEXT NOT NULL,
                clip_no INTEGER NOT NULL,
                youtube_video_id TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                published_at TEXT,
                age_hours REAL,
                views INTEGER DEFAULT 0,
                likes INTEGER DEFAULT 0,
                comments INTEGER DEFAULT 0,
                view_velocity_per_hour REAL DEFAULT 0,
                engagement_rate REAL DEFAULT 0,
                FOREIGN KEY (upload_id) REFERENCES uploads(upload_id)
            );

            CREATE TABLE IF NOT EXISTS upload_outcomes (
                upload_id INTEGER PRIMARY KEY,
                job_id TEXT NOT NULL,
                clip_no INTEGER NOT NULL,
                youtube_video_id TEXT NOT NULL,
                label TEXT NOT NULL,
                confidence REAL DEFAULT 0,
                baseline_percentile REAL DEFAULT 0,
                reason TEXT,
                classified_at TEXT NOT NULL,
                FOREIGN KEY (upload_id) REFERENCES uploads(upload_id)
            );

            CREATE TABLE IF NOT EXISTS selection_weight_recommendations (
                recommendation_id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                dimension TEXT NOT NULL,
                direction TEXT NOT NULL,
                delta REAL NOT NULL,
                reason TEXT,
                sample_size INTEGER DEFAULT 0,
                created_at TEXT NOT NULL,
                status TEXT DEFAULT 'PENDING'
            );

            CREATE TABLE IF NOT EXISTS selection_weights (
                scope TEXT NOT NULL,
                dimension TEXT NOT NULL,
                value REAL NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (scope, dimension)
            );

            CREATE TABLE IF NOT EXISTS upload_feature_history (
                feature_id INTEGER PRIMARY KEY AUTOINCREMENT,
                upload_id INTEGER NOT NULL UNIQUE,
                job_id TEXT NOT NULL,
                clip_no INTEGER NOT NULL,
                source_id TEXT,
                source_video_id TEXT,
                niche TEXT,
                heuristic_score REAL,
                final_score REAL,
                transcript_score REAL,
                hook_score REAL,
                broad_audience_score REAL,
                low_context_risk REAL,
                inside_joke_risk REAL,
                humor_score REAL,
                feature_payload TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (upload_id) REFERENCES uploads(upload_id)
            );
        """)
        conn.commit()
        logger.info(f"✅ MCP DB initialized at {MCP_DB_PATH}")
    finally:
        conn.close()

# ─── Source CRUD ──────────────────────────────────────────────

def register_source(source_id: str, url: str, channel_id: str = None,
                    title: str = None, published_at: str = None) -> bool:
    """Register a source video. Returns True if new, False if existing."""
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR IGNORE INTO sources (source_id, url, channel_id, title, published_at) VALUES (?,?,?,?,?)",
            (source_id, url, channel_id, title, published_at)
        )
        conn.commit()
        return conn.total_changes > 0
    finally:
        conn.close()

def get_source(source_id: str) -> Optional[Dict]:
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM sources WHERE source_id=?", (source_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def update_source_status(source_id: str, status: str, error: str = None, increment_attempts: bool = True):
    conn = get_connection()
    try:
        if increment_attempts:
            conn.execute(
                "UPDATE sources SET status=?, last_error=?, attempts=attempts+1, updated_at=CURRENT_TIMESTAMP WHERE source_id=?",
                (status, error, source_id)
            )
        else:
            conn.execute(
                "UPDATE sources SET status=?, last_error=?, updated_at=CURRENT_TIMESTAMP WHERE source_id=?",
                (status, error, source_id)
            )
        conn.commit()
    finally:
        conn.close()

def get_unprocessed_sources(limit: int = 20) -> List[Dict]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM sources WHERE status IN ('NEW','QUEUED') ORDER BY published_at DESC LIMIT ?",
            (limit,)
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()

# ─── Job CRUD ─────────────────────────────────────────────────

def record_job(job_id: str, source_id: str = None) -> Dict:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO jobs (job_id, source_id, status) VALUES (?,?,?)",
            (job_id, source_id, "QUEUED")
        )
        conn.commit()
        return {"job_id": job_id, "status": "QUEUED"}
    finally:
        conn.close()

def update_job_status(job_id: str, status: str, decision: str = None):
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE jobs SET status=?, decision=?, updated_at=CURRENT_TIMESTAMP WHERE job_id=?",
            (status, decision, job_id)
        )
        conn.commit()
    finally:
        conn.close()

# ─── Upload CRUD ──────────────────────────────────────────────

def check_upload_exists(job_id: str, clip_no: int) -> Optional[Dict]:
    """Check if a clip was already uploaded (idempotency)."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM uploads WHERE job_id=? AND clip_no=? AND status='UPLOADED'",
            (job_id, clip_no)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def record_upload(job_id: str, clip_no: int, youtube_video_id: str,
                  title: str, privacy: str = "private") -> Dict:
    conn = get_connection()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO uploads (job_id, clip_no, youtube_video_id, title, privacy, status) VALUES (?,?,?,?,?,?)",
            (job_id, clip_no, youtube_video_id, title, privacy, "UPLOADED")
        )
        conn.commit()
        row = conn.execute(
            "SELECT upload_id, job_id, clip_no, youtube_video_id, title, privacy, status, created_at FROM uploads WHERE job_id=? AND clip_no=?",
            (str(job_id), int(clip_no)),
        ).fetchone()
        return dict(row) if row else {"job_id": job_id, "clip_no": clip_no, "youtube_video_id": youtube_video_id}
    finally:
        conn.close()


def enqueue_upload(job_id: str, clip_no: int, title: str = "", privacy: str = "public") -> Dict[str, Any]:
    """Queue clip for later upload. Idempotent and UPLOADED-safe."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT status, youtube_video_id FROM uploads WHERE job_id=? AND clip_no=?",
            (job_id, int(clip_no)),
        ).fetchone()
        if row and str(row["status"] or "").upper() == "UPLOADED":
            return {
                "job_id": job_id,
                "clip_no": int(clip_no),
                "status": "ALREADY_UPLOADED",
                "youtube_video_id": row["youtube_video_id"],
            }

        conn.execute(
            """
            INSERT INTO uploads (job_id, clip_no, title, privacy, status)
            VALUES (?,?,?,?,?)
            ON CONFLICT(job_id, clip_no) DO UPDATE SET
              title=excluded.title,
              privacy=excluded.privacy,
              status=CASE
                WHEN uploads.status='UPLOADED' THEN uploads.status
                ELSE 'QUEUED'
              END
            """,
            (str(job_id), int(clip_no), str(title or ""), str(privacy or "public"), "QUEUED"),
        )
        conn.commit()
        status_row = conn.execute(
            "SELECT upload_id, status FROM uploads WHERE job_id=? AND clip_no=?",
            (str(job_id), int(clip_no)),
        ).fetchone()
        return {
            "upload_id": int(status_row["upload_id"]) if status_row and status_row["upload_id"] is not None else None,
            "job_id": str(job_id),
            "clip_no": int(clip_no),
            "status": str(status_row["status"]) if status_row else "QUEUED",
        }
    finally:
        conn.close()


def list_pending_uploads(limit: int = 50) -> List[Dict[str, Any]]:
    """Return queued/deferred uploads in FIFO order."""
    try:
        limit = int(limit)
    except Exception:
        limit = 50
    if limit < 1:
        limit = 1
    if limit > 1000:
        limit = 1000

    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT upload_id, job_id, clip_no, title, privacy, status, created_at
            FROM uploads
            WHERE status IN ('QUEUED','DEFERRED')
            ORDER BY upload_id ASC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def update_upload_status(job_id: str, clip_no: int, status: str):
    """Update queued upload status for retries/defer/fail tracking."""
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE uploads SET status=? WHERE job_id=? AND clip_no=?",
            (str(status), str(job_id), int(clip_no)),
        )
        conn.commit()
    finally:
        conn.close()


def list_uploads_for_job(job_id: str) -> List[Dict[str, Any]]:
    """List uploaded clips for a given job (newest first)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT upload_id, job_id, clip_no, youtube_video_id, title, privacy, status, created_at "
            "FROM uploads WHERE job_id=? AND status='UPLOADED' ORDER BY upload_id DESC",
            (job_id,),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_uploads(date: str = None, limit: int = 50) -> List[Dict[str, Any]]:
    """List uploaded clips for a date (newest first)."""
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    try:
        limit = int(limit)
    except Exception:
        limit = 50
    if limit < 1:
        limit = 1
    if limit > 500:
        limit = 500

    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT upload_id, job_id, clip_no, youtube_video_id, title, privacy, status, created_at "
            "FROM uploads "
            "WHERE status='UPLOADED' AND date(created_at, 'localtime')=date(?) "
            "ORDER BY upload_id DESC LIMIT ?",
            (date, limit),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def record_upload_performance_snapshot(
    *,
    upload_id: int,
    job_id: str,
    clip_no: int,
    youtube_video_id: str,
    observed_at: str,
    published_at: str | None = None,
    age_hours: float | None = None,
    views: int = 0,
    likes: int = 0,
    comments: int = 0,
    view_velocity_per_hour: float = 0.0,
    engagement_rate: float = 0.0,
) -> Dict[str, Any]:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO upload_performance_snapshots (
                upload_id, job_id, clip_no, youtube_video_id, observed_at, published_at,
                age_hours, views, likes, comments, view_velocity_per_hour, engagement_rate
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                int(upload_id),
                str(job_id),
                int(clip_no),
                str(youtube_video_id),
                str(observed_at),
                str(published_at) if published_at else None,
                None if age_hours is None else float(age_hours),
                int(views or 0),
                int(likes or 0),
                int(comments or 0),
                float(view_velocity_per_hour or 0.0),
                float(engagement_rate or 0.0),
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM upload_performance_snapshots WHERE snapshot_id = last_insert_rowid()"
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def list_upload_performance_snapshots(upload_id: int) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT * FROM upload_performance_snapshots WHERE upload_id=? ORDER BY observed_at ASC, snapshot_id ASC",
            (int(upload_id),),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def record_upload_outcome(
    *,
    upload_id: int,
    job_id: str,
    clip_no: int,
    youtube_video_id: str,
    label: str,
    confidence: float = 0.0,
    baseline_percentile: float = 0.0,
    reason: str = "",
    classified_at: str | None = None,
) -> Dict[str, Any]:
    classified_at = str(classified_at or datetime.now().isoformat())
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO upload_outcomes (
                upload_id, job_id, clip_no, youtube_video_id, label,
                confidence, baseline_percentile, reason, classified_at
            ) VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT(upload_id) DO UPDATE SET
              job_id=excluded.job_id,
              clip_no=excluded.clip_no,
              youtube_video_id=excluded.youtube_video_id,
              label=excluded.label,
              confidence=excluded.confidence,
              baseline_percentile=excluded.baseline_percentile,
              reason=excluded.reason,
              classified_at=excluded.classified_at
            """,
            (
                int(upload_id),
                str(job_id),
                int(clip_no),
                str(youtube_video_id),
                str(label),
                float(confidence or 0.0),
                float(baseline_percentile or 0.0),
                str(reason or ""),
                classified_at,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM upload_outcomes WHERE upload_id=?",
            (int(upload_id),),
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def get_upload_outcome(upload_id: int) -> Optional[Dict[str, Any]]:
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT * FROM upload_outcomes WHERE upload_id=?",
            (int(upload_id),),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_upload_outcomes(label: str | None = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        if label is None:
            rows = conn.execute(
                "SELECT * FROM upload_outcomes ORDER BY classified_at ASC, upload_id ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM upload_outcomes WHERE label=? ORDER BY classified_at ASC, upload_id ASC",
                (str(label),),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def record_selection_weight_recommendation(
    *,
    scope: str,
    dimension: str,
    direction: str,
    delta: float,
    reason: str = "",
    sample_size: int = 0,
    created_at: str | None = None,
    status: str = "PENDING",
) -> Dict[str, Any]:
    created_at = str(created_at or datetime.now().isoformat())
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO selection_weight_recommendations (
                scope, dimension, direction, delta, reason, sample_size, created_at, status
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            (
                str(scope),
                str(dimension),
                str(direction),
                float(delta),
                str(reason or ""),
                int(sample_size or 0),
                created_at,
                str(status or "PENDING"),
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM selection_weight_recommendations WHERE recommendation_id = last_insert_rowid()"
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def list_selection_weight_recommendations(status: str | None = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        if status is None:
            rows = conn.execute(
                "SELECT * FROM selection_weight_recommendations ORDER BY recommendation_id ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM selection_weight_recommendations WHERE status=? ORDER BY recommendation_id ASC",
                (str(status),),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def upsert_selection_weight(
    *,
    scope: str,
    dimension: str,
    value: float,
    updated_at: str | None = None,
) -> Dict[str, Any]:
    updated_at = str(updated_at or datetime.now().isoformat())
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO selection_weights (scope, dimension, value, updated_at)
            VALUES (?,?,?,?)
            ON CONFLICT(scope, dimension) DO UPDATE SET
              value=excluded.value,
              updated_at=excluded.updated_at
            """,
            (str(scope), str(dimension), float(value), updated_at),
        )
        conn.commit()
        row = conn.execute(
            "SELECT * FROM selection_weights WHERE scope=? AND dimension=?",
            (str(scope), str(dimension)),
        ).fetchone()
        return dict(row) if row else {}
    finally:
        conn.close()


def list_selection_weights(scope: str | None = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        if scope is None:
            rows = conn.execute(
                "SELECT * FROM selection_weights ORDER BY scope ASC, dimension ASC"
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM selection_weights WHERE scope=? ORDER BY dimension ASC",
                (str(scope),),
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def record_upload_feature_history(
    *,
    upload_id: int,
    job_id: str,
    clip_no: int,
    source_id: str = "",
    source_video_id: str = "",
    niche: str = "",
    heuristic_score: float | None = None,
    final_score: float | None = None,
    transcript_score: float | None = None,
    hook_score: float | None = None,
    broad_audience_score: float | None = None,
    low_context_risk: float | None = None,
    inside_joke_risk: float | None = None,
    humor_score: float | None = None,
    feature_payload: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    conn = get_connection()
    try:
        conn.execute(
            """
            INSERT INTO upload_feature_history (
                upload_id, job_id, clip_no, source_id, source_video_id, niche,
                heuristic_score, final_score, transcript_score, hook_score,
                broad_audience_score, low_context_risk, inside_joke_risk, humor_score,
                feature_payload
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(upload_id) DO UPDATE SET
                job_id=excluded.job_id,
                clip_no=excluded.clip_no,
                source_id=excluded.source_id,
                source_video_id=excluded.source_video_id,
                niche=excluded.niche,
                heuristic_score=excluded.heuristic_score,
                final_score=excluded.final_score,
                transcript_score=excluded.transcript_score,
                hook_score=excluded.hook_score,
                broad_audience_score=excluded.broad_audience_score,
                low_context_risk=excluded.low_context_risk,
                inside_joke_risk=excluded.inside_joke_risk,
                humor_score=excluded.humor_score,
                feature_payload=excluded.feature_payload
            """,
            (
                int(upload_id),
                str(job_id),
                int(clip_no),
                str(source_id or ""),
                str(source_video_id or ""),
                str(niche or ""),
                None if heuristic_score is None else float(heuristic_score),
                None if final_score is None else float(final_score),
                None if transcript_score is None else float(transcript_score),
                None if hook_score is None else float(hook_score),
                None if broad_audience_score is None else float(broad_audience_score),
                None if low_context_risk is None else float(low_context_risk),
                None if inside_joke_risk is None else float(inside_joke_risk),
                None if humor_score is None else float(humor_score),
                json.dumps(feature_payload or {}, ensure_ascii=False),
            ),
        )
        conn.commit()
        row = conn.execute(
            """
            SELECT * FROM upload_feature_history WHERE upload_id=?
            """,
            (int(upload_id),),
        ).fetchone()
        return _decode_feature_history_row(dict(row) if row else {})
    finally:
        conn.close()


def list_upload_feature_history(upload_id: int | None = None, job_id: str | None = None) -> List[Dict[str, Any]]:
    conn = get_connection()
    try:
        if upload_id is not None:
            rows = conn.execute(
                "SELECT * FROM upload_feature_history WHERE upload_id=? ORDER BY feature_id ASC",
                (int(upload_id),),
            ).fetchall()
        elif job_id is not None:
            rows = conn.execute(
                "SELECT * FROM upload_feature_history WHERE job_id=? ORDER BY feature_id ASC",
                (str(job_id),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM upload_feature_history ORDER BY feature_id ASC"
            ).fetchall()
        return [_decode_feature_history_row(dict(r)) for r in rows]
    finally:
        conn.close()


def _decode_feature_history_row(row: Dict[str, Any]) -> Dict[str, Any]:
    if not row:
        return row
    payload = row.get("feature_payload")
    if isinstance(payload, str):
        try:
            row["feature_payload"] = json.loads(payload) if payload else {}
        except Exception:
            row["feature_payload"] = {}
    elif payload is None:
        row["feature_payload"] = {}
    return row


def get_last_successful_upload_at() -> Optional[str]:
    """Return created_at timestamp of the most recent successful upload."""
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT created_at FROM uploads WHERE status='UPLOADED' ORDER BY upload_id DESC LIMIT 1"
        ).fetchone()
        return str(row["created_at"]) if row else None
    finally:
        conn.close()


def is_upload_cooldown_active(min_interval_sec: int) -> Dict[str, Any]:
    """Cooldown is based on last successful upload time (not attempts)."""
    try:
        min_interval_sec = int(min_interval_sec)
    except Exception:
        min_interval_sec = 0
    if min_interval_sec <= 0:
        return {"active": False, "remaining_sec": 0, "last_upload_at": None}

    last = get_last_successful_upload_at()
    if not last:
        return {"active": False, "remaining_sec": 0, "last_upload_at": None}

    try:
        # SQLite CURRENT_TIMESTAMP returns "YYYY-MM-DD HH:MM:SS"
        last_dt = datetime.fromisoformat(str(last).replace("Z", "").replace("T", " "))
    except Exception:
        return {"active": False, "remaining_sec": 0, "last_upload_at": last}

    now = datetime.now()
    elapsed = (now - last_dt).total_seconds()
    remaining = int(max(0, min_interval_sec - elapsed))
    return {"active": remaining > 0, "remaining_sec": remaining, "last_upload_at": last}

# ─── Daily Quota ──────────────────────────────────────────────

def get_daily_quota(date: str = None) -> Dict:
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM daily_quota WHERE date=?", (date,)).fetchone()
        if not row:
            conn.execute("INSERT INTO daily_quota (date) VALUES (?)", (date,))
            conn.commit()
            row = conn.execute("SELECT * FROM daily_quota WHERE date=?", (date,)).fetchone()
        return dict(row)
    finally:
        conn.close()


def set_daily_quota_target(target: int, date: str = None):
    """Set today's (or given date's) upload target."""
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE daily_quota SET target=? WHERE date=?",
            (int(target), date),
        )
        conn.commit()
    finally:
        conn.close()

def increment_upload_count(date: str = None):
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE daily_quota SET uploaded_count=uploaded_count+1, last_run_at=CURRENT_TIMESTAMP WHERE date=?",
            (date,)
        )
        conn.commit()
    finally:
        conn.close()

# ─── Locks ────────────────────────────────────────────────────

def acquire_lock(key: str, owner: str = "mcp", ttl_seconds: int = 3600) -> bool:
    """Try to acquire a lock. Returns True if acquired."""
    conn = get_connection()
    now = datetime.now()
    expires_at = (now + timedelta(seconds=ttl_seconds)).isoformat()
    try:
        # Clean expired locks
        conn.execute("DELETE FROM locks WHERE expires_at < ?", (now.isoformat(),))
        # Try insert
        conn.execute(
            "INSERT OR IGNORE INTO locks (key, owner, expires_at) VALUES (?,?,?)",
            (key, owner, expires_at)
        )
        conn.commit()
        row = conn.execute("SELECT owner FROM locks WHERE key=?", (key,)).fetchone()
        return row and row["owner"] == owner
    finally:
        conn.close()


def get_lock(key: str) -> Optional[Dict[str, Any]]:
    """Get lock if present and not expired."""
    conn = get_connection()
    now = datetime.now().isoformat()
    try:
        conn.execute("DELETE FROM locks WHERE expires_at < ?", (now,))
        row = conn.execute(
            "SELECT key, owner, expires_at FROM locks WHERE key=?",
            (key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def set_lock(key: str, owner: str, ttl_seconds: int) -> Dict[str, Any]:
    """Force-set a lock (overwrites existing)."""
    conn = get_connection()
    now = datetime.now()
    expires_at = (now + timedelta(seconds=int(ttl_seconds))).isoformat()
    try:
        conn.execute("DELETE FROM locks WHERE key=?", (key,))
        conn.execute(
            "INSERT INTO locks (key, owner, expires_at) VALUES (?,?,?)",
            (key, str(owner), expires_at),
        )
        conn.commit()
        return {"key": key, "owner": str(owner), "expires_at": expires_at}
    finally:
        conn.close()


def seconds_until_local_midnight() -> int:
    now = datetime.now()
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((tomorrow - now).total_seconds())

def release_lock(key: str):
    conn = get_connection()
    try:
        conn.execute("DELETE FROM locks WHERE key=?", (key,))
        conn.commit()
    finally:
        conn.close()

# Auto-init on import
init_db()

# ─── Gemini Budget ────────────────────────────────────────────

def get_gemini_budget(date: str = None) -> Dict:
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    try:
        row = conn.execute("SELECT * FROM gemini_budget WHERE date=?", (date,)).fetchone()
        if not row:
            conn.execute("INSERT INTO gemini_budget (date) VALUES (?)", (date,))
            conn.commit()
            row = conn.execute("SELECT * FROM gemini_budget WHERE date=?", (date,)).fetchone()
        return dict(row)
    finally:
        conn.close()

def increment_gemini_calls(tokens: int = 0, date: str = None):
    if not date:
        date = datetime.now().strftime("%Y-%m-%d")
    conn = get_connection()
    try:
        conn.execute(
            "INSERT INTO gemini_budget (date, calls_made, tokens_used, last_call_at) VALUES (?, 1, ?, CURRENT_TIMESTAMP) "
            "ON CONFLICT(date) DO UPDATE SET calls_made=calls_made+1, tokens_used=tokens_used+?, last_call_at=CURRENT_TIMESTAMP",
            (date, tokens, tokens)
        )
        conn.commit()
    finally:
        conn.close()

def is_gemini_budget_available(date: str = None) -> bool:
    budget = get_gemini_budget(date)
    return budget["calls_made"] < budget["daily_limit"]
