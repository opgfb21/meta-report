# META Report v1.3 Implementation Plan

> **For agentic workers:** REQUIRED: Use superpowers:subagent-driven-development (if subagents available) or superpowers:executing-plans to implement this plan. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Upgrade META Report to v1.3 with 3 bug fixes (threshold carry-over, LIFETIME budget display, clear formatting) and new bot inline keyboard menu with Custom Report feature (adset/ad level, date presets, GEO filter).

**Architecture:** Data layer gets new API methods for adset/ad level and date presets; sheets_writer gets 3 targeted fixes; a new custom_report_writer handles Custom_Report files; the bot is fully rewritten around inline keyboards with text input state machine. All parallel agents converge in integration step. NOTE: `CustomStatFetch` goes in its own file `custom_stat_fetch.py` (deviation from spec §4 for clarity).

**Tech Stack:** Python 3.11+, python-telegram-bot 20.x, google-api-python-client, requests, dataclasses, pytest

---

## Key Schema Facts (read before writing any test or implementation)

Actual `MetricRow` required fields (all positional, no defaults):
```
bm_name, account_id, account_name, campaign_id, campaign_name,
campaign_daily_budget, [campaign_lifetime_budget NEW], budget_type, campaign_status,
date_start, spend, reach, unique_clicks, link_clicks, leads, registrations, purchases, geo,
cpa, reg2dep, cpr, inst2reg, cpi, click2inst, cpc, ctr, cpm
```
NOTE: There is NO `impressions` field. CTR uses `link_clicks/reach*100`; CPM uses `spend/reach*1000`.
`link_clicks` comes from the `link_click` action type in Meta API actions array.

Use this helper in ALL tests that construct MetricRow:
```python
from meta_report.models import MetricRow

def _mr(**kwargs):
    """Create a MetricRow with sensible defaults. Pass overrides as kwargs."""
    defaults = dict(
        bm_name="BG1", account_id="act_1", account_name="BG1 - A1",
        campaign_id="camp_1", campaign_name="AR | Test | Camp",
        campaign_daily_budget=20.0, campaign_lifetime_budget=0.0,
        budget_type="DAILY", campaign_status="ACTIVE",
        date_start="2026-03-10", spend=10.0, reach=1000,
        unique_clicks=50, link_clicks=40, leads=8,
        registrations=4, purchases=2, geo="AR",
        cpa=5.0, reg2dep=50.0, cpr=2.5, inst2reg=50.0,
        cpi=1.25, click2inst=20.0, cpc=0.25, ctr=4.0, cpm=10.0,
    )
    defaults.update(kwargs)
    return MetricRow(**defaults)
```

---

## Chunk 1: Foundation — Models + Data Layer

### Task 0: Update models.py (prerequisite for all agents)

**Files:**
- Modify: `meta_report/models.py`
- Test: `tests/test_models.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_models.py (add to existing or create)
import dataclasses
from meta_report.models import CampaignRow, MetricRow, CustomReportParams

def test_campaign_row_has_lifetime_budget():
    fields = {f.name for f in dataclasses.fields(CampaignRow)}
    assert "campaign_lifetime_budget" in fields

def test_metric_row_has_lifetime_budget():
    fields = {f.name for f in dataclasses.fields(MetricRow)}
    assert "campaign_lifetime_budget" in fields

def test_custom_report_params_defaults():
    p = CustomReportParams()
    assert p.level == "ad"
    assert p.period == "last_7d"
    assert p.geo == "all"
    assert p.custom_start == ""
    assert p.custom_end == ""

def test_custom_report_params_display_campaign():
    p = CustomReportParams(level="campaign", period="today", geo="AR,PE")
    text = p.display()
    assert "Campaign" in text
    assert "Today" in text
    assert "AR,PE" in text

def test_custom_report_params_display_custom_period():
    p = CustomReportParams(period="custom", custom_start="01-03-2026", custom_end="07-03-2026")
    text = p.display()
    assert "01-03-2026" in text
    assert "07-03-2026" in text
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
cd META_Report_v1.1 && source .venv/bin/activate && pytest tests/test_models.py -v 2>&1 | head -30
```

- [ ] **Step 3: Add `campaign_lifetime_budget` to CampaignRow and MetricRow, add CustomReportParams**

In `meta_report/models.py`:

**CampaignRow** — add after `campaign_daily_budget: float`:
```python
campaign_lifetime_budget: float  # 0.0 for DAILY campaigns; dollars (cents/100)
```

**MetricRow** — add after `campaign_daily_budget: float`:
```python
campaign_lifetime_budget: float  # 0.0 for DAILY campaigns; dollars
```

**Add new dataclass at end of file:**
```python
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
            "custom": f"Custom ({self.custom_start}–{self.custom_end})",
        }
        level_labels = {
            "campaign": "🏢 Campaign", "adset": "📦 Adset", "ad": "🎯 Ad",
        }
        return (
            "📈 *Custom Report*\n\n"
            f"Level: {level_labels.get(self.level, self.level)}\n"
            f"Period: 📅 {period_labels.get(self.period, self.period)}\n"
            f"GEO: 🌍 {self.geo}"
        )
```

- [ ] **Step 4: Update `data_transform.py` — propagate campaign_lifetime_budget**

In `_calc_metrics`: add `campaign_lifetime_budget=row.campaign_lifetime_budget,`
In `_make_totals`: add `campaign_lifetime_budget=sum(r.campaign_lifetime_budget for r in rows),`

- [ ] **Step 5: Run tests — expect PASS**

```bash
pytest tests/test_models.py -v
```

Expected: all 5 tests PASS

- [ ] **Step 6: Commit**

```bash
git add meta_report/models.py meta_report/data_transform.py tests/test_models.py
git commit -m "feat(v1.3): add campaign_lifetime_budget to models, add CustomReportParams"
```

---

### Task 1: Meta API — adset/ad level + date preset support

**Files:**
- Modify: `meta_report/meta_api.py`
- Test: `tests/test_meta_api.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_meta_api.py (add to existing)
from unittest.mock import patch, MagicMock
from meta_report.meta_api import MetaAPIClient

def _client():
    return MetaAPIClient(token="test_token", bm_name="TEST")

def test_get_campaign_insights_default_date_preset():
    c = _client()
    with patch.object(c, "_paginate", return_value=[]) as mock:
        c.get_campaign_insights("act_123")
        params = mock.call_args[0][1]
        assert params["date_preset"] == "today"
        assert "time_range" not in params

def test_get_campaign_insights_custom_preset():
    c = _client()
    with patch.object(c, "_paginate", return_value=[]) as mock:
        c.get_campaign_insights("act_123", date_preset="last_7_d")
        assert mock.call_args[0][1]["date_preset"] == "last_7_d"

def test_get_campaign_insights_time_range_overrides_preset():
    c = _client()
    with patch.object(c, "_paginate", return_value=[]) as mock:
        c.get_campaign_insights("act_123", time_range={"since": "2026-03-01", "until": "2026-03-07"})
        params = mock.call_args[0][1]
        assert "time_range" in params
        assert "date_preset" not in params

def test_get_adset_insights_level_and_fields():
    c = _client()
    with patch.object(c, "_paginate", return_value=[]) as mock:
        c.get_adset_insights("act_123")
        params = mock.call_args[0][1]
        assert params["level"] == "adset"
        assert "adset_id" in params["fields"]
        assert "adset_name" in params["fields"]

def test_get_ad_insights_level_and_fields():
    c = _client()
    with patch.object(c, "_paginate", return_value=[]) as mock:
        c.get_ad_insights("act_123")
        params = mock.call_args[0][1]
        assert params["level"] == "ad"
        assert "ad_id" in params["fields"]
        assert "ad_name" in params["fields"]
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
pytest tests/test_meta_api.py -v 2>&1 | head -30
```

