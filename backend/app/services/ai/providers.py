from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
import json
import re

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import AppSetting
from app.services.api_safety import (
    APISafetyManager,
    IntegrationAuthPausedError,
    IntegrationNotConfiguredError,
)


@dataclass
class AIAnalysisOutput:
    provider: str
    ai_configured: bool
    business_focus: str
    summary: str
    website_needs: list[str]
    recommendations: list[str]
    score_explanation: str


SYSTEM_PROMPT = (
    "You are LeadForge Intelligence Analyst. Analyze ONLY the supplied structured business facts. "
    "NEVER invent email addresses, phone numbers, URLs, social accounts, financial revenue, or unverified facts. "
    "If data is missing, state that it is missing. "
    "Return valid JSON with keys: business_focus (string), summary (string), "
    "website_needs (array of short strings), recommendations (array of short strings), score_explanation (string)."
)


def _strip_hallucinated_contacts(text: str, allowed_urls: set[str], allowed_emails: set[str]) -> str:
    def check_email(m: re.Match[str]) -> str:
        val = m.group(0).lower()
        return m.group(0) if val in allowed_emails else "[redacted-unverified-email]"

    def check_url(m: re.Match[str]) -> str:
        val = m.group(0).rstrip(".,;)")
        if any(val.lower().startswith(a.lower()) for a in allowed_urls if a):
            return m.group(0)
        return "[redacted-unverified-url]"

    cleaned = re.sub(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,12}", check_email, text)
    cleaned = re.sub(r"https?://[^\s,;\"'<>]+", check_url, cleaned)
    return cleaned


class AIProvider(ABC):
    provider_key: str

    @abstractmethod
    def analyze(self, context: dict) -> AIAnalysisOutput:
        raise NotImplementedError


class OpenAIProvider(AIProvider):
    provider_key = "openai_ai"

    def __init__(self, safety: APISafetyManager, model: str, http_client: httpx.Client | None = None):
        self.safety = safety
        self.model = model or "gpt-4o-mini"
        self.http_client = http_client

    def analyze(self, context: dict) -> AIAnalysisOutput:
        api_key = self.safety.get_api_key(self.provider_key)
        payload = self.safety.request_json(
            provider_key=self.provider_key,
            operation="lead_analysis",
            method="POST",
            url="https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json_body={
                "model": self.model,
                "temperature": 0.2,
                "response_format": {"type": "json_object"},
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": json.dumps(context, ensure_ascii=False)},
                ],
            },
            estimated_cost_usd=Decimal("0.002"),
            http_client=self.http_client,
        )
        content = (((payload.get("choices") or [{}])[0].get("message") or {}).get("content")) or "{}"
        return _parse_ai_json(content, self.provider_key, context)


class AnthropicProvider(AIProvider):
    provider_key = "anthropic_ai"

    def __init__(self, safety: APISafetyManager, model: str, http_client: httpx.Client | None = None):
        self.safety = safety
        self.model = model or "claude-3-5-haiku-latest"
        self.http_client = http_client

    def analyze(self, context: dict) -> AIAnalysisOutput:
        api_key = self.safety.get_api_key(self.provider_key)
        payload = self.safety.request_json(
            provider_key=self.provider_key,
            operation="lead_analysis",
            method="POST",
            url="https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json_body={
                "model": self.model,
                "max_tokens": 700,
                "temperature": 0.2,
                "system": SYSTEM_PROMPT,
                "messages": [{"role": "user", "content": json.dumps(context, ensure_ascii=False)}],
            },
            estimated_cost_usd=Decimal("0.003"),
            http_client=self.http_client,
        )
        blocks = payload.get("content") or []
        text = "".join(b.get("text", "") for b in blocks if isinstance(b, dict))
        return _parse_ai_json(text, self.provider_key, context)


class GeminiProvider(AIProvider):
    provider_key = "gemini_ai"

    def __init__(self, safety: APISafetyManager, model: str, http_client: httpx.Client | None = None):
        self.safety = safety
        self.model = model or "gemini-2.5-flash"
        self.http_client = http_client

    def analyze(self, context: dict) -> AIAnalysisOutput:
        api_key = self.safety.get_api_key(self.provider_key)
        payload = self.safety.request_json(
            provider_key=self.provider_key,
            operation="lead_analysis",
            method="POST",
            url=f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            params={"key": api_key},
            headers={"Content-Type": "application/json"},
            json_body={
                "contents": [
                    {"parts": [{"text": f"{SYSTEM_PROMPT}\n\nBusiness data:\n{json.dumps(context, ensure_ascii=False)}"}]}
                ],
                "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"},
            },
            estimated_cost_usd=Decimal("0.001"),
            http_client=self.http_client,
        )
        candidates = payload.get("candidates") or [{}]
        parts = ((candidates[0].get("content") or {}).get("parts")) or [{}]
        text = parts[0].get("text", "{}")
        return _parse_ai_json(text, self.provider_key, context)


def _parse_ai_json(raw_text: str, provider_key: str, context: dict) -> AIAnalysisOutput:
    match = re.search(r"\{.*\}", raw_text, re.DOTALL)
    parsed = json.loads(match.group(0) if match else raw_text)
    allowed_urls = {u for u in context.get("known_urls", []) if u}
    allowed_emails = {e.lower() for e in context.get("known_emails", []) if e}

    return AIAnalysisOutput(
        provider=provider_key,
        ai_configured=True,
        business_focus=_strip_hallucinated_contacts(str(parsed.get("business_focus") or ""), allowed_urls, allowed_emails),
        summary=_strip_hallucinated_contacts(str(parsed.get("summary") or ""), allowed_urls, allowed_emails),
        website_needs=[
            _strip_hallucinated_contacts(str(x), allowed_urls, allowed_emails)
            for x in (parsed.get("website_needs") or [])
        ],
        recommendations=[
            _strip_hallucinated_contacts(str(x), allowed_urls, allowed_emails)
            for x in (parsed.get("recommendations") or [])
        ],
        score_explanation=_strip_hallucinated_contacts(
            str(parsed.get("score_explanation") or ""), allowed_urls, allowed_emails
        ),
    )


def resolve_ai_provider(
    db: Session,
    safety: APISafetyManager,
    http_client: httpx.Client | None = None,
) -> AIProvider | None:
    settings = get_settings()
    prefs = db.get(AppSetting, "provider_preferences")
    preferred = (prefs.value or {}).get("active_ai_provider") if prefs else None

    registry: dict[str, tuple[type[AIProvider], str]] = {
        "openai_ai": (OpenAIProvider, settings.openai_model),
        "anthropic_ai": (AnthropicProvider, settings.anthropic_model),
        "gemini_ai": (GeminiProvider, settings.gemini_model),
    }
    order = [preferred] if preferred in registry else []
    order.extend([k for k in registry if k not in order])

    for key in order:
        try:
            _ = safety.get_api_key(key)
            integ = safety.get_integration(key)
            model = (integ.config_json or {}).get("model") if integ else None
            cls, default_model = registry[key]
            return cls(safety=safety, model=model or default_model, http_client=http_client)
        except (IntegrationNotConfiguredError, IntegrationAuthPausedError):
            continue
    return None
