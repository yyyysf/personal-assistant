"""前沿资讯栏目分类与结构化字段测试。"""

from src.core.db import SessionLocal
from src.core.news_intel import classify_section
from src.models import NewsItem


def test_classify_section_cases():
    assert classify_section("Claude Skills: build your own") == "skill"
    assert classify_section("New GPT-5 model released") == "model"
    assert classify_section("Building an autonomous agent") == "agent"
    assert classify_section("AI workflow tutorial") == "workflow"
    assert classify_section("Nano Banana 3") == "model"
    assert classify_section("Random story") == "other"


def test_news_item_parses_json_fields():
    item = NewsItem(
        title="标题",
        link="https://example.com/item",
        section="agent",
        metrics='{"points": 100, "comments": 20}',
        analysis='{"verdict": "值得关注"}',
    )
    assert item.metrics_data == {"points": 100, "comments": 20}
    assert item.analysis_data == {"verdict": "值得关注"}
    assert item.section_label == "智能体口碑"


def test_news_item_handles_bad_json():
    item = NewsItem(title="标题", link="https://example.com/bad", metrics="not-json", analysis="")
    assert item.metrics_data == {}
    assert item.analysis_data == {}
    assert item.section_label == "行业动态"


def test_news_section_filter_and_labels(client):
    with SessionLocal() as db:
        db.add_all(
            [
                NewsItem(
                    source="Hacker News",
                    title="Agent story",
                    link="https://example.com/agent-story",
                    section="agent",
                    heat_score=120,
                ),
                NewsItem(
                    source="GitHub",
                    title="skill repo",
                    link="https://example.com/skill-repo",
                    section="skill",
                    heat_score=80,
                ),
            ]
        )
        db.commit()

    response = client.get("/api/v1/news?section=agent")
    data = response.json()["data"]
    assert [item["title"] for item in data] == ["Agent story"]
    assert data[0]["section_label"] == "智能体口碑"
    assert data[0]["heat_score"] == 120


def test_news_page_renders_section_tabs(client):
    response = client.get("/news")
    assert response.status_code == 200
    for label in ("模型雷达", "智能体口碑", "Claude Skills", "AI 使用技巧"):
        assert label in response.text
