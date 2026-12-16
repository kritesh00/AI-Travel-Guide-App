"""AI provider layer.

- `mock`   : deterministic fake answers. No GPU or API key needed (default).
- `openai` : any OpenAI-compatible server. Point AI_BASE_URL at vLLM, Ollama or
             LM Studio serving a 3B/7B vision-language model (e.g. Qwen2.5-VL).
"""
import base64
import hashlib
import json
import re

import httpx
from django.conf import settings


class AIError(Exception):
    pass


def parse_json(text: str) -> dict:
    """Pull a JSON object out of a model reply (handles ```json fences and extra prose)."""
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end == -1:
        raise AIError("The AI model did not return JSON.")
    try:
        return json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise AIError("The AI model returned invalid JSON.") from exc


def _clean_candidates(raw: dict) -> list[dict]:
    out = []
    for item in (raw.get("candidates") or [])[:3]:
        name = str(item.get("name", "")).strip()
        if not name:
            continue
        try:
            conf = max(0.0, min(1.0, float(item.get("confidence", 0))))
        except (TypeError, ValueError):
            conf = 0.0
        out.append({"name": name, "location": str(item.get("location", "")).strip(), "confidence": conf})
    return sorted(out, key=lambda c: c["confidence"], reverse=True)


def _clean_content(raw: dict) -> dict:
    facts = [str(f).strip() for f in (raw.get("facts") or []) if str(f).strip()][:5]
    return {
        "description": str(raw.get("description", "")).strip(),
        "history": str(raw.get("history", "")).strip(),
        "architecture": str(raw.get("architecture", "")).strip(),
        "significance": str(raw.get("significance", "")).strip(),
        "visitor_info": str(raw.get("visitor_info", "")).strip(),
        "facts": facts,
    }


# --------------------------------------------------------------------------- mock
MOCK_LANDMARKS = [
    ("Eiffel Tower", "Paris, France"),
    ("Taj Mahal", "Agra, India"),
    ("Boudhanath Stupa", "Kathmandu, Nepal"),
    ("Pashupatinath Temple", "Kathmandu, Nepal"),
    ("Colosseum", "Rome, Italy"),
    ("Swayambhunath Stupa", "Kathmandu, Nepal"),
]
MOCK_LOW_CONFIDENCE_BYTES = 5_000  # images smaller than this simulate an unclear photo


class MockAI:
    def identify(self, image: bytes, mime: str, gps: tuple[float, float] | None = None) -> list[dict]:
        idx = int(hashlib.sha256(image).hexdigest(), 16) % len(MOCK_LANDMARKS)
        picks = [MOCK_LANDMARKS[(idx + i) % len(MOCK_LANDMARKS)] for i in range(3)]
        confs = [0.92, 0.05, 0.03] if len(image) >= MOCK_LOW_CONFIDENCE_BYTES else [0.40, 0.35, 0.25]
        return [{"name": n, "location": loc, "confidence": c} for (n, loc), c in zip(picks, confs)]

    def generate_content(self, place: dict) -> dict:
        name = place["name"]
        return {
            "description": f"{name} is a well-known landmark and a popular stop for travellers.",
            "history": f"(mock) {name} has a long history. Replace the mock AI provider to get real, researched content.",
            "architecture": f"(mock) The architecture of {name} reflects the style of its era and region.",
            "significance": f"(mock) {name} holds cultural and historical significance for the local community.",
            "visitor_info": f"(mock) Best visited early in the day. Check official sources for {name} opening hours and tickets.",
            "facts": [f"(mock) Fact {i} about {name}." for i in range(1, 6)],
        }

    def chat(self, system: str, messages: list[dict]) -> str:
        question = messages[-1]["content"]
        place = system.split("about ", 1)[-1].split(".", 1)[0]
        return f"(mock) About {place}: you asked \"{question}\". I have {len(messages) - 1} earlier messages of context."


# ------------------------------------------------------------------------ openai
class OpenAICompatibleAI:
    def _complete(self, model: str, messages: list[dict], max_tokens: int = 1500) -> str:
        headers = {"Content-Type": "application/json"}
        if settings.AI_API_KEY:
            headers["Authorization"] = f"Bearer {settings.AI_API_KEY}"
        try:
            resp = httpx.post(
                f"{settings.AI_BASE_URL.rstrip('/')}/chat/completions",
                json={"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": 0.3},
                headers=headers,
                timeout=settings.AI_TIMEOUT,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            raise AIError(f"AI service request failed: {exc}") from exc

    def identify(self, image: bytes, mime: str, gps: tuple[float, float] | None = None) -> list[dict]:
        hint = f" The photo was taken near latitude {gps[0]:.4f}, longitude {gps[1]:.4f}." if gps else ""
        prompt = (
            "Identify the tourist attraction or landmark in this photo." + hint +
            ' Reply with JSON only: {"candidates":[{"name":"...","location":"city, country","confidence":0.0}]}'
            " with up to 3 candidates, most likely first. Confidence is between 0 and 1."
            " If it is not a recognisable place, return an empty candidates list."
        )
        data_url = f"data:{mime};base64,{base64.b64encode(image).decode()}"
        reply = self._complete(
            settings.AI_VLM_MODEL,
            [{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": data_url}},
            ]}],
            max_tokens=400,
        )
        return _clean_candidates(parse_json(reply))

    def generate_content(self, place: dict) -> dict:
        prompt = (
            f"Write a travel guide entry for {place['name']} ({place.get('address') or 'location unknown'}). "
            "Reply with JSON only, with these keys: description (2-3 sentences), history, architecture, "
            "significance, visitor_info (opening times, best time to visit, tips), "
            "facts (a list of 4 or 5 short interesting facts). Be accurate; if unsure, say less."
        )
        reply = self._complete(settings.AI_LLM_MODEL, [{"role": "user", "content": prompt}], max_tokens=1800)
        return _clean_content(parse_json(reply))

    def chat(self, system: str, messages: list[dict]) -> str:
        return self._complete(settings.AI_LLM_MODEL, [{"role": "system", "content": system}, *messages], 800).strip()


def get_ai():
    return OpenAICompatibleAI() if settings.AI_PROVIDER == "openai" else MockAI()
