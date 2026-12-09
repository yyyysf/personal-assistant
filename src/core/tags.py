"""标签文本工具：标准化与长度控制。"""

TAG_MAX_LENGTH = 30
TAGS_MAX_LENGTH = 200


def clean_tag(name: str) -> str:
    return " ".join(name.split())[:TAG_MAX_LENGTH]


def normalize_tags(value: str) -> list[str]:
    tags: list[str] = []
    seen: set[str] = set()
    for raw in (value or "").split(","):
        name = clean_tag(raw)
        key = name.casefold()
        if name and key not in seen:
            seen.add(key)
            tags.append(name)
    return tags


def normalize_tag_string(value: str) -> str:
    result: list[str] = []
    for name in normalize_tags(value):
        candidate = ",".join(result + [name])
        if len(candidate) > TAGS_MAX_LENGTH:
            break
        result.append(name)
    return ",".join(result)


__all__ = [
    "clean_tag",
    "normalize_tag_string",
    "normalize_tags",
]
