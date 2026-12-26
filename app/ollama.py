"""Read only the final structured answer from Ollama, never intermediate thinking."""

import json
import re

import httpx


class ModelOutputError(ValueError):
    pass


def structured_answer(response: httpx.Response) -> dict:
    response.raise_for_status()
    try:
        payload = response.json()
        content = payload["message"]["content"]
    except (ValueError, KeyError, TypeError) as error:
        raise ModelOutputError("Brak prawidłowej odpowiedzi API.") from error
    if not isinstance(content, str) or not content.strip():
        if payload.get("done_reason") == "length":
            raise ModelOutputError("Model wyczerpał limit generowania przed zwróceniem odpowiedzi JSON.")
        raise ModelOutputError("Model nie zwrócił końcowej odpowiedzi JSON.")
    content = content.strip()
    # Some models wrap an otherwise valid object in a single Markdown code fence.
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", content, re.DOTALL | re.IGNORECASE)
    if fenced:
        content = fenced.group(1)
    try:
        data = json.loads(content)
    except ValueError as error:
        if payload.get("done_reason") == "length":
            raise ModelOutputError("Model wyczerpał limit generowania przed ukończeniem JSON.") from error
        raise ModelOutputError("Końcowa odpowiedź modelu nie jest poprawnym JSON-em.") from error
    if not isinstance(data, dict):
        raise ModelOutputError("Model nie zwrócił obiektu JSON.")
    return data
