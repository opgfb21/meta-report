# META Report v1.3 — Design Spec

**Date:** 2026-03-10
**Status:** Approved by Дimas
**Base:** META_Report_v1.1/ → upgrading to v1.3

---

## 1. Fixes

### 1.1 Threshold carry-over
**Problem:** When a new daily report file is created, `_read_thresholds()` finds no "Пороги" sheet (empty new file) and falls back to hardcoded `DEFAULT_THRESHOLDS`. Changes made by the user in the previous day's file are lost.

**Fix:** In `SheetsWriter.run()`, when the current file has no thresholds, search the Campaign_Reports Drive folder for the most recent `META_Report_*` file (by `createdTime` desc, excluding the current file). Read its "Пороги" sheet and use those thresholds.

### 1.2 Budget column shows correct value
**Problem:** `_row_values()` always shows `campaign_daily_budget`. For LIFETIME campaigns, `daily_budget` is 0 in Meta API, so the budget column shows "-".

**Fix:**
- Store `lifetime_budget` in `CampaignRow` and `MetricRow` (already present in v1.2 as metadata but not used for display).
- In `_row_values()`: if `budget_type == "LIFETIME"`, show `campaign_lifetime_budget`; else show `campaign_daily_budget`.
- For Custom Report at AD level: budget column always shows "-".

### 1.3 Clear cell formatting before overwrite
**Problem:** When a report is overwritten (same day, re-run), stale conditional formatting and background colors from the previous run remain in cells that no longer have data or have changed values.

**Fix:** Before writing each GEO sheet, send a `repeatCell` batchUpdate request that resets all cell formatting (backgroundColor, textFormat, etc.) across the full used range. This runs before `_write_values()` and before `_apply_conditional_formatting()`.

---

## 2. Bot Menu (Inline Keyboards)

### 2.1 Main menu
Shown on `/start` and via "back" buttons:

```
┌─────────────────────────────────────────┐
│ 📊 Campaign Report  │ 📈 Custom Report  │
│              ℹ️ Status                  │
└─────────────────────────────────────────┘
```

### 2.2 Campaign Report submenu
```
┌───────────────────────────────────────────┐
│ ▶️ Make Report (now)  │ 🔄 Recurring       │
│              ◀️ Back                       │
└───────────────────────────────────────────┘
```

Recurring → Start/Stop submenu:
```
┌───────────────────────────────────────────┐
│       ▶️ Start         │    ⏹️ Stop        │
│              ◀️ Back                       │
└───────────────────────────────────────────┘
```

### 2.3 Status
Message with current monitoring state. If active → includes ⏹️ Stop button. If not → shows only ◀️ Back.

### 2.4 Custom Report
**Message text** (edited in place on param change):
```
📈 Custom Report

Level: 🎯 AD
Period: 📅 Last 7 days
GEO: 🌍 all
```

**Buttons:**
```
┌───────────────────────────────────────────┐
│            🚀 MAKE REPORT                 │
│ 📊 Level  │  📅 Period  │  🌍 GEO         │
└───────────────────────────────────────────┘
```

**Level submenu:**
```
[🏢 Campaign] [📦 Adset] [🎯 Ad]
[◀️ Back]
```

**Period submenu:**
```
[📅 Today]       [📅 Yesterday]
[📅 Last 7 days] [📅 Last 30 days]
[📅 This month]  [📅 Maximum]
[📅 Custom]
[◀️ Back]
```

Custom period → bot sends: "Введите диапазон в формате ДД-ММ-ГГГГ ДД-ММ-ГГГГ"
Validation: format match + end > start (minimum 1 day apart).

**GEO input:**
Bot sends: "Введите GEO через запятую (AR, PE, CL) или 'all'"
Validation: each code is 2 uppercase letters; 'all' is special value.
If user presses another button while GEO/date input is pending → cancel pending, process button.

**Params persistence:** `custom_report_params.json` in project root. Loaded on bot start.

---

## 3. Custom Report Pipeline

### 3.1 API levels
- **campaign:** existing `get_campaign_insights()` — no change
- **adset:** new `get_adset_insights()` — `level=adset`, same fields + `adset_id,adset_name`
- **ad:** new `get_ad_insights()` — `level=ad`, same fields + `ad_id,ad_name,adset_name`

### 3.2 Date presets
Add `date_preset` param to all insight calls. Supported:
- `today`, `yesterday`, `last_7d`, `last_30d`, `this_month`, `maximum`
- Custom: use `time_range={"since":"YYYY-MM-DD","until":"YYYY-MM-DD"}`

### 3.3 GEO filter
Applied post-fetch: keep only campaigns/adsets/ads where the parent campaign name matches `^[A-Z]{2}` and the first 2 chars are in the GEO list (if not "all").

### 3.4 Output
- Google Sheets file: `Custom_Report_DD-MM-YYYY` in `Campaign_Reports` folder (overwrite if exists)
- Same GEO sheet structure as Campaign Report (no "Пороги" sheet, no conditional formatting)
- Columns B-E: campaign name for campaign level, adset name for adset level, ad name for ad level
- Budget: DAILY→daily_budget, LIFETIME→lifetime_budget for campaign/adset; "-" for ad level
- Telegram summary after completion (same format: `GEO | $spend | purchases | $CPA | ...`)

---

## 4. File Changes

| File | Change |
|------|--------|
| `meta_report/models.py` | Add `campaign_lifetime_budget: float` to CampaignRow/MetricRow; add `CustomReportParams` dataclass |
| `meta_report/meta_api.py` | Add `get_adset_insights()`, `get_ad_insights()`; add `date_preset`/`time_range` params to all insight methods |
| `meta_report/stat_fetch.py` | Fix LIFETIME budget; add `CustomStatFetch` class supporting level + date params |
| `meta_report/data_transform.py` | Fix budget display; handle adset/ad level name columns |
| `meta_report/sheets_writer.py` | Fix 3 issues: threshold carry-over, budget display, clear formatting |
| `meta_report/custom_report_writer.py` | New: writes Custom_Report_* files |
| `meta_report/bot_state.py` | New: CustomReportParams persistence (JSON file) |
| `meta_report/bot.py` | Full rewrite: inline keyboard menu, Custom Report flow, ConversationHandler for text inputs |

---

## 5. Agent Breakdown

| Agent | Files | Scope |
|-------|-------|-------|
| **A – Data Layer** | `meta_api.py`, `stat_fetch.py`, `data_transform.py`, `models.py` | API levels, date presets, GEO filter, lifetime budget fix |
| **B – Writers** | `sheets_writer.py`, `custom_report_writer.py` | 3 fixes + custom report output |
| **C – Bot** | `bot.py`, `bot_state.py` | Full inline keyboard menu + Custom Report UI |

Agents A and B can run in parallel. Agent C depends on A (needs CustomReportParams model) but can run alongside B.

---

## 6. Testing

Each agent writes/updates tests in `tests/`:
- `test_meta_api.py`: mock requests, verify adset/ad endpoints, date_preset params
- `test_stat_fetch.py`: LIFETIME budget, level routing, GEO filter
- `test_data_transform.py`: adset/ad name columns, budget display logic
- `test_sheets_writer.py`: threshold carry-over mock, budget column values, clear formatting call
- `test_custom_report_writer.py`: new, covers Custom_Report file creation
- `test_bot_state.py`: new, covers JSON persistence, default values
- `test_bot.py`: update with new callback handlers, text input state machine
