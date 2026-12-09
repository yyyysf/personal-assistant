"""智能体学习路线：在科研学习页以实操任务形式展示。"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models import LearningItem, LearningTrack

AGENT_CATEGORY = "agent"
AGENT_TRACK_TITLE = "智能体开发 4 周实操路线"
AGENT_TRACK_DESCRIPTION = (
    "从 LLM 调用、工具调用和 Agent 循环开始，逐步加入混合 RAG、MCP、科研画像与供需匹配。"
)

AGENT_ROADMAP = [
    {
        "label": "第 1 周 · Agent 最小闭环",
        "goal": "跑通 LLM 调用、工具调用和 Agent 循环",
        "tasks": [
            (
                "Day 1：跑通 LLM API 与流式对话",
                "建 agent-lab，调通 DeepSeek/OpenAI 兼容接口，做出 /chat 接口。",
                "",
            ),
            (
                "Day 2：实现单轮工具调用",
                "定义时间、计算器工具，完成 tool_calls → 执行 → 结果回填。",
                "",
            ),
            (
                "Day 3：实现 Agent 循环",
                "最多 5 步，处理错误，跑通多步任务；参考 Agent Runtime 示例。",
                "",
            ),
            (
                "Day 4：加入记忆与状态",
                "多轮 messages、摘要压缩、最大步数、超时与重试。",
                "",
            ),
            (
                "Day 5：部署成 FastAPI 服务",
                "包成 /chat 服务，写 Dockerfile，在服务器上 curl 验证。",
                "",
            ),
        ],
    },
    {
        "label": "第 2 周 · RAG 与混合检索",
        "goal": "从 BM25 到向量检索，做出带引用的混合 RAG",
        "tasks": [
            (
                "Day 6：准备语料与分块",
                "30 篇论文/笔记，清洗、500 字分块、80 字重叠、补元数据。",
                "",
            ),
            (
                "Day 7：实现 BM25 检索",
                "jieba 分词 + 结构化过滤，跑 20 条 query 看召回。",
                "",
            ),
            (
                "Day 8：实现向量检索",
                "embedding + pgvector/Qdrant，建索引，对比 BM25。",
                "",
            ),
            (
                "Day 9：混合检索与引用",
                "RRF 融合 + 重排 + 上下文拼装，答案带来源。",
                "",
            ),
            (
                "Day 10：RAG 评测",
                "30 条 QA，算 Recall@5/10、MRR，做错误分析。",
                "",
            ),
        ],
    },
    {
        "label": "第 3 周 · MCP 与科研画像",
        "goal": "把检索封装成工具，跑通 MCP 与教师画像",
        "tasks": [
            (
                "Day 11：写 MCP server（stdio）",
                "暴露 search/read/query 三个工具，用 MCP client 调通。",
                "https://modelcontextprotocol.io/specification",
            ),
            (
                "Day 12：MCP HTTP + JWT",
                "改 Streamable HTTP，加 Bearer/JWT，部署远程 MCP。",
                "",
            ),
            (
                "Day 13：多步 Agent",
                "检索→详情→对比→引用，支持并行工具和失败重试。",
                "",
            ),
            (
                "Day 14：数据模型与实体对齐",
                "六类成果 + 教师 + 企业需求，做 50 条脱敏种子数据。",
                "",
            ),
            (
                "Day 15：教师画像 + 匹配 v1",
                "聚合研究方向/成果/趋势/合作，需求解析 + 多特征打分。",
                "",
            ),
        ],
    },
    {
        "label": "第 4 周 · 图谱、编排与评测",
        "goal": "补齐图谱特征、智能体编排和评测闭环",
        "tasks": [
            (
                "Day 16：知识图谱",
                "NetworkX 建教师—成果—学院—企业图，图谱检索接回 RAG。",
                "",
            ),
            (
                "Day 17：图谱特征 + 匹配报告",
                "图谱关联度并入打分，输出证据列表和匹配理由。",
                "",
            ),
            (
                "Day 18：规划器—执行器—反思器",
                "任务拆解、并行调用、结果校验，端到端串联。",
                "",
            ),
            (
                "Day 19：评测与消融",
                "30 QA + 20 对供需样本，对比 BM25/向量/混合/+图谱。",
                "",
            ),
            (
                "Day 20：LobeHub 走读与改造",
                "读 agent-runtime、Njupt 工具、KB RAG，做一个小改动。",
                "",
            ),
        ],
    },
]

PHASE_ORDER = {phase["label"]: index for index, phase in enumerate(AGENT_ROADMAP)}


def ensure_agent_track(db: Session) -> LearningTrack:
    """获取智能体学习路线；首次访问时创建路线和 20 个实操任务。"""
    track = db.scalar(select(LearningTrack).where(LearningTrack.category == AGENT_CATEGORY))
    if track is not None:
        return track

    track = LearningTrack(
        category=AGENT_CATEGORY,
        title=AGENT_TRACK_TITLE,
        description=AGENT_TRACK_DESCRIPTION,
        progress=0,
    )
    db.add(track)
    db.flush()
    for phase in AGENT_ROADMAP:
        for title, description, resource_url in phase["tasks"]:
            db.add(
                LearningItem(
                    track_id=track.id,
                    title=title,
                    description=description,
                    resource_url=resource_url,
                    resource_urls="[]",
                    phase=phase["label"],
                )
            )
    db.commit()
    db.refresh(track)
    return track


__all__ = [
    "AGENT_CATEGORY",
    "AGENT_ROADMAP",
    "AGENT_TRACK_DESCRIPTION",
    "AGENT_TRACK_TITLE",
    "PHASE_ORDER",
    "ensure_agent_track",
]
