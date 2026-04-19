from __future__ import annotations
import pytest
from meta_report.models import CampaignRow, FetchResult, VerificationRow
from meta_report.data_transform import DataTransform, _safe_div, _calc_metrics, _make_totals


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_row(
    campaign_name: str = "AR_test campaign",
    spend: float = 100.0,
    purchases: int = 10,
    registrations: int = 20,
    leads: int = 40,
    link_clicks: int = 200,
    reach: int = 5000,
    unique_clicks: int = 180,
    bm_name: str = "BG5",
    account_id: str = "act_123",
    account_name: str = "A123",
    campaign_id: str = "cmp_001",
    campaign_daily_budget: float = 50.0,
    campaign_lifetime_budget: float = 0.0,
    budget_type: str = "DAILY",
    campaign_status: str = "ACTIVE",
    date_start: str = "2026-03-07",
) -> CampaignRow:
    return CampaignRow(
        bm_name=bm_name,
        account_id=account_id,
        account_name=account_name,
        campaign_id=campaign_id,
        campaign_name=campaign_name,
        campaign_daily_budget=campaign_daily_budget,
        campaign_lifetime_budget=campaign_lifetime_budget,
        budget_type=budget_type,
        campaign_status=campaign_status,
        date_start=date_start,
        spend=spend,
        reach=reach,
        unique_clicks=unique_clicks,
        link_clicks=link_clicks,
        leads=leads,
        registrations=registrations,
        purchases=purchases,
    )


def _make_fetch(rows: list[CampaignRow], date: str = "2026-03-07") -> FetchResult:
    return FetchResult(date=date, rows=rows, verification=[], errors=[])


def _transform(rows: list[CampaignRow], **kwargs) -> "TransformResult":
    return DataTransform().run(_make_fetch(rows), **kwargs)


# ---------------------------------------------------------------------------
# _safe_div unit tests
# ---------------------------------------------------------------------------

class TestSafeDiv:
    def test_normal_division(self):
        assert _safe_div(100.0, 10.0) == 10.0

    def test_with_multiplier(self):
        assert _safe_div(5.0, 10.0, 100.0) == 50.0

    def test_zero_denominator_returns_none(self):
        assert _safe_div(100.0, 0.0) is None

    def test_zero_numerator(self):
        assert _safe_div(0.0, 10.0) == 0.0

    def test_result_rounded_to_two_decimals(self):
        # 1/3 * 1 = 0.333... → 0.33
        assert _safe_div(1.0, 3.0) == 0.33


# ---------------------------------------------------------------------------
# GEO extraction
# ---------------------------------------------------------------------------

class TestGeoExtraction:
    def test_geo_prefix_is_first_two_chars(self):
        row = _make_row(campaign_name="AR_test campaign")
        assert row.geo_prefix == "AR"

    def test_geo_prefix_pe(self):
        row = _make_row(campaign_name="PE|some|stuff")
        assert row.geo_prefix == "PE"

    def test_geo_prefix_two_uppercase_letters_valid(self):
        row = _make_row(campaign_name="BR_campaign")
        assert row.has_valid_geo is True

    def test_geo_extraction_in_transform(self):
        row = _make_row(campaign_name="CL|campaign|name")
        result = _transform([row])
        assert "CL" in result.geo_groups


# ---------------------------------------------------------------------------
# Invalid GEO skipped
# ---------------------------------------------------------------------------

class TestInvalidGeoSkipped:
    def test_boosted_post_skipped(self):
        row = _make_row(campaign_name="[boost] AR campaign")
        result = _transform([row])
        assert result.skipped_geo == 1
        assert result.geo_groups == {}

    def test_starts_with_bracket_skipped(self):
        row = _make_row(campaign_name="[AR] some campaign")
        result = _transform([row])
        assert result.skipped_geo == 1

    def test_starts_with_digit_skipped(self):
        row = _make_row(campaign_name="1AR_bad campaign")
        result = _transform([row])
        assert result.skipped_geo == 1

    def test_lowercase_geo_skipped(self):
        row = _make_row(campaign_name="ar_lowercase")
        result = _transform([row])
        assert result.skipped_geo == 1

    def test_single_char_prefix_skipped(self):
        row = _make_row(campaign_name="A_only one letter")
        result = _transform([row])
        assert result.skipped_geo == 1

    def test_has_valid_geo_false_for_bracket(self):
        row = _make_row(campaign_name="[boost] test")
        assert row.has_valid_geo is False

    def test_has_valid_geo_false_for_digit_start(self):
        row = _make_row(campaign_name="1AR_bad")
        assert row.has_valid_geo is False

    def test_skipped_geo_count_accumulates(self):
        rows = [
            _make_row(campaign_name="[boost] AR campaign"),
            _make_row(campaign_name="1AR_bad"),
            _make_row(campaign_name="ar_lowercase"),
        ]
        result = _transform(rows)
        assert result.skipped_geo == 3


