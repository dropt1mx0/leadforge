from datetime import datetime, timezone
from decimal import Decimal
import time
from typing import Any

import httpx
import redis
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.core.security import decrypt_secret
from app.db.models import ApiIntegration, ApiUsageLog

logger = get_logger(__name__)


class APISafetyError(Exception):
    pass


class IntegrationNotConfiguredError(APISafetyError):
    pass


class IntegrationAuthPausedError(APISafetyError):
    pass


class BudgetExceededError(APISafetyError):
    pass


class RateLimitExceededError(APISafetyError):
    pass


_IN_MEMORY_BUCKETS: dict[str, list[float]] = {}


class APISafetyManager:
    def __init__(self, db: Session, redis_client: redis.Redis | None = None):
        self.db = db
        if redis_client is not None:
            self.redis = redis_client
        else:
            try:
                client = redis.Redis.from_url(get_settings().redis_url, decode_responses=True, socket_timeout=1.0)
                client.ping()
                self.redis = client
            except Exception:
                self.redis = None

    def get_integration(self, provider_key: str) -> ApiIntegration | None:
        return self.db.scalar(select(ApiIntegration).where(ApiIntegration.provider_key == provider_key))

    def get_api_key(self, provider_key: str) -> str:
        integration = self.get_integration(provider_key)
        if not integration or not integration.encrypted_api_key:
            raise IntegrationNotConfiguredError(f"Integration '{provider_key}' has no configured API key")
        if not integration.is_enabled:
            raise IntegrationNotConfiguredError(f"Integration '{provider_key}' is disabled")
        if integration.status == "paused_auth_error":
            raise IntegrationAuthPausedError(f"Integration '{provider_key}' is paused due to authentication failure")
        key = decrypt_secret(integration.encrypted_api_key)
        if not key:
            raise IntegrationNotConfiguredError(f"Integration '{provider_key}' API key could not be decrypted")
        return key

    def check_limits_and_budget(self, integration: ApiIntegration) -> None:
        now = datetime.now(timezone.utc)
        day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        daily_count = (
            self.db.scalar(
                select(func.count())
                .select_from(ApiUsageLog)
                .where(
                    ApiUsageLog.provider_key == integration.provider_key,
                    ApiUsageLog.cached.is_(False),
                    ApiUsageLog.created_at >= day_start,
                )
            )
            or 0
        )
        if daily_count >= integration.daily_request_limit:
            integration.status = "budget_exhausted"
            self.db.commit()
            raise BudgetExceededError(
                f"Daily request limit ({integration.daily_request_limit}) reached for '{integration.provider_key}'"
            )

        monthly_spend = (
            self.db.scalar(
                select(func.coalesce(func.sum(ApiUsageLog.estimated_cost_usd), 0))
                .where(
                    ApiUsageLog.provider_key == integration.provider_key,
                    ApiUsageLog.created_at >= month_start,
                )
            )
            or Decimal("0")
        )
        if integration.monthly_budget_usd > 0 and Decimal(monthly_spend) >= integration.monthly_budget_usd:
            integration.status = "budget_exhausted"
            self.db.commit()
            raise BudgetExceededError(
                f"Monthly USD budget (${integration.monthly_budget_usd}) reached for '{integration.provider_key}'"
            )

        self._enforce_rpm(integration.provider_key, integration.rate_limit_rpm)

    def _enforce_rpm(self, provider_key: str, rpm: int) -> None:
        if rpm <= 0:
            return
        if self.redis is not None:
            minute_bucket = int(time.time() // 60)
            rkey = f"leadforge:rl:{provider_key}:{minute_bucket}"
            try:
                count = self.redis.incr(rkey)
                if count == 1:
                    self.redis.expire(rkey, 65)
                if count > rpm:
                    raise RateLimitExceededError(f"Rate limit ({rpm} RPM) reached for '{provider_key}'")
                return
            except RateLimitExceededError:
                raise
            except Exception:
                pass

        now = time.monotonic()
        window = [ts for ts in _IN_MEMORY_BUCKETS.get(provider_key, []) if now - ts < 60.0]
        if len(window) >= rpm:
            raise RateLimitExceededError(f"Rate limit ({rpm} RPM) reached for '{provider_key}'")
        window.append(now)
        _IN_MEMORY_BUCKETS[provider_key] = window

    def log_usage(
        self,
        provider_key: str,
        operation: str,
        status_code: int | None,
        success: bool,
        latency_ms: int | None,
        estimated_cost_usd: Decimal = Decimal("0"),
        cached: bool = False,
        error_message: str | None = None,
    ) -> None:
        self.db.add(
            ApiUsageLog(
                provider_key=provider_key,
                operation=operation,
                status_code=status_code,
                success=success,
                latency_ms=latency_ms,
                estimated_cost_usd=estimated_cost_usd,
                cached=cached,
                error_message=error_message,
            )
        )
        self.db.commit()

    def request_json(
        self,
        provider_key: str,
        operation: str,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        estimated_cost_usd: Decimal = Decimal("0.003"),
        timeout_seconds: float = 15.0,
        max_retries: int = 2,
        http_client: httpx.Client | None = None,
    ) -> dict[str, Any]:
        integration = self.get_integration(provider_key)
        if not integration:
            raise IntegrationNotConfiguredError(f"Unknown integration '{provider_key}'")
        _ = self.get_api_key(provider_key)
        self.check_limits_and_budget(integration)

        own_client = http_client is None
        client = http_client or httpx.Client(timeout=timeout_seconds)
        try:
            last_exc: Exception | None = None
            for attempt in range(max_retries + 1):
                t0 = time.monotonic()
                try:
                    resp = client.request(
                        method=method,
                        url=url,
                        headers=headers,
                        params=params,
                        json=json_body,
                    )
                    latency_ms = int((time.monotonic() - t0) * 1000)

                    if resp.status_code in {401, 403}:
                        integration.status = "paused_auth_error"
                        integration.last_error = f"HTTP {resp.status_code}: authentication failed"
                        self.log_usage(
                            provider_key,
                            operation,
                            resp.status_code,
                            False,
                            latency_ms,
                            Decimal("0"),
                            False,
                            integration.last_error,
                        )
                        raise IntegrationAuthPausedError(integration.last_error)

                    if resp.status_code == 429:
                        retry_after = self._parse_retry_after(resp.headers.get("Retry-After"))
                        self.log_usage(
                            provider_key,
                            operation,
                            429,
                            False,
                            latency_ms,
                            Decimal("0"),
                            False,
                            f"HTTP 429 rate limited (Retry-After={retry_after}s)",
                        )
                        if attempt < max_retries and retry_after <= 10:
                            time.sleep(retry_after)
                            continue
                        integration.status = "rate_limited"
                        integration.last_error = f"HTTP 429 Retry-After={retry_after}s"
                        self.db.commit()
                        raise RateLimitExceededError(integration.last_error)

                    if resp.status_code >= 500:
                        self.log_usage(
                            provider_key,
                            operation,
                            resp.status_code,
                            False,
                            latency_ms,
                            Decimal("0"),
                            False,
                            f"HTTP {resp.status_code}",
                        )
                        if attempt < max_retries:
                            time.sleep(min(2.0 ** attempt, 8.0))
                            continue
                        resp.raise_for_status()

                    resp.raise_for_status()
                    integration.status = "active"
                    integration.last_error = None
                    self.log_usage(
                        provider_key,
                        operation,
                        resp.status_code,
                        True,
                        latency_ms,
                        estimated_cost_usd,
                        False,
                        None,
                    )
                    return resp.json()

                except (IntegrationAuthPausedError, RateLimitExceededError):
                    raise
                except httpx.HTTPError as exc:
                    latency_ms = int((time.monotonic() - t0) * 1000)
                    last_exc = exc
                    self.log_usage(
                        provider_key,
                        operation,
                        None,
                        False,
                        latency_ms,
                        Decimal("0"),
                        False,
                        str(exc),
                    )
                    if attempt < max_retries:
                        time.sleep(min(2.0 ** attempt, 8.0))
                        continue
            raise APISafetyError(f"Request to '{provider_key}' failed: {last_exc}")
        finally:
            if own_client:
                client.close()

    @staticmethod
    def _parse_retry_after(header_val: str | None) -> float:
        if not header_val:
            return 2.0
        try:
            return max(0.5, min(float(header_val.strip()), 60.0))
        except ValueError:
            return 2.0
