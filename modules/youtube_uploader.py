"""
YouTube Uploader Module
Based on BMAD/yt-short-clipper/youtube_uploader.py
"""

import os
import sys
import json
import logging
import subprocess
from pathlib import Path
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import time

# Optional imports for YouTube API
try:
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError
    GOOGLE_AUTH_AVAILABLE = True
except ImportError:
    GOOGLE_AUTH_AVAILABLE = False

logger = logging.getLogger(__name__)


def _normalize_tags(raw_tags):
    """Return tags as a clean list[str] regardless of provider shape."""
    if raw_tags is None:
        return []

    if isinstance(raw_tags, str):
        parts = raw_tags.replace("\n", ",").split(",")
        return [p.strip() for p in parts if p and p.strip()]

    if isinstance(raw_tags, (list, tuple, set)):
        out = []
        for item in raw_tags:
            text = str(item).strip()
            if text:
                out.append(text)
        return out

    return []


def _safe_json_object(raw):
    if isinstance(raw, dict):
        return raw
    from modules.hook_validator import _extract_json_object

    return _extract_json_object(str(raw or ""))


def _seo_generation_cfg(config: dict | None) -> dict:
    cfg = config or {}
    youtube = cfg.get("youtube", {}) if isinstance(cfg, dict) else {}
    seo = youtube.get("seo_generation", {}) if isinstance(youtube, dict) else {}
    if not isinstance(seo, dict):
        seo = {}
    return seo


def _9router_seo_call(prompt: str, model: str = "gaspol", timeout_sec: int = 90):
    """Call 9Router for SEO metadata generation/review via OpenAI-compatible API."""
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
                    {"role": "system", "content": "You are a YouTube Shorts SEO metadata expert. Respond with JSON only."},
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 2000,
                "temperature": 0.1,
            },
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            timeout=float(timeout_sec or 90),
        )
        r.raise_for_status()
        raw_text = r.json().get("choices", [{}])[0].get("message", {}).get("content", "")
        if not raw_text:
            raise RuntimeError("9router_empty_output")
        return _safe_json_object(raw_text)
    except requests.RequestException as e:
        raise RuntimeError(f"9router_failed: {e}")


def _seo_llm_json_call(provider_name: str, model_name: str, prompt: str, timeout_sec: int, config: dict | None):
    provider_key = str(provider_name or "gemini_cli").strip().lower()
    model_key = str(model_name or "").strip()
    if provider_key in {"openclaw", "openclaw_glm", "openclaw_glm47"}:
        from modules.hook_validator import _openclaw_glm_call

        raw = _openclaw_glm_call(prompt, {"model": model_key}, timeout_sec)
        return _safe_json_object(raw)

    if provider_key == "9router":
        return _9router_seo_call(prompt, model=model_key or "gaspol", timeout_sec=timeout_sec)

    cmd0 = "gemini.cmd" if os.name == "nt" else "gemini"
    run_cmd = [cmd0, "--prompt", "-"]
    if model_key:
        run_cmd.extend(["--model", model_key])
    try:
        p = subprocess.run(
            run_cmd,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=float(timeout_sec or 120),
        )
    except FileNotFoundError:
        run_cmd[0] = "gemini"
        p = subprocess.run(
            run_cmd,
            input=prompt,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=float(timeout_sec or 120),
        )
    rc = getattr(p, "returncode", 1)
    try:
        rc = 1 if rc is None else int(rc)
    except Exception:
        rc = 1
    if rc != 0:
        raise RuntimeError((p.stderr or p.stdout or "gemini_cli_failed").strip())
    raw = (p.stdout or "").strip()
    return _safe_json_object(raw)


