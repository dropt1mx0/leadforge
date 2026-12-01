from decimal import Decimal
import httpx

from app.services.api_safety import APISafetyManager
from app.services.search.base import SearchHit, SearchProvider


class BraveSearchProvider(SearchProvider):
    provider_key = "brave_search"

    def __init__(self, safety: APISafetyManager, http_client: httpx.Client | None = None):
        self.safety = safety
        self.http_client = http_client

    def search(self, query: str, count: int = 8, country: str | None = None) -> list[SearchHit]:
        api_key = self.safety.get_api_key(self.provider_key)
        params: dict[str, object] = {"q": query, "count": min(count, 20)}
        if country and len(country) == 2:
            params["country"] = country.upper()

        payload = self.safety.request_json(
            provider_key=self.provider_key,
            operation="web_search",
            method="GET",
            url="https://api.search.brave.com/res/v1/web/search",
            headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
            params=params,
            estimated_cost_usd=Decimal("0.005"),
            http_client=self.http_client,
        )
        web_results = (payload.get("web") or {}).get("results") or []
        return [
            SearchHit(
                title=str(item.get("title") or ""),
                url=str(item.get("url") or ""),
                snippet=str(item.get("description") or ""),
                provider=self.provider_key,
                position=idx + 1,
            )
            for idx, item in enumerate(web_results)
            if item.get("url")
        ]


class SerperSearchProvider(SearchProvider):
    provider_key = "serper_search"

    def __init__(self, safety: APISafetyManager, http_client: httpx.Client | None = None):
        self.safety = safety
        self.http_client = http_client

    def search(self, query: str, count: int = 8, country: str | None = None) -> list[SearchHit]:
        api_key = self.safety.get_api_key(self.provider_key)
        body: dict[str, object] = {"q": query, "num": min(count, 20)}
        if country and len(country) == 2:
            body["gl"] = country.lower()

        payload = self.safety.request_json(
            provider_key=self.provider_key,
            operation="web_search",
            method="POST",
            url="https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json_body=body,
            estimated_cost_usd=Decimal("0.001"),
            http_client=self.http_client,
        )
        organic = payload.get("organic") or []
        return [
            SearchHit(
                title=str(item.get("title") or ""),
                url=str(item.get("link") or ""),
                snippet=str(item.get("snippet") or ""),
                provider=self.provider_key,
                position=idx + 1,
            )
            for idx, item in enumerate(organic)
            if item.get("link")
        ]


class TavilySearchProvider(SearchProvider):
    provider_key = "tavily_search"

    def __init__(self, safety: APISafetyManager, http_client: httpx.Client | None = None):
        self.safety = safety
        self.http_client = http_client

    def search(self, query: str, count: int = 8, country: str | None = None) -> list[SearchHit]:
        api_key = self.safety.get_api_key(self.provider_key)
        payload = self.safety.request_json(
            provider_key=self.provider_key,
            operation="web_search",
            method="POST",
            url="https://api.tavily.com/search",
            headers={"Content-Type": "application/json"},
            json_body={"api_key": api_key, "query": query, "max_results": min(count, 15)},
            estimated_cost_usd=Decimal("0.004"),
            http_client=self.http_client,
        )
        results = payload.get("results") or []
        return [
            SearchHit(
                title=str(item.get("title") or ""),
                url=str(item.get("url") or ""),
                snippet=str(item.get("content") or ""),
                provider=self.provider_key,
                position=idx + 1,
            )
            for idx, item in enumerate(results)
            if item.get("url")
        ]


SEARCH_PROVIDER_REGISTRY: dict[str, type[SearchProvider]] = {
    "brave_search": BraveSearchProvider,
    "serper_search": SerperSearchProvider,
    "tavily_search": TavilySearchProvider,
}
