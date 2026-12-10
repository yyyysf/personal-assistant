"""论文与 RSS 抓取：网络失败只记录日志，不阻塞服务。"""

import html
import json
import re
from datetime import datetime, timedelta
from typing import Any

import feedparser
import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from src.core.config import settings
from src.core.logging import get_logger
from src.core.news_intel import classify_section
from src.core.time_utils import today
from src.llm.assistant import (
    analyze_news_discussion,
    generate_daily_digest,
    suggest_tags,
    summarize_news,
    summarize_paper_bilingual,
    translate_news_bilingual,
)
from src.models import NEWS_SECTIONS, FeedSource, NewsDigest, NewsItem, Paper

logger = get_logger(__name__)

ARXIV_API = "https://export.arxiv.org/api/query"
HN_SEARCH_API = "https://hn.algolia.com/api/v1/search"
HN_ITEM_API = "https://hn.algolia.com/api/v1/items"
GITHUB_SEARCH_API = "https://api.github.com/search/repositories"
HF_MODELS_API = "https://huggingface.co/api/models"
USER_AGENT = "MyPrivateAssistant/0.1 (personal research helper)"
LLM_SUMMARY_LIMIT = 10
MAX_RSS_PER_FEED = 12
HN_QUERIES = ("agent", "llm", "claude", "mcp", "openai", "gemini", "ai coding")
GITHUB_SKILL_QUERIES = (
    "topic:claude-skills",
    "topic:agent-skills",
    "topic:mcp-server",
    "claude skills in:name,description",
)


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    try:
        parsed = datetime(*value[:6])
        return parsed
    except (TypeError, ValueError):
        return None


