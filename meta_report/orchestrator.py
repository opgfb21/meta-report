from .config import load_bm_tokens
from .stat_fetch import StatFetch
from .data_transform import DataTransform
from .sheets_writer import SheetsWriter
from .telegram import TelegramNotifier


def run_pipeline(min_spend: float = 0.0) -> dict:
    telegram = TelegramNotifier()
    try:
        bms = load_bm_tokens()
        fetch_result = StatFetch().run(bms)
        transform_result = DataTransform().run(fetch_result, min_spend=min_spend)
        write_result = SheetsWriter().run(transform_result)

        geos = list(transform_result.geo_groups.keys())
        campaigns = sum(len(g.rows) for g in transform_result.geo_groups.values())
        skipped = transform_result.skipped_geo + transform_result.skipped_zero_spend
        date_display = transform_result.date.replace("-", ".")

        telegram.send_report(
            date=date_display,
            geos=geos,
            campaigns=campaigns,
            skipped=skipped,
            url=write_result["spreadsheet_url"],
        )
        return write_result
    except Exception as e:
        telegram.send_error(stage="pipeline", error=str(e))
        raise