- [ ] **Step 3: Update `meta_api.py`**

Replace `get_campaign_insights` signature and body:
```python
def get_campaign_insights(
    self,
    account_id: str,
    date_preset: str = "today",
    time_range: dict | None = None,
) -> list[dict]:
    import json as _json
    params: dict = {
        "level": "campaign",
        "fields": (
            "campaign_id,campaign_name,spend,reach,reach,"
            "unique_clicks,actions,action_values,date_start"
        ),
    }
    if time_range:
        params["time_range"] = _json.dumps(time_range)
    else:
        params["date_preset"] = date_preset
    return self._paginate(self._url(f"{account_id}/insights"), params)
```

Add after it:
```python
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
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
pytest tests/test_meta_api.py -v
```

- [ ] **Step 5: Commit**

```bash
git add meta_report/meta_api.py tests/test_meta_api.py
git commit -m "feat(v1.3): add adset/ad insight methods and date_preset/time_range params"
```

---

### Task 2: StatFetch — LIFETIME budget fix + CustomStatFetch

**Files:**
- Modify: `meta_report/stat_fetch.py`
- Create: `meta_report/custom_stat_fetch.py`
- Test: `tests/test_stat_fetch.py`, `tests/test_custom_stat_fetch.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_stat_fetch.py (add to existing)
from unittest.mock import patch, MagicMock
from meta_report.stat_fetch import StatFetch

def _mock_bm_with_lifetime():
    bms = [{"name": "BG1", "token": "tok1"}]
    with patch("meta_report.stat_fetch.MetaAPIClient") as MockClient:
        client = MagicMock()
        MockClient.return_value = client
        client.get_active_accounts.return_value = [
            {"id": "act_1", "name": "Account1", "account_status": 1}
        ]
        client.get_campaign_metadata.return_value = {
            "camp_1": {
                "daily_budget": "0",
                "lifetime_budget": "5000000",  # $50 in cents
                "status": "ACTIVE",
            }
        }
        client.get_campaign_insights.return_value = [{
            "campaign_id": "camp_1",
            "campaign_name": "AR | Test | Camp",
            "spend": "10.00", "reach": "1000", "unique_clicks": "50",
            "actions": [], "action_values": [], "date_start": "2026-03-10",
        }]
        return StatFetch().run(bms)

def test_lifetime_campaign_has_correct_budget_type():
    result = _mock_bm_with_lifetime()
    assert result.rows[0].budget_type == "LIFETIME"

def test_lifetime_campaign_has_lifetime_budget():
    result = _mock_bm_with_lifetime()
    assert result.rows[0].campaign_lifetime_budget == 50.0
    assert result.rows[0].campaign_daily_budget == 0.0
```

```python
# tests/test_custom_stat_fetch.py (new)
from unittest.mock import patch, MagicMock
from meta_report.custom_stat_fetch import CustomStatFetch
from meta_report.models import CustomReportParams

def _base_client_mock(insights):
    client = MagicMock()
    client.get_active_accounts.return_value = [{"id": "act_1", "name": "A1"}]
    client.get_campaign_metadata.return_value = {
        "camp_1": {"daily_budget": "1000000", "lifetime_budget": "0", "status": "ACTIVE"}
    }
    client.get_adset_insights.return_value = insights
    client.get_campaign_insights.return_value = insights
    client.get_ad_insights.return_value = insights
    return client

def _insight(entity_id_key, entity_name_key, name, campaign_name="AR | Test | Camp"):
    return {
        entity_id_key: "ent_001",
        entity_name_key: name,
        "campaign_id": "camp_1",
        "campaign_name": campaign_name,
        "spend": "5.00", "reach": "500", "unique_clicks": "25",
        "actions": [{"action_type": "link_click", "value": "20"}],
        "action_values": [],
        "date_start": "2026-03-10",
    }

def test_adset_level_fetches_adsets():
    params = CustomReportParams(level="adset", period="today", geo="all")
    with patch("meta_report.custom_stat_fetch.MetaAPIClient") as MockClient:
        client = _base_client_mock([_insight("adset_id", "adset_name", "AR | Ad Group")])
        MockClient.return_value = client
        result = CustomStatFetch().run([{"name": "BG1", "token": "t"}], params)
    client.get_adset_insights.assert_called_once()
    assert len(result.rows) == 1
    assert result.rows[0].entity_name == "AR | Ad Group"
    assert result.rows[0].level == "adset"

def test_geo_filter_excludes_non_matching():
    params = CustomReportParams(level="campaign", period="today", geo="PE")
    ar_ins = _insight("campaign_id", "campaign_name", "AR | Camp", "AR | Camp")
    pe_ins = _insight("campaign_id", "campaign_name", "PE | Camp", "PE | Camp")
    ar_ins["campaign_id"] = "camp_ar"
    pe_ins["campaign_id"] = "camp_pe"
    with patch("meta_report.custom_stat_fetch.MetaAPIClient") as MockClient:
        client = MagicMock()
        MockClient.return_value = client
        client.get_active_accounts.return_value = [{"id": "act_1", "name": "A1"}]
        client.get_campaign_metadata.return_value = {
            "camp_ar": {"daily_budget": "1000000", "lifetime_budget": "0", "status": "ACTIVE"},
            "camp_pe": {"daily_budget": "1000000", "lifetime_budget": "0", "status": "ACTIVE"},
        }
        client.get_campaign_insights.return_value = [ar_ins, pe_ins]
        result = CustomStatFetch().run([{"name": "BG1", "token": "t"}], params)
    assert len(result.rows) == 1
    assert result.rows[0].campaign_name.startswith("PE")

def test_custom_date_range_uses_time_range_not_preset():
    params = CustomReportParams(level="campaign", period="custom",
                                custom_start="01-03-2026", custom_end="07-03-2026")
    ins = _insight("campaign_id", "campaign_name", "AR | Camp", "AR | Camp")
    ins["campaign_id"] = "camp_1"
    with patch("meta_report.custom_stat_fetch.MetaAPIClient") as MockClient:
        client = _base_client_mock([ins])
        MockClient.return_value = client
        CustomStatFetch().run([{"name": "BG1", "token": "t"}], params)
    # Verify time_range was passed, not date_preset
    call_kwargs = client.get_campaign_insights.call_args[1]
    assert "time_range" in call_kwargs
    assert "date_preset" not in call_kwargs
    assert call_kwargs["time_range"]["since"] == "2026-03-01"
    assert call_kwargs["time_range"]["until"] == "2026-03-07"

def test_zero_spend_rows_excluded():
    params = CustomReportParams(level="campaign", period="today", geo="all")
    zero_ins = _insight("campaign_id", "campaign_name", "AR | Camp", "AR | Camp")
    zero_ins["spend"] = "0"
    zero_ins["campaign_id"] = "camp_1"
    with patch("meta_report.custom_stat_fetch.MetaAPIClient") as MockClient:
        client = _base_client_mock([zero_ins])
        MockClient.return_value = client
        result = CustomStatFetch().run([{"name": "BG1", "token": "t"}], params)
    assert result.rows == []
```

