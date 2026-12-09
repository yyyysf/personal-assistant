"""科研板块页面：arXiv 抓取、中文摘要、Zotero 导入、收藏与阅读笔记。"""

from datetime import datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from src.api.common import recalculate_progress
from src.api.deps import get_db, render, render_partial
from src.api.pagination import paginate
from src.core.agent_learning import (
    AGENT_ROADMAP,
    PHASE_ORDER,
    ensure_agent_track,
)
from src.core.taxonomy import all_tags, tag_filter
from src.core.time_utils import today
from src.core.zotero import ZoteroError, import_paper
from src.llm.assistant import summarize_paper_bilingual
from src.models import PAPER_CATEGORIES, LearningItem, Paper
from src.scheduler.fetchers import fetch_arxiv

router = APIRouter()
REFRESH = {"HX-Trigger": '{"list:refresh": true}'}
MODAL_DONE = {"HX-Trigger": '{"modal:close": true, "list:refresh": true}'}


def _stats(db: Session) -> dict:
    return {
        "total": db.scalar(select(func.count()).select_from(Paper)) or 0,
        "read": db.scalar(
            select(func.count()).select_from(Paper).where(Paper.read_status == "read")
        )
        or 0,
        "imported": db.scalar(
            select(func.count()).select_from(Paper).where(Paper.imported_to_zotero.is_(True))
        )
        or 0,
    }


def _category_counts(db: Session) -> dict[str, int]:
    counts = {"all": db.scalar(select(func.count()).select_from(Paper)) or 0}
    for key in PAPER_CATEGORIES:
        counts[key] = (
            db.scalar(select(func.count()).select_from(Paper).where(Paper.category == key)) or 0
        )
    return counts


def _agent_context(db: Session) -> dict:
    track = ensure_agent_track(db)
    grouped: dict[str, list[LearningItem]] = {}
    for item in track.items:
        grouped.setdefault(item.phase or "路线任务", []).append(item)

    phases = []
    for label, items in sorted(grouped.items(), key=lambda pair: PHASE_ORDER.get(pair[0], 999)):
        items.sort(key=lambda item: item.id)
        goal = next((phase["goal"] for phase in AGENT_ROADMAP if phase["label"] == label), "")
        phases.append(
            {
                "label": label,
                "goal": goal,
                "items": items,
                "done": sum(1 for item in items if item.status == "done"),
                "total": len(items),
            }
        )

    agent_papers = db.scalars(
        select(Paper).where(Paper.category == "agent").order_by(Paper.fetched_at.desc())
    ).all()
    return {
        "agent_track": track,
        "agent_phases": phases,
        "agent_done": sum(1 for item in track.items if item.status == "done"),
        "agent_total": len(track.items),
        "agent_progress": track.progress,
        "agent_papers": list(agent_papers),
    }


def research_context(
    db: Session,
    read: str = "",
    zotero: str = "",
    tag: str = "",
    favorite: str = "",
    category: str = "",
    q: str = "",
    page: int = 1,
) -> dict:
    if category not in PAPER_CATEGORIES:
        category = "frontier"
    stmt = select(Paper)
    if category in PAPER_CATEGORIES:
        stmt = stmt.where(Paper.category == category)
    if read in {"read", "unread"}:
        stmt = stmt.where(Paper.read_status == read)
    if zotero == "imported":
        stmt = stmt.where(Paper.imported_to_zotero.is_(True))
    elif zotero == "pending":
        stmt = stmt.where(Paper.imported_to_zotero.is_(False))
    if tag:
        stmt = stmt.where(tag_filter(Paper.tags, tag))
    if favorite:
        stmt = stmt.where(Paper.favorite.is_(True))
    if q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Paper.title.ilike(pattern),
                Paper.title_zh.ilike(pattern),
                Paper.authors.ilike(pattern),
                Paper.summary.ilike(pattern),
                Paper.tags.ilike(pattern),
            )
        )
    page_data = paginate(db, stmt.order_by(Paper.fetched_at.desc(), Paper.id.desc()), page)
    return {
        "papers": page_data["items"],
        "page_data": page_data,
        "stats": _stats(db),
        "tag_options": all_tags(db, "paper"),
        "categories": PAPER_CATEGORIES,
        "category_counts": _category_counts(db),
        "filters": {
            "read": read,
            "zotero": zotero,
            "tag": tag,
            "favorite": favorite,
            "category": category,
            "q": q,
        },
        "notice": "",
        "error": "",
        **_agent_context(db),
    }


