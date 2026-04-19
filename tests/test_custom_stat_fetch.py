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