def _parse_iso_dt(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def purge_stale_frontier_papers(
    db: Session,
    keep_arxiv_ids: set[str] | None = None,
    max_keep: int | None = None,
) -> int:
    """清理前沿论文，最多保留最新 max_keep 篇。

    保留：本轮 arXiv feed 返回的论文、收藏、已导入 Zotero、已读、手动添加的资料；
    其余 arXiv 前沿论文按抓取时间倒序，只保留最新 max_keep 篇。
    """
    limit = max_keep if max_keep is not None else settings.arxiv_max_results
    stmt = (
        select(Paper)
        .where(
            Paper.category == "frontier",
            Paper.source == "arxiv",
            Paper.favorite.isnot(True),
            Paper.imported_to_zotero.isnot(True),
            or_(Paper.read_status.is_(None), Paper.read_status != "read"),
        )
        .order_by(Paper.fetched_at.desc(), Paper.id.desc())
    )
    candidates = db.scalars(stmt).all()
    keep = keep_arxiv_ids or set()
    ordered = sorted(candidates, key=lambda paper: paper.arxiv_id not in keep)
    stale = ordered[limit:]
    if not stale:
        return 0
    for paper in stale:
        db.delete(paper)
    db.commit()
    logger.info("清理前沿论文 %s 篇（最多保留 %s 篇）", len(stale), limit)
    return len(stale)


def fetch_arxiv(db: Session, max_results: int | None = None) -> dict:
    categories = settings.arxiv_category_list or ["cs.AI"]
    query = " OR ".join(f"cat:{category}" for category in categories)
    params = {
        "search_query": query,
        "start": 0,
        "max_results": max_results or settings.arxiv_max_results,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
    }
    try:
        response = httpx.get(
            ARXIV_API,
            params=params,
            headers={"User-Agent": USER_AGENT},
            timeout=30,
            follow_redirects=True,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        logger.warning("arXiv 抓取失败：%s", exc)
        return {"ok": False, "message": f"arXiv 抓取失败：{exc}", "created": 0}

    feed = feedparser.parse(response.content)
    if feed.bozo and not feed.entries:
        return {"ok": False, "message": "arXiv 返回内容无法解析", "created": 0}

    existing_ids = set(db.scalars(select(Paper.arxiv_id)).all())
    created = 0
    llm_budget = LLM_SUMMARY_LIMIT
    feed_ids: set[str] = set()
    for entry in feed.entries:
        raw_id = str(entry.get("id", ""))
        arxiv_id = raw_id.rsplit("/", 1)[-1].split("v")[0]
        if not arxiv_id:
            continue
        feed_ids.add(arxiv_id)
        if arxiv_id in existing_ids:
            continue
        title = _clean(entry.get("title", "未命名论文"))
        abstract = _clean(entry.get("summary", ""))
        authors = ", ".join(_clean(author.get("name", "")) for author in entry.get("authors", []))[
            :500
        ]
        published = _parse_dt(entry.get("published_parsed"))
        link = str(entry.get("link", raw_id))
        title_zh = ""
        if llm_budget > 0:
            title_zh, summary = summarize_paper_bilingual(title, abstract, authors)
            tags = suggest_tags(title, abstract)
            llm_budget -= 1
        else:
            summary = abstract[:300] + ("…" if len(abstract) > 300 else "")
            tags = "arXiv,cs.AI"

        db.add(
            Paper(
                arxiv_id=arxiv_id,
                title=title,
                title_zh=title_zh,
                authors=authors,
                abstract=abstract,
                summary=summary,
                url=link,
                published_at=published,
                fetched_at=datetime.now(),
                tags=tags[:200],
                category="frontier",
                source="arxiv",
                published_date=published.date() if published else None,
            )
        )
        existing_ids.add(arxiv_id)
        created += 1

    db.commit()
    purged = purge_stale_frontier_papers(db, feed_ids) if feed.entries else 0
    logger.info("arXiv 抓取完成：新增 %s 篇，清理历史论文 %s 篇", created, purged)
    message = f"arXiv 抓取完成，新增 {created} 篇论文"
    if purged:
        message += f"，清理历史论文 {purged} 篇"
    return {
        "ok": True,
        "created": created,
        "purged": purged,
        "fetched": len(feed.entries),
        "message": message,
    }


def _comment_url(entry: Any) -> str:
    direct = entry.get("comments") or entry.get("comment_url")
    if direct:
        return str(direct)
    for link in entry.get("links", []) or []:
        if link.get("rel") in {"replies", "reply"}:
            return str(link.get("href", ""))
    return ""


def _feed_items(feed: Any, source: str) -> list[dict]:
    items = []
    for entry in feed.entries[:MAX_RSS_PER_FEED]:
        link = str(entry.get("link", ""))
        title = _clean(entry.get("title", ""))
        if not link or not title:
            continue
        content = entry.get("summary", "") or entry.get("description", "")
        items.append(
            {
                "source": source,
                "title": title[:500],
                "link": link[:800],
                "comment_url": _comment_url(entry)[:800],
                "raw_summary": _clean(content)[:1500],
                "published_at": _parse_dt(entry.get("published_parsed")),
            }
        )
    return items


def _feed_urls(db: Session) -> list[str]:
    db_urls = db.scalars(select(FeedSource.url).where(FeedSource.enabled.is_(True))).all()
    return list(dict.fromkeys([*settings.rss_feed_list, *db_urls]))


def fetch_rss(db: Session) -> dict:
    feeds = _feed_urls(db)
    if not feeds:
        return {"ok": False, "message": "未配置 RSS 订阅源", "created": 0}

    existing_links = set(db.scalars(select(NewsItem.link)).all())
    created = 0
    failures: list[str] = []

    for url in feeds:
        try:
            response = httpx.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=25,
                follow_redirects=True,
            )
            response.raise_for_status()
            feed = feedparser.parse(response.content)
            source = _clean(feed.feed.get("title", url))[:100]
            for item in _feed_items(feed, source):
                if item["link"] in existing_links:
                    continue
                summary = item["raw_summary"][:300]
                db.add(
                    NewsItem(
                        source=item["source"],
                        title=item["title"],
                        link=item["link"],
                        summary=summary,
                        comment_url=item["comment_url"],
                        published_at=item["published_at"],
                        fetched_at=datetime.now(),
                        digest_date=today(),
                    )
                )
                existing_links.add(item["link"])
                created += 1
        except httpx.HTTPError as exc:
            logger.warning("RSS 抓取失败 [%s]：%s", url, exc)
            failures.append(url)

    db.commit()

    message = f"RSS 聚合完成，新增 {created} 条资讯"
    if failures:
        message += f"，{len(failures)} 个源抓取失败"
    return {"ok": True, "created": created, "failures": failures, "message": message}


def fetch_hn_news(db: Session) -> dict:
    """抓取 Hacker News 近几天的 AI 热门讨论，按热度保留前 N 条。"""
    existing_links = set(db.scalars(select(NewsItem.link)).all())
    cutoff = int((datetime.now() - timedelta(days=settings.news_hn_lookback_days)).timestamp())
    failures: list[str] = []
    candidates: dict[str, dict] = {}

    for query in HN_QUERIES:
        params = {
            "query": query,
            "tags": "story",
            "numericFilters": f"created_at_i>{cutoff},points>{settings.news_hn_min_points}",
            "hitsPerPage": 20,
        }
        try:
            response = httpx.get(
                HN_SEARCH_API,
                params=params,
                headers={"User-Agent": USER_AGENT},
                timeout=25,
            )
            response.raise_for_status()
            hits = response.json().get("hits", [])
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Hacker News 抓取失败 [%s]：%s", query, exc)
            failures.append(f"HN:{query}")
            continue

        for hit in hits:
            hn_id = str(hit.get("objectID") or "")
            title = _clean(hit.get("title") or "")
            if not hn_id or not title:
                continue
            link = (hit.get("url") or f"https://news.ycombinator.com/item?id={hn_id}")[:800]
            if link in existing_links or link in candidates:
                continue
            candidates[link] = {
                "hn_id": hn_id,
                "title": title,
                "link": link,
                "points": int(hit.get("points") or 0),
                "comments": int(hit.get("num_comments") or 0),
                "created_at": hit.get("created_at"),
            }

    selected = sorted(
        candidates.values(),
        key=lambda item: item["points"] + item["comments"] * 2,
        reverse=True,
    )[: settings.news_hn_limit]
    for item in selected:
        points, comments = item["points"], item["comments"]
        db.add(
            NewsItem(
                source="Hacker News",
                title=item["title"][:500],
                link=item["link"],
                summary=f"{points} 分 · {comments} 条讨论",
                summary_zh=f"{points} 分 · {comments} 条讨论",
                comment_url=f"https://news.ycombinator.com/item?id={item['hn_id']}",
                published_at=_parse_iso_dt(item["created_at"]),
                fetched_at=datetime.now(),
                digest_date=today(),
                section=classify_section(item["title"], default="other"),
                heat_score=points + comments * 2,
                metrics=json.dumps(
                    {"points": points, "comments": comments, "hn_id": item["hn_id"]},
                    ensure_ascii=False,
                ),
            )
        )

    db.commit()
    return {
        "ok": True,
        "created": len(selected),
        "failures": failures,
        "message": f"Hacker News 新增 {len(selected)} 条讨论",
    }


def fetch_github_skills(db: Session) -> dict:
    """抓取近期活跃的 Claude Skills / MCP 项目，按 star 保留前 N 个。"""
    existing_links = set(db.scalars(select(NewsItem.link)).all())
    active_after = datetime.now() - timedelta(days=settings.news_github_active_days)
    failures: list[str] = []
    candidates: dict[str, dict] = {}

    for query in GITHUB_SKILL_QUERIES:
        params = {"q": query, "sort": "stars", "order": "desc", "per_page": 10}
        try:
            response = httpx.get(
                GITHUB_SEARCH_API,
                params=params,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/vnd.github+json",
                },
                timeout=25,
            )
            response.raise_for_status()
            items = response.json().get("items", [])
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("GitHub 抓取失败 [%s]：%s", query, exc)
            failures.append(f"GitHub:{query}")
            continue

        for repo in items:
            full_name = _clean(repo.get("full_name") or "")
            link = (repo.get("html_url") or "")[:800]
            if not full_name or not link or link in existing_links or link in candidates:
                continue
            stars = int(repo.get("stargazers_count") or 0)
            pushed_at = _parse_iso_dt(repo.get("pushed_at"))
            if stars < settings.news_github_min_stars:
                continue
            if pushed_at is not None and pushed_at < active_after:
                continue
            candidates[link] = {
                "full_name": full_name,
                "link": link,
                "description": _clean(repo.get("description") or "")[:300],
                "stars": stars,
                "pushed_at": pushed_at,
                "pushed_raw": repo.get("pushed_at") or "",
                "language": repo.get("language") or "",
            }

    selected = sorted(candidates.values(), key=lambda item: item["stars"], reverse=True)[
        : settings.news_github_limit
    ]
    for item in selected:
        db.add(
            NewsItem(
                source="GitHub",
                title=item["full_name"][:500],
                link=item["link"],
                summary=item["description"],
                published_at=item["pushed_at"],
                fetched_at=datetime.now(),
                digest_date=today(),
                section="skill",
                heat_score=item["stars"],
                metrics=json.dumps(
                    {
                        "stars": item["stars"],
                        "language": item["language"],
                        "pushed_at": item["pushed_raw"],
                    },
                    ensure_ascii=False,
                ),
            )
        )

    db.commit()
    return {
        "ok": True,
        "created": len(selected),
        "failures": failures,
        "message": f"GitHub 新增 {len(selected)} 个 Skills 项目",
    }


