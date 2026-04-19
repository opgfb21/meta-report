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
