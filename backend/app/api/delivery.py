"""交付包：一次生成译文、报价单、回信草稿、检查报告与 manifest，打包成 ZIP。"""

from __future__ import annotations

import json
import tempfile
import zipfile
from datetime import datetime
import os
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.core import jobs as job_core
from app.core import qa
from app.documents import export_document as render_document
from app.documents.cache import parse_cached
from app.deliver.quote_pdf import render_quote_pdf
from app.store.db import Database
from app.store.files import relative_to_root
from app.store.preferences import read_export_font

router = APIRouter()


class DeliveryRequest(BaseModel):
    mode: str = "translation"
    document_id: str | None = None


@router.post("/jobs/{job_id}/delivery-pack", status_code=201)
def build_delivery_pack(job_id: str, payload: DeliveryRequest, request: Request) -> dict:
    settings = request.app.state.settings
    db: Database = request.app.state.db
    mode = payload.mode if payload.mode in ("translation", "bilingual") else "translation"
    with db.session() as conn:
        job = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=404, detail="找不到这个任务")
        documents = [
            dict(row)
            for row in conn.execute(
                "SELECT * FROM documents WHERE job_id = ? AND role = 'source'"
                " ORDER BY created_at",
                (job_id,),
            ).fetchall()
        ]
        if not documents:
            raise HTTPException(status_code=400, detail="这个任务还没有源文件")

        if payload.document_id:
            document = next(
                (item for item in documents if item["id"] == payload.document_id), None
            )
            if document is None:
                raise HTTPException(status_code=400, detail="这份文档不属于当前任务")
            rows = [
                dict(row)
                for row in conn.execute(
                    "SELECT * FROM segments WHERE document_id = ? ORDER BY seq_index",
                    (document["id"],),
                ).fetchall()
            ]
            if not any(row["target_text"].strip() for row in rows):
                raise HTTPException(status_code=400, detail="这份文档还没有译文")
        else:
            document = None
            rows = []
            for candidate in documents:
                candidate_rows = [
                    dict(row)
                    for row in conn.execute(
                        "SELECT * FROM segments WHERE document_id = ? ORDER BY seq_index",
                        (candidate["id"],),
                    ).fetchall()
                ]
                if any(row["target_text"].strip() for row in candidate_rows):
                    document = candidate
                    rows = candidate_rows
                    break
            if document is None:
                raise HTTPException(status_code=400, detail="还没有任何译文，先翻一段再生成交付包")

        terms = [dict(row) for row in conn.execute("SELECT * FROM glossary")]
        quote = conn.execute(
            "SELECT * FROM quotes WHERE job_id = ? ORDER BY version DESC LIMIT 1",
            (job_id,),
        ).fetchone()

    texts = {row["anchor"]: row["target_text"] for row in rows if row["target_text"].strip()}
    if not texts:
        raise HTTPException(status_code=400, detail="还没有任何译文，先翻一段再生成交付包")

    source_path = settings.root / document["rel_path"]
    if not source_path.exists():
        raise HTTPException(status_code=410, detail="原始文件不见了，可能被移动或删除")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    output_dir = settings.root / "output" / "delivery"
    output_dir.mkdir(parents=True, exist_ok=True)
    name = f"交付包_{job_id}_{stamp}.zip"
    zip_path = output_dir / name
    index = 2
    while zip_path.exists():
        name = f"交付包_{job_id}_{stamp}-{index}.zip"
        zip_path = output_dir / name
        index += 1

    with tempfile.TemporaryDirectory() as workdir:
        work = Path(workdir)
        exported = work / f"{source_path.stem}_{'对照' if mode == 'bilingual' else '译文'}{source_path.suffix}"
        try:
            render_document(
                source_path,
                exported,
                texts,
                font=read_export_font(db),
                mode=mode,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        parsed = parse_cached(source_path, settings.root / "cache" / "parse")
        report = qa.check(parsed.blocks, rows, json.loads(document["flags"] or "[]"), terms)
        qa_path = work / "qa-report.json"
        qa_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

        files: list[Path] = [exported, qa_path]
        if quote is not None:
            quote_path = work / "报价单.pdf"
            render_quote_pdf(
                quote_path,
                job=dict(job),
                quote=dict(quote),
                client_name=job["client_name"] or "",
            )
            files.append(quote_path)

        reply_path = work / "回信草稿.eml"
        reply_path.write_text(
            "\n".join(
                [
                    "To: （客户邮箱待填）",
                    f"Subject: 交付：{job['title']}",
                    "",
                    f"{job['client_name'] or '您好'}：",
                    "",
                    f"附件是《{job['title']}》的交付文件，请查收。",
                    "",
                    "Aura Margin",
                ]
            ),
            encoding="utf-8",
        )
        files.append(reply_path)

        manifest = {
            "job_id": job_id,
            "job_title": job["title"],
            "mode": mode,
            "document_id": document["id"],
            "files": [path.name for path in files],
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.name)
            archive.writestr(
                "manifest.json",
                json.dumps(manifest, ensure_ascii=False, indent=2),
            )

    _prune_delivery(output_dir, job_id)
    job_core.record_event(db, job_id, "deliver", f"交付包 {name}")
    return {
        "name": name,
        "rel_path": relative_to_root(settings, zip_path),
        "files": manifest["files"] + ["manifest.json"],
        "mode": mode,
    }


def _delivery_keep() -> int:
    raw = os.environ.get("AURA_DELIVERY_KEEP", "20").strip() or "20"
    try:
        return max(1, min(200, int(raw)))
    except ValueError:
        return 20


def _prune_delivery(output_dir: Path, job_id: str) -> None:
    files = sorted(
        output_dir.glob(f"交付包_{job_id}_*.zip"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    for old in files[_delivery_keep():]:
        old.unlink(missing_ok=True)


@router.delete("/jobs/{job_id}/delivery-packs")
def clear_delivery_packs(job_id: str, request: Request) -> dict:
    db: Database = request.app.state.db
    with db.session() as conn:
        job = conn.execute("SELECT id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if job is None:
            raise HTTPException(status_code=404, detail="找不到这个任务")
    output_dir = request.app.state.settings.root / "output" / "delivery"
    deleted = 0
    if output_dir.exists():
        for path in output_dir.glob(f"交付包_{job_id}_*.zip"):
            path.unlink(missing_ok=True)
            deleted += 1
    return {"deleted": deleted}


@router.get("/delivery/{name}")
def download_delivery(name: str, request: Request) -> FileResponse:
    if "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=400, detail="文件名不合法")
    path = request.app.state.settings.root / "output" / "delivery" / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="交付包不存在")
    return FileResponse(path, filename=name, media_type="application/zip")
