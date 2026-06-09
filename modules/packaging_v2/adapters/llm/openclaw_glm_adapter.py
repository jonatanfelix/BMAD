"""
OpenClawGLMAdapter — LLMPort backed by the OpenClaw GLM-4.7 API via WSL.

Extracts the _openclaw_glm_call() pattern from hook_validator.py into a
reusable, injectable adapter. No subprocess logic is duplicated here —
the full WSL heredoc pattern is replicated but encapsulated.
"""

from __future__ import annotations
import subprocess
import base64
import logging
import time
from typing import Dict, Any

from ...domain.ports.llm_port import LLMPort, LLMError

logger = logging.getLogger(__name__)

# Template for the Python script run inside WSL
_SCRIPT_TPL = """python3 - <<'PY_EOF'
import base64, os, json, urllib.request, urllib.error

def load_env(path):
    env = {}
    try:
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and '=' in line and not line.startswith('#'):
                    k, _, v = line.partition('=')
                    env[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return env

env_path = os.path.expanduser('~/.openclaw/.env')
env = load_env(env_path)
api_key = env.get('GLM_API_KEY') or env.get('ZAI_API_KEY') or env.get('OPENAI_API_KEY', '')

prompt_b64 = '__PROMPT_B64__'
prompt = base64.b64decode(prompt_b64).decode('utf-8', 'replace')
model = '__MODEL__'
endpoint = '__ENDPOINT__'
max_tokens = __MAX_TOKENS__
temperature = __TEMPERATURE__

payload = json.dumps({
    "model": model,
    "messages": [{"role": "user", "content": prompt}],
    "max_tokens": max_tokens,
    "temperature": temperature,
}).encode('utf-8')

req = urllib.request.Request(
    endpoint,
    data=payload,
    headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    },
    method="POST",
)
try:
    with urllib.request.urlopen(req, timeout=__TIMEOUT__) as resp:
        data = json.loads(resp.read().decode('utf-8', 'replace'))
        print(data['choices'][0]['message']['content'], end='')
except urllib.error.HTTPError as e:
    body = e.read().decode('utf-8', 'replace')
    print(f'HTTP_ERROR:{e.code}:{body}', end='')
except Exception as e:
    print(f'ERROR:{e}', end='')
PY_EOF
"""


class OpenClawGLMAdapter(LLMPort):
    """
    LLMPort implementation backed by the OpenClaw GLM-4.7 API.
    Calls the API via a Python script executed inside WSL.
    """

    def __init__(
        self,
        model: str = "zai/glm-4.7",
        endpoint: str = "https://api.z.ai/api/coding/paas/v4/chat/completions",
        max_tokens: int = 2048,
        temperature: float = 0.3,
        max_retries: int = 2,
    ):
        self._model       = model
        self._endpoint    = endpoint
        self._max_tokens  = max_tokens
        self._temperature = temperature
        self._max_retries = max_retries

    def generate(self, prompt: str, timeout_sec: int = 60) -> str:
        """
        Call GLM via WSL Python heredoc and return raw text response.

        Raises:
            LLMError on unrecoverable failure after retries.
        """
        prompt_b64 = base64.b64encode(prompt.encode("utf-8")).decode("ascii")
        script = (
            _SCRIPT_TPL
            .replace("__PROMPT_B64__", prompt_b64)
            .replace("__MODEL__",     self._model)
            .replace("__ENDPOINT__",  self._endpoint)
            .replace("__MAX_TOKENS__", str(self._max_tokens))
            .replace("__TEMPERATURE__", str(self._temperature))
            .replace("__TIMEOUT__",   str(timeout_sec))
        )

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                result = subprocess.run(
                    ["wsl", "bash", "-lc", script],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=float(timeout_sec + 10),
                )
                stdout = (result.stdout or "").strip()
                if stdout.startswith("HTTP_ERROR:") or stdout.startswith("ERROR:"):
                    raise LLMError(f"GLM API error: {stdout}")
                if not stdout:
                    raise LLMError("GLM API returned empty response")
                return stdout
            except LLMError:
                raise
            except subprocess.TimeoutExpired as e:
                last_exc = LLMError(f"GLM WSL call timed out after {timeout_sec}s")
            except Exception as e:
                last_exc = LLMError(f"GLM WSL call failed: {e}")

            if attempt < self._max_retries:
                wait = 3 * (attempt + 1)
                logger.warning(
                    f"OpenClawGLMAdapter attempt {attempt + 1} failed, "
                    f"retrying in {wait}s: {last_exc}"
                )
                time.sleep(wait)

        raise last_exc or LLMError("GLM adapter: unknown failure")
