from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.llm.prompts import HARD_RULES, PRESETS, compose
from tests.test_translate import FakeGateway, use_gateway


def test_compose_keeps_hard_rules_last() -> None:
    system = compose(
        source="英语",
        target="中文",
        preset_id="legal",
        custom_text="称呼统一用「您」。",
    )
    assert "法律文本" in system
    assert "称呼统一用「您」" in system
    assert system.rstrip().endswith(HARD_RULES)
    # 自定义内容必须排在硬规则之前，盖不掉硬规则
    assert system.index("称呼统一用") < system.index("【硬规则】")


def test_unknown_preset_falls_back_to_general() -> None:
    system = compose(source="英语", target="中文", preset_id="does-not-exist")
    assert "译文要通顺、准确、不过度发挥" in system


def test_prompt_settings_roundtrip(client: TestClient) -> None:
    presets = client.get("/api/settings").json()["prompt_presets"]
    assert any(item["id"] == "legal" for item in presets)
    assert len(presets) == len(PRESETS)

    saved = client.put(
        "/api/settings/prompt",
        json={"preset": "marketing", "custom": ""},
    ).json()
    assert saved == {"preset": "marketing", "custom": ""}

    current = client.get("/api/settings").json()["prompt"]
    assert current["preset"] == "marketing"
    assert current["custom"] == ""

    # 测试客户端默认是 Pro：自定义提示词必须能保存
    saved_custom = client.put(
        "/api/settings/prompt", json={"preset": "marketing", "custom": "品牌名保留英文。"}
    )
    assert saved_custom.status_code == 200
    assert saved_custom.json()["custom"] == "品牌名保留英文。"

    normalized = client.put(
        "/api/settings/prompt", json={"preset": "not-a-preset", "custom": ""}
    ).json()
    assert normalized["preset"] == "general"


def test_job_prompt_override_reaches_model(
    client: TestClient, upload_doc, sample_docx: Path
) -> None:
    job = client.post("/api/jobs", json={"title": "合同任务"}).json()
    document = upload_doc(job["id"], sample_docx).json()["document"]
    segments = client.get(f"/api/documents/{document['id']}/segments").json()

    client.patch(f"/api/jobs/{job['id']}", json={"prompt_preset": "legal"})
    gateway = FakeGateway("译文")
    use_gateway(client, gateway)
    client.post(f"/api/segments/{segments[2]['id']}/translate")
    system = gateway.calls[0][0]["content"]
    assert "法律文本" in system
    assert "【硬规则】" in system

    other = client.post("/api/jobs", json={"title": "普通任务"}).json()
    other_doc = upload_doc(other["id"], sample_docx).json()["document"]
    other_segments = client.get(f"/api/documents/{other_doc['id']}/segments").json()
    gateway2 = FakeGateway("译文")
    use_gateway(client, gateway2)
    client.post(f"/api/segments/{other_segments[2]['id']}/translate")
    system2 = gateway2.calls[0][0]["content"]
    assert "法律文本" not in system2
    assert "【硬规则】" in system2


def test_client_industry_roundtrip_and_merge_inherits(client: TestClient) -> None:
    job = client.post("/api/jobs", json={"title": "行业", "client_name": "甲公司"}).json()
    client.put(
        f"/api/clients/{job['client_id']}",
        json={"name": "甲公司", "email": "a@b.com", "notes": "", "industry": "法律"},
    )
    listed = client.get("/api/clients").json()
    assert listed[0]["industry"] == "法律"

    source_job = client.post("/api/jobs", json={"title": "乙单", "client_name": "乙公司"}).json()
    client.put(
        f"/api/clients/{source_job['client_id']}",
        json={"name": "乙公司", "email": "", "notes": "", "industry": "制造"},
    )
    merged = client.post(
        "/api/clients/merge",
        json={"source_id": source_job["client_id"], "target_id": job["client_id"]},
    ).json()
    assert merged["industry"] == "法律"


def test_merge_fills_empty_industry_from_source(client: TestClient) -> None:
    first = client.post("/api/jobs", json={"title": "甲单", "client_name": "甲"}).json()
    second = client.post("/api/jobs", json={"title": "乙单", "client_name": "乙"}).json()
    client.put(
        f"/api/clients/{second['client_id']}",
        json={"name": "乙", "email": "", "notes": "", "industry": "电商"},
    )
    merged = client.post(
        "/api/clients/merge",
        json={"source_id": second["client_id"], "target_id": first["client_id"]},
    ).json()
    assert merged["industry"] == "电商"
