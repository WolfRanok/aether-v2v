"""配置读取：从环境变量、本地密钥文件或外部 Markdown 加载凭据。"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import env


@dataclass(frozen=True)
class QwenConfig:
    """调用 Qwen VL 所需的最小配置。"""

    api_key: str
    base_url: str
    model: str


@dataclass(frozen=True)
class ToApisConfig:
    """调用 ToAPIs 视频生成所需的最小配置。"""

    api_key: str
    base_url: str
    model: str


def _read_api_key_file(path: Path) -> str:
    """读取本地纯文本密钥；空文件与占位符视为未配置。"""

    if not path.is_file():
        return ""
    value = path.read_text(encoding="utf-8-sig").strip()
    if not value or value.startswith("请在此处粘贴你的") or value in {
        "YOUR_DASHSCOPE_API_KEY_HERE",
        "YOUR_TOAPIS_API_KEY_HERE",
    }:
        return ""
    return value


def _parse_markdown_table_section(path: Path, heading_prefix: str) -> dict[str, str]:
    """读取指定 Markdown 标题下的两列表格，不打印任何字段值。"""

    if not path.is_file():
        return {}

    values: dict[str, str] = {}
    in_section = False
    section_level: int | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        heading = re.match(r"^(#{1,6})\s+(.+)$", line)
        if heading:
            level = len(heading.group(1))
            title = heading.group(2).strip()
            if title.startswith(heading_prefix):
                in_section = True
                section_level = level
            elif in_section and section_level is not None and level <= section_level:
                in_section = False
                section_level = None
            continue
        if not in_section or not (line.startswith("|") and line.endswith("|")):
            continue
        cells = [cell.strip().strip("`") for cell in line.strip("|").split("|")]
        if len(cells) != 2 or cells[0] in {"配置项", "---"}:
            continue
        if set(cells[0]) == {"-"}:
            continue
        values[cells[0]] = cells[1]
    return values


def load_qwen_config() -> QwenConfig:
    """按环境变量、本地密钥文件、外部 Markdown 的顺序加载 Qwen 配置。"""

    external = _parse_markdown_table_section(env.EXTERNAL_CONFIG_PATH, "Qwen")
    api_key = (
        os.getenv("DASHSCOPE_API_KEY")
        or _read_api_key_file(env.API_KEY_FILE)
        or external.get("API Key", "")
    )
    base_url = os.getenv("QWEN_BASE_URL") or external.get("Base URL") or env.QWEN_BASE_URL
    model = os.getenv("V2V_VL_MODEL") or external.get("默认模型") or env.V2V_VL_MODEL

    if not api_key:
        raise RuntimeError(
            "未找到 Qwen API Key。请设置 DASHSCOPE_API_KEY，"
            "写入 APIKEY.txt，或在 EXTERNAL_CONFIG_PATH 中配置 Qwen 区段。"
        )
    return QwenConfig(api_key=api_key, base_url=base_url.rstrip("/"), model=model)


def load_toapis_config() -> ToApisConfig:
    """加载 ToAPIs 凭据；视频模型以 env.py 为准，外部文档中的图像模型不覆盖。"""

    external = _parse_markdown_table_section(env.EXTERNAL_CONFIG_PATH, "ToAPIs")
    api_key = (
        os.getenv("TOAPIS_API_KEY")
        or _read_api_key_file(env.TOAPIS_API_KEY_FILE)
        or external.get("API Key", "")
    )
    base_url = os.getenv("TOAPIS_BASE_URL") or external.get("Base URL") or env.TOAPIS_BASE_URL
    model = os.getenv("V2V_VIDEO_MODEL") or env.V2V_VIDEO_MODEL

    if not api_key:
        raise RuntimeError(
            "未找到 ToAPIs API Key。请设置 TOAPIS_API_KEY，"
            "写入 TOAPIS_APIKEY.txt，或在 EXTERNAL_CONFIG_PATH 中配置 ToAPIs 区段。"
        )
    return ToApisConfig(api_key=api_key, base_url=base_url.rstrip("/"), model=model)


def public_qwen_config(config: QwenConfig) -> dict[str, str]:
    """返回可安全写入日志的 Qwen 配置摘要。"""

    return {"model": config.model, "base_url": config.base_url}


def public_toapis_config(config: ToApisConfig) -> dict[str, str]:
    """返回可安全写入日志的 ToAPIs 配置摘要。"""

    return {"model": config.model, "base_url": config.base_url}
