import os
import sys
import time
import json
import logging
import telebot
import yaml
import threading
from pathlib import Path
from dotenv import load_dotenv

# Fix UTF-8 encoding for Windows console (emojis)
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')

# Setup Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("remote_bot.log", encoding='utf-8')
    ]
)
logger = logging.getLogger("TelegramService")

# Load Environment
# Assuming we are running from project root or inside modules
ROOT_DIR = Path(__file__).parent.parent
sys.path.append(str(ROOT_DIR))
load_dotenv(ROOT_DIR / ".env", override=True)


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding='utf-8')) or {}
    except Exception:
        return {}


def _count_source_queue(queue_file: Path) -> int:
    try:
        lines = queue_file.read_text(encoding='utf-8').splitlines()
    except Exception:
        return 0
    return sum(1 for line in lines if line.strip() and not line.strip().startswith('#'))


def _recent_active_job(runtime_dir: Path) -> tuple[str, str]:
    jobs_dir = runtime_dir / "jobs"
    if not jobs_dir.exists():
        return "", ""

    candidates = []
    for job_dir in jobs_dir.glob("job_*"):
        state = _read_json(job_dir / "state.json")
        status = str((state or {}).get("status") or "").upper()
        if status in {"DONE", "FAILED", "REJECTED"}:
            continue
        try:
            mtime = max(
                (job_dir / "state.json").stat().st_mtime if (job_dir / "state.json").exists() else 0.0,
                (job_dir / "job.log").stat().st_mtime if (job_dir / "job.log").exists() else 0.0,
            )
        except Exception:
            mtime = 0.0
        candidates.append((mtime, job_dir.name, status or "PENDING"))

    if not candidates:
        return "", ""

    candidates.sort(reverse=True)
    _, job_id, status = candidates[0]
    return job_id, status


def _require_approval(config: dict | None) -> bool:
    cfg = config or {}
    settings = cfg.get("settings", {}) if isinstance(cfg, dict) else {}
    if isinstance(settings.get("framing"), dict):
        if "require_approval" in settings.get("framing", {}):
            return bool(settings.get("framing", {}).get("require_approval"))
    return bool((cfg.get("framing") or {}).get("require_approval", False))


def _collect_runtime_snapshot(root_dir: Path | None = None, config: dict | None = None, db_module=None) -> dict:
    root = Path(root_dir or ROOT_DIR)
    runtime_dir = root / "runtime"
    snapshot = {
        "autopilot_state": "UNKNOWN",
        "source_queue": _count_source_queue(runtime_dir / "queue.txt"),
        "active_job_id": "",
        "active_job_status": "",
        "daily_uploaded": 0,
        "daily_target": 0,
        "pending_uploads": 0,
        "approval_mode": "manual" if _require_approval(config) else "auto",
        "active_profile": str(((config or {}).get("youtube") or {}).get("active_profile") or "default"),
    }

    auto_status = _read_json(runtime_dir / "youtube" / "youtube_autotrigger_status.json")
    snapshot["autopilot_state"] = str(auto_status.get("state") or "UNKNOWN")

    active_job_id, active_job_status = _recent_active_job(runtime_dir)
    snapshot["active_job_id"] = active_job_id
    snapshot["active_job_status"] = active_job_status

    try:
        mcp_db = db_module
        if mcp_db is None:
            from bmad_mcp import db as mcp_db

        quota = mcp_db.get_daily_quota()
        snapshot["daily_uploaded"] = int((quota or {}).get("uploaded_count") or 0)
        desired_target = int((((config or {}).get("youtube") or {}).get("daily_quota_target") or 0))
        snapshot["daily_target"] = desired_target if desired_target > 0 else int((quota or {}).get("target") or 0)
        snapshot["pending_uploads"] = len(mcp_db.list_pending_uploads(limit=1000) or [])
    except Exception:
        pass

    return snapshot


