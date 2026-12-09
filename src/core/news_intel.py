"""资讯栏目分类：用关键词把条目归入模型、智能体、Skills 与使用技巧。"""

SECTION_KEYWORDS: dict[str, tuple[str, ...]] = {
    "skill": (
        "skill",
        "mcp",
        "plugin",
        "add-on",
        "toolkit",
        "技能",
        "插件",
        "工具",
    ),
    "workflow": (
        "tutorial",
        "guide",
        "how to",
        "workflow",
        "prompt",
        "best practice",
        "tips",
        "教程",
        "工作流",
        "技巧",
        "实战",
    ),
    "agent": (
        "agent",
        "agentic",
        "autonomous",
        "copilot",
        "coding agent",
        "computer use",
        "browser use",
        "智能体",
        "自动化",
    ),
    "model": (
        "llm",
        "model",
        "gpt",
        "claude",
        "gemini",
        "llama",
        "mistral",
        "qwen",
        "deepseek",
        "grok",
        "nano banana",
        "benchmark",
        "context window",
        "pricing",
        "模型",
        "发布",
        "推理",
    ),
}

SECTION_PRIORITY = ("skill", "workflow", "agent", "model")


def classify_section(title: str, summary: str = "", default: str = "other") -> str:
    """按关键词命中数分类；同分时按 skill > workflow > agent > model 优先。"""
    text = f"{title} {summary}".lower()
    best_section = ""
    best_score = 0
    for section in SECTION_PRIORITY:
        score = sum(1 for keyword in SECTION_KEYWORDS[section] if keyword in text)
        if score > best_score:
            best_score = score
            best_section = section
    return best_section or default


__all__ = ["SECTION_KEYWORDS", "SECTION_PRIORITY", "classify_section"]
