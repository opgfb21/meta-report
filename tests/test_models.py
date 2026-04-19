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