def _build_status_message(snapshot: dict) -> str:
    autopilot = str(snapshot.get("autopilot_state") or "UNKNOWN")
    source_queue = int(snapshot.get("source_queue") or 0)
    active_job_id = str(snapshot.get("active_job_id") or "").strip()
    active_job_status = str(snapshot.get("active_job_status") or "").strip()
    daily_uploaded = int(snapshot.get("daily_uploaded") or 0)
    daily_target = int(snapshot.get("daily_target") or 0)
    pending_uploads = int(snapshot.get("pending_uploads") or 0)
    approval_mode = str(snapshot.get("approval_mode") or "auto")
    active_profile = str(snapshot.get("active_profile") or "default")

    lines = [
        "📺 **Current Channel Status**",
        "",
        f"✅ **Active Profile:** `{active_profile}`",
        f"🤖 **Autopilot:** `{autopilot}`",
        f"📥 **Source Queue:** `{source_queue}` item",
        f"📤 **Upload-Ready Queue:** `{pending_uploads}` clip",
        f"🎯 **Daily Uploads:** `{daily_uploaded}/{daily_target or 0}`",
        f"🛂 **Approval Mode:** `{approval_mode}`",
    ]
    if active_job_id:
        lines.append(f"🔥 **Active Job:** `{active_job_id}` ({active_job_status or 'PENDING'})")
    else:
        lines.append("💤 **Active Job:** `none`")

    if approval_mode == "auto" and pending_uploads == 0 and source_queue > 0:
        lines.append("ℹ️ Auto-approval aktif; queue yang penuh sekarang adalah source queue, bukan clip siap upload.")

    return "\n".join(lines)

def load_config():
    config_path = ROOT_DIR / "config" / "app_config.yaml"
    if not config_path.exists():
        logger.error(f"Config not found at {config_path}")
        return None
    try:
        raw = yaml.safe_load(config_path.read_text(encoding='utf-8'))
        return raw
    except Exception as e:
        logger.error(f"Failed to load config: {e}")
        return None

def save_config(new_config):
    """Save config to file safely."""
    config_path = ROOT_DIR / "config" / "app_config.yaml"
    try:
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump(new_config, f, default_flow_style=False, sort_keys=False)
        return True
    except Exception as e:
        logger.error(f"Failed to save config: {e}")
        return False

def substitute_env(token_str):
    if token_str.startswith("${") and token_str.endswith("}"):
        var = token_str[2:-1]
        return os.environ.get(var, "")
    return token_str