def fetch_hf_models(db: Session) -> dict:
    """抓取 Hugging Face 当前趋势模型。"""
    existing_links = set(db.scalars(select(NewsItem.link)).all())
    try:
        response = httpx.get(
            HF_MODELS_API,
            params={"sort": "trendingScore", "direction": -1, "limit": 10},
            headers={"User-Agent": USER_AGENT},
            timeout=25,
        )
        response.raise_for_status()
        models = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Hugging Face 热门模型抓取失败：%s", exc)
        return {"ok": False, "created": 0, "message": f"Hugging Face 抓取失败：{exc}"}
    if not isinstance(models, list):
        return {"ok": False, "created": 0, "message": "Hugging Face 返回格式异常"}

    created = 0
    for model in models:
        model_id = _clean(str(model.get("id") or ""))
        if not model_id:
            continue
        link = f"https://huggingface.co/{model_id}"[:800]
        if link in existing_links:
            continue
        likes = int(model.get("likes") or 0)
        downloads = int(model.get("downloads") or 0)
        trend = model.get("trendingScore")
        db.add(
            NewsItem(
                source="Hugging Face",
                title=model_id[:500],
                link=link,
                summary=f"likes {likes} · downloads {downloads}",
                fetched_at=datetime.now(),
                digest_date=today(),
                section="model",
                heat_score=int(trend) if trend else likes,
                metrics=json.dumps(
                    {"likes": likes, "downloads": downloads},
                    ensure_ascii=False,
                ),
            )
        )
        existing_links.add(link)
        created += 1

    db.commit()
    return {
        "ok": True,
        "created": created,
        "message": f"Hugging Face 新增 {created} 个模型",
    }


