"""连通性自检：验证 Qwen 与 ToAPIs 配置可用。"""

from __future__ import annotations

from dataclasses import dataclass

import env
from v2v.config import (
    load_qwen_config,
    load_toapis_config,
    public_qwen_config,
    public_toapis_config,
)
from v2v.video_generator import (
    get_token_balance,
    submit_video_generation,
    wait_for_video_task,
)
from v2v.vl_client import probe_qwen_text


@dataclass
class ConnectivityReport:
    """自检结果摘要。"""

    qwen_ok: bool
    qwen_reply: str
    toapis_balance_ok: bool
    toapis_balance: dict | None
    toapis_video_ok: bool
    toapis_task_id: str | None
    toapis_video_url: str | None
    errors: list[str]

    @property
    def ok(self) -> bool:
        return self.qwen_ok and self.toapis_balance_ok and self.toapis_video_ok


def run_connectivity_check(*, skip_video_generation: bool = False) -> ConnectivityReport:
    """执行连通性检查；默认会提交一次最小成本探针视频任务。"""

    report = ConnectivityReport(
        qwen_ok=False,
        qwen_reply="",
        toapis_balance_ok=False,
        toapis_balance=None,
        toapis_video_ok=False,
        toapis_task_id=None,
        toapis_video_url=None,
        errors=[],
    )

    print(f"外部配置: {env.EXTERNAL_CONFIG_PATH}")

    try:
        qwen = load_qwen_config()
        print(f"Qwen 配置: {public_qwen_config(qwen)}")
        report.qwen_reply = probe_qwen_text(qwen)
        report.qwen_ok = True
        print(f"Qwen 探针成功: {report.qwen_reply[:120]}")
    except Exception as exc:  # noqa: BLE001 - 自检需汇总全部错误
        report.errors.append(f"Qwen: {exc}")
        print(f"Qwen 探针失败: {exc}")

    try:
        toapis = load_toapis_config()
        print(f"ToAPIs 配置: {public_toapis_config(toapis)}")
        balance = get_token_balance(toapis)
        report.toapis_balance = balance
        report.toapis_balance_ok = True
        print(f"ToAPIs 余额查询成功: {balance}")
    except Exception as exc:  # noqa: BLE001
        report.errors.append(f"ToAPIs balance: {exc}")
        print(f"ToAPIs 余额查询失败: {exc}")
        return report

    if skip_video_generation:
        print("已跳过视频生成探针（--skip-video-probe）")
        return report

    try:
        toapis = load_toapis_config()
        task = submit_video_generation(
            toapis,
            prompt=env.V2V_PROBE_VIDEO_PROMPT,
            duration=env.V2V_PROBE_VIDEO_DURATION,
            aspect_ratio=env.V2V_VIDEO_ASPECT_RATIO,
            mode="std",
            client_business_id="v2v_connectivity_probe",
        )
        task_id = str(task.get("id") or "")
        if not task_id:
            raise RuntimeError(f"提交视频任务未返回 id: {task}")
        report.toapis_task_id = task_id
        print(f"ToAPIs 视频任务已提交: {task_id}")

        result = wait_for_video_task(toapis, task_id)
        report.toapis_video_ok = True
        report.toapis_video_url = result.video_url
        print(f"ToAPIs 视频生成成功: {result.video_url}")
    except Exception as exc:  # noqa: BLE001
        report.errors.append(f"ToAPIs video: {exc}")
        print(f"ToAPIs 视频生成失败: {exc}")

    return report
