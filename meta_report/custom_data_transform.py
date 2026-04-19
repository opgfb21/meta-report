"""Transform CustomFetchResult into GEO-grouped MetricRows for Custom Reports."""
from __future__ import annotations
import re
from .custom_stat_fetch import CustomFetchResult, CustomRow
from .models import MetricRow, GeoGroup, TransformResult

_GEO_RE = re.compile(r"^([A-Z]{2})")


def _geo(name: str) -> str:
    m = _GEO_RE.match(name)
    return m.group(1) if m else "XX"


def _safe_div(a: float, b: float, mul: float = 1.0) -> float | None:
    return round(a / b * mul, 2) if b else None


def _to_metric(row: CustomRow) -> MetricRow:
    return MetricRow(
        bm_name=row.bm_name,
        account_id=row.account_id,
        account_name=row.account_name,
        campaign_id=row.entity_id,
        campaign_name=row.entity_name,
        campaign_daily_budget=row.campaign_daily_budget,
        campaign_lifetime_budget=row.campaign_lifetime_budget,
        budget_type=row.budget_type,
        campaign_status=row.campaign_status,
        date_start=row.date_start,
        spend=row.spend,
        reach=row.reach,
        unique_clicks=row.unique_clicks,
        link_clicks=row.link_clicks,
        leads=row.leads,
        registrations=row.registrations,
        purchases=row.purchases,
        geo=_geo(row.campaign_name),
        cpa=_safe_div(row.spend, row.purchases),
        reg2dep=_safe_div(row.purchases, row.registrations, 100),
        cpr=_safe_div(row.spend, row.registrations),
        inst2reg=_safe_div(row.registrations, row.leads, 100),
        cpi=_safe_div(row.spend, row.leads),
        click2inst=_safe_div(row.leads, row.link_clicks, 100),
        cpc=_safe_div(row.spend, row.link_clicks),
        ctr=_safe_div(row.link_clicks, row.reach, 100),
        cpm=_safe_div(row.spend, row.reach, 1000),
    )


def _make_totals(rows: list[MetricRow], geo: str) -> MetricRow:
    spend = sum(r.spend for r in rows)
    reach = sum(r.reach for r in rows)
    uc = sum(r.unique_clicks for r in rows)
    lc = sum(r.link_clicks for r in rows)
    leads = sum(r.leads for r in rows)
    regs = sum(r.registrations for r in rows)
    purch = sum(r.purchases for r in rows)
    return MetricRow(
        bm_name="", account_id="", account_name="ИТОГО",
        campaign_id="", campaign_name="ИТОГО",
        campaign_daily_budget=sum(r.campaign_daily_budget for r in rows),
        campaign_lifetime_budget=sum(r.campaign_lifetime_budget for r in rows),
        budget_type="", campaign_status="",
        date_start=rows[0].date_start if rows else "",
        spend=spend, reach=reach, unique_clicks=uc, link_clicks=lc,
        leads=leads, registrations=regs, purchases=purch, geo=geo,
        cpa=_safe_div(spend, purch),
        reg2dep=_safe_div(purch, regs, 100),
        cpr=_safe_div(spend, regs),
        inst2reg=_safe_div(regs, leads, 100),
        cpi=_safe_div(spend, leads),
        click2inst=_safe_div(leads, lc, 100),
        cpc=_safe_div(spend, lc),
        ctr=_safe_div(lc, reach, 100),
        cpm=_safe_div(spend, reach, 1000),
    )


class CustomDataTransform:
    def run(self, fetch_result: CustomFetchResult) -> TransformResult:
        buckets: dict[str, list[MetricRow]] = {}
        for row in fetch_result.rows:
            geo = _geo(row.campaign_name)
            buckets.setdefault(geo, []).append(_to_metric(row))

        geo_groups = {}
        for geo, rows in buckets.items():
            rows.sort(key=lambda r: (-r.purchases, -r.registrations, -r.leads, -r.unique_clicks))
            geo_groups[geo] = GeoGroup(rows=rows, totals=_make_totals(rows, geo))

        date = fetch_result.rows[0].date_start if fetch_result.rows else ""
        return TransformResult(
            date=date, geo_groups=geo_groups,
            verification=[], skipped_geo=0, skipped_zero_spend=0,
        )
