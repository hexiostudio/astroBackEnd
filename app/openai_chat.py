from __future__ import annotations

import logging

import httpx

from .config import settings
from .errors import ApiError

log = logging.getLogger(__name__)

# 503, not 502: Cloudflare replaces the body of a 502 with its own HTML page.

CRISIS_WORDS = ('suicide', 'kill myself', 'end my life', 'want to die', 'self harm', 'self-harm')
CRISIS_REPLY = (
    'I am glad you said this. Please reach a person who can stay with you now. '
    'In India you can call AASRA at 91-9820466726. If you are elsewhere, contact local emergency services. '
    'I can stay with a chart or a quiet conversation after you are safe.'
)


def is_crisis(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in CRISIS_WORDS)


def _error_code(response: httpx.Response) -> str:
    try:
        return str(response.json()['error']['code'])[:60]
    except (KeyError, TypeError, ValueError):
        return 'unknown'


def complete(messages: list[dict[str, str]]) -> str:
    cfg = settings()
    if not cfg.openai_api_key:
        raise ApiError(503, 'generation_unavailable', 'ChatGPT is not configured. Set OPENAI_API_KEY.')
    url = cfg.openai_base_url.rstrip('/') + '/chat/completions'
    try:
        with httpx.Client(timeout=45) as client:
            response = client.post(
                url,
                headers={'Authorization': f'Bearer {cfg.openai_api_key}', 'Content-Type': 'application/json'},
                json={'model': cfg.openai_model, 'messages': messages, 'temperature': 0.7},
            )
    except httpx.HTTPError as exc:
        log.error('OpenAI unreachable: %s', type(exc).__name__)
        raise ApiError(503, 'generation_failed', 'ChatGPT could not be reached.') from exc
    if response.status_code >= 400:
        log.error('OpenAI returned %s (code %s)', response.status_code, _error_code(response))
        raise ApiError(503, 'generation_failed', 'ChatGPT rejected the request.')
    try:
        text = response.json()['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ApiError(503, 'generation_failed', 'ChatGPT returned an empty reply.') from exc
    text = (text or '').strip()
    if not text:
        raise ApiError(503, 'generation_failed', 'ChatGPT returned an empty reply.')
    return text
