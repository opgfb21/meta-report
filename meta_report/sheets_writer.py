from __future__ import annotations

import os
import re
from datetime import datetime

from googleapiclient.discovery import build

from .models import TransformResult, MetricRow, VerificationRow
from .google_auth import get_credentials

PARENT_FOLDER_ID = os.getenv("GOOGLE_DRIVE_PARENT_FOLDER_ID", "1sNnBRIkGVNOCUVtkkXiJmaHY6XIU0k1K")
FONT = os.getenv("REPORT_SHEETS_FONT", "Comfortaa")

HEADERS = [
    "Кабинет", "Кампания", "", "", "",
    "Тип бюджета",
    "Бюджет ($)", "Статус", "Расход ($)",
    "Покупки", "CPA ($)", "Reg2Dep (%)",
    "Регистрации", "CPR ($)", "Inst2Reg (%)",
    "Лиды", "CPI ($)", "Click2Inst (%)",
    "Unique Clicks", "CPC ($)", "CTR (%)", "CPM ($)", "Охват",
]

# Default thresholds used when the "Пороги" sheet doesn't exist
DEFAULT_THRESHOLDS = {
    "AR": {"CPC": 0.50, "CPI": 10.00, "CPR": 15.00, "CPA": 50.00},
    "PE": {"CPC": 0.60, "CPI": 12.00, "CPR": 18.00, "CPA": 60.00},
    "BR": {"CPC": 0.40, "CPI": 8.00,  "CPR": 12.00, "CPA": 40.00},
    "CL": {"CPC": 0.55, "CPI": 11.00, "CPR": 16.00, "CPA": 55.00},
    "PH": {"CPC": 0.35, "CPI": 7.00,  "CPR": 10.00, "CPA": 35.00},
    "CO": {"CPC": 0.45, "CPI": 9.00,  "CPR": 13.00, "CPA": 45.00},
}

# Column indices (0-based) for threshold columns in the new 23-column layout
_THRESHOLD_COLS = {
    "CPA": 10,  # col K
    "CPR": 13,  # col N
    "CPI": 16,  # col Q
    "CPC": 19,  # col T
}


def _fmt(v) -> str:
    if v is None or v == 0 or v == 0.0:
        return "-"
    if isinstance(v, float):
        return f"{v:.2f}".replace(".", ",")
    return str(v)


def _fmt_int(v: int) -> str:
    return "-" if v == 0 else str(v)


def _split_campaign_name(name: str) -> list[str]:
    parts = name.split("|")
    if len(parts) <= 4:
        return (parts + ["", "", "", ""])[:4]
    return parts[:3] + [" | ".join(parts[3:])]


def _row_values(r: MetricRow) -> list:
    camp = _split_campaign_name(r.campaign_name)
    return [
        r.account_name,
        camp[0].strip(), camp[1].strip(), camp[2].strip(), camp[3].strip(),
        r.budget_type,
        _fmt(r.campaign_lifetime_budget if r.budget_type == "LIFETIME" else r.campaign_daily_budget),
        r.campaign_status,
        _fmt(r.spend),
        _fmt_int(r.purchases),
        _fmt(r.cpa),
        _fmt(r.reg2dep),
        _fmt_int(r.registrations),
        _fmt(r.cpr),
        _fmt(r.inst2reg),
        _fmt_int(r.leads),
        _fmt(r.cpi),
        _fmt(r.click2inst),
        _fmt_int(r.unique_clicks),
        _fmt(r.cpc),
        _fmt(r.ctr),
        _fmt(r.cpm),
        _fmt_int(r.reach),
    ]


def _filename(date_str: str) -> str:
    """Convert "2026-03-07" → "META_Report_07-03-2026"."""
    dt = datetime.strptime(date_str, "%Y-%m-%d")
    return f"META_Report_{dt.strftime('%d-%m-%Y')}"


def _header_col_width(header: str) -> int:
    """Estimate pixel width for column based on header text in Comfortaa 12px bold, +20% buffer."""
    # ~8px per character + 16px padding, minimum 45px, then +20% buffer
    base = max(len(header) * 8 + 16, 45)
    return int(base * 1.2)