# ---------------------------------------------------------------------------
# Zero spend skipped
# ---------------------------------------------------------------------------

class TestZeroSpendSkipped:
    def test_zero_spend_skipped(self):
        row = _make_row(campaign_name="AR_test", spend=0.0)
        result = _transform([row])
        assert result.skipped_zero_spend == 1
        assert result.geo_groups == {}

    def test_negative_spend_skipped(self):
        row = _make_row(campaign_name="AR_test", spend=-5.0)
        result = _transform([row])
        assert result.skipped_zero_spend == 1

    def test_positive_spend_included(self):
        row = _make_row(campaign_name="AR_test", spend=0.01)
        result = _transform([row])
        assert result.skipped_zero_spend == 0
        assert "AR" in result.geo_groups

    def test_min_spend_filters_below_threshold(self):
        row = _make_row(campaign_name="AR_test", spend=5.0)
        result = DataTransform().run(_make_fetch([row]), min_spend=10.0)
        assert result.skipped_zero_spend == 1

    def test_min_spend_passes_at_threshold(self):
        row = _make_row(campaign_name="AR_test", spend=10.0)
        result = DataTransform().run(_make_fetch([row]), min_spend=10.0)
        assert result.skipped_zero_spend == 0
        assert "AR" in result.geo_groups

    def test_zero_spend_count_accumulates(self):
        rows = [
            _make_row(campaign_name="AR_test1", spend=0.0),
            _make_row(campaign_name="AR_test2", spend=0.0),
        ]
        result = _transform(rows)
        assert result.skipped_zero_spend == 2


# ---------------------------------------------------------------------------
# CPA formula
# ---------------------------------------------------------------------------

class TestCpaFormula:
    def test_cpa_spend_divided_by_purchases(self):
        row = _make_row(spend=100.0, purchases=10)
        result = _transform([row])
        metric = result.geo_groups["AR"].rows[0]
        assert metric.cpa == 10.0  # 100 / 10

    def test_cpa_none_when_purchases_zero(self):
        row = _make_row(spend=100.0, purchases=0)
        result = _transform([row])
        metric = result.geo_groups["AR"].rows[0]
        assert metric.cpa is None

    def test_cpa_rounded_to_two_decimals(self):
        row = _make_row(spend=100.0, purchases=3)
        result = _transform([row])
        metric = result.geo_groups["AR"].rows[0]
        assert metric.cpa == 33.33  # 100/3 = 33.333...

    def test_cpa_zero_spend_zero_purchases(self):
        # spend=0 is filtered out; verify via _calc_metrics directly
        from meta_report.data_transform import _calc_metrics
        row = _make_row(spend=50.0, purchases=0)
        metric = _calc_metrics(row, "AR")
        assert metric.cpa is None


# ---------------------------------------------------------------------------
# Other metric formulas
# ---------------------------------------------------------------------------

class TestMetricFormulas:
    def setup_method(self):
        self.row = _make_row(
            spend=100.0,
            purchases=10,
            registrations=20,
            leads=40,
            link_clicks=200,
            reach=5000,
            unique_clicks=180,
        )
        result = _transform([self.row])
        self.metric = result.geo_groups["AR"].rows[0]

    def test_reg2dep(self):
        # purchases / registrations * 100 = 10/20*100 = 50.0
        assert self.metric.reg2dep == 50.0

    def test_cpr(self):
        # spend / registrations = 100/20 = 5.0
        assert self.metric.cpr == 5.0

    def test_inst2reg(self):
        # registrations / leads * 100 = 20/40*100 = 50.0
        assert self.metric.inst2reg == 50.0

    def test_cpi(self):
        # spend / leads = 100/40 = 2.5
        assert self.metric.cpi == 2.5

    def test_click2inst(self):
        # leads / link_clicks * 100 = 40/200*100 = 20.0
        assert self.metric.click2inst == 20.0

    def test_cpc(self):
        # spend / link_clicks = 100/200 = 0.5
        assert self.metric.cpc == 0.5

    def test_ctr(self):
        # link_clicks / reach * 100 = 200/5000*100 = 4.0
        assert self.metric.ctr == 4.0

    def test_cpm(self):
        # spend / reach * 1000 = 100/5000*1000 = 20.0
        assert self.metric.cpm == 20.0

    def test_none_metrics_when_denominators_zero(self):
        row = _make_row(
            spend=50.0,
            purchases=0, registrations=0, leads=0, link_clicks=0, reach=0,
        )
        from meta_report.data_transform import _calc_metrics
        m = _calc_metrics(row, "AR")
        assert m.cpa is None
        assert m.reg2dep is None
        assert m.cpr is None
        assert m.inst2reg is None
        assert m.cpi is None
        assert m.click2inst is None
        assert m.cpc is None
        assert m.ctr is None
        assert m.cpm is None