- [ ] **Step 2: Run tests — expect FAIL**

```bash
pytest tests/test_stat_fetch.py::test_lifetime_campaign_has_correct_budget_type \
       tests/test_stat_fetch.py::test_lifetime_campaign_has_lifetime_budget \
       tests/test_custom_stat_fetch.py -v 2>&1 | head -40
```

- [ ] **Step 3: Fix StatFetch — add campaign_lifetime_budget to CampaignRow construction**

In `meta_report/stat_fetch.py`, in the `row = CampaignRow(...)` block, add:
```python
campaign_lifetime_budget=lifetime_budget / 100,  # after campaign_daily_budget
```
`lifetime_budget` is already computed on line 79: `lifetime_budget = float(meta.get("lifetime_budget") or 0)`

- [ ] **Step 4: Create `meta_report/custom_stat_fetch.py`**

```python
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
```

- [ ] **Step 5: Run tests — expect PASS**

```bash
pytest tests/test_stat_fetch.py tests/test_custom_stat_fetch.py -v
```

- [ ] **Step 6: Commit**

```bash
git add meta_report/stat_fetch.py meta_report/custom_stat_fetch.py \
        tests/test_stat_fetch.py tests/test_custom_stat_fetch.py
git commit -m "feat(v1.3): fix LIFETIME budget in StatFetch, add CustomStatFetch"
```

---

### Task 3: CustomDataTransform

**Files:**
- Create: `meta_report/custom_data_transform.py`
- Test: `tests/test_custom_data_transform.py`

NOTE: The regular `data_transform.py` already propagates `campaign_lifetime_budget` after Task 0. This task only covers the new `CustomDataTransform` class.

CTR formula matches existing: `link_clicks / reach * 100`. CPM: `spend / reach * 1000`.
`inst2reg` = `registrations / leads * 100` (matching existing data_transform.py line 34).

- [ ] **Step 1: Write failing tests**

```python
# tests/test_custom_data_transform.py (new)
from meta_report.custom_stat_fetch import CustomRow, CustomFetchResult
from meta_report.custom_data_transform import CustomDataTransform

def _row(campaign_name="AR | Test", entity_name="AR | Test", level="campaign", **kwargs):
    defaults = dict(
        bm_name="BG1", account_id="act_1", account_name="BG1 - A1",
        entity_id="ent_1", entity_name=entity_name, campaign_name=campaign_name,
        level=level, budget_type="DAILY",
        campaign_daily_budget=20.0, campaign_lifetime_budget=0.0,
        campaign_status="ACTIVE", date_start="2026-03-10",
        spend=10.0, reach=1000, unique_clicks=50, link_clicks=40,
        leads=8, registrations=4, purchases=2,
    )
    defaults.update(kwargs)
    return CustomRow(**defaults)

def test_groups_by_campaign_geo():
    fr = CustomFetchResult(rows=[
        _row("AR | Test"), _row("AR | Other"), _row("PE | Camp"),
    ])
    tr = CustomDataTransform().run(fr)
    assert "AR" in tr.geo_groups
    assert "PE" in tr.geo_groups
    assert len(tr.geo_groups["AR"].rows) == 2

def test_metric_row_has_correct_cpa():
    fr = CustomFetchResult(rows=[_row(spend=10.0, purchases=2)])
    tr = CustomDataTransform().run(fr)
    row = tr.geo_groups["AR"].rows[0]
    assert row.cpa == 5.0

def test_metric_row_has_all_required_fields():
    import dataclasses
    from meta_report.models import MetricRow
    fr = CustomFetchResult(rows=[_row()])
    tr = CustomDataTransform().run(fr)
    row = tr.geo_groups["AR"].rows[0]
    assert isinstance(row, MetricRow)
    # Verify key fields present
    assert row.bm_name == "BG1"
    assert row.campaign_lifetime_budget == 0.0

def test_sort_by_purchases_desc():
    fr = CustomFetchResult(rows=[
        _row(purchases=1, spend=5.0), _row(purchases=5, spend=25.0),
    ])
    tr = CustomDataTransform().run(fr)
    rows = tr.geo_groups["AR"].rows
    assert rows[0].purchases == 5

def test_totals_row_sums_spend():
    fr = CustomFetchResult(rows=[
        _row(spend=10.0, purchases=2), _row(spend=15.0, purchases=3),
    ])
    tr = CustomDataTransform().run(fr)
    assert tr.geo_groups["AR"].totals.spend == 25.0
```

- [ ] **Step 2: Run — expect FAIL**

```bash
pytest tests/test_custom_data_transform.py -v 2>&1 | head -20
```

- [ ] **Step 3: Create `meta_report/custom_data_transform.py`**

```python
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
```

- [ ] **Step 4: Run — expect PASS**

```bash
pytest tests/test_custom_data_transform.py -v
```

- [ ] **Step 5: Commit**

```bash
git add meta_report/custom_data_transform.py tests/test_custom_data_transform.py
git commit -m "feat(v1.3): add CustomDataTransform"
```

---

## Chunk 2: Writers

### Task 4: SheetsWriter — 3 fixes