def _build_generator_prompt(
    clip_title: str,
    hook_text: str,
    content_type: str,
    seed_title: str,
    variant_count: int,
    attempt_no: int = 1,
    reviewer_feedback: str = "",
) -> str:
    retry_block = ""
    if attempt_no > 1:
        retry_block = f"""

RETRY ROUND:
- attempt_number: {attempt_no}
- Previous reviewer feedback: {reviewer_feedback or 'Previous variants were rejected. Produce stronger, more specific alternatives.'}
- Do not repeat the same framing, title pattern, or generic wording from prior failed variants.
- Increase specificity and make the promise match the transcript excerpt exactly.
"""

    return f"""You are a YouTube Shorts metadata generator for Indonesian audience.

Create exactly {variant_count} distinct metadata variants for one Shorts clip.

INPUT:
- source_title: {clip_title}
- transcript_excerpt: {hook_text[:1200]}
- content_type: {content_type}
- optional_seed_title: {seed_title}
{retry_block}

RULES:
- Title must be under 70 characters.
- Title must feel self-contained, specific, and scroll-stopping.
- Do not output transcript fragments or dangling context.
- Do not mention clip numbers, jobs, or internal ids.
- Prefer simple, awam Indonesian. Avoid jargon-heavy finance wording unless absolutely necessary.
- Lead with one clear problem, fear, mistake, benefit, or comparison.
- Use titles that feel like: warning, costly mistake, safer choice, hidden risk, practical takeaway.
- For social/podcast clips, prefer titles built around a moment, reaction, confession, argument, awkward silence, warning, or consequence.
- For general podcast clips, strong title patterns include: "Ternyata ...", "Masak ...?", "Kalau ...?", "Siapa Berani ...?", "Jangan ...", "Ketika ...".
- Avoid stuffing too many entities/tickers/names in one title.
- Prefer one idea only; do not make list-vs-list battle titles unless the payoff is obvious for awam viewers.
- If the clip is finance/investing, translate technical framing into everyday stakes like rugi, aman, salah langkah, pilih mana, or untung.
- If the clip has dialogue/social tension, prefer the human moment over the abstract topic.
- Good patterns: "Jangan Lakukan Kesalahan Ini", "Kenapa ...?", "Mana yang Paling Aman?", "Awas ...", "Hindari ...".
- Bad patterns: raw transcript fragments, too many stock tickers, vague podcast wording, titles requiring prior context.
- Description must be under 500 characters.
- Tags must contain 3 to 8 items.
- Include #shorts in the title or description.

Return JSON only:
{{
  "variants": [
    {{
      "variant_id": 1,
      "title": "...",
      "description": "...",
      "tags": ["..."],
      "rationale": "..."
    }}
  ]
}}"""


def _build_reviewer_prompt(clip_title: str, hook_text: str, content_type: str, variants: list[dict], min_score: float) -> str:
    variants_json = json.dumps(variants, ensure_ascii=False, indent=2)
    return f"""You are a YouTube Shorts packaging reviewer.

Review these metadata variants for this clip.

INPUT:
- source_title: {clip_title}
- transcript_excerpt: {hook_text[:1200]}
- content_type: {content_type}
- variants:
{variants_json}

TASK:
- Reject transcript fragments, vague context, weak hooks, generic titles, and titles that need prior context.
- Reject titles that are too technical for general viewers when a more awam framing is possible.
- Reject titles overloaded with multiple company names, tickers, or niche labels without a simple payoff.
- Prefer the variant with the clearest problem/payoff framing for ordinary viewers.
- Prefer variants that surface the social moment or strongest emotional turn, not just the broad topic.
- Reward short provocative titles when they still stay self-contained.
- Accept only if at least one variant is clearly strong enough for upload.
- Winner score uses a 1.0 to 10.0 scale.
- Reject all variants if the best option is below {float(min_score):.1f}.

Return JSON only:
{{
  "decision": "ACCEPT" or "REJECT",
  "winner_variant_id": <int or null>,
  "winner_score": <float>,
  "reason": "..."
}}"""


