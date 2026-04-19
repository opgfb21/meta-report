"""Fetch Meta Ads data for Custom Reports (any level, any date preset)."""
from __future__ import annotations
import re
from dataclasses import dataclass, field
from .meta_api import MetaAPIClient, TokenExpiredError
from .models import CustomReportParams

ACTION_MAP = {
    "offsite_conversion.fb_pixel_lead": "leads",
    "offsite_conversion.fb_pixel_complete_registration": "registrations",
    "offsite_conversion.fb_pixel_purchase": "purchases",
    "link_click": "link_clicks",
}

_CAMPAIGN_RE = re.compile(r"^[A-Z]{2}")


def _extract_actions(actions: list[dict]) -> dict:
    out = {"leads": 0, "registrations": 0, "purchases": 0, "link_clicks": 0}
    for a in actions:
        key = ACTION_MAP.get(a.get("action_type", ""))
        if key:
            out[key] = int(float(a.get("value", 0)))
    return out


def _geo_allowed(campaign_name: str, geo: str) -> bool:
    if geo == "all":
        return True
    if not _CAMPAIGN_RE.match(campaign_name):
        return False
    allowed = {g.strip().upper() for g in geo.split(",")}
    return campaign_name[:2].upper() in allowed


def _date_kwargs(params: CustomReportParams) -> dict:
    """Return kwargs for get_*_insights: either date_preset= or time_range=."""
    if params.period == "custom":
        def to_iso(d: str) -> str:
            dd, mm, yyyy = d.split("-")
            return f"{yyyy}-{mm}-{dd}"
        return {"time_range": {"since": to_iso(params.custom_start),
                               "until": to_iso(params.custom_end)}}
    preset_map = {
        "today": "today", "yesterday": "yesterday",
        "last_7d": "last_7_d", "last_30d": "last_30_d",
        "this_month": "this_month", "maximum": "maximum",
    }
    return {"date_preset": preset_map.get(params.period, "today")}


@dataclass
class CustomRow:
    bm_name: str
    account_id: str
    account_name: str
    entity_id: str
    entity_name: str       # campaign/adset/ad name for display
    campaign_name: str     # always campaign name (for GEO detection)
    level: str             # "campaign" | "adset" | "ad"
    budget_type: str       # "DAILY" | "LIFETIME" | "" (ad level)
    campaign_daily_budget: float
    campaign_lifetime_budget: float
    campaign_status: str
    date_start: str
    spend: float
    reach: int
    unique_clicks: int
    link_clicks: int
    leads: int
    registrations: int
    purchases: int


@dataclass
class CustomFetchResult:
    rows: list[CustomRow] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class CustomStatFetch:
    def run(self, bms: list[dict], params: CustomReportParams) -> CustomFetchResult:
        result = CustomFetchResult()
        dkw = _date_kwargs(params)

        for bm in bms:
            client = MetaAPIClient(token=bm["token"], bm_name=bm["name"])
            try:
                accounts = client.get_active_accounts()
            except TokenExpiredError as e:
                result.errors.append(f"Token expired: {e.bm_name}")
                continue

            for acc in accounts:
                acc_id, acc_name = acc["id"], acc.get("name", acc["id"])
                try:
                    meta_map = client.get_campaign_metadata(acc_id)
                    if params.level == "campaign":
                        insights = client.get_campaign_insights(acc_id, **dkw)
                    elif params.level == "adset":
                        insights = client.get_adset_insights(acc_id, **dkw)
                    else:
                        insights = client.get_ad_insights(acc_id, **dkw)
                except Exception as e:
                    result.errors.append(f"{acc_name}: {e}")
                    continue

                for row in insights:
                    camp_name = row.get("campaign_name", "")
                    if not _CAMPAIGN_RE.match(camp_name) or camp_name.startswith("["):
                        continue
                    if not _geo_allowed(camp_name, params.geo):
                        continue

                    spend = float(row.get("spend", 0))
                    if spend == 0:
                        continue

                    if params.level == "campaign":
                        entity_id = row.get("campaign_id", "")
                        entity_name = camp_name
                    elif params.level == "adset":
                        entity_id = row.get("adset_id", "")
                        entity_name = row.get("adset_name", "")
                    else:
                        entity_id = row.get("ad_id", "")
                        entity_name = row.get("ad_name", "")

                    camp_id = row.get("campaign_id", entity_id if params.level == "campaign" else "")
                    meta = meta_map.get(camp_id, {})
                    lb = float(meta.get("lifetime_budget") or 0)
                    budget_type = ("" if params.level == "ad"
                                   else "LIFETIME" if lb > 0 else "DAILY")
                    acts = _extract_actions(row.get("actions", []))

                    result.rows.append(CustomRow(
                        bm_name=bm["name"],
                        account_id=acc_id,
                        account_name=f"{bm['name']} - {acc_name}",
                        entity_id=entity_id,
                        entity_name=entity_name,
                        campaign_name=camp_name,
                        level=params.level,
                        budget_type=budget_type,
                        campaign_daily_budget=float(meta.get("daily_budget", "0")) / 100,
                        campaign_lifetime_budget=lb / 100,
                        campaign_status=meta.get("status", ""),
                        date_start=row.get("date_start", ""),
                        spend=spend,
                        reach=int(row.get("reach", 0)),
                        unique_clicks=int(row.get("unique_clicks", 0)),
                        link_clicks=acts["link_clicks"],
                        leads=acts["leads"],
                        registrations=acts["registrations"],
                        purchases=acts["purchases"],
                    ))
        return result
