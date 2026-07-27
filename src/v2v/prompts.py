"""VL 提示词与编辑指令抽卡：提高批次多样性。"""

from __future__ import annotations

import random
from dataclasses import dataclass


# 采购文档对齐的操作 × 四级类目（抽卡用；主题由模型结合画面自行构思）
EDIT_CATEGORY_POOL: tuple[tuple[str, str], ...] = (
    ("增加", "增加实体"),
    ("增加", "增加附着元素"),
    ("增加", "增加视觉特效"),
    ("修改", "实体替换"),
    ("修改", "动作修改"),
    ("修改", "属性修改"),
    ("修改", "材质修改"),
)


@dataclass(frozen=True)
class EditDraw:
    """单次指令生成前的抽卡结果（仅约束操作类目）。"""

    operation: str
    category: str

    def summary(self) -> str:
        return f"{self.operation}/{self.category}"


def draw_edit_constraint() -> EditDraw:
    """随机抽取操作类目；具体主题交给 VL 结合画面自行设计。"""

    operation, category = random.choice(EDIT_CATEGORY_POOL)
    return EditDraw(operation=operation, category=category)


def build_instruction_generation_prompt(draw: EditDraw, *, candidate_count: int) -> str:
    """根据抽卡类目构造 VL 提示词，要求一次产出多条互异候选。"""

    n = max(1, int(candidate_count))
    return f"""你是视频局部实体编辑指令撰写专家。请观看这段源视频，设计清晰、可验收的编辑指令。

编辑范围（优先 fantasy / 奇幻向局部实体编辑，但必须能自然融入本片）：
- 主体：人物、动物、植物或物品（以画面中真实可见主体为准）
- 人物/动物身上的服饰、配饰、持有物、附着元素归属其主体

本次抽卡约束（必须遵守）：
- 操作类型：{draw.operation}
- 四级类目：{draw.category}
- 主题与具体元素：请你根据源视频的场景、光照、色调、写实/风格化程度自行构思
  （不要使用外部固定主题词表；不要为了奇幻而奇幻）

画风与自然度（关键，必须满足）：
- 编辑结果应像本来就属于这段视频，而不是后期硬贴上去
- 元素的风格、材质、颜色饱和度、光影方向须与画面一致
- 避免过于夸张、霓虹感过强、或与纪实/日常场景严重冲突的特效
- 若源视频偏写实，优先克制、局部、可物理成立的变化；奇幻元素也要低调融入

多样性要求：
- 请一次给出 {n} 条彼此明显不同的候选指令（对象细节、结果形态或作用方式应有差异）
- 避免总是使用高频套路：精灵翅膀、独角兽角、光剑、唐老鸭、机器人舞、粉色丝带、彩色烟雾（除非确实最贴合本片）

硬性要求：
1. 明确编辑对象与编辑动作；必要时写清目标属性、位置或结果
2. 必须与源视频中可见内容一致，不要编造画面中不存在的主体
3. 不要包含无法验收的主观词（如「更好看」「优化一下」「更高级」）
4. 不要引用任何生产模型或生产过程
5. 指令应描述「目标视频应呈现的变化」，而不是拍摄建议
6. 中英文语义一致

请只输出一个 JSON 对象，不要 Markdown 代码围栏，不要额外说明。格式：
{{
  "candidates": [
    {{"instruction_zh": "中文编辑指令", "instruction_en": "English editing instruction"}}
  ]
}}
candidates 数组长度必须恰好为 {n}。
"""


def build_video_edit_prompt(instruction_zh: str, instruction_en: str) -> str:
    """构造 Kling 真·视频编辑提示词：执行指令且强调画风一致、避免突兀。"""

    return (
        f"Edit <<<video_1>>> according to this instruction: {instruction_en.strip()}\n\n"
        f"Editing instruction (Chinese): {instruction_zh.strip()}\n\n"
        "Critical visual consistency rules for <<<video_1>>>:\n"
        "- Apply ONLY the requested local edit; keep identity, pose continuity, camera motion, "
        "background, lighting direction, color grade, and all non-edited regions unchanged.\n"
        "- The edit must look native to the original footage: match the video's style "
        "(photoreal / cinematic / casual), material response, grain, and depth of field.\n"
        "- Do NOT make the change abrupt, oversaturated, neon-glowing, sticker-like, or "
        "visually conflicting with the scene. Avoid pasted-on VFX that ignore lighting and perspective.\n"
        "- Blend edges naturally across frames; no flickering, popping, sudden size jumps, "
        "or objects that float without physical motivation unless the instruction requires it.\n"
        "- Do not regenerate the whole scene from a single frame; this is video-to-video editing of <<<video_1>>>."
    )
