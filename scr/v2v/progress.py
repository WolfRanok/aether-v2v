"""终端进度条辅助（基于 tqdm）。"""

from __future__ import annotations

from contextlib import contextmanager

from tqdm import tqdm

# 单条样本流水线阶段权重（合计 100）
SAMPLE_STAGE_WEIGHTS: dict[str, int] = {
    "original": 8,
    "vl": 18,
    "upload": 12,
    "generate": 52,
    "download": 10,
}

SAMPLE_STAGE_LABELS: dict[str, str] = {
    "original": "写出 original",
    "vl": "VL 生成指令",
    "upload": "上传视频",
    "generate": "Kling 生成",
    "download": "下载结果",
}


def log(message: str = "") -> None:
    """在进度条环境下安全打印，避免打断条形显示。"""

    tqdm.write(str(message))


@contextmanager
def sample_pipeline_bar(sample_name: str, *, enabled: bool = True):
    """单条样本阶段进度条；enabled=False 时仅打日志友好的空回调（并发模式用）。"""

    if not enabled:

        def set_stage(stage: str) -> None:
            label = SAMPLE_STAGE_LABELS.get(stage, stage)
            log(f"  [{sample_name[:24]}] {label}…")

        def set_generate_progress(percent: float | int | None, status: str = "") -> None:
            return None

        def finish() -> None:
            return None

        yield set_stage, set_generate_progress, finish
        return

    bar = tqdm(
        total=100,
        desc=f"  {sample_name[:28]}",
        unit="%",
        leave=False,
        dynamic_ncols=True,
        bar_format="{l_bar}{bar}| {n_fmt}/{total_fmt} [{elapsed}] {postfix}",
    )
    completed_weight = 0
    current_stage = ""
    current_weight = 0

    def set_stage(stage: str) -> None:
        nonlocal completed_weight, current_stage, current_weight
        if current_stage and current_stage in SAMPLE_STAGE_WEIGHTS:
            completed_weight += SAMPLE_STAGE_WEIGHTS[current_stage]
        current_stage = stage
        current_weight = SAMPLE_STAGE_WEIGHTS.get(stage, 0)
        label = SAMPLE_STAGE_LABELS.get(stage, stage)
        bar.n = min(100, completed_weight)
        bar.set_postfix_str(label)
        bar.refresh()

    def set_generate_progress(percent: float | int | None, status: str = "") -> None:
        """将 Kling API 的 0～100 进度映射到 generate 阶段权重区间。"""

        pct = 0.0 if percent is None else float(percent)
        pct = max(0.0, min(100.0, pct))
        mapped = completed_weight + current_weight * (pct / 100.0)
        bar.n = min(100, int(mapped))
        status_bit = f" · {status}" if status else ""
        bar.set_postfix_str(f"{SAMPLE_STAGE_LABELS.get('generate', '生成')} {pct:.0f}%{status_bit}")
        bar.refresh()

    def finish() -> None:
        bar.n = 100
        bar.set_postfix_str("完成")
        bar.refresh()

    try:
        yield set_stage, set_generate_progress, finish
    finally:
        bar.close()