def translate_daily_news(db: Session) -> int:
    """把当天新增的英文资讯翻译成中文，各栏目均匀分配名额。"""
    start = datetime.combine(today(), datetime.min.time())
    per_section = max(1, settings.news_translate_limit // 5)
    items: list[NewsItem] = []
    for section in (*NEWS_SECTIONS, "other"):
        rows = db.scalars(
            select(NewsItem)
            .where(
                NewsItem.fetched_at >= start,
                NewsItem.section == section,
                NewsItem.title_zh == "",
            )
            .order_by(NewsItem.heat_score.desc(), NewsItem.fetched_at.desc())
            .limit(per_section)
        ).all()
        items.extend(rows)
    translated = 0
    for item in items:
        if not re.search(r"[A-Za-z]", item.title):
            continue
        title_zh, summary_zh = translate_news_bilingual(item.title, item.source, item.summary)
        if not title_zh and not summary_zh:
            continue
        item.title_zh = (title_zh or item.title_zh)[:500]
        item.summary_zh = summary_zh or item.summary_zh
        translated += 1
    db.commit()
    return translated


def _fetch_hn_comments(hn_id: str, max_comments: int = 12) -> str:
    try:
        response = httpx.get(
            f"{HN_ITEM_API}/{hn_id}",
            headers={"User-Agent": USER_AGENT},
            timeout=25,
        )
        response.raise_for_status()
        data = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Hacker News 评论抓取失败 [%s]：%s", hn_id, exc)
        return ""

    texts: list[str] = []
    for child in data.get("children") or []:
        raw = child.get("text") or ""
        if not raw:
            continue
        plain = _clean(html.unescape(re.sub(r"<[^>]+>", " ", raw)))
        if len(plain) < 20:
            continue
        texts.append(f"- {plain[:600]}")
        if len(texts) >= max_comments:
            break
    return "\n".join(texts)


def analyze_hot_news(db: Session) -> int:
    """对当天热度最高的 HN 讨论做结构化评论分析。"""
    start = datetime.combine(today(), datetime.min.time())
    items = db.scalars(
        select(NewsItem)
        .where(
            NewsItem.fetched_at >= start,
            NewsItem.source == "Hacker News",
            NewsItem.analysis == "",
        )
        .order_by(NewsItem.heat_score.desc())
        .limit(settings.news_analysis_limit)
    ).all()
    analyzed = 0
    for item in items:
        hn_id = str(item.metrics_data.get("hn_id") or "")
        if not hn_id:
            continue
        comments = _fetch_hn_comments(hn_id)
        if not comments:
            continue
        analysis = analyze_news_discussion(item.title, comments)
        if not analysis:
            continue
        item.analysis = json.dumps(analysis, ensure_ascii=False)
        analyzed += 1
    db.commit()
    return analyzed


def prune_daily_news(db: Session) -> dict[str, int]:
    """清理过期资讯：只保留今天抓取的条目和收藏，旧日报一并删除。"""
    start_of_today = datetime.combine(today(), datetime.min.time())
    items_deleted = max(
        db.execute(
            delete(NewsItem).where(
                NewsItem.favorite.is_(False),
                NewsItem.fetched_at < start_of_today,
            )
        ).rowcount
        or 0,
        0,
    )
    digests_deleted = max(
        db.execute(delete(NewsDigest).where(NewsDigest.digest_date < today())).rowcount or 0,
        0,
    )
    db.commit()
    if items_deleted or digests_deleted:
        logger.info("资讯清理：删除 %s 条旧资讯、%s 份旧日报", items_deleted, digests_deleted)
    return {"items": items_deleted, "digests": digests_deleted}


def fetch_news_daily(db: Session) -> dict:
    """每日资讯流水线：多源抓取 → 中文翻译 → 评论分析 → 清理旧资讯。"""
    steps = (
        ("RSS", fetch_rss),
        ("Hacker News", fetch_hn_news),
        ("GitHub", fetch_github_skills),
        ("Hugging Face", fetch_hf_models),
    )
    results: dict[str, dict] = {}
    created = 0
    failures: list[str] = []
    for label, fetcher in steps:
        try:
            result = fetcher(db)
        except Exception as exc:  # 单个源失败不影响其他源
            logger.exception("%s 抓取异常：%s", label, exc)
            results[label] = {"ok": False, "created": 0, "failures": [label]}
            failures.append(label)
            continue
        results[label] = result
        created += int(result.get("created") or 0)
        failures.extend(result.get("failures") or [])

    translated = translate_daily_news(db)
    analyzed = analyze_hot_news(db)
    pruned = prune_daily_news(db)

    parts = [f"新增 {created} 条资讯"]
    if translated:
        parts.append(f"中文翻译 {translated} 条")
    if analyzed:
        parts.append(f"评论分析 {analyzed} 条")
    if pruned["items"]:
        parts.append(f"清理 {pruned['items']} 条旧资讯")
    if pruned["digests"]:
        parts.append(f"清理 {pruned['digests']} 份旧日报")
    if failures:
        parts.append(f"{len(failures)} 个源失败")
    return {
        "ok": True,
        "created": created,
        "translated": translated,
        "analyzed": analyzed,
        "pruned": pruned,
        "failures": failures,
        "details": results,
        "message": "资讯更新完成：" + "；".join(parts),
    }


def build_daily_digest(db: Session) -> str:
    start = datetime.combine(today(), datetime.min.time())
    items: list[NewsItem] = []
    for key in NEWS_SECTIONS:
        rows = db.scalars(
            select(NewsItem)
            .where(NewsItem.fetched_at >= start, NewsItem.section == key)
            .order_by(NewsItem.heat_score.desc(), NewsItem.published_at.desc())
            .limit(3)
        ).all()
        items.extend(rows)
    if not items:
        items = list(
            db.scalars(
                select(NewsItem)
                .where(NewsItem.fetched_at >= start)
                .order_by(NewsItem.fetched_at.desc())
                .limit(5)
            ).all()
        )
    if not items:
        return ""
    payload = [
        {
            "section": item.section_label,
            "source": item.source,
            "title": item.display_title,
            "summary": item.display_summary,
            "heat": item.heat_score,
        }
        for item in items
    ]
    content = generate_daily_digest(payload)
    title = f"{today().month} 月 {today().day} 日 AI 前沿简报"
    digest = db.scalar(select(NewsDigest).where(NewsDigest.digest_date == today()))
    if digest:
        digest.title = title
        digest.content = content
        digest.item_count = len(items)
    else:
        db.add(
            NewsDigest(
                digest_date=today(),
                title=title,
                content=content,
                item_count=len(items),
            )
        )
    db.commit()
    return "今日简报已更新"


def refresh_news_summary(db: Session, item: NewsItem) -> str:
    """按需为单条资讯生成 LLM 精简摘要。"""
    summary = summarize_news(item.title, item.source, item.summary)
    item.summary = summary
    db.commit()
    return summary