def _normalize_variant(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    variant_id = int(raw.get("variant_id") or 0)
    title = str(raw.get("title") or "").strip()
    description = str(raw.get("description") or "").strip()
    tags = _normalize_tags(raw.get("tags"))
    if (
        variant_id < 1
        or not title
        or not description
        or len(title) > 70
        or len(description) > 500
        or len(tags) < 3
        or len(tags) > 8
        or "#shorts" not in (title.lower() + " " + description.lower())
    ):
        return None
    return {
        "variant_id": variant_id,
        "title": title,
        "description": description,
        "tags": tags,
        "rationale": str(raw.get("rationale") or "").strip(),
    }

# YouTube API scopes
SCOPES = [
    'https://www.googleapis.com/auth/youtube.upload',
    'https://www.googleapis.com/auth/youtube.readonly'
]

class YouTubeUploader:
    """Handle YouTube OAuth and video uploads with multi-user support"""
    
    def __init__(self, config, profile: str = "default"):
        self.config = config
        self.profile = profile
        self.youtube_config = config.get("youtube", {}) or config.get("settings", {}).get("youtube", {})
        
        # Determine project root (where config/ is located)
        # If running from ui/, go up one level
        project_root = Path(__file__).parent.parent
        
        # Paths from config (convert to absolute paths)
        client_secret_path = self.youtube_config.get("client_secret_path", "config/client_secret.json")
        self.client_secret_file = project_root / client_secret_path if not Path(client_secret_path).is_absolute() else Path(client_secret_path)
        
        # Determine Credential Path based on Profile
        profiles = self.youtube_config.get("profiles", {})
        if profile in profiles:
            entry = profiles[profile]
            if isinstance(entry, dict):
                # New format: {'token': 'path', 'secret': 'path'}
                token_path = entry.get('token')
                self.credentials_file = project_root / token_path if not Path(token_path).is_absolute() else Path(token_path)
                if entry.get('secret'):
                    secret_path = entry.get('secret')
                    self.client_secret_file = project_root / secret_path if not Path(secret_path).is_absolute() else Path(secret_path)
                    logger.info(f"🔑 Using Custom Secret for '{profile}' -> {self.client_secret_file}")
            else:
                # Legacy format: string path
                cred_path = entry
                self.credentials_file = project_root / cred_path if not Path(cred_path).is_absolute() else Path(cred_path)
                
            logger.info(f"🔑 Using YouTube Profile: '{profile}' -> {self.credentials_file}")
        elif profile == "default":
            # Fallback to legacy path if defined
            legacy_path = self.youtube_config.get("credentials_path", "config/youtube_credentials.json")
            self.credentials_file = project_root / legacy_path if not Path(legacy_path).is_absolute() else Path(legacy_path)
            # logger.info(f"🔑 Using Default/Legacy Profile -> {self.credentials_file}")
        else:
            raise ValueError(f"Unknown YouTube profile: '{profile}'. Available: {list(profiles.keys())} or 'default'")
        
        self.credentials = None
        self.youtube = None
        self.channel_info = None

        if not GOOGLE_AUTH_AVAILABLE:
            logger.warning("⚠️ Google Auth libraries not installed. YouTube upload will fail.")

    def is_configured(self) -> bool:
        """Check if client_secret.json exists"""
        return self.client_secret_file.exists()
    
    def is_authenticated(self) -> bool:
        """Check if we have valid credentials"""
        if not self.credentials_file.exists():
            return False
        
        try:
            self.credentials = Credentials.from_authorized_user_file(str(self.credentials_file), SCOPES)
            if self.credentials and self.credentials.valid:
                return True
            if self.credentials and self.credentials.expired and self.credentials.refresh_token:
                logger.info(f"Refreshing YouTube credentials for '{self.profile}'...")
                self.credentials.refresh(Request())
                self._save_credentials()
                return True
        except Exception as e:
            logger.warning(f"Failed to load credentials for '{self.profile}': {e}")
            pass
        
        return False
    
    def _save_credentials(self):
        """Save credentials to file"""
        self.credentials_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.credentials_file, 'w') as f:
            f.write(self.credentials.to_json())
    
    def authenticate(self):
        """Start OAuth flow - opens browser for user to login"""
        if not self.is_configured():
            logger.error(f"Client secret not found at {self.client_secret_file}")
            return False
        
        try:
            flow = InstalledAppFlow.from_client_secrets_file(
                str(self.client_secret_file),
                SCOPES
            )
            
            # Run local server
            # Try random port (0) first to avoid conflicts, then fallback to common ports
            ports_to_try = [0, 8080, 8090, 8888, 9000]
            last_error = None
            
            for port in ports_to_try:
                try:
                    logger.info(f"Please check your browser to authorize YouTube upload (port {port})...")
                    self.credentials = flow.run_local_server(
                        port=port,
                        prompt='consent',
                        success_message=f'YouTube connected successfully for profile "{self.profile}"! You can close this window.'
                    )
                    break
                except OSError as e:
                    # Handle both POSIX and Windows "Address in use" errors
                    error_msg = str(e).lower()
                    if "address already in use" in error_msg or "only one usage" in error_msg or getattr(e, 'errno', 0) == 10048:
                         logger.warning(f"Port {port} busy, trying next...")
                         continue
                    else:
                        raise
            else:
                raise Exception("Could not find available port for OAuth callback")
            
            self._save_credentials()
            self._init_youtube()
            return True
            
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            return False
    
    def _init_youtube(self):
        """Initialize YouTube API client"""
        if not self.credentials:
            if not self.is_authenticated():
                raise Exception(f"Not authenticated for profile '{self.profile}'")
        
        self.youtube = build('youtube', 'v3', credentials=self.credentials)
    
    def upload_video(
        self,
        video_path: str,
        title: str,
        description: str,
        tags: list = None,
        privacy_status: str = "private",
        publish_at: str = None
    ) -> dict:
        """Upload video to YouTube"""
        if not GOOGLE_AUTH_AVAILABLE:
            return {'success': False, 'error': "Google Auth libraries missing"}
            
        if not self.youtube:
            try:
                self._init_youtube()
            except Exception as e:
                return {'success': False, 'error': f"Init failed: {e}"}
        
        # Validate inputs
        title = title[:100]
        description = description[:5000]
        tags = _normalize_tags(tags)
        
        # Append auto_tags from config
        auto_tags = _normalize_tags(self.youtube_config.get("auto_tags", []))
        if auto_tags:
            # Avoid duplicates
            current_tags = set(tags)
            for t in auto_tags:
                if t not in current_tags:
                    tags.append(t)

        
        category_id = self.youtube_config.get("category_id", "22") # People & Blogs default
        
        body = {
            'snippet': {
                'title': title,
                'description': description,
                'tags': tags,
                'categoryId': category_id
            },
            'status': {
                'privacyStatus': privacy_status,
                'selfDeclaredMadeForKids': False
            }
        }
        
        if publish_at:
            body['status']['publishAt'] = publish_at
            if privacy_status != 'private':
                body['status']['privacyStatus'] = 'private'
        
        media = MediaFileUpload(
            video_path,
            mimetype='video/mp4',
            resumable=True,
            chunksize=1024*1024
        )
        
        try:
            logger.info(f"📤 Starting YouTube Upload: {title} ({privacy_status}) [Profile: {self.profile}]")
            
            request = self.youtube.videos().insert(
                part=','.join(body.keys()),
                body=body,
                media_body=media
            )
            
            response = None
            start_time = time.time()
            upload_timeout = 3600 # 1 hour
            
            while response is None:
                if time.time() - start_time > upload_timeout:
                    raise TimeoutError("YouTube upload timed out after 1 hour")
                
                # Fix Bug #58: YouTube Upload Retry Logic
                retry_count = 0
                max_retries = 3
                while retry_count <= max_retries:
                    try:
                        status, response = request.next_chunk()
                        if status:
                            progress = int(status.progress() * 100)
                            if progress % 20 == 0:
                                logger.info(f"   Upload Progress: {progress}%")
                        break # Success
                    except Exception as e:
                        retry_count += 1
                        if retry_count > max_retries:
                            logger.error(f"❌ Upload chunk failed after {max_retries} retries: {e}")
                            raise e
                        
                        logger.warning(f"⚠️ Upload chunk error (retry {retry_count}/{max_retries}): {e}")
                        time.sleep(2 ** retry_count) # Exponential backoff
            
            video_id = response['id']
            video_url = f"https://youtube.com/shorts/{video_id}"
            logger.info(f"✅ Upload Complete: {video_url}")
            
            return {
                'success': True,
                'video_id': video_id,
                'url': video_url
            }
            
        except HttpError as e:
            error_msg = f"YouTube API error: {e.resp.status} - {e.content.decode()}"
            logger.error(error_msg)

            # Persist blockers so automation can inform user and stop spamming.
            try:
                import json as _json
                from bmad_mcp import db as mcp_db
                body = {}
                try:
                    body = _json.loads(e.content.decode() or "{}")
                except Exception:
                    body = {}

                reason = None
                try:
                    errs = (body.get("error") or {}).get("errors") or []
                    if errs and isinstance(errs, list):
                        reason = errs[0].get("reason")
                except Exception:
                    reason = None

                if reason == "quotaExceeded":
                    ttl = mcp_db.seconds_until_local_midnight() + 60
                    mcp_db.set_lock("yt_quota_exceeded", owner="quotaExceeded", ttl_seconds=ttl)
                elif reason in ("uploadLimitExceeded", "dailyLimitExceeded"):
                    ttl = mcp_db.seconds_until_local_midnight() + 60
                    mcp_db.set_lock("yt_upload_limit_exceeded", owner=str(reason), ttl_seconds=ttl)
                elif reason in ("authError", "invalidCredentials"):
                    ttl = 6 * 3600
                    mcp_db.set_lock("yt_auth_error", owner=reason, ttl_seconds=ttl)
            except Exception:
                pass

            return {'success': False, 'error': error_msg}
        except Exception as e:
            error_msg = f"Upload error: {str(e)}"
            logger.error(error_msg)
            return {'success': False, 'error': error_msg}

    def verify_channel(self) -> dict:
        """Verify credentials and get channel details"""
        if not GOOGLE_AUTH_AVAILABLE:
            return {'success': False, 'error': "Google Auth libraries missing"}
            
        try:
            self._init_youtube()
            # Test API Code
            request = self.youtube.channels().list(
                mine=True,
                part='snippet'
            )
            response = request.execute()
            
            if not response.get('items'):
                # Crucial hint for the user
                return {
                    'success': False, 
                    'error': (
                        "Authentication successful, but NO YouTube Channel was found for this account.\n"
                        "Please go to youtube.com/create_channel to create one, then try again."
                    )
                }
                
            snippet = response['items'][0]['snippet']
            title = snippet.get('title')
            custom_url = snippet.get('customUrl', '')
            
            return {
                'success': True,
                'channel': title,
                'custom_url': custom_url,
                'thumbnail': snippet.get('thumbnails', {}).get('default', {}).get('url')
            }
            
        except Exception as e:
            return {'success': False, 'error': str(e)}

