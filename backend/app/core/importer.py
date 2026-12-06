"""扫描目录、抽取三层资产。

TIER1：双语表（csv/xlsx）、tmx、docx 两列表格，直接成为句对。
TIER2：同目录、文件名去掉语言标记后同名，一边拉丁一边中文，字数比例合理，算疑似配对。
TIER3：配不上的单语文件，存一段样本当文风参考。
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

import openpyxl
from docx import Document
from lxml import etree

from app.core.assets import cjk_ratio, content_hash, normalize, normalized_stem, pair_score

SUPPORTED_SUFFIXES = {".docx", ".txt", ".md", ".csv", ".xlsx", ".tmx"}
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".idea", ".venv"}
MAX_FILES = 400
MAX_PAIRS_PER_FILE = 300
MAX_TEXT = 20000
HEADER_WORDS = {"原文", "译文", "source", "target", "english", "chinese", "en", "zh", "语言", "src", "tgt"}


@dataclass
class ScannedFile:
    path: Path
    kind: str
    sample: str
    cjk: float


@dataclass
class Asset:
    tier: str
    source_text: str
    target_text: str
    source_path: str
    score: float = 1.0


def kind_of(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".csv", ".xlsx"}:
        return "table"
    if suffix == ".tmx":
        return "tmx"
    if suffix == ".docx":
        return "docx"
    return "text"


def _read_text_file(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return path.read_text(encoding=encoding)
        except UnicodeDecodeError:
            continue
        except OSError:
            return ""
    return ""


def _xlsx_rows(path: Path) -> list[list[str]]:
    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        rows: list[list[str]] = []
        for sheet in workbook.worksheets:
            for values in sheet.iter_rows(values_only=True):
                rows.append(["" if value is None else str(value).strip() for value in values])
                if len(rows) >= 2000:
                    return rows
        return rows
    finally:
        workbook.close()


def _csv_rows(path: Path) -> list[list[str]]:
    text = _read_text_file(path)
    if not text:
        return []
    rows = []
    for row in csv.reader(io.StringIO(text)):
        rows.append([cell.strip() for cell in row])
        if len(rows) >= 2000:
            break
    return rows


def _docx_text(path: Path) -> str:
    document = Document(str(path))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(part for part in parts if part.strip())


def _tmx_segments(path: Path) -> list[list[tuple[str, str]]]:
    """每个 tu 返回 [(lang, text), ...]。"""
    try:
        tree = etree.parse(str(path))
    except (etree.XMLSyntaxError, OSError):
        return []
    units = []
    for tu in tree.iter("{*}tu"):
        variants = []
        for tuv in tu.iter("{*}tuv"):
            lang = tuv.get("{http://www.w3.org/XML/1998/namespace}lang") or ""
            seg = tuv.find("{*}seg")
            text = "".join(seg.itertext()).strip() if seg is not None else ""
            if text:
                variants.append((lang, text))
        if len(variants) >= 2:
            units.append(variants[:2])
    return units


def read_full_ex(path: Path, limit: int = MAX_TEXT) -> tuple[str, bool]:
    """返回（截断后的文本，是否被截断）。"""
    kind = kind_of(path)
    try:
        if kind == "table":
            rows = _xlsx_rows(path) if path.suffix.lower() == ".xlsx" else _csv_rows(path)
            text = "\n".join(" | ".join(cell for cell in row if cell) for row in rows)
        elif kind == "tmx":
            text = "\n".join(
                variant[1] for unit in _tmx_segments(path) for variant in unit
            )
        elif kind == "docx":
            text = _docx_text(path)
        else:
            text = _read_text_file(path)
    except Exception:
        return "", False
    full = text.strip()
    return full[:limit], len(full) > limit


def read_full(path: Path, limit: int = MAX_TEXT) -> str:
    return read_full_ex(path, limit)[0]


def scan_folder(root: Path) -> tuple[list[ScannedFile], bool]:
    """扫描目录，返回（文件列表，是否因为文件数上限提前停下）。"""
    files: list[ScannedFile] = []
    truncated = False
    for path in sorted(root.rglob("*")):
        if len(files) >= MAX_FILES:
            truncated = True
            break
        if not path.is_file():
            continue
        if path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name.startswith("~$") or path.name.startswith("."):
            continue
        sample = read_full(path, limit=2000)
        if len(sample.strip()) < 8:
            continue
        files.append(ScannedFile(path=path, kind=kind_of(path), sample=sample, cjk=cjk_ratio(sample)))
    return files, truncated


def _looks_like_header(first: str, second: str) -> bool:
    return first.strip().lower() in HEADER_WORDS and second.strip().lower() in HEADER_WORDS


def _clean_pair(first: str, second: str) -> tuple[str, str] | None:
    source = normalize(first)
    target = normalize(second)
    if len(source) < 2 or len(target) < 1:
        return None
    if source == target:
        return None
    if _looks_like_header(source, target):
        return None
    return source[:MAX_TEXT], target[:MAX_TEXT]


def _pairs_from_rows(rows: list[list[str]]) -> list[tuple[str, str]]:
    pairs = []
    for row in rows:
        cells = [cell for cell in row if cell]
        if len(cells) < 2:
            continue
        pair = _clean_pair(cells[0], cells[1])
        if pair:
            pairs.append(pair)
        if len(pairs) >= MAX_PAIRS_PER_FILE:
            break
    return pairs


def _pairs_from_docx_tables(path: Path) -> list[tuple[str, str]]:
    pairs = []
    try:
        document = Document(str(path))
    except Exception:
        return []
    for table in document.tables:
        if len(table.columns) < 2:
            continue
        for row in table.rows:
            cells = row.cells
            pair = _clean_pair(cells[0].text, cells[1].text)
            if pair:
                pairs.append(pair)
            if len(pairs) >= MAX_PAIRS_PER_FILE:
                return pairs
    return pairs


def extract_pairs(scanned: ScannedFile) -> list[tuple[str, str]]:
    try:
        if scanned.kind == "table":
            rows = (
                _xlsx_rows(scanned.path)
                if scanned.path.suffix.lower() == ".xlsx"
                else _csv_rows(scanned.path)
            )
            return _pairs_from_rows(rows)
        if scanned.kind == "tmx":
            return [
                pair
                for unit in _tmx_segments(scanned.path)
                if (pair := _clean_pair(unit[0][1], unit[1][1]))
            ]
        if scanned.kind == "docx":
            return _pairs_from_docx_tables(scanned.path)
    except Exception:
        return []
    return []


def build_assets(files: list[ScannedFile], truncated_files: bool = False) -> tuple[list[Asset], dict]:
    used: set[Path] = set()
    assets: list[Asset] = []
    seen: set[str] = set()
    pairs_capped = 0
    text_capped = 0

    def add(asset: Asset) -> None:
        key = content_hash(asset.source_text, asset.target_text)
        if key in seen:
            return
        seen.add(key)
        assets.append(asset)

    for scanned in files:
        if scanned.kind not in {"table", "tmx", "docx"}:
            continue
        pairs = extract_pairs(scanned)
        if not pairs:
            continue
        if len(pairs) >= MAX_PAIRS_PER_FILE:
            pairs_capped += 1
        used.add(scanned.path)
        for source, target in pairs:
            add(Asset("TIER1", source, target, str(scanned.path), 1.0))

    groups: dict[tuple[Path, str], list[ScannedFile]] = {}
    for scanned in files:
        if scanned.path in used:
            continue
        key = (scanned.path.parent, normalized_stem(scanned.path.stem))
        groups.setdefault(key, []).append(scanned)

    for items in groups.values():
        if len(items) < 2:
            continue
        cjk_files = [item for item in items if item.cjk >= 0.35]
        latin_files = [item for item in items if item.cjk < 0.1]
        if not cjk_files or not latin_files:
            continue
        best: tuple[float, ScannedFile, ScannedFile] | None = None
        for latin in latin_files:
            for cjk in cjk_files:
                score = pair_score(latin.sample, cjk.sample)
                if best is None or score > best[0]:
                    best = (score, latin, cjk)
        if best is None or best[0] < 0.5:
            continue
        score, latin, cjk = best
        source_text, source_cut = read_full_ex(latin.path)
        target_text, target_cut = read_full_ex(cjk.path)
        if source_cut or target_cut:
            text_capped += 1
        if not source_text or not target_text:
            continue
        used.add(latin.path)
        used.add(cjk.path)
        add(Asset("TIER2", source_text, target_text, f"{latin.path} ↔ {cjk.path}", round(score, 2)))

    for scanned in files:
        if scanned.path in used:
            continue
        text = read_full(scanned.path, limit=2000)
        if len(text) < 20:
            continue
        add(Asset("TIER3", text, "", str(scanned.path), 0.0))

    stats = {
        "files": len(files),
        "tier1": sum(1 for asset in assets if asset.tier == "TIER1"),
        "tier2": sum(1 for asset in assets if asset.tier == "TIER2"),
        "tier3": sum(1 for asset in assets if asset.tier == "TIER3"),
        "assets": len(assets),
        "used_files": len(used),
        "truncated": {
            "files": bool(truncated_files),
            "pairs": pairs_capped,
            "text": text_capped,
        },
    }
    return assets, stats
