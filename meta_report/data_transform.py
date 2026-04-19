from __future__ import annotations
import re
from .models import FetchResult, MetricRow, GeoGroup, TransformResult, CampaignRow


def _safe_div(num: float, den: float, multiplier: float = 1.0) -> float | None:
    if den == 0:
        return None
    return round(num / den * multiplier, 2)


def _calc_metrics(row: CampaignRow, geo: str) -> MetricRow:
    return MetricRow(
        bm_name=row.bm_name,
        account_id=row.account_id,
        account_name=row.account_name,
        campaign_id=row.campaign_id,
        campaign_name=row.campaign_name,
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
        geo=geo,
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
    purchases = sum(r.purchases for r in rows)
    registrations = sum(r.registrations for r in rows)
    leads = sum(r.leads for r in rows)
    link_clicks = sum(r.link_clicks for r in rows)
    reach = sum(r.reach for r in rows)
    unique_clicks = sum(r.unique_clicks for r in rows)
    return MetricRow(
        bm_name="", account_id="", account_name="ИТОГО",
        campaign_id="", campaign_name="",
        campaign_daily_budget=sum(r.campaign_daily_budget for r in rows),
        campaign_lifetime_budget=sum(r.campaign_lifetime_budget for r in rows),
        budget_type="",
        campaign_status="",
        date_start=rows[0].date_start if rows else "",
        spend=spend, reach=reach, unique_clicks=unique_clicks,
        link_clicks=link_clicks, leads=leads,
        registrations=registrations, purchases=purchases,
        geo=geo,
        cpa=_safe_div(spend, purchases),
        reg2dep=_safe_div(purchases, registrations, 100),
        cpr=_safe_div(spend, registrations),
        inst2reg=_safe_div(registrations, leads, 100),
        cpi=_safe_div(spend, leads),
        click2inst=_safe_div(leads, link_clicks, 100),
        cpc=_safe_div(spend, link_clicks),
        ctr=_safe_div(link_clicks, reach, 100),
        cpm=_safe_div(spend, reach, 1000),
    )


class DataTransform:
    def run(self, fetch_result: FetchResult, min_spend: float = 0.0) -> TransformResult:
        skipped_geo = 0
        skipped_zero_spend = 0
        geo_buckets: dict[str, list[MetricRow]] = {}

        for row in fetch_result.rows:
            if not row.has_valid_geo:
                skipped_geo += 1
                continue
            if row.spend <= 0:
                skipped_zero_spend += 1
                continue
            if row.spend < min_spend:
                skipped_zero_spend += 1
                continue
            geo = row.geo_prefix
            metric = _calc_metrics(row, geo)
            geo_buckets.setdefault(geo, []).append(metric)

        geo_groups: dict[str, GeoGroup] = {}
        for geo, rows in geo_buckets.items():
            sorted_rows = sorted(rows, key=lambda r: r.spend, reverse=True)
            geo_groups[geo] = GeoGroup(rows=sorted_rows, totals=_make_totals(sorted_rows, geo))

        return TransformResult(
            date=fetch_result.date,
            geo_groups=geo_groups,
            verification=fetch_result.verification,
            skipped_geo=skipped_geo,
            skipped_zero_spend=skipped_zero_spend,
        )