def generate_seo_metadata(
    provider,
    clip_title: str,
    hook_text: str,
    content_type: str = "general",
    config: dict | None = None,
    seed_title: str = "",
) -> dict:
    seo_cfg = _seo_generation_cfg(config or getattr(provider, "config", None))
    if seo_cfg.get("enabled") is False:
        return {
            "ok": False,
            "status": "HOLD_REQUIRED",
            "error": "SEO model orchestration disabled",
            "title": "",
            "description": "",
            "tags": [],
        }

    strict_model_only = bool(seo_cfg.get("strict_model_only", True))
    gen_cfg = seo_cfg.get("generator", {}) if isinstance(seo_cfg.get("generator", {}), dict) else {}
    rev_cfg = seo_cfg.get("reviewer", {}) if isinstance(seo_cfg.get("reviewer", {}), dict) else {}
    variant_count = max(1, min(8, int(gen_cfg.get("variant_count", 4) or 4)))
    generator_provider = str(gen_cfg.get("provider") or "gemini_cli")
    generator_model = str(gen_cfg.get("model") or "gemini-2.5-flash")
    reviewer_provider = str(rev_cfg.get("provider") or "openclaw_glm")
    reviewer_model = str(rev_cfg.get("model") or "zai/glm-4.7")
    reviewer_fallback_provider = str(rev_cfg.get("fallback_provider") or "").strip()
    reviewer_fallback_model = str(rev_cfg.get("fallback_model") or "").strip()
    timeout_sec = int(seo_cfg.get("timeout_sec", 90) or 90)
    min_score = float(rev_cfg.get("min_score", 7.5) or 7.5)
    max_regeneration_rounds = max(1, min(5, int(seo_cfg.get("max_regeneration_rounds", 3) or 3)))

    try:
        last_failure = {
            "error": "Model reviewer rejected all variants",
            "status": "HOLD_REQUIRED",
            "title": "",
            "description": "",
            "tags": [],
        }
        reviewer_feedback = ""

        for attempt_no in range(1, max_regeneration_rounds + 1):
            generator_prompt = _build_generator_prompt(
                clip_title=clip_title,
                hook_text=hook_text,
                content_type=content_type,
                seed_title=seed_title,
                variant_count=variant_count,
                attempt_no=attempt_no,
                reviewer_feedback=reviewer_feedback,
            )
            generated = _seo_llm_json_call(generator_provider, generator_model, generator_prompt, timeout_sec, config)
            variants_raw = generated.get("variants") if isinstance(generated, dict) else None
            variants = []
            for raw in variants_raw or []:
                item = _normalize_variant(raw)
                if item:
                    variants.append(item)
            if not variants:
                last_failure = {
                    "ok": False,
                    "status": "HOLD_REQUIRED",
                    "error": "Generator returned no valid metadata variants",
                    "title": "",
                    "description": "",
                    "tags": [],
                    "audit": {"attempt": attempt_no, "attempts": max_regeneration_rounds},
                }
                reviewer_feedback = last_failure["error"]
                continue

            review_prompt = _build_reviewer_prompt(clip_title, hook_text, content_type, variants, min_score=min_score)
            try:
                review = _seo_llm_json_call(reviewer_provider, reviewer_model, review_prompt, timeout_sec, config)
            except Exception:
                if reviewer_fallback_provider and reviewer_fallback_model:
                    review = _seo_llm_json_call(reviewer_fallback_provider, reviewer_fallback_model, review_prompt, timeout_sec, config)
                else:
                    raise

            decision = str((review or {}).get("decision") or "REJECT").upper()
            winner_variant_id = review.get("winner_variant_id")
            winner_score = float((review or {}).get("winner_score") or 0.0)
            winner = next((v for v in variants if int(v.get("variant_id") or 0) == int(winner_variant_id or 0)), None)

            if decision != "ACCEPT" or winner is None or winner_score < min_score:
                reviewer_feedback = str((review or {}).get("reason") or "Model reviewer rejected all variants")
                last_failure = {
                    "ok": False,
                    "status": "HOLD_REQUIRED",
                    "error": reviewer_feedback,
                    "title": "",
                    "description": "",
                    "tags": [],
                    "audit": {
                        "decision": decision,
                        "winner_score": winner_score,
                        "attempt": attempt_no,
                        "attempts": max_regeneration_rounds,
                    },
                }
                continue

            from modules.upload_title_gate import evaluate_title_for_upload

            ok_title, reasons, metrics = evaluate_title_for_upload(
                winner["title"],
                config=config,
                source_title=clip_title,
                transcript_text=hook_text,
            )
            if not ok_title:
                reviewer_feedback = "Model-selected title failed final gate"
                last_failure = {
                    "ok": False,
                    "status": "HOLD_REQUIRED",
                    "error": reviewer_feedback,
                    "title": "",
                    "description": "",
                    "tags": [],
                    "reasons": reasons,
                    "metrics": metrics,
                    "audit": {"attempt": attempt_no, "attempts": max_regeneration_rounds},
                }
                continue

            return {
                "ok": True,
                "title": winner["title"],
                "description": winner["description"],
                "tags": winner["tags"],
                "audit": {
                    "generator_provider": generator_provider,
                    "generator_model": generator_model,
                    "reviewer_provider": reviewer_provider,
                    "reviewer_model": reviewer_model,
                    "winner_variant_id": winner_variant_id,
                    "winner_score": winner_score,
                    "variant_count": len(variants),
                    "attempt": attempt_no,
                    "attempts": max_regeneration_rounds,
                },
            }

        return last_failure
    except Exception as e:
        logger.error(f"SEO Generation failed: {e}")
        if strict_model_only:
            return {
                "ok": False,
                "status": "HOLD_REQUIRED",
                "error": f"Model metadata generation failed: {e}",
                "title": "",
                "description": "",
                "tags": [],
            }
        return _fallback_metadata(clip_title, hook_text)

def _fallback_metadata(title, hook):
    return {
        "ok": True,
        "title": f"🔥 {title[:80]}",
        "description": f"{hook[:100]}...\n\n#shorts #viral",
        "tags": ["shorts", "viral", "video"]
    }