**Files:**
- Modify: `meta_report/sheets_writer.py`
- Test: `tests/test_sheets_writer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_sheets_writer.py (add to existing — use _mr() helper from Key Schema Facts)
from meta_report.models import MetricRow
from meta_report.sheets_writer import _row_values

def _mr(**kwargs):
    defaults = dict(
        bm_name="BG1", account_id="act_1", account_name="BG1 - A1",
        campaign_id="camp_1", campaign_name="AR | Test | Camp",
        campaign_daily_budget=20.0, campaign_lifetime_budget=0.0,
        budget_type="DAILY", campaign_status="ACTIVE",
        date_start="2026-03-10", spend=10.0, reach=1000,
        unique_clicks=50, link_clicks=40, leads=8,
        registrations=4, purchases=2, geo="AR",
        cpa=5.0, reg2dep=50.0, cpr=2.5, inst2reg=50.0,
        cpi=1.25, click2inst=20.0, cpc=0.25, ctr=4.0, cpm=10.0,
    )
    defaults.update(kwargs)
    return MetricRow(**defaults)

def test_budget_display_lifetime_shows_lifetime_budget():
    row = _mr(budget_type="LIFETIME", campaign_lifetime_budget=50.0, campaign_daily_budget=0.0)
    values = _row_values(row)
    # Budget is col G = index 6 in 0-based layout (A=Кабинет,B-E=Кампания,F=ТипБюджета,G=Бюджет)
    budget_val = values[6]
    assert budget_val != "-"
    assert "50" in budget_val  # "50,00" contains "50"

def test_budget_display_daily_shows_daily_budget():
    row = _mr(budget_type="DAILY", campaign_daily_budget=20.0, campaign_lifetime_budget=0.0)
    values = _row_values(row)
    budget_val = values[6]
    assert "20" in budget_val

def test_budget_display_lifetime_zero_daily():
    """LIFETIME campaigns have daily_budget=0; should not show '-'."""
    row = _mr(budget_type="LIFETIME", campaign_lifetime_budget=100.0, campaign_daily_budget=0.0)
    values = _row_values(row)
    assert values[6] != "-"

def test_write_geo_sheet_clears_formatting_before_writing():
    """_clear_sheet_formatting must be called before _write_values."""
    from meta_report.sheets_writer import SheetsWriter
    from meta_report.models import GeoGroup
    from unittest.mock import MagicMock, patch

    writer = SheetsWriter.__new__(SheetsWriter)
    writer.sheets = MagicMock()
    writer.drive = MagicMock()
    writer.sheets.batchUpdate.return_value.execute.return_value = {}
    writer.sheets.values.return_value.update.return_value.execute.return_value = {}
    writer.sheets.values.return_value.clear.return_value.execute.return_value = {}

    call_order = []

    with patch.object(SheetsWriter, '_clear_sheet_formatting',
                      side_effect=lambda *a, **kw: call_order.append("clear")), \
         patch.object(SheetsWriter, '_write_values',
                      side_effect=lambda *a, **kw: call_order.append("write")), \
         patch.object(SheetsWriter, '_apply_formatting'), \
         patch.object(SheetsWriter, '_apply_conditional_formatting'), \
         patch.object(SheetsWriter, '_ensure_sheet', return_value=1):
        group = GeoGroup(rows=[_mr()], totals=_mr(account_name="ИТОГО"))
        writer._write_geo_sheet("ss_id", "AR", group, {"AR": 1}, {})

    assert "clear" in call_order, "_clear_sheet_formatting was not called"
    assert "write" in call_order, "_write_values was not called"
    assert call_order.index("clear") < call_order.index("write"), \
        "clear must happen before write"

def test_threshold_carryover_from_prev_file():
    from meta_report.sheets_writer import SheetsWriter
    from meta_report.models import TransformResult
    from unittest.mock import MagicMock, patch

    with patch.object(SheetsWriter, '_find_spreadsheet', return_value=None), \
         patch.object(SheetsWriter, '_create_spreadsheet', return_value="new_id"), \
         patch.object(SheetsWriter, '_get_sheet_ids', return_value={}), \
         patch.object(SheetsWriter, '_read_thresholds', return_value={}), \
         patch.object(SheetsWriter, '_find_prev_thresholds',
                      return_value={"AR": {"CPC": 0.45}}) as mock_prev, \
         patch.object(SheetsWriter, '_write_geo_sheet'), \
         patch.object(SheetsWriter, '_write_verification_sheet'), \
         patch.object(SheetsWriter, '_write_thresholds_sheet'):
        from meta_report.google_auth import get_credentials
        with patch('meta_report.sheets_writer.get_credentials'), \
             patch('meta_report.sheets_writer.build'):
            tr = TransformResult(geo_groups={}, verification=[], date="2026-03-11",
                                 skipped_geo=0, skipped_zero_spend=0)
            SheetsWriter().run(tr)
        mock_prev.assert_called_once()
```

- [ ] **Step 2: Run — expect FAIL**

```bash
pytest tests/test_sheets_writer.py -k "budget_display or clear_format or threshold_carry" -v 2>&1 | head -40
```

- [ ] **Step 3: Fix `_row_values` — budget display**

In `sheets_writer.py`, find `_row_values`. Replace the budget value in the returned list:
```python
# Before (somewhere in the list):
_fmt(r.campaign_daily_budget),  # col G

# After:
_fmt(r.campaign_lifetime_budget if r.budget_type == "LIFETIME" else r.campaign_daily_budget),
```

- [ ] **Step 4: Add `_clear_sheet_formatting` method to SheetsWriter**

```python
def _clear_sheet_formatting(
    self, spreadsheet_id: str, sheet_id: int, num_rows: int
) -> None:
    """Reset all cell formatting (colors, bold, etc.) before rewriting."""
    self.sheets.batchUpdate(
        spreadsheetId=spreadsheet_id,
        body={"requests": [{
            "repeatCell": {
                "range": {
                    "sheetId": sheet_id,
                    "startRowIndex": 0,
                    "endRowIndex": max(num_rows + 2, 10),
                    "startColumnIndex": 0,
                    "endColumnIndex": 23,
                },
                "cell": {"userEnteredFormat": {}},
                "fields": "userEnteredFormat",
            }
        }]},
    ).execute()
```

Call it inside `_write_geo_sheet` **before** `_write_values`, passing `len(group.rows)` as `num_rows`.

- [ ] **Step 5: Add `_find_prev_thresholds` method**

```python
def _find_prev_thresholds(self, exclude_id: str) -> dict:
    """Find most recent META_Report_* in folder (except current file) and read its thresholds."""
    q = f"name contains 'META_Report_' and '{PARENT_FOLDER_ID}' in parents and trashed=false"
    try:
        results = self.drive.files().list(
            q=q,
            fields="files(id,name,createdTime)",
            orderBy="createdTime desc",
            pageSize=10,
        ).execute()
    except Exception:
        return {}
    for f in results.get("files", []):
        if f["id"] == exclude_id:
            continue
        thresholds = self._read_thresholds(f["id"])
        if thresholds:
            return thresholds
    return {}
```

Update `run()` threshold logic:
```python
thresholds = self._read_thresholds(spreadsheet_id)
if not thresholds:
    thresholds = self._find_prev_thresholds(spreadsheet_id)
if not thresholds:
    thresholds = dict(DEFAULT_THRESHOLDS)
```

- [ ] **Step 6: Run tests — expect PASS**

```bash
pytest tests/test_sheets_writer.py -v
```

- [ ] **Step 7: Commit**

```bash
git add meta_report/sheets_writer.py tests/test_sheets_writer.py
git commit -m "fix(v1.3): threshold carry-over, LIFETIME budget display, clear formatting before overwrite"
```

---

### Task 5: CustomReportWriter