# ---------------------------------------------------------------------------
# Totals recalculated (not averaged)
# ---------------------------------------------------------------------------

class TestTotalsRecalculated:
    def test_totals_cpa_is_total_spend_over_total_purchases(self):
        # Row A: spend=100, purchases=10  → cpa=10
        # Row B: spend=50,  purchases=5   → cpa=10
        # Totals: spend=150, purchases=15 → cpa=10
        # (same here; use asymmetric to prove it's not averaged)
        row_a = _make_row(campaign_name="AR_row_a", spend=100.0, purchases=10,
                          registrations=20, leads=40, link_clicks=200, reach=5000)
        row_b = _make_row(campaign_name="AR_row_b", spend=60.0, purchases=3,
                          registrations=6, leads=12, link_clicks=60, reach=1500)
        result = _transform([row_a, row_b])
        totals = result.geo_groups["AR"].totals
        # total spend=160, total purchases=13 → cpa=160/13=12.31
        assert totals.spend == 160.0
        assert totals.purchases == 13
        assert totals.cpa == round(160.0 / 13, 2)

    def test_totals_cpa_not_average_of_row_cpas(self):
        row_a = _make_row(campaign_name="AR_row_a", spend=100.0, purchases=10,
                          registrations=20, leads=40, link_clicks=200, reach=5000)
        row_b = _make_row(campaign_name="AR_row_b", spend=60.0, purchases=3,
                          registrations=6, leads=12, link_clicks=60, reach=1500)
        result = _transform([row_a, row_b])
        totals = result.geo_groups["AR"].totals
        # Average of individual CPAs: (10 + 20) / 2 = 15 — this is NOT the totals CPA
        individual_avg = (10.0 + 20.0) / 2
        assert totals.cpa != individual_avg

    def test_totals_spend_is_sum(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0),
            _make_row(campaign_name="AR_b", spend=200.0),
            _make_row(campaign_name="AR_c", spend=50.0),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].totals.spend == 350.0

    def test_totals_date_from_first_row(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0, date_start="2026-03-07"),
            _make_row(campaign_name="AR_b", spend=50.0, date_start="2026-03-07"),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].totals.date_start == "2026-03-07"

    def test_totals_campaign_name_is_empty(self):
        # v1.4: ИТОГО label only in account_name; campaign_name is blank
        row = _make_row(campaign_name="AR_something", spend=100.0)
        result = _transform([row])
        assert result.geo_groups["AR"].totals.campaign_name == ""

    def test_totals_account_name_is_itogo(self):
        row = _make_row(campaign_name="AR_something", spend=100.0)
        result = _transform([row])
        assert result.geo_groups["AR"].totals.account_name == "ИТОГО"

    def test_totals_none_cpa_when_total_purchases_zero(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0, purchases=0),
            _make_row(campaign_name="AR_b", spend=50.0, purchases=0),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].totals.cpa is None

    def test_totals_budget_is_sum(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0, campaign_daily_budget=30.0),
            _make_row(campaign_name="AR_b", spend=50.0, campaign_daily_budget=20.0),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].totals.campaign_daily_budget == 50.0


# ---------------------------------------------------------------------------
# Sort by spend descending
# ---------------------------------------------------------------------------

class TestSortBySpend:
    def test_rows_sorted_spend_descending(self):
        rows = [
            _make_row(campaign_name="AR_low", spend=10.0),
            _make_row(campaign_name="AR_high", spend=300.0),
            _make_row(campaign_name="AR_mid", spend=150.0),
        ]
        result = _transform(rows)
        geo_rows = result.geo_groups["AR"].rows
        spends = [r.spend for r in geo_rows]
        assert spends == sorted(spends, reverse=True)

    def test_first_row_is_highest_spend(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=50.0),
            _make_row(campaign_name="AR_b", spend=500.0),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].rows[0].spend == 500.0

    def test_last_row_is_lowest_spend(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=50.0),
            _make_row(campaign_name="AR_b", spend=500.0),
            _make_row(campaign_name="AR_c", spend=200.0),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].rows[-1].spend == 50.0


# ---------------------------------------------------------------------------
# Multiple GEOs in one result
# ---------------------------------------------------------------------------

