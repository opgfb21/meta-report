from unittest.mock import patch, Mock
from meta_report.telegram import TelegramNotifier

def test_send_calls_api():
    notifier = TelegramNotifier(token="test_token", chat_id="12345")
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    with patch("requests.post", return_value=mock_resp) as mock_post:
        notifier.send("hello")
    assert mock_post.called
    call_kwargs = mock_post.call_args
    assert "hello" in str(call_kwargs)

def test_send_report_format():
    notifier = TelegramNotifier(token="tok", chat_id="123")
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    with patch("requests.post", return_value=mock_resp) as mock_post:
        notifier.send_report(
            date="07-03-2026",
            geos=["AR", "PE"],
            campaigns=130,
            skipped=50,
            url="https://docs.google.com/spreadsheets/d/abc"
        )
    text = mock_post.call_args[1]["json"]["text"]
    assert "AR, PE" in text
    assert "130" in text
    assert "07-03-2026" in text

def test_send_error_format():
    notifier = TelegramNotifier(token="tok", chat_id="123")
    mock_resp = Mock()
    mock_resp.raise_for_status = Mock()
    with patch("requests.post", return_value=mock_resp) as mock_post:
        notifier.send_error("stat_fetch", "API timeout")
    text = mock_post.call_args[1]["json"]["text"]
    assert "stat_fetch" in text
    assert "API timeout" in text
    assert "❌" in text
