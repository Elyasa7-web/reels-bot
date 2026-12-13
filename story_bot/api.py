"""Talks to the story bot's Worker (login: GitHub Actions OIDC, see reels_bot/cloud_sync.py)."""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "reels_bot"))
from cloud_sync import _auth_token  # noqa: E402

RETRIES = 4
HOPELESS = ("daily free allocation", "ElevenLabs 4")        # trying again can't help


class ApiError(RuntimeError):
    def __init__(self, code: int, text: str):
        super().__init__(f"HTTP {code}: {text}")
        self.code = code


def worker_url() -> str:
    """The story Worker lives next to the music bot's Worker, only the name differs."""
    return os.environ["WORKER_URL"].rstrip("/").replace("//reels-bot.", "//karar-hatti-bot.")


def call(method: str, action: str, body: bytes | dict | None = None, ctype: str = "application/json",
         timeout: int = 300, retry: bool = True, **params) -> bytes:
    """retry=False for requests that must not run twice (posting to Instagram)."""
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    url = f"{worker_url()}/api/bot/{action}" + ("?" + urllib.parse.urlencode(params) if params else "")
    tries = RETRIES if retry else 1
    for attempt in range(tries):
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {_auth_token()}", "User-Agent": "story-bot-ci", "Content-Type": ctype})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            error = ApiError(e.code, e.read().decode("utf-8", "replace")[:500])
            if e.code < 500 or any(h in str(error) for h in HOPELESS):
                break
        except (urllib.error.URLError, TimeoutError) as e:
            error = ApiError(0, str(e))
        if attempt + 1 < tries:
            time.sleep(5 * 2 ** attempt)
    raise error


def call_json(method: str, action: str, body: dict | None = None, **kw) -> dict:
    return json.loads(call(method, action, body, **kw) or b"{}")


def status(text: str, error: bool = False, busy: bool = False) -> None:
    print(text, flush=True)
    call("PUT", "story/status", {"text": text, "error": error, "busy": busy})
