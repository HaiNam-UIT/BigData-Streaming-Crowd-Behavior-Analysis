"""Initialize the local GD3 topology from the repository configuration."""

import os

from dotenv import load_dotenv
import psycopg

from ai_service.config import DEFAULT_CONFIG_PATH, REPO_ROOT, load_yaml


def connect():
    load_dotenv(REPO_ROOT / ".env")
    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "plaza"),
        user=os.getenv("POSTGRES_USER", "plaza"),
        password=os.environ["POSTGRES_PASSWORD"],
        connect_timeout=8,
    )


def seed(conn):
    site = load_yaml(DEFAULT_CONFIG_PATH)["site"]
    sources = load_yaml(REPO_ROOT / "producer/video_sources.yaml")
    geometry = load_yaml(REPO_ROOT / "configs/geometry.yaml")
    site_id = site["site_id"]
    if not site_id == sources["site_id"] == geometry["site_id"]:
        raise ValueError("Conflicting site IDs")
    with conn.cursor() as cur:
        cur.execute("INSERT INTO plaza.sites VALUES (%s,%s) ON CONFLICT DO NOTHING",
                    (site_id, site["name"]))
        cur.executemany("INSERT INTO plaza.cameras VALUES (%s,%s) ON CONFLICT DO NOTHING",
                        [(site_id, c["camera_id"]) for c in sources["cameras"]])
        cur.executemany("INSERT INTO plaza.zones VALUES (%s,%s,%s) ON CONFLICT DO NOTHING",
                        [(site_id, z["zone_id"], z["area_m2"]) for z in geometry["zones"]])
        cur.executemany("INSERT INTO plaza.edges VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                        [(site_id, k, a, b) for k, (a, b) in sources["edge_map"].items()])
    return site_id


def migrate_windows(conn):
    conn.execute((REPO_ROOT / "storage/windows.sql").read_text(encoding="utf8"))


if __name__ == "__main__":
    with connect() as db:
        print("Initialized", seed(db))
        migrate_windows(db)
