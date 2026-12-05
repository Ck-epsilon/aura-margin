"""pdf 的文本提取。

pdf 只读不写：把每页的文字块抽成段落，用来计字数、看内容、给 AI 当参考；
导出仍走 docx/xlsx/pptx，因为 pdf 没法可靠地"保留排版"回填。
"""

from __future__ import annotations

from pathlib import Path

import pymupdf

from app.documents.common import Block, ParsedDocument


def parse(path: Path) -> ParsedDocument:
    parsed = ParsedDocument()
    document = pymupdf.open(str(path))
    try:
        for page_index, page in enumerate(document):
            blocks = page.get_text("blocks")
            empty = True
            for block_index, block in enumerate(blocks):
                text = (block[4] or "").strip()
                if not text:
                    continue
                empty = False
                parsed.blocks.append(
                    Block(
                        anchor=f"page[{page_index}]/block[{block_index}]",
                        kind="pdf-block",
                        text=text,
                        mixed_format=False,
                        blocked_reason=None,
                    )
                )
            if empty:
                parsed.flags.append(f"第 {page_index + 1} 页没有文字层，可能是扫描件")
    finally:
        document.close()
    return parsed