class TestMultipleGeos:
    def test_campaigns_split_by_geo(self):
        rows = [
            _make_row(campaign_name="AR_camp1", spend=100.0),
            _make_row(campaign_name="PE_camp1", spend=200.0),
            _make_row(campaign_name="BR_camp1", spend=150.0),
        ]
        result = _transform(rows)
        assert set(result.geo_groups.keys()) == {"AR", "PE", "BR"}

    def test_each_geo_has_correct_rows(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0),
            _make_row(campaign_name="AR_b", spend=50.0),
            _make_row(campaign_name="PE_a", spend=200.0),
        ]
        result = _transform(rows)
        assert len(result.geo_groups["AR"].rows) == 2
        assert len(result.geo_groups["PE"].rows) == 1

    def test_geo_groups_independent_totals(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0, purchases=10,
                      registrations=20, leads=40, link_clicks=200, reach=5000),
            _make_row(campaign_name="PE_a", spend=200.0, purchases=20,
                      registrations=40, leads=80, link_clicks=400, reach=10000),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].totals.spend == 100.0
        assert result.geo_groups["PE"].totals.spend == 200.0

    def test_mixed_valid_invalid_rows_multiple_geos(self):
        rows = [
            _make_row(campaign_name="AR_valid", spend=100.0),
            _make_row(campaign_name="[boost] AR", spend=50.0),  # invalid geo
            _make_row(campaign_name="CL_valid", spend=75.0),
            _make_row(campaign_name="CL_zero", spend=0.0),      # zero spend
        ]
        result = _transform(rows)
        assert set(result.geo_groups.keys()) == {"AR", "CL"}
        assert result.skipped_geo == 1
        assert result.skipped_zero_spend == 1

    def test_geo_totals_geo_field_correct(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=100.0),
            _make_row(campaign_name="PE_a", spend=200.0),
        ]
        result = _transform(rows)
        assert result.geo_groups["AR"].totals.geo == "AR"
        assert result.geo_groups["PE"].totals.geo == "PE"

    def test_date_preserved_in_result(self):
        rows = [_make_row(campaign_name="AR_test", spend=100.0, date_start="2026-03-07")]
        result = DataTransform().run(_make_fetch(rows, date="2026-03-07"))
        assert result.date == "2026-03-07"

    def test_verification_passed_through(self):
        from meta_report.models import VerificationRow
        v = VerificationRow(bm_name="BG5", account_name="A1", account_id="act_1",
                            status="fetch_ok", rows_fetched=3, error=None)
        fetch = FetchResult(date="2026-03-07", rows=[], verification=[v], errors=[])
        result = DataTransform().run(fetch)
        assert result.verification == [v]


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------

class TestEdgeCases:
    def test_empty_fetch_result(self):
        result = DataTransform().run(_make_fetch([]))
        assert result.geo_groups == {}
        assert result.skipped_geo == 0
        assert result.skipped_zero_spend == 0

    def test_all_rows_invalid_geo(self):
        rows = [
            _make_row(campaign_name="[boost] AR", spend=100.0),
            _make_row(campaign_name="1AR_bad", spend=50.0),
        ]
        result = _transform(rows)
        assert result.geo_groups == {}
        assert result.skipped_geo == 2

    def test_all_rows_zero_spend(self):
        rows = [
            _make_row(campaign_name="AR_a", spend=0.0),
            _make_row(campaign_name="AR_b", spend=0.0),
        ]
        result = _transform(rows)
        assert result.geo_groups == {}
        assert result.skipped_zero_spend == 2

    def test_single_row_totals_match_row(self):
        row = _make_row(campaign_name="AR_only", spend=123.45, purchases=7,
                        registrations=14, leads=28, link_clicks=140, reach=3500)
        result = _transform([row])
        group = result.geo_groups["AR"]
        assert len(group.rows) == 1
        assert group.totals.spend == group.rows[0].spend
        assert group.totals.purchases == group.rows[0].purchases

    def test_metric_row_geo_field_set(self):
        row = _make_row(campaign_name="CL_test", spend=50.0)
        result = _transform([row])
        assert result.geo_groups["CL"].rows[0].geo == "CL"

    def test_budget_type_propagates_to_metric_row(self):
        row = _make_row(campaign_name="AR_test", spend=100.0, budget_type="LIFETIME")
        result = _transform([row])
        assert result.geo_groups["AR"].rows[0].budget_type == "LIFETIME"

    def test_budget_type_daily_propagates_to_metric_row(self):
        row = _make_row(campaign_name="AR_test", spend=100.0, budget_type="DAILY")
        result = _transform([row])
        assert result.geo_groups["AR"].rows[0].budget_type == "DAILY"
