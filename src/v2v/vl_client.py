"""Qwen VL 客户端：视频理解、指令生成与文本探针。"""

from __future__ import annotations

import base64
import json
import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openai import OpenAI

import env
from v2v.config import QwenConfig
from v2v.prompts import EditDraw, build_instruction_generation_prompt, draw_edit_constraint


@dataclass(frozen=True)
class EditInstructions:
    """单条样本的中英文编辑指令。"""

    instruction_zh: str
    instruction_en: str

    def to_dict(self) -> dict[str, str]:
        return {
            "instruction_zh": self.instruction_zh,
            "instruction_en": self.instruction_en,
        }


@dataclass(frozen=True)
class InstructionGenerationResult:
    """指令生成结果：含抽卡信息、全部候选与最终选用。"""

    selected: EditInstructions
    candidates: tuple[EditInstructions, ...]
    draw: EditDraw
    selected_index: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "instruction_zh": self.selected.instruction_zh,
            "instruction_en": self.selected.instruction_en,
            "draw": {
                "operation": self.draw.operation,
                "category": self.draw.category,
            },
            "selected_index": self.selected_index,
            "candidates": [item.to_dict() for item in self.candidates],
        }


def create_qwen_client(config: QwenConfig) -> OpenAI:
    """创建 OpenAI 兼容的 Qwen 客户端。"""

    return OpenAI(
        api_key=config.api_key,
        base_url=config.base_url,
        timeout=env.V2V_VL_TIMEOUT_SECONDS,
    )


def probe_qwen_text(config: QwenConfig, prompt: str = "请回复：连接成功") -> str:
    """发送纯文本探针，验证 API Key 与模型可用性。"""

    client = create_qwen_client(config)
    response = client.chat.completions.create(
        model=config.model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=64,
    )
    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("Qwen 返回空内容")
    return content.strip()


def _video_data_url(video_path: Path) -> str:
    """将本地视频编码为 data URL，供 VL 多模态消息使用。"""

    suffix = video_path.suffix.lower().lstrip(".")
    mime = {
        "mp4": "video/mp4",
        "mov": "video/quicktime",
        "webm": "video/webm",
        "mkv": "video/x-matroska",
        "avi": "video/x-msvideo",
    }.get(suffix, "video/mp4")
    encoded = base64.b64encode(video_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _parse_json_payload(raw: str) -> Any:
    """解析 JSON，兼容偶发 Markdown 代码围栏。"""

    value = raw.strip()
    if value.startswith("```"):
        value = value.split("\n", 1)[1] if "\n" in value else ""
        if value.endswith("```"):
            value = value[:-3]
        value = value.strip()
        if value.lower().startswith("json"):
            value = value[4:].strip()

    try:
        return json.loads(value)
    except json.JSONDecodeError:
        match = re.search(r"(\{.*\}|\[.*\])", value, flags=re.DOTALL)
        if not match:
            raise
        return json.loads(match.group(0))


def validate_edit_instructions(payload: dict[str, Any]) -> EditInstructions:
    """校验指令 JSON，只接受非空 instruction_zh / instruction_en。"""

    zh = payload.get("instruction_zh")
    en = payload.get("instruction_en")
    if not isinstance(zh, str) or not zh.strip():
        raise ValueError("instruction_zh 必须是非空字符串")
    if not isinstance(en, str) or not en.strip():
        raise ValueError("instruction_en 必须是非空字符串")
    return EditInstructions(instruction_zh=zh.strip(), instruction_en=en.strip())


def _parse_instruction_candidates(payload: Any) -> list[EditInstructions]:
    """从 VL 响应中提取候选指令列表。"""

    items: list[Any]
    if isinstance(payload, dict):
        if "candidates" in payload:
            raw_candidates = payload.get("candidates")
            if not isinstance(raw_candidates, list):
                raise ValueError("candidates 必须是数组")
            items = raw_candidates
        elif "instruction_zh" in payload and "instruction_en" in payload:
            items = [payload]
        else:
            raise ValueError("VL 响应缺少 candidates 或单条 instruction 字段")
    elif isinstance(payload, list):
        items = payload
    else:
        raise ValueError("VL 响应必须是 JSON 对象或数组")

    candidates: list[EditInstructions] = []
    errors: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"候选[{index}] 不是对象")
            continue
        try:
            candidates.append(validate_edit_instructions(item))
        except ValueError as exc:
            errors.append(f"候选[{index}] {exc}")

    if not candidates:
        detail = "; ".join(errors) if errors else "空列表"
        raise ValueError(f"未解析到有效候选指令: {detail}")
    return candidates


def describe_video(
    config: QwenConfig,
    video_path: Path,
    prompt: str = "请用一句话概括这段视频的主要内容。",
) -> str:
    """向 VL 模型提交本地视频并返回文本描述。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")

    client = create_qwen_client(config)
    response = client.chat.completions.create(
        model=config.model,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "video_url", "video_url": {"url": _video_data_url(video_path)}},
                    {"type": "text", "text": prompt},
                ],
            }
        ],
        max_tokens=512,
    )
    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("Qwen VL 返回空内容")
    return content.strip()


def generate_edit_instructions(
    config: QwenConfig,
    video_path: Path,
    *,
    candidate_count: int | None = None,
    temperature: float | None = None,
    top_p: float | None = None,
) -> EditInstructions:
    """观看源视频并生成指令；内部抽卡 + 多候选后随机选一条。"""

    return generate_edit_instructions_detailed(
        config,
        video_path,
        candidate_count=candidate_count,
        temperature=temperature,
        top_p=top_p,
    ).selected


def generate_edit_instructions_detailed(
    config: QwenConfig,
    video_path: Path,
    *,
    candidate_count: int | None = None,
    temperature: float | None = None,
    top_p: float | None = None,
    draw: EditDraw | None = None,
) -> InstructionGenerationResult:
    """观看源视频：抽卡约束 → 一次生成多条候选 → 随机选用一条。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")

    count = (
        env.V2V_VL_INSTRUCTION_CANDIDATES
        if candidate_count is None
        else int(candidate_count)
    )
    if count <= 0:
        raise ValueError(f"candidate_count 必须为正整数，收到: {count}")

    chosen_draw = draw or draw_edit_constraint()
    prompt = build_instruction_generation_prompt(chosen_draw, candidate_count=count)
    temp = env.V2V_VL_TEMPERATURE if temperature is None else float(temperature)
    nucleus = env.V2V_VL_TOP_P if top_p is None else float(top_p)

    client = create_qwen_client(config)
    response = client.chat.completions.create(
        model=config.model,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "video_url", "video_url": {"url": _video_data_url(video_path)}},
                    {"type": "text", "text": prompt},
                ],
            }
        ],
        max_tokens=2048,
        temperature=temp,
        top_p=nucleus,
    )
    content = response.choices[0].message.content
    if not content:
        raise RuntimeError("Qwen VL 返回空内容")

    candidates = _parse_instruction_candidates(_parse_json_payload(content))
    selected_index = random.randrange(len(candidates))
    selected = candidates[selected_index]
    return InstructionGenerationResult(
        selected=selected,
        candidates=tuple(candidates),
        draw=chosen_draw,
        selected_index=selected_index,
    )
