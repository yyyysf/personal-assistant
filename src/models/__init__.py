"""ORM 模型统一导出。"""

from src.core.db import Base
from src.models.learning import LearningItem, LearningLog, LearningTrack
from src.models.news import (
    NEWS_SECTION_LABELS,
    NEWS_SECTIONS,
    FeedSource,
    NewsDigest,
    NewsItem,
)
from src.models.reading import Book, ReadingNote
from src.models.research import PAPER_CATEGORIES, PAPER_SOURCES, Paper
from src.models.review import WeeklyReview
from src.models.taxonomy import Category
from src.models.travel import (
    CANDIDATE_STATUS_LABELS,
    JOURNEY_STATUS_COLORS,
    JOURNEY_STATUS_LABELS,
    MOOD_COLORS,
    MOOD_LABELS,
    POINT_CATEGORIES,
    POINT_CATEGORY_COLORS,
    POINT_CATEGORY_DEFAULT_COLOR,
    POINT_STATUS_COLORS,
    POINT_STATUS_LABELS,
    Journey,
    JourneyPlace,
    Place,
    TravelPlaceCandidate,
)

__all__ = [
    "Base",
    "Book",
    "CANDIDATE_STATUS_LABELS",
    "Category",
    "FeedSource",
    "LearningItem",
    "LearningLog",
    "LearningTrack",
    "JOURNEY_STATUS_COLORS",
    "JOURNEY_STATUS_LABELS",
    "MOOD_COLORS",
    "MOOD_LABELS",
    "Journey",
    "JourneyPlace",
    "NEWS_SECTION_LABELS",
    "NEWS_SECTIONS",
    "NewsDigest",
    "NewsItem",
    "POINT_CATEGORIES",
    "POINT_CATEGORY_COLORS",
    "POINT_CATEGORY_DEFAULT_COLOR",
    "POINT_STATUS_COLORS",
    "POINT_STATUS_LABELS",
    "PAPER_CATEGORIES",
    "PAPER_SOURCES",
    "Paper",
    "Place",
    "ReadingNote",
    "TravelPlaceCandidate",
    "WeeklyReview",
]
