import unittest
from unittest.mock import patch, MagicMock

from meta_report.stat_fetch import StatFetch
from meta_report.meta_api import TokenExpiredError


def make_insight(
    campaign_id="c001",
    campaign_name="AR|Test|Camp|Name",
    spend="100.00",
    reach="5000",
    unique_clicks="200",
    date_start="2026-03-06",
    actions=None,
):
    return {
        "campaign_id": campaign_id,
        "campaign_name": campaign_name,
        "spend": spend,
        "reach": reach,
        "unique_clicks": unique_clicks,
        "date_start": date_start,
        "actions": actions or [],
    }


def make_metadata(campaign_id="c001", daily_budget="5000", status="ACTIVE", lifetime_budget="0"):
    return {campaign_id: {"daily_budget": daily_budget, "lifetime_budget": lifetime_budget, "status": status}}


class TestStatFetchAll(unittest.TestCase):

    # Test 1: 2 BMs, each with 1 account, rows come from both
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_fetches_all_bms(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [
            {"id": "act_111", "name": "A001"}
        ]
        instance.get_campaign_insights.return_value = [make_insight(campaign_id="c001")]
        instance.get_campaign_metadata.return_value = make_metadata("c001")

        bms = [
            {"name": "BG5", "token": "tok1"},
            {"name": "BG6", "token": "tok2"},
        ]
        result = StatFetch().run(bms)

        # 2 BMs x 1 account x 1 campaign = 2 rows
        self.assertEqual(len(result.rows), 2)
        bm_names = {r.bm_name for r in result.rows}
        self.assertIn("BG5", bm_names)
        self.assertIn("BG6", bm_names)

    # Test 2: date comes from API date_start, not server date
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_date_from_api_not_server(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = [
            make_insight(date_start="2026-03-06")
        ]
        instance.get_campaign_metadata.return_value = make_metadata("c001")

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertEqual(result.date, "2026-03-06")

    # Test 3: all 4 action types are extracted correctly
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_action_extraction(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        actions = [
            {"action_type": "offsite_conversion.fb_pixel_lead", "value": "7"},
            {"action_type": "offsite_conversion.fb_pixel_complete_registration", "value": "3"},
            {"action_type": "offsite_conversion.fb_pixel_purchase", "value": "1"},
            {"action_type": "link_click", "value": "42"},
        ]
        instance.get_campaign_insights.return_value = [
            make_insight(actions=actions)
        ]
        instance.get_campaign_metadata.return_value = make_metadata("c001")

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        row = result.rows[0]
        self.assertEqual(row.leads, 7)
        self.assertEqual(row.registrations, 3)
        self.assertEqual(row.purchases, 1)
        self.assertEqual(row.link_clicks, 42)

    # Test 4: TokenExpiredError on get_active_accounts → verification status=fetch_error
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_token_expired_marks_bm_as_error(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.side_effect = TokenExpiredError("BG5")

        result = StatFetch().run([{"name": "BG5", "token": "expired_tok"}])

        self.assertEqual(len(result.rows), 0)
        self.assertEqual(len(result.verification), 1)
        v = result.verification[0]
        self.assertEqual(v.status, "fetch_error")
        self.assertEqual(v.bm_name, "BG5")
        self.assertIn("Token expired", result.errors[0])

    # Test 5: empty insights → verification status=no_data
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_no_insights_marks_account_as_no_data(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = []
        instance.get_campaign_metadata.return_value = {}

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertEqual(len(result.rows), 0)
        self.assertEqual(len(result.verification), 1)
        self.assertEqual(result.verification[0].status, "no_data")

    # Test 6: one account raises, next account still processes
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_account_fetch_error_continues(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [
            {"id": "act_bad", "name": "Bad"},
            {"id": "act_good", "name": "Good"},
        ]

        def insights_side_effect(account_id):
            if account_id == "act_bad":
                raise RuntimeError("Network error")
            return [make_insight()]

        def metadata_side_effect(account_id):
            if account_id == "act_bad":
                raise RuntimeError("Network error")
            return make_metadata("c001")

        instance.get_campaign_insights.side_effect = insights_side_effect
        instance.get_campaign_metadata.side_effect = metadata_side_effect

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        # One row from the good account
        self.assertEqual(len(result.rows), 1)
        # Two verification entries: fetch_error + fetch_ok
        statuses = {v.status for v in result.verification}
        self.assertIn("fetch_error", statuses)
        self.assertIn("fetch_ok", statuses)
        self.assertEqual(len(result.errors), 1)

    # Test 7: daily_budget in cents is divided by 100
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_daily_budget_converted_from_cents(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = [make_insight()]
        instance.get_campaign_metadata.return_value = {"c001": {"daily_budget": "5000", "status": "ACTIVE"}}

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertAlmostEqual(result.rows[0].campaign_daily_budget, 50.0)

    # Test 8: account_name formatted as "BM Name - Account Name"
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_account_name_format(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = [make_insight()]
        instance.get_campaign_metadata.return_value = make_metadata("c001")

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertEqual(result.rows[0].account_name, "BG5 - A001")

    # Test 9: successful fetch → verification status=fetch_ok with correct rows_fetched
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_verification_fetch_ok(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = [
            make_insight(campaign_id="c001"),
            make_insight(campaign_id="c002"),
            make_insight(campaign_id="c003"),
        ]
        instance.get_campaign_metadata.return_value = {
            "c001": {"daily_budget": "1000", "lifetime_budget": "0", "status": "ACTIVE"},
            "c002": {"daily_budget": "2000", "lifetime_budget": "0", "status": "ACTIVE"},
            "c003": {"daily_budget": "3000", "lifetime_budget": "0", "status": "PAUSED"},
        }

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertEqual(len(result.verification), 1)
        v = result.verification[0]
        self.assertEqual(v.status, "fetch_ok")
        self.assertEqual(v.rows_fetched, 3)
        self.assertIsNone(v.error)


    # Test 10: lifetime_budget > 0 → budget_type == "LIFETIME"
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_lifetime_budget_detected(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = [make_insight()]
        instance.get_campaign_metadata.return_value = make_metadata("c001", daily_budget="0", lifetime_budget="500000")

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertEqual(result.rows[0].budget_type, "LIFETIME")

    # Test 11: lifetime_budget == 0 → budget_type == "DAILY"
    @patch("meta_report.stat_fetch.MetaAPIClient")
    def test_daily_budget_detected(self, MockClient):
        instance = MagicMock()
        MockClient.return_value = instance

        instance.get_active_accounts.return_value = [{"id": "act_111", "name": "A001"}]
        instance.get_campaign_insights.return_value = [make_insight()]
        instance.get_campaign_metadata.return_value = make_metadata("c001", daily_budget="5000", lifetime_budget="0")

        result = StatFetch().run([{"name": "BG5", "token": "tok"}])

        self.assertEqual(result.rows[0].budget_type, "DAILY")


if __name__ == "__main__":
    unittest.main()


# ── Task 2 additions ──────────────────────────────────────────────────────────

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
                "lifetime_budget": "5000",  # $50 in cents (5000 cents / 100 = $50)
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