**Files:**
- Create: `meta_report/custom_report_writer.py`
- Test: `tests/test_custom_report_writer.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_custom_report_writer.py (new)
import pytest
from unittest.mock import MagicMock, patch
from meta_report.models import TransformResult

def _empty_tr(date="2026-03-10"):
    return TransformResult(geo_groups={}, verification=[], date=date,
                           skipped_geo=0, skipped_zero_spend=0)

def test_filename_format():
    from meta_report.custom_report_writer import _custom_filename
    assert _custom_filename("2026-03-10") == "Custom_Report_10-03-2026"

def test_filename_format_different_date():
    from meta_report.custom_report_writer import _custom_filename
    assert _custom_filename("2026-01-05") == "Custom_Report_05-01-2026"

def test_custom_report_does_not_write_thresholds_sheet():
    """CustomReportWriter must NOT call _write_thresholds_sheet."""
    from meta_report.custom_report_writer import CustomReportWriter
    from meta_report.sheets_writer import SheetsWriter

    writer = CustomReportWriter.__new__(CustomReportWriter)
    writer.sheets = MagicMock()
    writer.drive = MagicMock()
    writer.drive.files.return_value.list.return_value.execute.return_value = {"files": []}
    writer.drive.files.return_value.create.return_value.execute.return_value = {"id": "new_id"}
    writer.sheets.get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 0, "title": "Лист1"}}]
    }

    called = []
    with patch.object(writer, '_write_geo_sheet', lambda *a, **kw: None), \
         patch.object(writer, '_write_verification_sheet', lambda *a, **kw: None), \
         patch.object(writer, '_write_thresholds_sheet',
                      side_effect=lambda *a, **kw: called.append("пороги")):
        writer.run(_empty_tr())

    assert "пороги" not in called, "_write_thresholds_sheet should not be called for custom reports"

def test_custom_report_url_in_result():
    from meta_report.custom_report_writer import CustomReportWriter

    writer = CustomReportWriter.__new__(CustomReportWriter)
    writer.sheets = MagicMock()
    writer.drive = MagicMock()
    writer.drive.files.return_value.list.return_value.execute.return_value = {"files": []}
    writer.drive.files.return_value.create.return_value.execute.return_value = {"id": "cust_123"}
    writer.sheets.get.return_value.execute.return_value = {
        "sheets": [{"properties": {"sheetId": 0, "title": "Лист1"}}]
    }

    with patch.object(writer, '_write_geo_sheet', lambda *a, **kw: None), \
         patch.object(writer, '_write_verification_sheet', lambda *a, **kw: None):
        result = writer.run(_empty_tr())

    assert "cust_123" in result["spreadsheet_url"]
    assert result["filename"] == "Custom_Report_10-03-2026"
```

- [ ] **Step 2: Run — expect FAIL**

```bash
pytest tests/test_custom_report_writer.py -v 2>&1 | head -20
```

- [ ] **Step 3: Create `meta_report/custom_report_writer.py`**

```python
"""Write Custom Reports to Google Sheets (no Пороги sheet, no conditional formatting)."""
from __future__ import annotations
from .sheets_writer import SheetsWriter, PARENT_FOLDER_ID


def _custom_filename(date_str: str) -> str:
    """Convert "2026-03-10" → "Custom_Report_10-03-2026"."""
    if not date_str:
        from datetime import datetime
        date_str = datetime.utcnow().strftime("%Y-%m-%d")
    yyyy, mm, dd = date_str.split("-")
    return f"Custom_Report_{dd}-{mm}-{yyyy}"


class CustomReportWriter(SheetsWriter):
    """SheetsWriter variant for Custom Reports: no threshold sheet, no conditional formatting."""

    def run(self, data) -> dict:
        name = _custom_filename(data.date)
        spreadsheet_id, existed = self._get_or_create_spreadsheet(name)
        sheet_ids = self._get_sheet_ids(spreadsheet_id)

        # Empty thresholds = _apply_conditional_formatting is a no-op
        for geo, group in data.geo_groups.items():
            self._write_geo_sheet(spreadsheet_id, geo, group, sheet_ids, thresholds={})

        self._write_verification_sheet(spreadsheet_id, data.verification, sheet_ids)
        # Intentionally no _write_thresholds_sheet

        url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"
        return {
            "spreadsheet_id": spreadsheet_id,
            "spreadsheet_url": url,
            "filename": name,
            "existed": existed,
            "sheets_written": list(data.geo_groups.keys()) + ["Верификация"],
        }
```

- [ ] **Step 4: Run — expect PASS**

```bash
pytest tests/test_custom_report_writer.py -v
```

- [ ] **Step 5: Commit**

```bash
git add meta_report/custom_report_writer.py tests/test_custom_report_writer.py
git commit -m "feat(v1.3): add CustomReportWriter"
```

---

## Chunk 3: Bot

### Task 6: BotState

**Files:**
- Create: `meta_report/bot_state.py`
- Test: `tests/test_bot_state.py`

- [ ] **Step 1: Write failing tests**

```python
# tests/test_bot_state.py (new)
import os, tempfile, importlib
from unittest.mock import patch

def test_load_returns_defaults_when_no_file():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "state.json")
        with patch("meta_report.bot_state.STATE_FILE", state_file):
            import meta_report.bot_state as bs
            importlib.reload(bs)
            params = bs.load_params()
    assert params.level == "ad"
    assert params.period == "last_7d"
    assert params.geo == "all"

def test_save_and_load_roundtrip():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "state.json")
        with patch("meta_report.bot_state.STATE_FILE", state_file):
            import meta_report.bot_state as bs
            importlib.reload(bs)
            from meta_report.models import CustomReportParams
            p = CustomReportParams(level="campaign", period="yesterday", geo="AR,PE")
            bs.save_params(p)
            loaded = bs.load_params()
    assert loaded.level == "campaign"
    assert loaded.period == "yesterday"
    assert loaded.geo == "AR,PE"

def test_save_is_atomic():
    with tempfile.TemporaryDirectory() as tmpdir:
        state_file = os.path.join(tmpdir, "state.json")
        with patch("meta_report.bot_state.STATE_FILE", state_file):
            import meta_report.bot_state as bs
            importlib.reload(bs)
            from meta_report.models import CustomReportParams
            bs.save_params(CustomReportParams())
            assert os.path.exists(state_file)
            assert not os.path.exists(state_file + ".tmp")

def test_validate_geo_codes():
    from meta_report.bot_state import validate_geo
    assert validate_geo("all") == (True, "all")
    assert validate_geo("AR") == (True, "AR")
    ok, val = validate_geo("AR, PE, CL")
    assert ok
    assert val == "AR,PE,CL"
    assert validate_geo("")[0] is False
    assert validate_geo("ARGEN")[0] is False
    assert validate_geo("ar")[0] is False    # must be uppercase

def test_validate_custom_dates():
    from meta_report.bot_state import validate_custom_dates
    ok, start, end = validate_custom_dates("01-03-2026 07-03-2026")
    assert ok and start == "01-03-2026" and end == "07-03-2026"
    assert validate_custom_dates("07-03-2026 01-03-2026")[0] is False   # end before start
    assert validate_custom_dates("01-03-2026 01-03-2026")[0] is False   # equal = invalid
    assert validate_custom_dates("2026-03-01 2026-03-07")[0] is False   # wrong format
    assert validate_custom_dates("garbage")[0] is False
```

- [ ] **Step 2: Run — expect FAIL**

```bash
pytest tests/test_bot_state.py -v 2>&1 | head -20
```

- [ ] **Step 3: Create `meta_report/bot_state.py`**

