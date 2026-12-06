from __future__ import annotations

from app.core.termlock import enforce


class SequenceGateway:
    def __init__(self, *replies: str):
        self.replies = list(replies)
        self.calls = 0

    def chat(self, messages, *, temperature=0.2, max_tokens=4000):
        self.calls += 1
        return self.replies.pop(0) if self.replies else ""


TERMS = [{"source_term": "Payment Terms", "target_term": "付款条件"}]


def test_no_terms_no_extra_call() -> None:
    gateway = SequenceGateway("任意")
    result = enforce(gateway, "Payment Terms", "付款条件", [])
    assert result.text == "付款条件"
    assert result.repaired is False
    assert gateway.calls == 0


def test_missing_term_triggers_repair() -> None:
    gateway = SequenceGateway("付款条件应予遵守。")
    result = enforce(gateway, "Payment Terms", "付款条款应予遵守。", TERMS)
    assert result.repaired is True
    assert "付款条件" in result.text
    assert result.missing == []
    assert gateway.calls == 1


def test_repair_that_still_misses_is_reported() -> None:
    gateway = SequenceGateway("还是要按合同办。")
    result = enforce(gateway, "Payment Terms", "按合同办。", TERMS)
    assert result.repaired is True
    assert result.text == "按合同办。"  # 没有变好就保留原译
    assert result.missing == ["付款条件"]


def test_terms_already_present_skip_repair() -> None:
    gateway = SequenceGateway("不该被调用")
    result = enforce(gateway, "Payment Terms", "付款条件按约定执行。", TERMS)
    assert result.repaired is False
    assert gateway.calls == 0
