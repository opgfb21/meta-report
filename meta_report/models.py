from __future__ import annotations
from dataclasses import dataclass, field
import re


@dataclass
class CampaignRow:
    bm_name: str
    account_id: str
    account_name: str
    campaign_id: str
    campaign_name: str
    campaign_daily_budget: float   # dollars (API returns cents / 100)
    campaign_lifetime_budget: float  # 0.0 for DAILY campaigns; dollars (cents/100)
    budget_type: str               # "DAILY" or "LIFETIME"
    campaign_status: str
    date_start: str               # YYYY-MM-DD from API
    spend: float
    reach: int
    unique_clicks: int
    link_clicks: int
    leads: int
    registrations: int
    purchases: int

    @property
    def geo_prefix(self) -> str:
        return self.campaign_name[:2]

    @property
    def has_valid_geo(self) -> bool:
        prefix = self.geo_prefix
        return bool(re.match(r'^[A-Z]{2}$', prefix)) and not self.campaign_name.startswith('[')


@dataclass
class VerificationRow:
    bm_name: str
    account_name: str
    account_id: str
    status: str          # fetch_ok | no_data | fetch_error | disabled
    rows_fetched: int
    error: str | None


@dataclass
class FetchResult:
    date: str            # YYYY-MM-DD from API date_start
    rows: list[CampaignRow]
    verification: list[VerificationRow]
    errors: list[str]


@dataclass
class MetricRow:
    bm_name: str
    account_id: str
    account_name: str
    campaign_id: str
    campaign_name: str
    campaign_daily_budget: float
    campaign_lifetime_budget: float  # 0.0 for DAILY campaigns; dollars
    budget_type: str              # "DAILY" or "LIFETIME"
    campaign_status: str
    date_start: str
    spend: float
    reach: int
    unique_clicks: int
    link_clicks: int
    leads: int
    registrations: int
    purchases: int
    geo: str
    # Calculated metrics (None when denominator is 0)
    cpa: float | None
    reg2dep: float | None
    cpr: float | None
    inst2reg: float | None
    cpi: float | None
    click2inst: float | None
    cpc: float | None
    ctr: float | None
    cpm: float | None


@dataclass
class GeoGroup:
    rows: list[MetricRow]
    totals: MetricRow


@dataclass
class TransformResult:
    date: str
    geo_groups: dict[str, GeoGroup]
    verification: list[VerificationRow]
    skipped_geo: int
    skipped_zero_spend: int


@dataclass
class CustomReportParams:
    level: str = "ad"           # "campaign" | "adset" | "ad"
    period: str = "last_7d"     # "today"|"yesterday"|"last_7d"|"last_30d"|"this_month"|"maximum"|"custom"
    custom_start: str = ""      # DD-MM-YYYY, only when period=="custom"
    custom_end: str = ""        # DD-MM-YYYY, only when period=="custom"
    geo: str = "all"            # "all" or comma-separated 2-letter ISO codes

    def display(self) -> str:
        period_labels = {
            "today": "Today", "yesterday": "Yesterday",
            "last_7d": "Last 7 days", "last_30d": "Last 30 days",
            "this_month": "This month", "maximum": "Maximum",
            "custom": f"Custom ({self.custom_start}\u2013{self.custom_end})",
        }
        level_labels = {
            "campaign": "\U0001f3e2 Campaign", "adset": "\U0001f4e6 Adset", "ad": "\U0001f3af Ad",
        }
        return (
            "\U0001f4c8 *Custom Report*\n\n"
            f"Level: {level_labels.get(self.level, self.level)}\n"
            f"Period: \U0001f4c5 {period_labels.get(self.period, self.period)}\n"
            f"GEO: \U0001f30d {self.geo}"
        )