def main():
    print("""
    ╔══════════════════════════════════════════╗
    ║     🤖 BMAD Telegram Worker v1.0         ║
    ║     Running Independent Process          ║
    ╚══════════════════════════════════════════╝
    """)
    
    config = load_config()
    if not config:
        print("❌ Config Load Failed.")
        return

    tg_conf = config.get('telegram', {})
    if not tg_conf.get('enabled', False):
        print("⚠️ Telegram disabled in config.")
        return

    token = substitute_env(tg_conf.get('bot_token', ''))
    chat_id = substitute_env(tg_conf.get('chat_id', ''))

    if not token or ":" not in token:
        print(f"❌ Invalid Token: {token}")
        return

    bot = telebot.TeleBot(token)
    
    # --- Handlers ---

    @bot.message_handler(commands=['start', 'help'])
    def send_welcome(message):
        logger.info(f"Command /start from {message.chat.id}")
        bot.reply_to(message, "🚀 **BMAD Bot Worker Online**\nThis instance handles approvals & status.")

    @bot.message_handler(commands=['status'])
    def send_status(message):
        try:
            current_config = load_config()
            msg = _build_status_message(_collect_runtime_snapshot(config=current_config))
            bot.reply_to(message, msg, parse_mode="Markdown")
        except Exception as e:
            logger.error(f"Status Error: {e}")
            bot.reply_to(message, "Error retrieving status.")

    @bot.message_handler(commands=['rshow'])
    def handle_research_show(message):
        from modules.research_governance import show_proposal as research_show_proposal
        parts = (message.text or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(message, "Usage: /rshow <proposal_id>")
            return
        proposal_id = parts[1].strip()
        try:
            p = research_show_proposal(proposal_id)
            lines = [
                "[RESEARCH] Detail Proposal",
                f"ID: {proposal_id}",
                f"Status: {p.get('status')}",
                f"Run: {p.get('research_run_id')}",
                f"Confidence: {p.get('confidence')}",
                f"Sample: {p.get('sample_size')}",
                f"Window: {p.get('window_days')}",
                "",
                "Perubahan:",
            ]
            changes = p.get("changes") if isinstance(p.get("changes"), list) else []
            if not changes:
                lines.append("- (tidak ada)")
            else:
                for i, ch in enumerate(changes[:8], start=1):
                    lines.append(f"{i}) {ch.get('file','config/app_config.yaml')}:{ch.get('path','')}")
                    lines.append(f"   {json.dumps(ch.get('from'), ensure_ascii=True)} -> {json.dumps(ch.get('to'), ensure_ascii=True)}")
                if len(changes) > 8:
                    lines.append(f"... +{len(changes)-8} perubahan lain")
            bot.reply_to(message, "\n".join(lines))
        except Exception as e:
            bot.reply_to(message, f"Gagal baca proposal: {e}")

    @bot.message_handler(commands=['rdiff'])
    def handle_research_diff(message):
        from modules.research_governance import diff_proposal as research_diff_proposal
        parts = (message.text or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(message, "Usage: /rdiff <proposal_id>")
            return
        proposal_id = parts[1].strip()
        try:
            d = research_diff_proposal(proposal_id)
            txt = str(d.get("diff") or "(no diff)")
            # Telegram has message length limits
            bot.reply_to(message, f"[RESEARCH] Diff {proposal_id}\n\n{txt[:3500]}")
        except Exception as e:
            bot.reply_to(message, f"Gagal lihat diff: {e}")

    @bot.message_handler(commands=['racc'])
    def handle_research_approve(message):
        from modules.research_governance import approve_proposal as research_approve_proposal
        parts = (message.text or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(message, "Usage: /racc <proposal_id>")
            return
        proposal_id = parts[1].strip()
        try:
            p = research_approve_proposal(proposal_id)
            bot.reply_to(
                message,
                "\n".join([
                    "[RESEARCH] ACC berhasil",
                    f"ID: {proposal_id}",
                    f"Status: {p.get('status')}",
                    "Catatan: config belum diterapkan. Jalankan apply terpisah jika ingin aktif.",
                ]),
            )
        except Exception as e:
            bot.reply_to(message, f"Gagal ACC: {e}")

    @bot.message_handler(commands=['rreject'])
    def handle_research_reject(message):
        from modules.research_governance import reject_proposal as research_reject_proposal
        parts = (message.text or "").strip().split(maxsplit=2)
        if len(parts) < 2:
            bot.reply_to(message, "Usage: /rreject <proposal_id> [alasan]")
            return
        proposal_id = parts[1].strip()
        reason = parts[2].strip() if len(parts) > 2 else ""
        try:
            p = research_reject_proposal(proposal_id, reason=reason)
            bot.reply_to(
                message,
                "\n".join([
                    "[RESEARCH] Proposal ditolak",
                    f"ID: {proposal_id}",
                    f"Status: {p.get('status')}",
                    f"Reason: {p.get('rejected_reason')}",
                ]),
            )
        except Exception as e:
            bot.reply_to(message, f"Gagal reject: {e}")

    @bot.message_handler(commands=['rapply'])
    def handle_research_apply(message):
        from modules.research_governance import apply_proposal as research_apply_proposal
        parts = (message.text or "").strip().split(maxsplit=1)
        if len(parts) < 2:
            bot.reply_to(message, "Usage: /rapply <proposal_id>")
            return
        proposal_id = parts[1].strip()
        try:
            p = research_apply_proposal(proposal_id)
            bot.reply_to(
                message,
                "\n".join([
                    "[RESEARCH] APPLY berhasil",
                    f"ID: {proposal_id}",
                    f"Status: {p.get('status')}",
                    f"Applied hash: {p.get('applied_config_hash')}",
                ]),
            )
        except Exception as e:
            bot.reply_to(message, f"Gagal apply: {e}")

    @bot.message_handler(commands=['rrollback'])
    def handle_research_rollback(message):
        from modules.research_governance import rollback_proposal as research_rollback_proposal
        parts = (message.text or "").strip().split(maxsplit=2)
        if len(parts) < 2:
            bot.reply_to(message, "Usage: /rrollback <proposal_id> [reason]")
            return
        proposal_id = parts[1].strip()
        reason = parts[2].strip() if len(parts) > 2 else ""
        try:
            p = research_rollback_proposal(proposal_id, reason=reason)
            bot.reply_to(
                message,
                "\n".join([
                    "[RESEARCH] ROLLBACK berhasil",
                    f"ID: {proposal_id}",
                    f"Status: {p.get('status')}",
                    f"Reason: {p.get('rollback_reason')}",
                ]),
            )
        except Exception as e:
            bot.reply_to(message, f"Gagal rollback: {e}")

    @bot.message_handler(commands=['setchannel', 'updatechannel'])
    def handle_set_channel(message):
        try:
            current_config = load_config()
            profiles = current_config.get("youtube", {}).get("profiles", {})
            active = current_config.get("youtube", {}).get("active_profile", "default")
            
            if not profiles:
                bot.reply_to(message, "❌ No profiles configured in `app_config.yaml`.")
                return

            markup = telebot.types.InlineKeyboardMarkup()
            for name in profiles.keys():
                label = f"✅ {name}" if name == active else name
                markup.add(telebot.types.InlineKeyboardButton(label, callback_data=f"set_profile:{name}"))
                
            bot.reply_to(message, "📺 **Select Active YouTube Channel:**\nAll future uploads will go here.", reply_markup=markup, parse_mode="Markdown")
        except Exception as e:
            logger.error(f"SetChannel Error: {e}")
            bot.reply_to(message, "Error listing channels.")

    @bot.callback_query_handler(func=lambda call: True)
    def handle_query(call):
        """
        Expected Data Format: 'action:job_id:clip_idx'
        Example: 'approve:job_1738472:1'
        Legacy: 'approve' (Handled as generic)
        """
        try:
            data = call.data
            parts = data.split(':')
            action = parts[0]
            
            if action == "set_profile":
                 if len(parts) < 2: return
                 profile_name = parts[1]
                 
                 # Atomic Update
                 current_config = load_config()
                 current_config['youtube']['active_profile'] = profile_name
                 if save_config(current_config):
                     bot.answer_callback_query(call.id, f"Channel set to: {profile_name}")
                     bot.edit_message_text(f"✅ **Active Channel Updated!**\n\nNew Target: `{profile_name}`", 
                                           chat_id=call.message.chat.id, 
                                           message_id=call.message.message_id,
                                           parse_mode="Markdown")
                 else:
                     bot.answer_callback_query(call.id, "Failed to save config!")
                 return
            
            logger.info(f"📩 Callback: {data} from {call.from_user.username}")
            
            if len(parts) >= 3:
                job_id = parts[1]
                clip_idx = parts[2]
                
                # Path to write decision
                # ROOT_DIR points to .../BMAD
                # Job files are in ROOT_DIR/runtime/jobs/{job_id}
                # Job files are in ROOT_DIR/runtime/jobs/{job_id}
                job_dir = ROOT_DIR / "runtime" / "jobs" / job_id

                # FIX: Check UI Runtime (Most likely location)
                if not job_dir.exists():
                    ui_job_dir = ROOT_DIR / "ui" / "runtime" / "jobs" / job_id
                    if ui_job_dir.exists():
                        job_dir = ui_job_dir

                # FIX: Check Shadow Project (Nested) Directory
                if not job_dir.exists():
                    shadow_dir = ROOT_DIR / "BMAD" / "runtime" / "jobs" / job_id
                    if shadow_dir.exists():
                        logger.info(f"👻 Shadow Project Detected: Redirecting to {shadow_dir}")
                        job_dir = shadow_dir
                
                # FIX: Fallback - Find similar job by timestamp (within 10 seconds)
                if not job_dir.exists():
                    logger.warning(f"Job {job_id} not found. Searching for recent similar jobs...")
                    jobs_dir = ROOT_DIR / "runtime" / "jobs"
                    if jobs_dir.exists():
                        # Extract timestamp from job_id (format: job_TIMESTAMP_SUFFIX)
                        try:
                            timestamp = int(job_id.split('_')[1])
                            # Find jobs within 10 seconds
                            candidates = []
                            for job_folder in jobs_dir.iterdir():
                                if job_folder.is_dir() and job_folder.name.startswith('job_'):
                                    try:
                                        job_timestamp = int(job_folder.name.split('_')[1])
                                        if abs(job_timestamp - timestamp) <= 10:
                                            candidates.append(job_folder)
                                    except (IndexError, ValueError):
                                        continue
                            
                            if candidates:
                                # Use the most recent one
                                job_dir = max(candidates, key=lambda p: p.stat().st_mtime)
                                logger.info(f"✅ Found similar job: {job_dir.name}")
                        except (IndexError, ValueError) as e:
                            logger.error(f"Failed to parse job_id timestamp: {e}")
                
                # Verify paths for debugging
                logger.info(f"🔍 Looking for Job Dir at: {job_dir}")

                if job_dir.exists():
                    decision_file = job_dir / f"clip_{clip_idx}_decision.json"
                    
                    with open(decision_file, 'w') as f:
                        json.dump({
                            "action": action, # approve / reject
                            "user": call.from_user.username,
                            "timestamp": time.time()
                        }, f)
                    
                    logger.info(f"✅ Decision written to {decision_file}")
                    
                    # 1. IMMEDIATE RESPONSIVENESS
                    # Stop spinner immediately
                    bot.answer_callback_query(call.id, f"Marked as {action}")
                    
                    # Update Message UI immediately
                    new_text = f"{call.message.caption}\n\n"
                    if action == 'approve':
                        new_text += "✅ APPROVED (Processing Upload...)"
                    else:
                        new_text += "❌ REJECTED"
                        
                    bot.edit_message_caption(
                        caption=new_text,
                        chat_id=call.message.chat.id,
                        message_id=call.message.message_id,
                        reply_markup=None
                    )

                    if action == 'approve':
                        # ======== YOUTUBE UPLOAD (BACKGROUND THREAD) ========
                        def upload_worker(job_dir, clip_idx, chat_id, message_caption):
                            try:
                                # Import here to avoid circular dependencies
                                from modules.youtube_uploader import YouTubeUploader
                                from modules.seo_generator import SEOGenerator
                                
                                # Find video file
                                output_video = job_dir / f"output_vertical_{clip_idx}.mp4"
                                transcript_file = job_dir / f"transcript_{clip_idx}.json"
                                
                                if not output_video.exists():
                                    logger.error(f"Video file not found: {output_video}")
                                    bot.send_message(chat_id, f"❌ **Upload Error**\n\nVideo missing: `output_vertical_{clip_idx}.mp4`")
                                    return

                                # RELOAD CONFIG TO GET LATEST ACTIVE CHANNEL
                                # This is critical for the Multi-Account feature
                                fresh_config = load_config()
                                if not fresh_config:
                                    logger.error("Failed to reload config in upload_worker")
                                    return

                                # Respect global upload enable flag
                                if not fresh_config.get('youtube', {}).get('enabled', False):
                                    bot.send_message(chat_id, "⛔ **Upload dimatikan di config** (youtube.enabled=false). Tidak jadi upload.")
                                    return

                                # Enforce upload cooldown based on last SUCCESSFUL upload
                                try:
                                    min_interval = int((fresh_config.get('youtube', {}) or {}).get('min_upload_interval_sec') or 0)
                                except Exception:
                                    min_interval = 0
                                try:
                                    from bmad_mcp import db as mcp_db
                                    cd = mcp_db.is_upload_cooldown_active(min_interval)
                                    if cd.get('active'):
                                        bot.send_message(
                                            chat_id,
                                            f"⏳ **Cooldown aktif**. Sisa {cd.get('remaining_sec')} detik. Upload ditunda demi keamanan.",
                                        )
                                        return
                                except Exception as e:
                                    logger.warning(f"Cooldown check failed in telegram upload_worker: {e}")

                                # Get active YouTube profile from FRESH config
                                active_profile = fresh_config.get("youtube", {}).get("active_profile", "default")
                                
                                # Initialize uploader
                                uploader = YouTubeUploader(fresh_config, profile=active_profile)
                                
                                # Check authentication
                                if not uploader.is_authenticated():
                                    logger.warning(f"YouTube not authenticated for profile '{active_profile}'")
                                    bot.send_message(chat_id, f"❌ **YouTube Not Authenticated**\nProfile: `{active_profile}`")
                                    return

                                # Send "uploading" message
                                upload_msg = bot.send_message(chat_id, "⏳ **starting Upload...**\nGenerating SEO & Pushing to YouTube...")
                                
                                # Load transcript for SEO
                                transcript_text = ""
                                if transcript_file.exists():
                                    try:
                                        with open(transcript_file, 'r', encoding='utf-8') as f:
                                            data = json.load(f)
                                            segments = data.get('segments', [])
                                            transcript_text = ' '.join([s.get('text', '') for s in segments])
                                    except Exception as e:
                                        logger.warning(f"Failed to load transcript: {e}")

                                # STRICT pre-upload text quality gate
                                try:
                                    from modules.upload_quality_gate import evaluate_clip_for_upload

                                    ok, reasons, _metrics = evaluate_clip_for_upload(job_dir, int(clip_idx), config=fresh_config, transcript_text_hint=transcript_text)
                                    if not ok:
                                        bot.send_message(
                                            chat_id,
                                            "⛔ **Upload dibatalkan (quality gate gagal)**\n" + "\n".join([f"- `{r}`" for r in (reasons or [])]),
                                        )
                                        return
                                except Exception as e:
                                    logger.warning(f"Quality gate check failed in telegram upload_worker: {e}")
                                
                                # Generate SEO metadata via LLM (if enabled)
                                seo_enabled = fresh_config.get("youtube", {}).get("seo_generation", {}).get("enabled", True)
                                title = ""
                                description = ""
                                tags = ["#shorts", "#viral"]

                                # Prefer original source video title (avoid "Clip X from job_...")
                                source_title = ""
                                try:
                                    state_path = job_dir / "state.json"
                                    if state_path.exists():
                                        st = json.loads(state_path.read_text(encoding="utf-8"))
                                        source_title = (
                                            (st.get("stages") or {})
                                            .get("DOWNLOAD", {})
                                            .get("result", {})
                                            .get("title")
                                            or ""
                                        )
                                        if isinstance(source_title, str):
                                            source_title = source_title.strip()
                                except Exception as e:
                                    logger.warning(f"Failed to read source title from state.json: {e}")
                                
                                if seo_enabled:
                                    try:
                                        logger.info("Generating SEO metadata with Configured Provider...")
                                        # Use get_provider to respect app_config.yaml
                                        from modules.legacy.llm_provider import get_provider
                                        provider = get_provider(fresh_config)
                                        seo_gen = SEOGenerator(provider)
                                        
                                        # Use source title as primary context (avoid job/clip naming)
                                        context_info = f"Source Title: {source_title}\n\nTranscript excerpt follows."
                                        metadata = seo_gen.generate(transcript_text, context=context_info)
                                        
                                        title = metadata.get('title', '')
                                        description = metadata.get('description', '')
                                        tags = metadata.get('tags', ["#shorts", "#viral"])
                                        if not title:
                                            raise ValueError("Empty title from SEO generator")
                                            
                                        logger.info(f"LLM SEO title: {title}")
                                    except Exception as e:
                                        logger.warning(f"SEO generation failed: {e}. Using smart fallback.")
                                
                                # Fallback logic (if SEO disabled or failed)
                                if not title:
                                    logger.info("Using Transcript/Fallback for Title")
                                    
                                    # 1. Try to use Transcript (First sentence/phrase)
                                    if transcript_text and len(transcript_text) > 5:
                                        clean_text = transcript_text.replace('\n', ' ').strip()
                                        # simple truncation to ~60 chars or first punctuation
                                        fallback_title = clean_text[:60]
                                        if '.' in fallback_title:
                                            fallback_title = fallback_title.split('.')[0]
                                    else:
                                        # 2. Source-title fallback
                                        fallback_title = source_title or "Viral Video Moment"
                                     
                                    title = f"{fallback_title} #shorts"

                                # Final safety: never publish a generic job/clip title
                                try:
                                    t_low = title.lower()
                                    if "job_" in t_low or " from job" in t_low or t_low.startswith("🔥 clip") or t_low.startswith("clip "):
                                        # Prefer transcript-derived title first
                                        transcript_title = ""
                                        try:
                                            clean = (transcript_text or "").replace("\n", " ").strip()
                                            if clean:
                                                transcript_title = " ".join(clean.split())[:60].strip()
                                        except Exception:
                                            transcript_title = ""
                                        if transcript_title:
                                            title = f"{transcript_title} #shorts"
                                        elif source_title:
                                            title = f"{source_title} #shorts"
                                except Exception:
                                    pass
                                
                                # Ensure description/tags have fallback values
                                if not description:
                                    description = transcript_text[:200] if transcript_text else ""
                                if not tags:
                                    tags = ["#shorts", "#viral"]

                                # Upload to YouTube
                                privacy_status = fresh_config.get("youtube", {}).get("privacy_status", "public")

                                # HARD safety: block uploads for non-whitelisted / short / low-res sources
                                try:
                                    from modules.source_guard import validate_source

                                    ok, reason = validate_source(job_dir, fresh_config)
                                    if not ok:
                                        bot.send_message(
                                            chat_id,
                                            f"⛔ **Upload dibatalkan (source tidak lolos policy)**\nReason: `{reason}`",
                                        )
                                        return
                                except Exception as e:
                                    logger.warning(f"Source policy check failed in telegram upload_worker: {e}")

                                # Enforce daily upload quota (hard safety stop)
                                try:
                                    from bmad_mcp import db as mcp_db
                                    # Sync target from config so this path can't bypass safety caps
                                    try:
                                        desired_target = int((fresh_config.get('youtube', {}) or {}).get('daily_quota_target') or 0)
                                    except Exception:
                                        desired_target = 0
                                    if desired_target > 0:
                                        try:
                                            mcp_db.set_daily_quota_target(desired_target)
                                        except Exception:
                                            pass

                                    quota = mcp_db.get_daily_quota()
                                    uploaded = int(quota.get('uploaded_count') or 0)
                                    target = desired_target if desired_target > 0 else int(quota.get('target') or 0)
                                    if target > 0 and uploaded >= target:
                                        bot.send_message(
                                            chat_id,
                                            f"⛔ **Quota Harian Tercapai**\n{uploaded}/{target} upload hari ini. Upload dibatalkan untuk keamanan.",
                                        )
                                        return

                                    # Enforce upload schedule windows (when enabled in config)
                                    try:
                                        from bmad_mcp.tools.upload import _schedule_window_check

                                        schedule_cfg = (fresh_config.get('youtube', {}) or {}).get('upload_schedule', {}) or {}
                                        sched = _schedule_window_check(schedule_cfg, uploaded_count=uploaded, daily_target=target)
                                        if not sched.get('allowed'):
                                            next_text = ""
                                            if sched.get('next_window_start') and sched.get('next_window_end'):
                                                next_text = f"\nNext window: `{sched.get('next_window_start')} -> {sched.get('next_window_end')}`"
                                            bot.send_message(
                                                chat_id,
                                                "⏰ **Di luar window upload YouTube**"
                                                f"\nReason: `{sched.get('reason')}`"
                                                f"{next_text}",
                                            )
                                            return
                                    except Exception as e:
                                        logger.warning(f"Schedule window check failed in telegram upload_worker: {e}")
                                except Exception as e:
                                    logger.warning(f"Quota check failed in telegram upload_worker: {e}")
                                 
                                result = uploader.upload_video(
                                    video_path=str(output_video),
                                    title=title,
                                    description=description,
                                    tags=tags,
                                    privacy_status=privacy_status
                                )
                                """
                                # DRY RUN / TEST MODE
                                logger.info(f"🧪 DRY RUN: Skipping actual upload.")
                                logger.info(f"   Title: {title}")
                                logger.info(f"   Desc:  {description}")
                                time.sleep(2) # Simulate network delay
                                result = {
                                    'success': True,
                                    'video_id': 'TEST_VIDEO_ID',
                                    'url': 'https://youtube.com/shorts/TEST_VIDEO_ID'
                                }
                                # """
                                
                                # Delete "uploading" message
                                try:
                                    bot.delete_message(chat_id, upload_msg.message_id)
                                except:
                                    pass
                                
                                # Send result
                                if result.get('success'):
                                    video_url = result.get('url', '')
                                    video_id = result.get('video_id', '')

                                    # Record upload in MCP DB so quota/URLs stay consistent across upload paths
                                    try:
                                        from bmad_mcp import db as mcp_db
                                        job_id_local = job_dir.name
                                        mcp_db.record_upload(job_id_local, int(clip_idx), str(video_id), str(title), str(privacy_status))
                                        mcp_db.increment_upload_count()
                                    except Exception as e:
                                        logger.warning(f"Failed to record upload in MCP DB (telegram path): {e}")
                                    
                                    bot.send_message(
                                        chat_id,
                                        f"✅ **Upload Success!**\n\n"
                                        f"📺 **Channel:** `{active_profile}`\n"
                                        f"📹 **Title:** {title}\n"
                                        f"🔗 **URL:** {video_url}\n"
                                        f"🆔 **Video ID:** `{video_id}`\n"
                                        f"🔒 **Privacy:** {privacy_status}"
                                    )
                                    
                                    # Update original message to "Uploaded"
                                    final_text = f"{message_caption}\n\n✅ APPROVED & UPLOADED"
                                    try:
                                        bot.edit_message_caption(
                                            caption=final_text,
                                            chat_id=chat_id,
                                            message_id=call.message.message_id,
                                            reply_markup=None
                                        )
                                    except:
                                        pass

                                    logger.info(f"✅ YouTube Upload Success: {video_url}")
                                else:
                                    error_msg = result.get('error', 'Unknown error')
                                    bot.send_message(chat_id, f"❌ **Upload Failed**\n\n{error_msg}")
                                    logger.error(f"❌ YouTube Upload Failed: {error_msg}")
                    
                            except Exception as e:
                                logger.error(f"YouTube upload error: {e}", exc_info=True)
                                bot.send_message(chat_id, f"❌ **Upload Error**\n\n```\n{str(e)}\n```")

                        # Start Background Thread
                        threading.Thread(target=upload_worker, args=(job_dir, clip_idx, call.message.chat.id, call.message.caption), daemon=True).start()
                        
                    # Optional: Cleanup after user decision (if enabled in config)
                    try:
                        from modules.utils import cleanup_interim_files
                        if config.get("output", {}).get("cleanup_enabled", False):
                            logger.info(f"🧹 Cleaning up job files for {job_id} after user decision...")
                            cleanup_interim_files(job_dir)
                    except Exception as e:
                        logger.warning(f"Post-decision cleanup failed: {e}")
                else:
                    logger.warning(f"Job Dir not found: {job_dir}")
                    bot.answer_callback_query(call.id, "Error: Job expired or not found.")
            
            else:
                # Legacy or Malformed
                logger.warning(f"Unknown callback format: {data}")
                bot.answer_callback_query(call.id, f"Action recorded: {action}")

        except Exception as e:
            logger.error(f"Callback Error: {e}")

    # --- Upload Handler ---
    @bot.message_handler(commands=['upload'])
    def handle_upload_command(message):
        """
        Handle /upload <url>
        """
        chat_id = message.chat.id
        text = message.text.strip()
        
        parts = text.split()
        if len(parts) < 2:
            bot.reply_to(message, "⚠️ **Cara Pakai:** `/upload <link_youtube>`\nContoh: `/upload https://youtu.be/...`")
            return
            
        url = parts[1]
        
        # Basic Validation
        if "youtube.com" not in url and "youtu.be" not in url:
             bot.reply_to(message, "❌ **Link tidak valid.** Mohon kirim link YouTube yang benar.")
             return

        bot.reply_to(message, "⏳ **Sedang Menambahkan ke Antrian...**")
        
        try:
            # Construct Queue Entry
            # Format: URL # {"option": "value", ...}
            options = {
                "source": "telegram_command",
                "telegram_chat_id": chat_id,
                "provider": "gemini_cli", # Default to Gemini CLI
                "skip_subs": False
            }
            
            queue_file = ROOT_DIR / "runtime" / "queue.txt"
            
            # Ensure runtime dir exists
            queue_file.parent.mkdir(parents=True, exist_ok=True)
            
            # Append to queue with file lock
            lock_file_path = queue_file.parent / "queue.lock"
            for _ in range(10):
                try:
                    import msvcrt
                    with open(lock_file_path, "w") as lock_f:
                        msvcrt.locking(lock_f.fileno(), msvcrt.LK_NBLCK, 1)
                        try:
                            with open(queue_file, "a", encoding="utf-8") as f:
                                f.write(f"\n{url} # {json.dumps(options)}")
                        finally:
                            msvcrt.locking(lock_f.fileno(), msvcrt.LK_UNLCK, 1)
                    break
                except OSError:
                    time.sleep(0.5)
                
            bot.send_message(chat_id, f"✅ **Berhasil Masuk Antrian!**\n🔗 Clip: {url}\n\n🕵️ **Pantau Status:** http://192.168.0.78:5000\n\n_Pastikan HP & PC di Wi-Fi yang sama._")
            logger.info(f"Job queued via Telegram from {message.from_user.username}: {url}")
            
        except Exception as e:
            logger.error(f"Failed to queue job from Telegram: {e}")
            bot.send_message(chat_id, f"❌ **Gagal Masuk Antrian:**\n{str(e)}")

    # --- Debug Handler ---
    @bot.message_handler(func=lambda m: True)
    def debug_logger(message):
        logger.info(f"🔍 DEBUG: Received Message: '{message.text}' from {message.chat.id}")
        text = (message.text or "").strip()
        first = text.split(maxsplit=1)[0] if text else ""
        cmd = first.split("@", 1)[0].lower()

        # Fallback router: some environments don't parse custom commands reliably.
        # Keep this as a safety net so /rshow,/rdiff,/racc,/rreject still work.
        if cmd == '/status':
            send_status(message)
            return
        if cmd == '/rshow':
            handle_research_show(message)
            return
        if cmd == '/rdiff':
            handle_research_diff(message)
            return
        if cmd == '/racc':
            handle_research_approve(message)
            return
        if cmd == '/rreject':
            handle_research_reject(message)
            return
        if cmd == '/rapply':
            handle_research_apply(message)
            return
        if cmd == '/rrollback':
            handle_research_rollback(message)
            return

        bot.reply_to(message, f"DEBUG: I saw '{message.text}'")

    # --- Start Polling ---
    logger.info(f"🤖 Connected as {bot.get_me().first_name}. Polling...")
    
    # Enable Verbose Logging for TeleBot
    telebot.logger.setLevel(logging.DEBUG)

    # Force remove webhook to ensure polling works
    try:
        bot.remove_webhook()
        logger.info("✅ Webhook removed (forcing polling mode).")
    except Exception as e:
        logger.warning(f"⚠️ Failed to remove webhook: {e}")

    # TEST: Send Startup Ping
    if chat_id:
        try:
             bot.send_message(chat_id, "🔔 **DEBUG SYSTEM RESTARTED**\nI cleared webhooks. Please reply to THIS message.")
             logger.info("✅ Startup Ping SENT successfully.")
        except Exception as e:
             logger.error(f"❌ Failed to send Ping: {e}")

    bot.infinity_polling(timeout=10, long_polling_timeout=5)

if __name__ == "__main__":
    main()
