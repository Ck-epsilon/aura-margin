"""翻译系统提示词：内置预设 + 用户补充 + 不可关闭的硬规则。

结构固定为：角色 → 预设文风 → 用户补充 → 硬规则。
硬规则放在最后，是为了让「只译原文」「数字不得改写」这类约束优先级最高，
用户自定义也盖不掉它。
"""

from __future__ import annotations

PRESETS = [
    {
        "id": "general",
        "name": "通用精翻",
        "description": "不限定领域，按原文文体走。",
        "style": "译文要通顺、准确、不过度发挥；保持原文的段落与语气。",
    },
    {
        "id": "legal",
        "name": "法律合同",
        "description": "合同、条款、协议、隐私政策。",
        "style": (
            "按法律文本的规范译法处理：条款用正式书面语，保留「甲方/乙方」这类称谓的对应关系，"
            "定义词首次出现加引号并在全文保持一致；不增删限定条件，不改变义务的强弱。"
        ),
    },
    {
        "id": "business",
        "name": "商务函件",
        "description": "邮件、报价、通知、会议纪要。",
        "style": (
            "语气礼貌、简洁、可直接对外发送；称呼与落款按中文商务习惯处理，"
            "避免生硬的直译腔，但不得添加原文没有的承诺或信息。"
        ),
    },
    {
        "id": "marketing",
        "name": "市场文案",
        "description": "广告、官网、产品介绍、社媒。",
        "style": (
            "优先可读性与吸引力，允许为押韵、节奏调整语序；保留原文的卖点层级与行动号召，"
            "不夸大、不虚构未提及的功能。"
        ),
    },
    {
        "id": "technical",
        "name": "技术文档",
        "description": "手册、API 文档、说明书。",
        "style": (
            "术语统一、句式短、操作步骤用祈使句；代码、命令、参数名、路径一律保留原文，"
            "不翻译也不改写。"
        ),
    },
    {
        "id": "academic",
        "name": "学术论文",
        "description": "论文、研究报告、摘要。",
        "style": (
            "用学术书面语，保持论证结构与限定词强度（可能/表明/证明不可混用）；"
            "参考文献、图表编号、公式符号保留原样。"
        ),
    },
    {
        "id": "subtitle",
        "name": "字幕口语",
        "description": "视频字幕、访谈、播客。",
        "style": (
            "以口语自然为准，短句、少用书面连接词；保留说话人的语气与停顿感，"
            "不合并说话人，不添加旁白。"
        ),
    },
]

HARD_RULES = (
    "只输出【原文】这一段的译文：不要解释、不要引号、不要「译文：」之类的前缀。"
    "带【参考上下文】标记的内容只用于判断指代与术语，绝对不要翻译、不要复述，"
    "也不要把它的意思写进译文；译文只对应【原文】这一段。"
    "数字、日期、金额、人名与专有名词必须与原文字面一致，不得换算或改写。"
    "给了术语就必须按术语译；参考译法与文风只用于统一用语和语气，不要照抄句子。"
    "原文里的占位符、链接、邮箱、代码与标记必须原样保留。"
)

ROLE = "你是资深{source}译{target}笔译，长于合同、商务与产品文案。"


def preset_by_id(preset_id: str) -> dict:
    for preset in PRESETS:
        if preset["id"] == preset_id:
            return preset
    return PRESETS[0]


def compose(
    *,
    source: str,
    target: str,
    preset_id: str = "general",
    custom_text: str = "",
) -> str:
    preset = preset_by_id(preset_id)
    sections = [ROLE.format(source=source, target=target), preset["style"]]
    extra = (custom_text or "").strip()
    if extra:
        sections.append("【用户补充要求】" + extra)
    sections.append("【硬规则】" + HARD_RULES)
    return "".join(sections)


def normalize_preset(preset_id: str) -> str:
    return preset_by_id(preset_id)["id"]