```python
"""Persistent storage for Custom Report parameters."""
from __future__ import annotations
import dataclasses, json, os, re
from datetime import datetime
from .models import CustomReportParams

STATE_FILE = os.path.join(os.path.dirname(__file__), "..", "custom_report_params.json")
_GEO_CODE_RE = re.compile(r"^[A-Z]{2}$")


def load_params() -> CustomReportParams:
    try:
        with open(STATE_FILE) as f:
            data = json.load(f)
        valid_fields = {f.name for f in dataclasses.fields(CustomReportParams)}
        return CustomReportParams(**{k: v for k, v in data.items() if k in valid_fields})
    except Exception:
        return CustomReportParams()


def save_params(params: CustomReportParams) -> None:
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(dataclasses.asdict(params), f)
    os.replace(tmp, STATE_FILE)


def validate_geo(raw: str) -> tuple[bool, str]:
    """Return (ok, normalized_value|error_msg). 'all' is always valid."""
    stripped = raw.strip()
    if stripped.lower() == "all":
        return True, "all"
    codes = [c.strip() for c in stripped.split(",") if c.strip()]
    if not codes:
        return False, "Введите коды GEO или 'all'"
    for code in codes:
        if not _GEO_CODE_RE.match(code):
            return False, f"Неверный код: {code!r} (нужно 2 заглавные буквы, например AR)"
    return True, ",".join(codes)


def validate_custom_dates(raw: str) -> tuple[bool, str, str]:
    """Parse 'DD-MM-YYYY DD-MM-YYYY'. Returns (ok, start_str, end_str|error_msg)."""
    parts = raw.strip().split()
    if len(parts) != 2:
        return False, "", "Нужно два значения: ДД-ММ-ГГГГ ДД-ММ-ГГГГ"
    fmt = "%d-%m-%Y"
    try:
        start = datetime.strptime(parts[0], fmt)
        end = datetime.strptime(parts[1], fmt)
    except ValueError:
        return False, "", "Неверный формат. Используй ДД-ММ-ГГГГ ДД-ММ-ГГГГ"
    if end <= start:
        return False, "", "Конечная дата должна быть строго позже начальной (минимум 1 день)"
    return True, parts[0], parts[1]
```

- [ ] **Step 4: Run — expect PASS**

```bash
pytest tests/test_bot_state.py -v
```

- [ ] **Step 5: Commit**

```bash
git add meta_report/bot_state.py tests/test_bot_state.py
git commit -m "feat(v1.3): add BotState — CustomReportParams persistence and input validation"
```

---

### Task 7: Bot — Full Inline Keyboard Rewrite

**Files:**
- Modify: `meta_report/bot.py` (full rewrite)
- Test: `tests/test_bot.py`

- [ ] **Step 1: Write key failing tests**

```python
# tests/test_bot.py (rewrite)
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from telegram import Update, Message, Chat, User, CallbackQuery
from telegram.ext import CallbackQueryHandler

def _make_cb_update(callback_data: str):
    user = User(id=1701192318, first_name="Дimas", is_bot=False, username="subid_3")
    chat = Chat(id=1701192318, type="private")
    msg = MagicMock(spec=Message)
    msg.chat = chat
    cq = MagicMock(spec=CallbackQuery)
    cq.data = callback_data
    cq.answer = AsyncMock()
    cq.edit_message_text = AsyncMock()
    cq.message = msg
    upd = MagicMock(spec=Update)
    upd.effective_user = user
    upd.callback_query = cq
    upd.message = None
    return upd

def _build():
    with patch("meta_report.bot.MonitoringWorker"), \
         patch("meta_report.bot.TelegramNotifier"), \
         patch("meta_report.bot.load_params", return_value=MagicMock(display=lambda: "params")):
        from meta_report.bot import build_app
        return build_app("fake_token", "1701192318")

def test_app_has_start_command_handler():
    from telegram.ext import CommandHandler
    app = _build()
    handlers = app.handlers.get(0, [])
    cmd_handlers = [h for h in handlers if isinstance(h, CommandHandler)]
    assert any("start" in getattr(h, 'commands', set()) for h in cmd_handlers)

def test_all_main_menu_callbacks_registered():
    """All expected callback_data values must have handlers."""
    from meta_report.bot import (CB_MAIN, CB_CAMPAIGN_REPORT, CB_CUSTOM_REPORT,
                                  CB_STATUS, CB_MAKE_REPORT_NOW, CB_RECURRING,
                                  CB_CUSTOM_MAKE, CB_CUSTOM_LEVEL, CB_CUSTOM_PERIOD, CB_CUSTOM_GEO)
    app = _build()
    cb_handlers = [h for h in app.handlers.get(0, [])
                   if isinstance(h, CallbackQueryHandler)]
    # Check at least 8 callback handlers registered
    assert len(cb_handlers) >= 8

@pytest.mark.asyncio
async def test_cb_main_edits_message():
    from meta_report.bot import CB_MAIN
    app = _build()
    upd = _make_cb_update(CB_MAIN)
    ctx = MagicMock()
    ctx.user_data = {}
    # Find and call the CB_MAIN handler
    from telegram.ext import CallbackQueryHandler
    for h in app.handlers.get(0, []):
        if isinstance(h, CallbackQueryHandler) and h.pattern:
            import re
            if re.match(h.pattern.pattern, CB_MAIN):
                await h.callback(upd, ctx)
                upd.callback_query.edit_message_text.assert_called_once()
                break

def test_validate_geo_rejects_lowercase():
    from meta_report.bot_state import validate_geo
    ok, _ = validate_geo("ar")
    assert not ok

def test_validate_geo_accepts_multiple():
    from meta_report.bot_state import validate_geo
    ok, val = validate_geo("AR, PE, CL")
    assert ok
    assert val == "AR,PE,CL"

def test_validate_dates_rejects_equal():
    from meta_report.bot_state import validate_custom_dates
    ok, _, _ = validate_custom_dates("01-03-2026 01-03-2026")
    assert not ok

def test_validate_dates_accepts_valid_range():
    from meta_report.bot_state import validate_custom_dates
    ok, start, end = validate_custom_dates("01-03-2026 07-03-2026")
    assert ok
    assert start == "01-03-2026"
    assert end == "07-03-2026"
```

- [ ] **Step 2: Run — expect FAIL**

```bash
pytest tests/test_bot.py -v 2>&1 | head -30
```

- [ ] **Step 3: Rewrite `meta_report/bot.py`**

Full rewrite. Key structure (implement fully — no stubs):

