import os
import time
import requests
from typing import Any


class TokenExpiredError(Exception):
    def __init__(self, bm_name: str):
        self.bm_name = bm_name
        super().__init__(f"Token expired for BM: {bm_name}")


class MetaAPIClient:
    BASE = "https://graph.facebook.com"

    def __init__(self, token: str, bm_name: str = "", api_version: str | None = None):
        self.token = token
        self.bm_name = bm_name
        self.version = api_version or os.getenv("META_API_VERSION", "v22.0")

    def _url(self, path: str) -> str:
        return f"{self.BASE}/{self.version}/{path.lstrip('/')}"

    def _get(self, url: str, params: dict | None = None) -> dict:
        p = {"access_token": self.token, **(params or {})}
        resp = requests.get(url, params=p, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        err = data.get("error", {})
        if err:
            code = err.get("code", 0)
            if code == 190:
                raise TokenExpiredError(self.bm_name)
            if code in (4, 17):
                # Rate limit — wait and retry once
                time.sleep(60)
                resp2 = requests.get(url, params=p, timeout=30)
                resp2.raise_for_status()
                data = resp2.json()
        return data

    def _paginate(self, url: str, params: dict | None = None) -> list[dict]:
        results = []
        data = self._get(url, params)
        results.extend(data.get("data", []))
        while "paging" in data and "next" in data["paging"]:
            data = self._get(data["paging"]["next"])
            results.extend(data.get("data", []))
        return results

    def get_active_accounts(self) -> list[dict]:
        """Return only accounts with account_status == 1 (active)."""
        accounts = self._paginate(
            self._url("me/adaccounts"),
            {"fields": "id,name,account_status,currency"}
        )
        return [a for a in accounts if a.get("account_status") == 1]

    def get_campaign_insights(
        self,
        account_id: str,
        date_preset: str = "today",
        time_range: dict | None = None,
    ) -> list[dict]:
        """Fetch campaign-level insights."""
        import json as _json
        params: dict = {
            "level": "campaign",
            "fields": (
                "campaign_id,campaign_name,spend,reach,"
                "unique_clicks,actions,action_values,date_start"
            ),
        }
        if time_range:
            params["time_range"] = _json.dumps(time_range)
        else:
            params["date_preset"] = date_preset
        return self._paginate(self._url(f"{account_id}/insights"), params)

    def get_adset_insights(
        self,
        account_id: str,
        date_preset: str = "today",
        time_range: dict | None = None,
    ) -> list[dict]:
        import json as _json
        params: dict = {
            "level": "adset",
            "fields": (
                "adset_id,adset_name,campaign_id,campaign_name,"
                "spend,reach,unique_clicks,actions,action_values,date_start"
            ),
        }
        if time_range:
            params["time_range"] = _json.dumps(time_range)
        else:
            params["date_preset"] = date_preset
        return self._paginate(self._url(f"{account_id}/insights"), params)

    def get_ad_insights(
        self,
        account_id: str,
        date_preset: str = "today",
        time_range: dict | None = None,
    ) -> list[dict]:
        import json as _json
        params: dict = {
            "level": "ad",
            "fields": (
                "ad_id,ad_name,adset_id,adset_name,campaign_id,campaign_name,"
                "spend,reach,unique_clicks,actions,action_values,date_start"
            ),
        }
        if time_range:
            params["time_range"] = _json.dumps(time_range)
        else:
            params["date_preset"] = date_preset
        return self._paginate(self._url(f"{account_id}/insights"), params)

    def get_campaign_metadata(self, account_id: str) -> dict[str, dict]:
        """Return {campaign_id: {daily_budget, status}}."""
        campaigns = self._paginate(
            self._url(f"{account_id}/campaigns"),
            {"fields": "id,daily_budget,lifetime_budget,status"}
        )
        return {c["id"]: {"daily_budget": c.get("daily_budget", "0"), "lifetime_budget": c.get("lifetime_budget", "0"), "status": c.get("status", "")} for c in campaigns}
