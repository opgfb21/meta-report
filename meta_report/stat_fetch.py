import os
from collections import Counter
from .models import CampaignRow, VerificationRow, FetchResult
from .meta_api import MetaAPIClient, TokenExpiredError

ACTION_MAP = {
    "offsite_conversion.fb_pixel_lead": "leads",
    "offsite_conversion.fb_pixel_complete_registration": "registrations",
    "offsite_conversion.fb_pixel_purchase": "purchases",
    "link_click": "link_clicks",
}

def _extract_actions(actions: list[dict]) -> dict[str, int]:
    out = {"leads": 0, "registrations": 0, "purchases": 0, "link_clicks": 0}
    for a in actions:
        key = ACTION_MAP.get(a.get("action_type", ""))
        if key:
            out[key] = int(float(a.get("value", 0)))
    return out

class StatFetch:
    def run(self, bms: list[dict]) -> FetchResult:
        all_rows: list[CampaignRow] = []
        verification: list[VerificationRow] = []
        errors: list[str] = []
        dates: list[str] = []

        for bm in bms:
            bm_name = bm["name"]
            token = bm["token"]
            client = MetaAPIClient(token=token, bm_name=bm_name)

            try:
                accounts = client.get_active_accounts()
            except TokenExpiredError:
                errors.append(f"Token expired for {bm_name}")
                # All accounts for this BM marked as fetch_error
                # (we can't list them without the token, so just log the BM)
                verification.append(VerificationRow(
                    bm_name=bm_name, account_name="ALL", account_id="",
                    status="fetch_error", rows_fetched=0,
                    error="Token expired"
                ))
                continue

            for account in accounts:
                account_id = account["id"]
                account_name = account.get("name", account_id)

                try:
                    insights = client.get_campaign_insights(account_id)
                    metadata = client.get_campaign_metadata(account_id)
                except Exception as e:
                    verification.append(VerificationRow(
                        bm_name=bm_name, account_name=account_name,
                        account_id=account_id, status="fetch_error",
                        rows_fetched=0, error=str(e)
                    ))
                    errors.append(f"Error fetching {account_id}: {e}")
                    continue

                if not insights:
                    verification.append(VerificationRow(
                        bm_name=bm_name, account_name=account_name,
                        account_id=account_id, status="no_data",
                        rows_fetched=0, error=None
                    ))
                    continue

                rows_for_account = []
                for ins in insights:
                    campaign_id = ins.get("campaign_id", "")
                    meta = metadata.get(campaign_id, {})
                    actions = _extract_actions(ins.get("actions", []))
                    date_start = ins.get("date_start", "")
                    if date_start:
                        dates.append(date_start)

                    lifetime_budget = float(meta.get("lifetime_budget") or 0)
                    budget_type = "LIFETIME" if lifetime_budget > 0 else "DAILY"
                    row = CampaignRow(
                        bm_name=bm_name,
                        account_id=account_id,
                        account_name=f"{bm_name} - {account_name}",
                        campaign_id=campaign_id,
                        campaign_name=ins.get("campaign_name", ""),
                        campaign_daily_budget=float(meta.get("daily_budget", "0")) / 100,
                        campaign_lifetime_budget=lifetime_budget / 100,
                        budget_type=budget_type,
                        campaign_status=meta.get("status", ""),
                        date_start=date_start,
                        spend=float(ins.get("spend", 0)),
                        reach=int(ins.get("reach", 0)),
                        unique_clicks=int(ins.get("unique_clicks", 0)),
                        link_clicks=actions["link_clicks"],
                        leads=actions["leads"],
                        registrations=actions["registrations"],
                        purchases=actions["purchases"],
                    )
                    rows_for_account.append(row)

                all_rows.extend(rows_for_account)
                verification.append(VerificationRow(
                    bm_name=bm_name, account_name=account_name,
                    account_id=account_id, status="fetch_ok",
                    rows_fetched=len(rows_for_account), error=None
                ))

        # Report date = most common date_start from API
        if dates:
            report_date = Counter(dates).most_common(1)[0][0]
        else:
            import datetime
            report_date = datetime.date.today().isoformat()

        return FetchResult(date=report_date, rows=all_rows, verification=verification, errors=errors)
