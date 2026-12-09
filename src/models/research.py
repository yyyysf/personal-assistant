"""科研板块：arXiv 论文与管理资料。"""

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.core.db import Base, TimestampMixin

PAPER_CATEGORIES = {
    "agent": "智能体学习",
    "frontier": "前沿推荐",
}

PAPER_SOURCES = {
    "arxiv": "arXiv",
    "manual": "手动添加",
}


class Paper(Base, TimestampMixin):
    __tablename__ = "papers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    arxiv_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    authors: Mapped[str] = mapped_column(String(500), default="")
    abstract: Mapped[str] = mapped_column(Text, default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(500), default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    imported_to_zotero: Mapped[bool] = mapped_column(Boolean, default=False)
    zotero_item_key: Mapped[str] = mapped_column(String(40), default="")
    tags: Mapped[str] = mapped_column(String(300), default="")
    read_status: Mapped[str] = mapped_column(String(20), default="unread")
    published_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    title_zh: Mapped[str] = mapped_column(String(500), default="")
    favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    category: Mapped[str] = mapped_column(String(20), default="frontier", index=True)
    source: Mapped[str] = mapped_column(String(20), default="arxiv")

    @property
    def tag_list(self) -> list[str]:
        return [tag.strip() for tag in self.tags.split(",") if tag.strip()]

    @property
    def display_title(self) -> str:
        return self.title_zh or self.title

    @property
    def category_label(self) -> str:
        return PAPER_CATEGORIES.get(self.category, self.category)

    @property
    def source_label(self) -> str:
        return PAPER_SOURCES.get(self.source, self.source)
