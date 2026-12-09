"""SQLite 幂等增量迁移：只做可空/带默认值的加列，保留既有数据。"""

import json

from sqlalchemy import inspect, select, text

from src.core.db import SessionLocal, engine
from src.core.logging import get_logger
from src.models import (
    PAPER_CATEGORIES,
    PAPER_SOURCES,
    Book,
    Category,
    LearningItem,
    Paper,
    Place,
)

logger = get_logger(__name__)

# table -> [(column, DDL type and default)]
COLUMNS: dict[str, list[tuple[str, str]]] = {
    "papers": [
        ("title_zh", "VARCHAR(500) DEFAULT ''"),
        ("favorite", "BOOLEAN DEFAULT 0"),
        ("read_at", "DATETIME"),
        ("category", "VARCHAR(20) DEFAULT 'frontier'"),
        ("source", "VARCHAR(20) DEFAULT 'arxiv'"),
    ],
    "books": [
        ("category", "VARCHAR(60) DEFAULT ''"),
        ("tags", "VARCHAR(200) DEFAULT ''"),
        ("finished_at", "DATETIME"),
    ],
    "news_items": [
        ("summary_zh", "TEXT DEFAULT ''"),
        ("title_zh", "VARCHAR(500) DEFAULT ''"),
        ("comment_url", "VARCHAR(800) DEFAULT ''"),
        ("favorite", "BOOLEAN DEFAULT 0"),
        ("section", "VARCHAR(20) DEFAULT 'other'"),
        ("heat_score", "INTEGER DEFAULT 0"),
        ("metrics", "TEXT DEFAULT '{}'"),
        ("analysis", "TEXT DEFAULT ''"),
    ],
    "learning_tracks": [("guide_urls", "TEXT DEFAULT '[]'")],
    "learning_items": [
        ("resource_urls", "TEXT DEFAULT '[]'"),
        ("phase", "VARCHAR(60) DEFAULT ''"),
    ],
    "places": [
        ("date_mode", "VARCHAR(20) DEFAULT 'single'"),
        ("visit_end_date", "DATE"),
        ("rating", "INTEGER DEFAULT 0"),
        ("category", "VARCHAR(60) DEFAULT ''"),
        ("tags", "VARCHAR(200) DEFAULT ''"),
        ("amap_poi_id", "VARCHAR(64) DEFAULT ''"),
        ("standard_address", "VARCHAR(255) DEFAULT ''"),
        ("point_status", "VARCHAR(10) DEFAULT 'want'"),
        ("point_category", "VARCHAR(20) DEFAULT ''"),
        ("source_note_url", "VARCHAR(600) DEFAULT ''"),
        ("sort_order", "INTEGER DEFAULT 0"),
    ],
    "journeys": [
        ("status", "VARCHAR(10) DEFAULT 'want'"),
        ("mood", "VARCHAR(20) DEFAULT 'normal'"),
        ("description", "TEXT DEFAULT ''"),
        ("cost_transport", "INTEGER DEFAULT 0"),
        ("cost_lodging", "INTEGER DEFAULT 0"),
        ("cost_food", "INTEGER DEFAULT 0"),
        ("cost_other", "INTEGER DEFAULT 0"),
        ("tags", "VARCHAR(200) DEFAULT ''"),
        ("photos", "TEXT DEFAULT '[]'"),
    ],
    "journey_places": [
        ("note", "VARCHAR(300) DEFAULT ''"),
    ],
}

CATEGORY_PRESETS = {
    "book": ["技术", "文学", "历史", "成长"],
    "place": ["景点", "美食", "住宿", "交通", "商场", "娱乐"],
}

LEGACY_POINT_CATEGORY = {
    "自然景点": "景点",
    "人文古迹": "景点",
    "美食探店": "美食",
    "娱乐": "娱乐",
}


def _add_missing_columns() -> None:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    with engine.begin() as conn:
        for table, columns in COLUMNS.items():
            if table not in existing_tables:
                continue
            existing = {column["name"] for column in inspector.get_columns(table)}
            for name, ddl in columns:
                if name in existing:
                    continue
                conn.execute(text(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {ddl}'))
                logger.info("迁移：%s 新增列 %s", table, name)


def _backfill() -> None:
    with SessionLocal() as db:
        for item in db.scalars(select(LearningItem)).all():
            has_urls = item.resource_urls and item.resource_urls != "[]"
            if not has_urls and item.resource_url:
                item.resource_urls = json.dumps([item.resource_url], ensure_ascii=False)
        for paper in db.scalars(select(Paper)).all():
            if paper.read_status == "read" and paper.read_at is None:
                paper.read_at = paper.fetched_at
            if paper.category not in PAPER_CATEGORIES:
                paper.category = "frontier"
            if paper.source not in PAPER_SOURCES:
                paper.source = "arxiv"
        for book in db.scalars(select(Book)).all():
            if book.status == "finished" and book.finished_at is None:
                book.finished_at = book.created_at

        for place in db.scalars(select(Place)).all():
            if place.point_status not in {"want", "visited"}:
                place.point_status = "visited" if place.visited else "want"
            if not place.point_category:
                place.point_category = LEGACY_POINT_CATEGORY.get(place.category, place.category)
            place.visited = place.point_status == "visited"

        existing = {(row.scope, row.name) for row in db.scalars(select(Category)).all()}
        for scope, names in CATEGORY_PRESETS.items():
            for name in names:
                if (scope, name) not in existing:
                    db.add(Category(scope=scope, name=name))
        db.commit()


def run_migrations() -> None:
    _add_missing_columns()
    _backfill()
