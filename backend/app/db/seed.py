from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import encrypt_secret, hash_password
from app.db.models import ApiIntegration, AppSetting, User

logger = get_logger(__name__)

DEFAULT_SCORING_WEIGHTS: dict[str, int] = {
    "no_website": 30,
    "website_unreachable": 20,
    "website_no_https": 10,
    "website_outdated": 10,
    "no_contact_form": 10,
    "no_services_page": 10,
    "verified_email": 10,
    "public_phone": 5,
    "active_socials": 5,
    "active_business_signals": 10,
}

DEFAULT_SCANNER_CONFIG: dict[str, object] = {
    "timeout_seconds": 12,
    "max_pages_per_site": 6,
    "respect_robots_txt": True,
    "check_social_discovery": True,
    "check_messenger_links": True,
    "retention_days": 365,
}

DEFAULT_INTEGRATIONS: list[dict] = [
    {
        "provider_key": "brave_search",
        "category": "search",
        "display_name": "Brave Search API",
        "rate_limit_rpm": 30,
        "daily_request_limit": 1000,
        "monthly_budget_usd": Decimal("25.00"),
        "env_attr": "brave_search_api_key",
        "config": {"endpoint": "https://api.search.brave.com/res/v1/web/search"},
    },
    {
        "provider_key": "serper_search",
        "category": "search",
        "display_name": "Serper Search API",
        "rate_limit_rpm": 30,
        "daily_request_limit": 1000,
        "monthly_budget_usd": Decimal("25.00"),
        "env_attr": "serper_api_key",
        "config": {"endpoint": "https://google.serper.dev/search"},
    },
    {
        "provider_key": "tavily_search",
        "category": "search",
        "display_name": "Tavily Search API",
        "rate_limit_rpm": 30,
        "daily_request_limit": 1000,
        "monthly_budget_usd": Decimal("25.00"),
        "env_attr": "tavily_api_key",
        "config": {"endpoint": "https://api.tavily.com/search"},
    },
    {
        "provider_key": "openai_ai",
        "category": "ai",
        "display_name": "OpenAI",
        "rate_limit_rpm": 20,
        "daily_request_limit": 500,
        "monthly_budget_usd": Decimal("20.00"),
        "env_attr": "openai_api_key",
        "config": {"model_env": "openai_model"},
    },
    {
        "provider_key": "anthropic_ai",
        "category": "ai",
        "display_name": "Anthropic Claude",
        "rate_limit_rpm": 20,
        "daily_request_limit": 500,
        "monthly_budget_usd": Decimal("20.00"),
        "env_attr": "anthropic_api_key",
        "config": {"model_env": "anthropic_model"},
    },
    {
        "provider_key": "gemini_ai",
        "category": "ai",
        "display_name": "Google Gemini",
        "rate_limit_rpm": 30,
        "daily_request_limit": 1000,
        "monthly_budget_usd": Decimal("20.00"),
        "env_attr": "gemini_api_key",
        "config": {"model_env": "gemini_model"},
    },
    {
        "provider_key": "telegram_bot",
        "category": "messaging",
        "display_name": "Telegram Bot API (Notifications & Commands)",
        "rate_limit_rpm": 30,
        "daily_request_limit": 2000,
        "monthly_budget_usd": Decimal("0.00"),
        "env_attr": "telegram_bot_token",
        "config": {"mode": "official_bot_api"},
    },
    {
        "provider_key": "whatsapp_cloud",
        "category": "messaging",
        "display_name": "WhatsApp Business Cloud API",
        "rate_limit_rpm": 20,
        "daily_request_limit": 1000,
        "monthly_budget_usd": Decimal("10.00"),
        "env_attr": "whatsapp_access_token",
        "config": {"mode": "official_cloud_api"},
    },
    {
        "provider_key": "viber_bot",
        "category": "messaging",
        "display_name": "Viber Bot API",
        "rate_limit_rpm": 20,
        "daily_request_limit": 1000,
        "monthly_budget_usd": Decimal("0.00"),
        "env_attr": "viber_bot_token",
        "config": {"mode": "official_bot_api"},
    },
]


def seed_defaults(db: Session) -> None:
    settings = get_settings()

    if settings.bootstrap_admin_email and settings.bootstrap_admin_password:
        existing_user = db.scalar(select(User).where(User.email == settings.bootstrap_admin_email.lower()))
        if not existing_user:
            admin = User(
                email=settings.bootstrap_admin_email.lower(),
                full_name=settings.bootstrap_admin_name,
                password_hash=hash_password(settings.bootstrap_admin_password),
                role="admin",
                is_active=True,
            )
            db.add(admin)
            logger.info("Seeded bootstrap admin user: %s", admin.email)

    for item in DEFAULT_INTEGRATIONS:
        row = db.scalar(select(ApiIntegration).where(ApiIntegration.provider_key == item["provider_key"]))
        env_secret = getattr(settings, item["env_attr"], "") or ""
        cfg = dict(item["config"])
        if "model_env" in cfg:
            cfg["model"] = getattr(settings, cfg.pop("model_env"), "")

        if not row:
            has_key = bool(env_secret.strip())
            row = ApiIntegration(
                provider_key=item["provider_key"],
                category=item["category"],
                display_name=item["display_name"],
                is_enabled=has_key,
                status="active" if has_key else "not_configured",
                encrypted_api_key=encrypt_secret(env_secret.strip()) if has_key else None,
                config_json=cfg,
                rate_limit_rpm=item["rate_limit_rpm"],
                daily_request_limit=item["daily_request_limit"],
                monthly_budget_usd=item["monthly_budget_usd"],
            )
            db.add(row)
        elif env_secret.strip() and not row.encrypted_api_key:
            row.encrypted_api_key = encrypt_secret(env_secret.strip())
            row.is_enabled = True
            row.status = "active"

    default_settings_map = {
        "scoring_weights": DEFAULT_SCORING_WEIGHTS,
        "scanner_config": DEFAULT_SCANNER_CONFIG,
        "provider_preferences": {
            "active_search_provider": settings.default_search_provider,
            "active_ai_provider": settings.default_ai_provider,
        },
    }
    for key, val in default_settings_map.items():
        existing_setting = db.get(AppSetting, key)
        if not existing_setting:
            db.add(AppSetting(key=key, value=val))

    db.commit()
