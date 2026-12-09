"""AI & 计算机前沿资讯日报模型。"""

import json
from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db import Base, TimestampMixin

NEWS_SECTIONS = {
    "model": "模型雷达",
    "agent": "智能体口碑",
    "skill": "Claude Skills",
    "workflow": "AI 使用技巧",
}

NEWS_SECTION_LABELS = {**NEWS_SECTIONS, "other": "行业动态"}


class NewsItem(Base, TimestampMixin):
    __tablename__ = "news_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(100), default="RSS")
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    link: Mapped[str] = mapped_column(String(800), unique=True, index=True)
    summary: Mapped[str] = mapped_column(Text, default="")
    summary_zh: Mapped[str] = mapped_column(Text, default="")
    title_zh: Mapped[str] = mapped_column(String(500), default="")
    comment_url: Mapped[str] = mapped_column(String(800), default="")
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    digest_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    section: Mapped[str] = mapped_column(String(20), default="other", index=True)
    heat_score: Mapped[int] = mapped_column(Integer, default=0)
    metrics: Mapped[str] = mapped_column(Text, default="{}")
    analysis: Mapped[str] = mapped_column(Text, default="")

    @property
    def display_title(self) -> str:
        return self.title_zh or self.title

    @property
    def display_summary(self) -> str:
        return self.summary_zh or self.summary

    @property
    def section_label(self) -> str:
        return NEWS_SECTION_LABELS.get(self.section, "行业动态")

    @property
    def metrics_data(self) -> dict:
        return _json_dict(self.metrics)

    @property
    def analysis_data(self) -> dict:
        return _json_dict(self.analysis)


def _json_dict(raw: str) -> dict:
    try:
        data = json.loads(raw or "{}")
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class FeedSource(Base, TimestampMixin):
    __tablename__ = "feed_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    url: Mapped[str] = mapped_column(String(800), unique=True, index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class NewsDigest(Base, TimestampMixin):
    __tablename__ = "news_digests"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    digest_date: Mapped[date] = mapped_column(Date, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    content: Mapped[str] = mapped_column(Text, default="")
    item_count: Mapped[int] = mapped_column(Integer, default=0)