```python
"""Telegram bot with inline keyboard menu for META Report v1.3."""
from __future__ import annotations
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler,
    ContextTypes, MessageHandler, filters,
)
from .monitoring import MonitoringWorker
from .telegram import TelegramNotifier
from .bot_state import load_params, save_params, validate_geo, validate_custom_dates
from .models import CustomReportParams

logger = logging.getLogger(__name__)

# Callback data constants
CB_MAIN            = "main"
CB_CAMPAIGN_REPORT = "cr"
CB_CUSTOM_REPORT   = "custom"
CB_STATUS          = "status"
CB_MAKE_REPORT_NOW = "cr:now"
CB_RECURRING       = "cr:recurring"
CB_RECURRING_START = "cr:start"
CB_RECURRING_STOP  = "cr:stop"
CB_STOP            = "stop"
CB_CUSTOM_MAKE     = "custom:make"
CB_CUSTOM_LEVEL    = "custom:level"
CB_CUSTOM_PERIOD   = "custom:period"
CB_CUSTOM_GEO      = "custom:geo"
CB_LEVEL_PFX       = "lv:"
CB_PERIOD_PFX      = "pd:"
_WAITING           = "waiting_for"   # context user_data key


def _kb_main() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📊 Campaign Report", callback_data=CB_CAMPAIGN_REPORT),
         InlineKeyboardButton("📈 Custom Report",   callback_data=CB_CUSTOM_REPORT)],
        [InlineKeyboardButton("ℹ️ Status",           callback_data=CB_STATUS)],
    ])

def _kb_campaign() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Make Report",  callback_data=CB_MAKE_REPORT_NOW),
         InlineKeyboardButton("🔄 Recurring",    callback_data=CB_RECURRING)],
        [InlineKeyboardButton("◀️ Back",         callback_data=CB_MAIN)],
    ])

def _kb_recurring() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Start", callback_data=CB_RECURRING_START),
         InlineKeyboardButton("⏹️ Stop",  callback_data=CB_RECURRING_STOP)],
        [InlineKeyboardButton("◀️ Back",  callback_data=CB_CAMPAIGN_REPORT)],
    ])

def _kb_status(is_running: bool) -> InlineKeyboardMarkup:
    rows = []
    if is_running:
        rows.append([InlineKeyboardButton("⏹️ Stop Monitoring", callback_data=CB_STOP)])
    rows.append([InlineKeyboardButton("◀️ Back", callback_data=CB_MAIN)])
    return InlineKeyboardMarkup(rows)

def _kb_custom(params: CustomReportParams) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🚀 MAKE REPORT", callback_data=CB_CUSTOM_MAKE)],
        [InlineKeyboardButton("📊 Level",  callback_data=CB_CUSTOM_LEVEL),
         InlineKeyboardButton("📅 Period", callback_data=CB_CUSTOM_PERIOD),
         InlineKeyboardButton("🌍 GEO",    callback_data=CB_CUSTOM_GEO)],
        [InlineKeyboardButton("◀️ Back",   callback_data=CB_MAIN)],
    ])

def _kb_level() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏢 Campaign", callback_data=f"{CB_LEVEL_PFX}campaign"),
         InlineKeyboardButton("📦 Adset",    callback_data=f"{CB_LEVEL_PFX}adset"),
         InlineKeyboardButton("🎯 Ad",       callback_data=f"{CB_LEVEL_PFX}ad")],
        [InlineKeyboardButton("◀️ Back",     callback_data=CB_CUSTOM_REPORT)],
    ])

def _kb_period() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📅 Today",        callback_data=f"{CB_PERIOD_PFX}today"),
         InlineKeyboardButton("📅 Yesterday",    callback_data=f"{CB_PERIOD_PFX}yesterday")],
        [InlineKeyboardButton("📅 Last 7 days",  callback_data=f"{CB_PERIOD_PFX}last_7d"),
         InlineKeyboardButton("📅 Last 30 days", callback_data=f"{CB_PERIOD_PFX}last_30d")],
        [InlineKeyboardButton("📅 This month",   callback_data=f"{CB_PERIOD_PFX}this_month"),
         InlineKeyboardButton("📅 Maximum",      callback_data=f"{CB_PERIOD_PFX}maximum")],
        [InlineKeyboardButton("📅 Custom",       callback_data=f"{CB_PERIOD_PFX}custom")],
        [InlineKeyboardButton("◀️ Back",         callback_data=CB_CUSTOM_REPORT)],
    ])


def build_app(token: str, chat_id: str) -> Application:
    notifier = TelegramNotifier(token=token, chat_id=chat_id)
    worker = MonitoringWorker(
        pipeline_fn=_make_pipeline_fn(),
        notify_fn=notifier.send,
    )
    _p: list[CustomReportParams] = [load_params()]

    def params() -> CustomReportParams:
        return _p[0]

    def set_params(p: CustomReportParams) -> None:
        _p[0] = p
        save_params(p)

    async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = None
        await update.message.reply_text("META Report", reply_markup=_kb_main())

    async def cb_main(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = None
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("META Report", reply_markup=_kb_main())

    async def cb_campaign(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = None
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "📊 Campaign Report", reply_markup=_kb_campaign()
        )

    async def cb_make_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer("Запускаю…")
        await update.callback_query.edit_message_text("⏳ Выгрузка запущена…")
        try:
            result = _make_pipeline_fn()()
            await notifier.send_transform_result(result)
            await update.callback_query.edit_message_text(
                "✅ Готово", reply_markup=_kb_campaign()
            )
        except Exception as e:
            logger.exception("Pipeline error")
            await update.callback_query.edit_message_text(
                f"❌ Ошибка: {e}", reply_markup=_kb_campaign()
            )

    async def cb_recurring(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        status = "активен" if worker.is_running else "остановлен"
        await update.callback_query.edit_message_text(
            f"🔄 Recurring Report\nМониторинг: {status}", reply_markup=_kb_recurring()
        )

    async def cb_recurring_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        if not worker.is_running:
            worker.start(worker.period_minutes)
        await update.callback_query.edit_message_text(
            f"✅ Запущен (каждые {worker.period_minutes} мин)", reply_markup=_kb_recurring()
        )

    async def cb_recurring_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        if worker.is_running:
            worker.stop()
        await update.callback_query.edit_message_text(
            "🛑 Мониторинг остановлен", reply_markup=_kb_recurring()
        )

    async def cb_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        if worker.is_running:
            nxt = worker.next_run_at
            ns = nxt.strftime("%H:%M:%S") if nxt else "—"
            text = f"✅ Мониторинг активен\nПериод: {worker.period_minutes} мин\nСледующий: {ns}"
        else:
            text = f"⛔ Мониторинг остановлен\nПериод: {worker.period_minutes} мин"
        await update.callback_query.edit_message_text(
            text, reply_markup=_kb_status(worker.is_running)
        )

    async def cb_stop(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer()
        if worker.is_running:
            worker.stop()
        await update.callback_query.edit_message_text("🛑 Остановлен", reply_markup=_kb_main())

    async def cb_custom_report(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = None
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            params().display(), parse_mode="Markdown", reply_markup=_kb_custom(params())
        )

    async def cb_custom_level(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = None
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "Выберите уровень:", reply_markup=_kb_level()
        )

    async def cb_set_level(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        level = update.callback_query.data[len(CB_LEVEL_PFX):]
        p = params(); p.level = level; set_params(p)
        await update.callback_query.answer(f"Level: {level}")
        await update.callback_query.edit_message_text(
            p.display(), parse_mode="Markdown", reply_markup=_kb_custom(p)
        )

    async def cb_custom_period(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = None
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "Выберите период:", reply_markup=_kb_period()
        )

    async def cb_set_period(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        period = update.callback_query.data[len(CB_PERIOD_PFX):]
        if period == "custom":
            ctx.user_data[_WAITING] = "custom_date"
            await update.callback_query.answer()
            await update.callback_query.edit_message_text(
                "Введите диапазон: ДД-ММ-ГГГГ ДД-ММ-ГГГГ\nПример: 01-03-2026 07-03-2026"
            )
        else:
            p = params(); p.period = period; p.custom_start = ""; p.custom_end = ""
            set_params(p)
            await update.callback_query.answer(f"Period: {period}")
            await update.callback_query.edit_message_text(
                p.display(), parse_mode="Markdown", reply_markup=_kb_custom(p)
            )

    async def cb_custom_geo(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        ctx.user_data[_WAITING] = "geo"
        await update.callback_query.answer()
        await update.callback_query.edit_message_text(
            "Введите GEO коды через запятую (AR, PE, CL) или 'all':"
        )

    async def cb_custom_make(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        await update.callback_query.answer("Запускаю Custom Report…")
        await update.callback_query.edit_message_text("⏳ Custom Report запущен…")
        try:
            p = params()
            from .config import load_bm_tokens
            from .custom_stat_fetch import CustomStatFetch
            from .custom_data_transform import CustomDataTransform
            from .custom_report_writer import CustomReportWriter
            bms = load_bm_tokens()
            fetch = CustomStatFetch().run(bms, p)
            transform = CustomDataTransform().run(fetch)
            result = CustomReportWriter().run(transform)
            await notifier.send(f"✅ Custom Report готов\n{result['spreadsheet_url']}")
            await update.callback_query.edit_message_text(
                params().display(), parse_mode="Markdown", reply_markup=_kb_custom(params())
            )
        except Exception as e:
            logger.exception("Custom report error")
            await update.callback_query.edit_message_text(
                f"❌ Ошибка: {e}", reply_markup=_kb_custom(params())
            )

    async def handle_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
        waiting = ctx.user_data.get(_WAITING)
        if not waiting:
            return
        text = update.message.text.strip()
        if waiting == "geo":
            ok, val = validate_geo(text)
            if not ok:
                await update.message.reply_text(f"❌ {val}\nПопробуй снова:")
                return
            p = params(); p.geo = val; set_params(p)
            ctx.user_data[_WAITING] = None
            await update.message.reply_text(
                p.display(), parse_mode="Markdown", reply_markup=_kb_custom(p)
            )
        elif waiting == "custom_date":
            ok, start, end = validate_custom_dates(text)
            if not ok:
                await update.message.reply_text(f"❌ {end}\nПример: 01-03-2026 07-03-2026")
                return
            p = params(); p.period = "custom"; p.custom_start = start; p.custom_end = end
            set_params(p)
            ctx.user_data[_WAITING] = None
            await update.message.reply_text(
                p.display(), parse_mode="Markdown", reply_markup=_kb_custom(p)
            )

    app = Application.builder().token(token).build()
    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CallbackQueryHandler(cb_main,            pattern=f"^{CB_MAIN}$"))
    app.add_handler(CallbackQueryHandler(cb_campaign,        pattern=f"^{CB_CAMPAIGN_REPORT}$"))
    app.add_handler(CallbackQueryHandler(cb_make_report,     pattern=f"^{CB_MAKE_REPORT_NOW}$"))
    app.add_handler(CallbackQueryHandler(cb_recurring,       pattern=f"^{CB_RECURRING}$"))
    app.add_handler(CallbackQueryHandler(cb_recurring_start, pattern=f"^{CB_RECURRING_START}$"))
    app.add_handler(CallbackQueryHandler(cb_recurring_stop,  pattern=f"^{CB_RECURRING_STOP}$"))
    app.add_handler(CallbackQueryHandler(cb_status,          pattern=f"^{CB_STATUS}$"))
    app.add_handler(CallbackQueryHandler(cb_stop,            pattern=f"^{CB_STOP}$"))
    app.add_handler(CallbackQueryHandler(cb_custom_report,   pattern=f"^{CB_CUSTOM_REPORT}$"))
    app.add_handler(CallbackQueryHandler(cb_custom_level,    pattern=f"^{CB_CUSTOM_LEVEL}$"))
    app.add_handler(CallbackQueryHandler(cb_set_level,       pattern=f"^{CB_LEVEL_PFX}"))
    app.add_handler(CallbackQueryHandler(cb_custom_period,   pattern=f"^{CB_CUSTOM_PERIOD}$"))
    app.add_handler(CallbackQueryHandler(cb_set_period,      pattern=f"^{CB_PERIOD_PFX}"))
    app.add_handler(CallbackQueryHandler(cb_custom_geo,      pattern=f"^{CB_CUSTOM_GEO}$"))
    app.add_handler(CallbackQueryHandler(cb_custom_make,     pattern=f"^{CB_CUSTOM_MAKE}$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    return app


def _make_pipeline_fn():
    from .config import load_bm_tokens
    from .stat_fetch import StatFetch
    from .data_transform import DataTransform
    from .sheets_writer import SheetsWriter

    def pipeline():
        bms = load_bm_tokens()
        fetch = StatFetch().run(bms)
        transform = DataTransform().run(fetch)
        SheetsWriter().run(transform)
        return transform
    return pipeline
```

