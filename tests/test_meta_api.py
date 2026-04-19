import unittest
from unittest.mock import patch, MagicMock, call

from meta_report.meta_api import MetaAPIClient, TokenExpiredError


def make_response(json_data: dict, status_code: int = 200) -> MagicMock:
    """Build a mock requests.Response object."""
    resp = MagicMock()
    resp.status_code = status_code
    resp.json.return_value = json_data
    resp.raise_for_status = MagicMock()
    return resp


class TestGetActiveAccounts(unittest.TestCase):
    """Test 1: get_active_accounts returns only active (status==1), skips inactive."""

    @patch("requests.get")
    def test_filters_inactive_accounts(self, mock_get):
        payload = {
            "data": [
                {"id": "act_111", "name": "Active", "account_status": 1},
                {"id": "act_222", "name": "Disabled", "account_status": 2},
                {"id": "act_333", "name": "Also Active", "account_status": 1},
                {"id": "act_444", "name": "Pending", "account_status": 3},
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="test_token", bm_name="TestBM")
        result = client.get_active_accounts()

        self.assertEqual(len(result), 2)
        ids = [a["id"] for a in result]
        self.assertIn("act_111", ids)
        self.assertIn("act_333", ids)
        self.assertNotIn("act_222", ids)
        self.assertNotIn("act_444", ids)

    @patch("requests.get")
    def test_returns_empty_when_all_inactive(self, mock_get):
        payload = {
            "data": [
                {"id": "act_111", "name": "Disabled", "account_status": 2},
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="test_token")
        result = client.get_active_accounts()

        self.assertEqual(result, [])

    @patch("requests.get")
    def test_returns_all_when_all_active(self, mock_get):
        payload = {
            "data": [
                {"id": "act_1", "account_status": 1},
                {"id": "act_2", "account_status": 1},
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_active_accounts()

        self.assertEqual(len(result), 2)


class TestPagination(unittest.TestCase):
    """Test 2: Pagination — follows paging.next until exhausted."""

    @patch("requests.get")
    def test_follows_next_page(self, mock_get):
        page1 = {
            "data": [{"id": "act_1", "account_status": 1}],
            "paging": {"next": "https://graph.facebook.com/v22.0/me/adaccounts?after=cursor1"},
        }
        page2 = {
            "data": [{"id": "act_2", "account_status": 1}],
            "paging": {"next": "https://graph.facebook.com/v22.0/me/adaccounts?after=cursor2"},
        }
        page3 = {
            "data": [{"id": "act_3", "account_status": 1}],
            # No "next" — final page
        }
        mock_get.side_effect = [
            make_response(page1),
            make_response(page2),
            make_response(page3),
        ]

        client = MetaAPIClient(token="tok")
        result = client.get_active_accounts()

        self.assertEqual(len(result), 3)
        ids = [a["id"] for a in result]
        self.assertEqual(ids, ["act_1", "act_2", "act_3"])
        self.assertEqual(mock_get.call_count, 3)

    @patch("requests.get")
    def test_single_page_no_paging_key(self, mock_get):
        payload = {"data": [{"id": "act_1", "account_status": 1}]}
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_active_accounts()

        self.assertEqual(len(result), 1)
        self.assertEqual(mock_get.call_count, 1)

    @patch("requests.get")
    def test_paging_present_but_no_next(self, mock_get):
        payload = {
            "data": [{"id": "act_1", "account_status": 1}],
            "paging": {"previous": "https://graph.facebook.com/prev"},
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_active_accounts()

        self.assertEqual(len(result), 1)
        self.assertEqual(mock_get.call_count, 1)

    @patch("requests.get")
    def test_pagination_collects_across_pages(self, mock_get):
        """Campaign metadata pagination: all pages merged into one dict."""
        page1 = {
            "data": [
                {"id": "c1", "daily_budget": "5000", "status": "ACTIVE"},
            ],
            "paging": {"next": "https://graph.facebook.com/next"},
        }
        page2 = {
            "data": [
                {"id": "c2", "daily_budget": "3000", "status": "PAUSED"},
            ],
        }
        mock_get.side_effect = [make_response(page1), make_response(page2)]

        client = MetaAPIClient(token="tok")
        result = client.get_campaign_metadata("act_123")

        self.assertIn("c1", result)
        self.assertIn("c2", result)
        self.assertEqual(mock_get.call_count, 2)


class TestRateLimit(unittest.TestCase):
    """Test 3: Rate limit (error code 17) triggers sleep + retry."""

    @patch("time.sleep")
    @patch("requests.get")
    def test_rate_limit_code_17_sleeps_and_retries(self, mock_get, mock_sleep):
        rate_limited = {"error": {"code": 17, "message": "User request limit reached"}}
        success = {"data": [{"id": "act_1", "account_status": 1}]}

        mock_get.side_effect = [
            make_response(rate_limited),
            make_response(success),
        ]

        client = MetaAPIClient(token="tok")
        # We call _get directly to test the retry in isolation
        result = client._get(client._url("me/adaccounts"), {"fields": "id"})

        mock_sleep.assert_called_once_with(60)
        self.assertEqual(result, success)
        self.assertEqual(mock_get.call_count, 2)

    @patch("time.sleep")
    @patch("requests.get")
    def test_rate_limit_code_4_sleeps_and_retries(self, mock_get, mock_sleep):
        rate_limited = {"error": {"code": 4, "message": "Application request limit reached"}}
        success = {"data": []}

        mock_get.side_effect = [
            make_response(rate_limited),
            make_response(success),
        ]

        client = MetaAPIClient(token="tok")
        result = client._get(client._url("me/adaccounts"))

        mock_sleep.assert_called_once_with(60)
        self.assertEqual(result, success)

    @patch("time.sleep")
    @patch("requests.get")
    def test_no_sleep_on_success(self, mock_get, mock_sleep):
        success = {"data": [{"id": "act_1", "account_status": 1}]}
        mock_get.return_value = make_response(success)

        client = MetaAPIClient(token="tok")
        client._get(client._url("me/adaccounts"))

        mock_sleep.assert_not_called()


class TestTokenExpired(unittest.TestCase):
    """Test 4: Token expired (error code 190) raises TokenExpiredError."""

    @patch("requests.get")
    def test_raises_token_expired_error(self, mock_get):
        expired = {"error": {"code": 190, "message": "Invalid OAuth access token."}}
        mock_get.return_value = make_response(expired)

        client = MetaAPIClient(token="bad_token", bm_name="BG5")

        with self.assertRaises(TokenExpiredError) as ctx:
            client.get_active_accounts()

        self.assertEqual(ctx.exception.bm_name, "BG5")

    @patch("requests.get")
    def test_token_expired_error_message(self, mock_get):
        expired = {"error": {"code": 190, "message": "Invalid OAuth access token."}}
        mock_get.return_value = make_response(expired)

        client = MetaAPIClient(token="bad_token", bm_name="BG7")

        with self.assertRaises(TokenExpiredError) as ctx:
            client._get("https://graph.facebook.com/v22.0/me/adaccounts")

        self.assertIn("BG7", str(ctx.exception))

    @patch("requests.get")
    def test_other_error_codes_do_not_raise_token_expired(self, mock_get):
        """Error codes that are not 190 should not raise TokenExpiredError."""
        # Code 100 = invalid parameter — not a token issue
        other_error = {"error": {"code": 100, "message": "Invalid parameter"}}
        mock_get.return_value = make_response(other_error)

        client = MetaAPIClient(token="tok", bm_name="BG5")

        # Should NOT raise TokenExpiredError — returns data as-is
        result = client._get("https://graph.facebook.com/v22.0/me/adaccounts")
        self.assertIn("error", result)


class TestGetCampaignMetadata(unittest.TestCase):
    """Test 5: get_campaign_metadata returns dict keyed by campaign id."""

    @patch("requests.get")
    def test_returns_dict_keyed_by_id(self, mock_get):
        payload = {
            "data": [
                {"id": "c001", "daily_budget": "10000", "status": "ACTIVE"},
                {"id": "c002", "daily_budget": "5000", "status": "PAUSED"},
                {"id": "c003", "daily_budget": "20000", "status": "ACTIVE"},
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_campaign_metadata("act_123")

        self.assertIsInstance(result, dict)
        self.assertEqual(set(result.keys()), {"c001", "c002", "c003"})

    @patch("requests.get")
    def test_metadata_values_contain_budget_and_status(self, mock_get):
        payload = {
            "data": [
                {"id": "c001", "daily_budget": "10000", "status": "ACTIVE"},
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_campaign_metadata("act_123")

        self.assertEqual(result["c001"]["daily_budget"], "10000")
        self.assertEqual(result["c001"]["status"], "ACTIVE")

    @patch("requests.get")
    def test_missing_budget_defaults_to_zero_string(self, mock_get):
        payload = {
            "data": [
                {"id": "c001", "status": "ACTIVE"},  # no daily_budget key
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_campaign_metadata("act_123")

        self.assertEqual(result["c001"]["daily_budget"], "0")

    @patch("requests.get")
    def test_missing_status_defaults_to_empty_string(self, mock_get):
        payload = {
            "data": [
                {"id": "c001", "daily_budget": "5000"},  # no status key
            ]
        }
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_campaign_metadata("act_123")

        self.assertEqual(result["c001"]["status"], "")

    @patch("requests.get")
    def test_empty_campaigns_returns_empty_dict(self, mock_get):
        payload = {"data": []}
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok")
        result = client.get_campaign_metadata("act_123")

        self.assertEqual(result, {})

    @patch("requests.get")
    def test_correct_endpoint_called(self, mock_get):
        payload = {"data": [{"id": "c1", "daily_budget": "1000", "status": "ACTIVE"}]}
        mock_get.return_value = make_response(payload)

        client = MetaAPIClient(token="tok", api_version="v22.0")
        client.get_campaign_metadata("act_999")

        called_url = mock_get.call_args[0][0]
        self.assertIn("act_999/campaigns", called_url)
        self.assertIn("v22.0", called_url)


class TestClientInit(unittest.TestCase):
    """Miscellaneous init / URL construction tests."""

    def test_default_version_from_env(self):
        with patch.dict("os.environ", {"META_API_VERSION": "v21.0"}):
            client = MetaAPIClient(token="tok")
        self.assertEqual(client.version, "v21.0")

    def test_explicit_version_overrides_env(self):
        with patch.dict("os.environ", {"META_API_VERSION": "v21.0"}):
            client = MetaAPIClient(token="tok", api_version="v20.0")
        self.assertEqual(client.version, "v20.0")

    def test_url_strips_leading_slash(self):
        client = MetaAPIClient(token="tok", api_version="v22.0")
        url = client._url("/me/adaccounts")
        self.assertEqual(url, "https://graph.facebook.com/v22.0/me/adaccounts")

    def test_url_no_leading_slash(self):
        client = MetaAPIClient(token="tok", api_version="v22.0")
        url = client._url("me/adaccounts")
        self.assertEqual(url, "https://graph.facebook.com/v22.0/me/adaccounts")


if __name__ == "__main__":
    unittest.main()


# ── Task 1 additions ──────────────────────────────────────────────────────────

from unittest.mock import patch, MagicMock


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
