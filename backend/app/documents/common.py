"""文档层的公共数据结构。各格式解析器（docx / xlsx / pptx）共用。"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Block:
    anchor: str
    kind: str
    text: str
    mixed_format: bool = False
    blocked_reason: str | None = None


@dataclass
class ParsedDocument:
    blocks: list[Block] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)
    part_hashes: dict[str, str] = field(default_factory=dict)


@dataclass
class ExportReport:
    rewritten: int = 0
    cleared: int = 0
    untouched: int = 0
    links_removed: int = 0
    unknown_anchors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "rewritten": self.rewritten,
            "cleared": self.cleared,
            "untouched": self.untouched,
            "links_removed": self.links_removed,
            "unknown_anchors": self.unknown_anchors,
        }
