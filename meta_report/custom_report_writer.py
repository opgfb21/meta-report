"""Write Custom Reports to Google Sheets (no Пороги sheet, no conditional formatting)."""
from __future__ import annotations
from .sheets_writer import SheetsWriter, PARENT_FOLDER_ID


def _custom_filename(date_str: str) -> str:
    """Convert "2026-03-10" -> "Custom_Report_10-03-2026"."""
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
