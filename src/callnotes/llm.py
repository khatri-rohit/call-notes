"""Send one request to the language model, at any provider, and return its reply."""

import json
from typing import Any

import requests

from callnotes.config import Settings
from callnotes.models import CallNotesError

LOCAL_CONTEXT_TOKENS = 16_384
MAX_REPLY_TOKENS = 4_000
CONNECT_SECONDS = 10
REPLY_SECONDS = 1800  # a model on a slow PC needs long


class ReplyTooLong(CallNotesError):
    """The reply was cut off by its length limit. Asking for less can help."""


class ModelBusy(CallNotesError):
    """The provider cannot answer at the moment. Asking again later can help."""


def ask(
    settings: Settings,
    instructions: str,
    text: str,
    schema: dict[str, Any],
    timeout: float | None = None,
) -> str:
    """Ask for JSON that matches the schema. Models can ignore it, so check the reply."""
    wait = timeout if timeout is not None else REPLY_SECONDS
    messages = [
        {"role": "system", "content": instructions},
        {"role": "user", "content": text},
    ]
    if settings.summary_provider == "openai":
        return _ask_openai(settings, messages, wait)
    return _ask_ollama(settings, messages, schema, wait)


def extract_json(reply: str) -> Any:
    """Read the JSON object in a reply, ignoring any remark or code fence around it.

    Raises ValueError when there is no object, or it is not valid JSON.
    """
    start, end = reply.find("{"), reply.rfind("}")
    if start < 0 or end < start:
        raise ValueError("no JSON object in the reply")
    return json.loads(reply[start : end + 1])


def _ask_ollama(
    settings: Settings,
    messages: list[dict[str, str]],
    schema: dict[str, Any],
    timeout: float,
) -> str:
    """Use Ollama's own API, which allows setting the context size of a local model."""
    body = _post(
        settings,
        "/api/chat",
        {
            "model": settings.summary_model,
            "messages": messages,
            "format": schema,  # cloud models ignore this
            "think": False,
            "stream": False,
            "options": {
                "temperature": 0,
                "num_ctx": LOCAL_CONTEXT_TOKENS,
                "num_predict": MAX_REPLY_TOKENS,
            },
        },
        timeout,
    )
    return _finished_reply(body["message"]["content"], body.get("done_reason"))


def _ask_openai(settings: Settings, messages: list[dict[str, str]], timeout: float) -> str:
    """Use the OpenAI-compatible API. Only the fields that every provider accepts
    are sent."""
    body = _post(
        settings,
        "/chat/completions",
        {"model": settings.summary_model, "messages": messages},
        timeout,
    )
    choice = body["choices"][0]
    return _finished_reply(choice["message"]["content"], choice.get("finish_reason"))


def _post(settings: Settings, path: str, payload: dict[str, Any], timeout: float) -> Any:
    """Send a request to the provider, turning its error message into ours."""
    response = requests.post(
        settings.summary_url + path,
        json=payload,
        headers=settings.summary_headers,
        timeout=(CONNECT_SECONDS, timeout),
    )
    if not response.ok:
        is_busy = response.status_code == 429 or response.status_code >= 500
        problem = ModelBusy if is_busy else CallNotesError
        raise problem(
            f"The summary provider said ({response.status_code}): {response.text[:300]}"
        )
    return response.json()


def _finished_reply(text: str | None, reason: str | None) -> str:
    """Return the reply, or fail if the model was cut off by its length limit."""
    if reason == "length":
        raise ReplyTooLong("The summary model ran out of room before finishing.")
    return text or ""