def _list_response(
    request: Request,
    db: Session,
    read: str = "",
    zotero: str = "",
    tag: str = "",
    favorite: str = "",
    category: str = "",
    q: str = "",
    page: int = 1,
    notice: str = "",
    error: str = "",
) -> HTMLResponse:
    context = research_context(
        db,
        read=read,
        zotero=zotero,
        tag=tag,
        favorite=favorite,
        category=category,
        q=q,
        page=page,
    )
    context["notice"] = notice
    context["error"] = error
    return render_partial(request, "partials/research_list.html", context)


@router.get("/research", response_class=HTMLResponse)
def research_page(
    request: Request,
    read: str = "",
    zotero: str = "",
    tag: str = "",
    favorite: str = "",
    category: str = "",
    q: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    context = research_context(
        db,
        read=read,
        zotero=zotero,
        tag=tag,
        favorite=favorite,
        category=category,
        q=q,
        page=page,
    )
    return render(request, "research.html", context, active="research")


@router.get("/research/list", response_class=HTMLResponse)
def research_list(
    request: Request,
    read: str = "",
    zotero: str = "",
    tag: str = "",
    favorite: str = "",
    category: str = "",
    q: str = "",
    page: int = 1,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    return _list_response(
        request,
        db,
        read=read,
        zotero=zotero,
        tag=tag,
        favorite=favorite,
        category=category,
        q=q,
        page=page,
    )


@router.post("/research/fetch", response_class=HTMLResponse)
def research_fetch(
    request: Request,
    read: str = Form(""),
    zotero: str = Form(""),
    tag: str = Form(""),
    favorite: str = Form(""),
    category: str = Form(""),
    q: str = Form(""),
    page: int = Form(1),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    result = fetch_arxiv(db)
    return _list_response(
        request,
        db,
        read=read,
        zotero=zotero,
        tag=tag,
        favorite=favorite,
        category=category,
        q=q,
        page=page,
        notice=result.get("message", "") if result.get("ok") else "",
        error="" if result.get("ok") else result.get("message", "抓取失败"),
    )


@router.post("/research/agent/items/{item_id}/toggle", response_class=HTMLResponse)
def research_agent_toggle(
    item_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    track = ensure_agent_track(db)
    item = db.get(LearningItem, item_id)
    if item is None or item.track_id != track.id:
        raise HTTPException(status_code=404, detail="学习任务不存在")
    if item.status == "done":
        item.status = "todo"
        item.completed_at = None
        item.mastery = 0
    else:
        item.status = "done"
        item.completed_at = datetime.now()
        item.mastery = max(item.mastery, 80)
    recalculate_progress(track)
    db.commit()
    return render_partial(request, "partials/agent_roadmap.html", _agent_context(db))


def _get_paper(db: Session, paper_id: int) -> Paper:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise HTTPException(status_code=404, detail="论文不存在")
    return paper


def _paper_form_context(db: Session, **extra) -> dict:
    return {
        "paper": None,
        "categories": PAPER_CATEGORIES,
        "tag_options": all_tags(db, "paper"),
        "error": "",
        "form": {},
        **extra,
    }


@router.get("/research/papers/new", response_class=HTMLResponse)
def research_new_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return render_partial(request, "partials/modals/paper_form.html", _paper_form_context(db))


@router.post("/research/papers/new", response_class=HTMLResponse)
def research_create(
    request: Request,
    title: str = Form(""),
    url: str = Form(""),
    summary: str = Form(""),
    category: str = Form("frontier"),
    tags: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    form = {
        "title": title.strip()[:500],
        "url": url.strip()[:500],
        "summary": summary.strip(),
        "category": category,
        "tags": tags.strip()[:300],
    }
    error = ""
    if not form["title"]:
        error = "标题不能为空"
    elif form["url"] and not form["url"].startswith(("http://", "https://")):
        error = "链接必须以 http:// 或 https:// 开头"
    if error:
        return render_partial(
            request,
            "partials/modals/paper_form.html",
            _paper_form_context(db, error=error, form=form),
        )
    if form["category"] not in PAPER_CATEGORIES:
        form["category"] = "frontier"
    paper = Paper(
        arxiv_id=f"manual-{uuid4().hex}",
        title=form["title"],
        url=form["url"],
        summary=form["summary"],
        tags=form["tags"],
        category=form["category"],
        source="manual",
        published_at=datetime.now(),
        fetched_at=datetime.now(),
        published_date=today(),
    )
    db.add(paper)
    db.commit()
    return HTMLResponse("", headers=MODAL_DONE)


@router.post("/research/papers/{paper_id}/summarize", response_class=HTMLResponse)
def research_summarize(paper_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    paper = _get_paper(db, paper_id)
    title_zh, summary = summarize_paper_bilingual(paper.title, paper.abstract, paper.authors)
    if title_zh:
        paper.title_zh = title_zh
    paper.summary = summary
    db.commit()
    return HTMLResponse("", headers=REFRESH)


@router.post("/research/papers/{paper_id}/zotero", response_class=HTMLResponse)
def research_zotero(paper_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    paper = _get_paper(db, paper_id)
    try:
        import_paper(db, paper)
    except ZoteroError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return HTMLResponse("", headers=REFRESH)


@router.post("/research/papers/{paper_id}/read", response_class=HTMLResponse)
def research_toggle_read(paper_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    paper = _get_paper(db, paper_id)
    if paper.read_status == "read":
        paper.read_status = "unread"
        paper.read_at = None
    else:
        paper.read_status = "read"
        paper.read_at = paper.read_at or datetime.now()
    db.commit()
    return HTMLResponse("", headers=REFRESH)


@router.post("/research/papers/{paper_id}/favorite", response_class=HTMLResponse)
def research_toggle_favorite(paper_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    paper = _get_paper(db, paper_id)
    paper.favorite = not paper.favorite
    db.commit()
    return HTMLResponse("", headers=REFRESH)


@router.post("/research/papers/{paper_id}/delete", response_class=HTMLResponse)
def research_delete(paper_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    paper = _get_paper(db, paper_id)
    db.delete(paper)
    db.commit()
    return HTMLResponse("", headers=MODAL_DONE)


@router.get("/research/papers/{paper_id}/detail", response_class=HTMLResponse)
def research_detail(paper_id: int, request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return render_partial(
        request, "partials/modals/paper_detail.html", {"paper": _get_paper(db, paper_id)}
    )


@router.get("/research/papers/{paper_id}/edit", response_class=HTMLResponse)
def research_edit_form(
    paper_id: int, request: Request, db: Session = Depends(get_db)
) -> HTMLResponse:
    return render_partial(
        request,
        "partials/modals/paper_form.html",
        {
            "paper": _get_paper(db, paper_id),
            "categories": PAPER_CATEGORIES,
            "tag_options": all_tags(db, "paper"),
            "error": "",
            "form": {},
        },
    )


@router.post("/research/papers/{paper_id}/edit", response_class=HTMLResponse)
def research_edit(
    paper_id: int,
    request: Request,
    title: str = Form(""),
    url: str = Form(""),
    title_zh: str = Form(""),
    summary: str = Form(""),
    tags: str = Form(""),
    category: str = Form("frontier"),
    read_status: str = Form("unread"),
    favorite: str = Form(""),
    db: Session = Depends(get_db),
) -> HTMLResponse:
    paper = _get_paper(db, paper_id)
    if paper.source == "manual":
        clean_title = title.strip()[:500]
        if clean_title:
            paper.title = clean_title
        clean_url = url.strip()[:500]
        if not clean_url or clean_url.startswith(("http://", "https://")):
            paper.url = clean_url
    if read_status not in {"read", "unread"}:
        read_status = paper.read_status
    paper.title_zh = title_zh.strip()[:500]
    paper.summary = summary.strip()
    paper.tags = tags.strip()[:300]
    if category in PAPER_CATEGORIES:
        paper.category = category
    paper.favorite = bool(favorite)
    if read_status == "read" and paper.read_status != "read":
        paper.read_at = datetime.now()
    if read_status == "unread":
        paper.read_at = None
    paper.read_status = read_status
    db.commit()
    return HTMLResponse("", headers=MODAL_DONE)
