"""前沿论文清理策略测试：未受保护论文最多保留最新 N 篇，收藏/已读/已入库永久保留。"""

from datetime import datetime, timedelta

from sqlalchemy import select

from src.core.db import SessionLocal
from src.core.time_utils import today
from src.models import Paper
from src.scheduler.fetchers import purge_stale_frontier_papers


def _yesterday() -> datetime:
    return datetime.combine(today() - timedelta(days=1), datetime.min.time()) + timedelta(hours=8)


def _today_morning() -> datetime:
    return datetime.combine(today(), datetime.min.time()) + timedelta(hours=8)


def _paper(**overrides) -> Paper:
    data = {
        "arxiv_id": overrides.pop("arxiv_id", "0000.0001"),
        "title": "测试论文",
        "source": "arxiv",
        "category": "frontier",
        "fetched_at": _yesterday(),
        "read_status": "unread",
        "favorite": False,
        "imported_to_zotero": False,
    }
    data.update(overrides)
    return Paper(**data)


def test_purge_keeps_favorite_read_imported_and_manual():
    with SessionLocal() as db:
        stale = _paper(arxiv_id="0000.0001")
        favorite = _paper(arxiv_id="0000.0002", favorite=True)
        read = _paper(arxiv_id="0000.0003", read_status="read")
        imported = _paper(arxiv_id="0000.0004", imported_to_zotero=True)
        manual = _paper(arxiv_id="0000.0005", source="manual")
        agent_paper = _paper(arxiv_id="0000.0006", category="agent")
        today_paper = _paper(arxiv_id="0000.0007", fetched_at=_today_morning())
        db.add_all([stale, favorite, read, imported, manual, agent_paper, today_paper])
        db.commit()

        purged = purge_stale_frontier_papers(db, max_keep=1)

        assert purged == 1
        remaining = {paper.arxiv_id for paper in db.scalars(select(Paper)).all()}
        assert "0000.0001" not in remaining
        assert remaining == {
            "0000.0002",
            "0000.0003",
            "0000.0004",
            "0000.0005",
            "0000.0006",
            "0000.0007",
        }


def test_purge_keeps_papers_still_in_today_batch():
    """昨天的论文只要还在今天的批次里，就不能被清理掉。"""
    with SessionLocal() as db:
        in_batch = _paper(arxiv_id="0001.0001")
        dropped = _paper(arxiv_id="0001.0002")
        db.add_all([in_batch, dropped])
        db.commit()

        purged = purge_stale_frontier_papers(db, {"0001.0001"}, max_keep=1)

        assert purged == 1
        remaining = {paper.arxiv_id for paper in db.scalars(select(Paper)).all()}
        assert remaining == {"0001.0001"}


def test_purge_caps_unprotected_papers_to_max_keep():
    """未受保护的前沿论文最多保留抓取时间最新的 max_keep 篇。"""
    with SessionLocal() as db:
        older = _paper(arxiv_id="0003.0001", fetched_at=_yesterday())
        middle = _paper(arxiv_id="0003.0002", fetched_at=_today_morning())
        newest = _paper(
            arxiv_id="0003.0003",
            fetched_at=_today_morning() + timedelta(hours=1),
        )
        db.add_all([older, middle, newest])
        db.commit()

        assert purge_stale_frontier_papers(db, max_keep=2) == 1
        remaining = {paper.arxiv_id for paper in db.scalars(select(Paper)).all()}
        assert remaining == {"0003.0002", "0003.0003"}


def test_purge_is_idempotent_when_no_stale_papers():
    with SessionLocal() as db:
        db.add(_paper(arxiv_id="0002.0001", fetched_at=_today_morning()))
        db.commit()

        assert purge_stale_frontier_papers(db) == 0
        assert purge_stale_frontier_papers(db) == 0
        assert db.scalar(select(Paper).where(Paper.arxiv_id == "0002.0001")) is not None