- [ ] **Step 4: Run tests — expect PASS**

```bash
pytest tests/test_bot.py tests/test_bot_state.py -v
```

- [ ] **Step 5: Commit**

```bash
git add meta_report/bot.py meta_report/bot_state.py tests/test_bot.py
git commit -m "feat(v1.3): full bot rewrite with inline keyboard menu and Custom Report"
```

---

### Task 8: Integration + Full Test Suite

- [ ] **Step 1: Run full pytest suite**

```bash
cd META_Report_v1.1 && source .venv/bin/activate && pytest tests/ -v 2>&1 | tail -30
```
Expected: all tests PASS, 0 failed

- [ ] **Step 2: Kill old bot and start fresh**

```bash
pkill -f "run_bot.py" || true
sleep 2
source .venv/bin/activate && nohup python run_bot.py > /tmp/meta_bot_v13.log 2>&1 &
sleep 3 && tail -15 /tmp/meta_bot_v13.log
```
Expected: "Application started" in logs, no errors

- [ ] **Step 3: Smoke test pipeline (run.py still works)**

```bash
source .venv/bin/activate && python run.py 2>&1
```
Expected: `✅ Done: https://docs.google.com/...`

- [ ] **Step 4: Final commit**

```bash
git add -A
git commit -m "feat: META Report v1.3 complete"
```

---

## Agent Roles Summary

| Agent | Tasks | Can start after |
|-------|-------|-----------------|
| **A – Data Layer** | 1, 2, 3 | Task 0 committed |
| **B – Writers** | 4, 5 | Task 0 committed |
| **C – Bot** | 6, 7 | Task 0 committed |
| **Integration** | 8 | A + B + C complete |

Wave 1: **Task 0** (main agent — ~10 min)
Wave 2: **Tasks 1+2+3** (Agent A), **Tasks 4+5** (Agent B), **Tasks 6+7** (Agent C) — parallel
Wave 3: **Task 8** (integration, main agent)
