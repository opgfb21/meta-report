import json, os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

def load_bm_tokens(path: str | None = None) -> list[dict]:
    """Load BM tokens from config JSON. Fixes curly/typographic quotes in BM names."""
    path = path or os.getenv(
        "META_CONFIG_PATH",
        str(Path(__file__).resolve().parent.parent.parent / "config" / "meta_tokens.json"),
    )
    path = str(Path(path).expanduser())
    raw = Path(path).read_bytes()
    data = json.loads(raw)
    bms = data["business_managers"]
    # Fix typographic curly quotes that may appear in BM names.
    for bm in bms:
        if "name" in bm:
            bm["name"] = bm["name"].replace("\u201c", '"').replace("\u201d", '"')
    return bms

def save_bm_tokens(bms: list[dict], path: str | None = None) -> None:
    """Atomically save BM tokens back to the config JSON."""
    path = path or os.getenv(
        "META_CONFIG_PATH",
        str(Path(__file__).resolve().parent.parent.parent / "config" / "meta_tokens.json"),
    )
    path = str(Path(path).expanduser())
    data = {"business_managers": bms}
    tmp = path + ".tmp"
    Path(tmp).write_text(json.dumps(data, ensure_ascii=False, indent=2))
    os.replace(tmp, path)

def get_env(key: str, default: str = "") -> str:
    return os.getenv(key, default)