class SheetsWriter:
    def __init__(self):
        creds = get_credentials()
        self.sheets = build("sheets", "v4", credentials=creds).spreadsheets()
        self.drive = build("drive", "v3", credentials=creds)

    def _find_spreadsheet(self, name: str) -> str | None:
        q = f"name='{name}' and '{PARENT_FOLDER_ID}' in parents and trashed=false"
        results = self.drive.files().list(q=q, fields="files(id)").execute()
        files = results.get("files", [])
        return files[0]["id"] if files else None

    def _create_spreadsheet(self, name: str) -> str:
        meta = {
            "name": name,
            "mimeType": "application/vnd.google-apps.spreadsheet",
            "parents": [PARENT_FOLDER_ID],
        }
        f = self.drive.files().create(body=meta, fields="id").execute()
        sheet_id = f["id"]

        # Transfer ownership to the parent folder owner so the file's storage
        # counts against their quota, not the service account's (which has none).
        try:
            folder_meta = self.drive.files().get(
                fileId=PARENT_FOLDER_ID, fields="owners"
            ).execute()
            owners = folder_meta.get("owners", [])
            if owners:
                self.drive.permissions().create(
                    fileId=sheet_id,
                    transferOwnership=True,
                    sendNotificationEmail=False,
                    body={
                        "type": "user",
                        "role": "owner",
                        "emailAddress": owners[0]["emailAddress"],
                    },
                ).execute()
        except Exception:
            pass  # best-effort; file is still usable without transfer

        return sheet_id

    def _get_or_create_spreadsheet(self, name: str) -> tuple[str, bool]:
        sid = self._find_spreadsheet(name)
        if sid:
            return sid, True  # existed
        return self._create_spreadsheet(name), False

    def _get_sheet_ids(self, spreadsheet_id: str) -> dict[str, int]:
        meta = self.sheets.get(spreadsheetId=spreadsheet_id).execute()
        return {
            s["properties"]["title"]: s["properties"]["sheetId"]
            for s in meta.get("sheets", [])
        }

    def _ensure_sheet(self, spreadsheet_id: str, title: str, sheet_ids: dict) -> int:
        if title in sheet_ids:
            return sheet_ids[title]
        resp = self.sheets.batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{"addSheet": {"properties": {"title": title}}}]},
        ).execute()
        return resp["replies"][0]["addSheet"]["properties"]["sheetId"]

    def _clear_sheet(self, spreadsheet_id: str, title: str):
        self.sheets.values().clear(
            spreadsheetId=spreadsheet_id, range=f"'{title}'"
        ).execute()

    def _write_values(self, spreadsheet_id: str, title: str, values: list[list]):
        self.sheets.values().update(
            spreadsheetId=spreadsheet_id,
            range=f"'{title}'!A1",
            valueInputOption="RAW",
            body={"values": values},
        ).execute()

    def _format_sheet(self, spreadsheet_id: str, sheet_id: int, num_rows: int):
        HEADER_BG = {"red": 0.4, "green": 0.4, "blue": 0.4}
        TOTALS_BG = {"red": 0.8, "green": 0.8, "blue": 0.8}
        WHITE = {"red": 1, "green": 1, "blue": 1}
        GREEN = {"red": 0.416, "green": 0.659, "blue": 0.310}

        def cell_range(start_row, end_row, start_col=0, end_col=23):
            return {
                "sheetId": sheet_id,
                "startRowIndex": start_row,
                "endRowIndex": end_row,
                "startColumnIndex": start_col,
                "endColumnIndex": end_col,
            }

        requests = [
            # Font everywhere
            {
                "repeatCell": {
                    "range": cell_range(0, num_rows + 2),
                    "cell": {"userEnteredFormat": {"textFormat": {"fontFamily": FONT}}},
                    "fields": "userEnteredFormat.textFormat.fontFamily",
                }
            },
            # Header: bold, center, size 12, bg #666666, white text
            {
                "repeatCell": {
                    "range": cell_range(0, 1),
                    "cell": {
                        "userEnteredFormat": {
                            "textFormat": {
                                "bold": True,
                                "fontSize": 12,
                                "foregroundColor": WHITE,
                                "fontFamily": FONT,
                            },
                            "backgroundColor": HEADER_BG,
                            "horizontalAlignment": "CENTER",
                        }
                    },
                    "fields": "userEnteredFormat(textFormat,backgroundColor,horizontalAlignment)",
                }
            },
            # Totals: bold, size 12, bg #CCCCCC
            {
                "repeatCell": {
                    "range": cell_range(num_rows + 1, num_rows + 2),
                    "cell": {
                        "userEnteredFormat": {
                            "textFormat": {"bold": True, "fontSize": 12, "fontFamily": FONT},
                            "backgroundColor": TOTALS_BG,
                        }
                    },
                    "fields": "userEnteredFormat(textFormat,backgroundColor)",
                }
            },
            # Тип бюджета col F center + bold (col 5)
            {
                "repeatCell": {
                    "range": cell_range(1, num_rows + 1, 5, 6),
                    "cell": {
                        "userEnteredFormat": {
                            "horizontalAlignment": "CENTER",
                            "textFormat": {"bold": True, "fontFamily": FONT},
                        }
                    },
                    "fields": "userEnteredFormat(horizontalAlignment,textFormat)",
                }
            },
            # Number cols G–W right-aligned (cols 6–22)
            {
                "repeatCell": {
                    "range": cell_range(1, num_rows + 1, 6, 23),
                    "cell": {"userEnteredFormat": {"horizontalAlignment": "RIGHT"}},
                    "fields": "userEnteredFormat.horizontalAlignment",
                }
            },
            # Status col H center + bold (col 7)
            {
                "repeatCell": {
                    "range": cell_range(1, num_rows + 1, 7, 8),
                    "cell": {
                        "userEnteredFormat": {
                            "horizontalAlignment": "CENTER",
                            "textFormat": {"bold": True, "fontFamily": FONT},
                        }
                    },
                    "fields": "userEnteredFormat(horizontalAlignment,textFormat)",
                }
            },
            # Budget col G center-aligned (col 6)
            {
                "repeatCell": {
                    "range": cell_range(1, num_rows + 1, 6, 7),
                    "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
                    "fields": "userEnteredFormat.horizontalAlignment",
                }
            },
            # ACTIVE status → dark green text (col 7)
            {
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [cell_range(1, num_rows + 1, 7, 8)],
                        "booleanRule": {
                            "condition": {
                                "type": "TEXT_EQ",
                                "values": [{"userEnteredValue": "ACTIVE"}],
                            },
                            "format": {
                                "textFormat": {
                                    "foregroundColor": GREEN,
                                    "bold": True,
                                }
                            },
                        },
                    },
                    "index": 0,
                }
            },
            # Freeze row 1
            {
                "updateSheetProperties": {
                    "properties": {
                        "sheetId": sheet_id,
                        "gridProperties": {"frozenRowCount": 1},
                    },
                    "fields": "gridProperties.frozenRowCount",
                }
            },
            # Add filter on header row
            {"setBasicFilter": {"filter": {"range": cell_range(0, 1)}}},
        ]

        # Set column widths based on header content + 20% buffer
        for col_idx, header in enumerate(HEADERS):
            requests.append({
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": sheet_id,
                        "dimension": "COLUMNS",
                        "startIndex": col_idx,
                        "endIndex": col_idx + 1,
                    },
                    "properties": {"pixelSize": _header_col_width(header)},
                    "fields": "pixelSize",
                }
            })

        self.sheets.batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}
        ).execute()

    def _apply_conditional_formatting(
        self,
        spreadsheet_id: str,
        sheet_id: int,
        geo: str,
        thresholds: dict[str, dict[str, float]],
        num_data_rows: int,
    ):
        """Apply red/yellow conditional formatting for threshold columns."""
        if geo not in thresholds:
            return

        geo_thresholds = thresholds[geo]
        requests = []

        # Data rows: 2 through (num_data_rows + 1), 0-indexed: rows 1 to num_data_rows+1
        start_row = 1  # row index 1 = spreadsheet row 2 (skip header)
        end_row = num_data_rows + 1  # excludes totals row

        for metric, col_idx in _THRESHOLD_COLS.items():
            if metric not in geo_thresholds:
                continue
            threshold = geo_thresholds[metric]
            threshold_80 = threshold * 0.8
            range_def = {
                "sheetId": sheet_id,
                "startRowIndex": start_row,
                "endRowIndex": end_row,
                "startColumnIndex": col_idx,
                "endColumnIndex": col_idx + 1,
            }

            # Cells contain localized strings like "14,4" (not numbers), so
            # NUMBER_GREATER conditions don't work. Use CUSTOM_FORMULA with
            # SUBSTITUTE to parse comma-decimal strings for comparison.
            col_letter = chr(65 + col_idx)
            first_cell = f"{col_letter}{start_row + 1}"  # 1-indexed spreadsheet row

            # Sheets API CUSTOM_FORMULA rejects decimal constants (e.g. >=0.4).
            # Workaround: multiply cell value by 100 and compare to integer threshold.
            # VALUE() parses ru_RU locale strings ("0,40") correctly.
            # Errors (e.g. VALUE("-")) are treated as FALSE by Sheets — no IFERROR needed.
            t100 = round(threshold * 100)
            t80_100 = round(threshold * 0.8 * 100)
            yellow_formula = f"=VALUE({first_cell})*100>={t80_100}"
            red_formula = f"=VALUE({first_cell})*100>{t100}"

            # Yellow rule (80% threshold) — add first so it gets higher index (lower priority)
            requests.append({
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [range_def],
                        "booleanRule": {
                            "condition": {
                                "type": "CUSTOM_FORMULA",
                                "values": [{"userEnteredValue": yellow_formula}],
                            },
                            "format": {
                                "backgroundColor": {
                                    "red": 1.0,
                                    "green": 1.0,
                                    "blue": 0.0,
                                }
                            },
                        },
                    },
                    "index": 0,
                }
            })

            # Red rule (above threshold) — inserted at index 0, gets lower index = higher priority
            requests.append({
                "addConditionalFormatRule": {
                    "rule": {
                        "ranges": [range_def],
                        "booleanRule": {
                            "condition": {
                                "type": "CUSTOM_FORMULA",
                                "values": [{"userEnteredValue": red_formula}],
                            },
                            "format": {
                                "textFormat": {
                                    "foregroundColor": {
                                        "red": 0.8,
                                        "green": 0.0,
                                        "blue": 0.0,
                                    },
                                    "bold": True,
                                }
                            },
                        },
                    },
                    "index": 0,
                }
            })

        if requests:
            self.sheets.batchUpdate(
                spreadsheetId=spreadsheet_id, body={"requests": requests}
            ).execute()

    def _read_thresholds(self, spreadsheet_id: str) -> dict[str, dict[str, float]]:
        """Read the 'Пороги' sheet and return thresholds dict. Empty dict if sheet missing."""
        try:
            result = self.sheets.values().get(
                spreadsheetId=spreadsheet_id,
                range="'Пороги'!A1:E100",
            ).execute()
        except Exception:
            return {}

        rows = result.get("values", [])
        if not rows or len(rows) < 2:
            return {}

        # Header row: ГЕО | CPC ($) | CPI ($) | CPR ($) | CPA ($)
        thresholds: dict[str, dict[str, float]] = {}
        for row in rows[1:]:
            if not row:
                continue
            geo = row[0].strip()
            try:
                thresholds[geo] = {
                    "CPC": float(row[1]) if len(row) > 1 else 0.0,
                    "CPI": float(row[2]) if len(row) > 2 else 0.0,
                    "CPR": float(row[3]) if len(row) > 3 else 0.0,
                    "CPA": float(row[4]) if len(row) > 4 else 0.0,
                }
            except (ValueError, IndexError):
                continue
        return thresholds

    def _find_prev_thresholds(self, exclude_id: str) -> dict:
        """Find most recent META_Report_* in folder (except current file) and read its thresholds."""
        q = f"name contains 'META_Report_' and '{PARENT_FOLDER_ID}' in parents and trashed=false"
        try:
            results = self.drive.files().list(
                q=q,
                fields="files(id,name,createdTime)",
                orderBy="createdTime desc",
                pageSize=10,
            ).execute()
        except Exception:
            return {}
        for f in results.get("files", []):
            if f["id"] == exclude_id:
                continue
            thresholds = self._read_thresholds(f["id"])
            if thresholds:
                return thresholds
        return {}

    def _write_thresholds_sheet(
        self, spreadsheet_id: str, thresholds: dict[str, dict[str, float]], sheet_ids: dict
    ):
        """Create/overwrite the 'Пороги' sheet with threshold data."""
        title = "Пороги"
        self._ensure_sheet(spreadsheet_id, title, sheet_ids)
        self._clear_sheet(spreadsheet_id, title)

        header = ["ГЕО", "CPC ($)", "CPI ($)", "CPR ($)", "CPA ($)"]
        rows = [
            [
                geo,
                vals.get("CPC", 0.0),
                vals.get("CPI", 0.0),
                vals.get("CPR", 0.0),
                vals.get("CPA", 0.0),
            ]
            for geo, vals in thresholds.items()
        ]
        self._write_values(spreadsheet_id, title, [header] + rows)

    def _clear_sheet_formatting(
        self, spreadsheet_id: str, sheet_id: int, num_rows: int
    ) -> None:
        """Reset all cell formatting (colors, bold, etc.) before rewriting."""
        self.sheets.batchUpdate(
            spreadsheetId=spreadsheet_id,
            body={"requests": [{
                "repeatCell": {
                    "range": {
                        "sheetId": sheet_id,
                        "startRowIndex": 0,
                        "endRowIndex": max(num_rows + 2, 10),
                        "startColumnIndex": 0,
                        "endColumnIndex": 23,
                    },
                    "cell": {"userEnteredFormat": {}},
                    "fields": "userEnteredFormat",
                }
            }]},
        ).execute()

    def _write_geo_sheet(
        self,
        spreadsheet_id: str,
        geo: str,
        group,
        sheet_ids: dict,
        thresholds: dict[str, dict[str, float]],
    ):
        sheet_id = self._ensure_sheet(spreadsheet_id, geo, sheet_ids)
        self._clear_sheet_formatting(spreadsheet_id, sheet_id, len(group.rows))
        self._clear_sheet(spreadsheet_id, geo)
        values = (
            [HEADERS]
            + [_row_values(r) for r in group.rows]
            + [_row_values(group.totals)]
        )
        self._write_values(spreadsheet_id, geo, values)
        self._format_sheet(spreadsheet_id, sheet_id, len(group.rows))
        self._apply_conditional_formatting(
            spreadsheet_id, sheet_id, geo, thresholds, len(group.rows)
        )

    def _write_verification_sheet(
        self,
        spreadsheet_id: str,
        verification: list[VerificationRow],
        sheet_ids: dict,
    ):
        title = "Верификация"
        sheet_id = self._ensure_sheet(spreadsheet_id, title, sheet_ids)
        self._clear_sheet(spreadsheet_id, title)
        headers = ["БМ", "Кабинет", "ID Кабинета", "Статус", "Строк выгружено"]
        rows = [
            [v.bm_name, v.account_name, v.account_id, v.status, v.rows_fetched]
            for v in verification
        ]
        self._write_values(spreadsheet_id, title, [headers] + rows)

    def run(self, data: TransformResult) -> dict:
        name = _filename(data.date)
        spreadsheet_id, existed = self._get_or_create_spreadsheet(name)

        sheet_ids = self._get_sheet_ids(spreadsheet_id)

        # Read existing thresholds BEFORE overwriting; fall back to prev file, then defaults
        thresholds = self._read_thresholds(spreadsheet_id)
        if not thresholds:
            thresholds = self._find_prev_thresholds(spreadsheet_id)
        if not thresholds:
            thresholds = dict(DEFAULT_THRESHOLDS)

        for geo, group in data.geo_groups.items():
            self._write_geo_sheet(spreadsheet_id, geo, group, sheet_ids, thresholds)

        self._write_verification_sheet(spreadsheet_id, data.verification, sheet_ids)
        self._write_thresholds_sheet(spreadsheet_id, thresholds, sheet_ids)

        url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"
        return {
            "spreadsheet_id": spreadsheet_id,
            "spreadsheet_url": url,
            "filename": name,
            "existed": existed,
            "sheets_written": list(data.geo_groups.keys()) + ["Верификация", "Пороги"],
        }
