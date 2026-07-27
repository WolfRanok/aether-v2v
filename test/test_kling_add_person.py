"""单独测试 Kling 真·视频编辑：对两段完整源视频做「增加实体/增加一个人」。

硬性约定（勿再改错）：
- 必须上传**整段源视频**走 video_list.refer_type=base
- **禁止**抽首帧 / 图生视频 / 仅用单张图片当编辑输入
- 「用两条样本测试」= 两个源视频文件，不是两张图

流程：
1. 读取 data/dataset_test/001.mp4、002.mp4 全视频（必要时按时长裁剪写入 original）
2. 上传 original → kling-video-o1 + <<<video_1>>> 指令 → 轮询 → 下载
3. 结果保留在 test/results/kling_add_person_<时间戳>/

用法（在项目根目录）：
  python test/test_kling_add_person.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

import env
from v2v.config import load_toapis_config, public_toapis_config
from v2v.media import materialize_original_video, probe_video_duration
from v2v.prompts import build_video_edit_prompt
from v2v.video_generator import (
    download_file,
    submit_kling_video_edit,
    upload_video,
    wait_for_video_task,
)


# 增加实体：增加一个人（固定测试指令，便于对照画风融合）
INSTRUCTION_ZH = (
    "在画面左侧自然增加一名成年女性，穿着与当前场景相符的日常服装，"
    "站姿与空间透视合理，光影、色调与原片一致；"
    "不改变原有人物身份、动作与镜头运动，不要出现突兀硬贴或过饱和特效。"
)
INSTRUCTION_EN = (
    "Naturally add one adult woman standing on the left side of the frame, "
    "wearing everyday clothes that match the scene, with plausible pose and perspective. "
    "Match the original lighting and color grade; keep the existing subject's identity, "
    "motion, and camera movement unchanged. Avoid abrupt pasted-on or oversaturated effects."
)

SOURCE_VIDEOS = (
    _ROOT / "data" / "dataset_test" / "001.mp4",
    _ROOT / "data" / "dataset_test" / "002.mp4",
)


def _configure_stdio() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def run_one(
    *,
    source_video: Path,
    case_dir: Path,
    toapis,
) -> dict:
    """对单个完整源视频执行增加人物编辑（真 V2V），结果写入 case_dir。"""

    case_dir.mkdir(parents=True, exist_ok=True)

    # 全视频落盘为 original（超长才裁剪）；绝不抽首帧作为生成输入
    original_path, duration, trimmed = materialize_original_video(source_video, case_dir)
    print(
        f"  全视频 original: {original_path.name} "
        f"({duration:.2f}s{', trimmed' if trimmed else ''})"
    )

    print("  上传完整 original 视频…")
    video_url = upload_video(toapis, original_path)

    prompt = build_video_edit_prompt(INSTRUCTION_ZH, INSTRUCTION_EN)
    print(
        f"  提交 Kling 真·视频编辑 "
        f"(model={toapis.model}, mode={env.V2V_KLING_MODE}, video_list.base)…"
    )
    task = submit_kling_video_edit(
        toapis,
        prompt=prompt,
        video_url=video_url,
        client_business_id=f"test_add_person_{source_video.stem}",
    )
    task_id = str(task.get("id") or "")
    if not task_id:
        raise RuntimeError(f"未返回 task id: {task}")
    print(f"  task_id={task_id}")

    def _on_progress(percent, status: str = "") -> None:
        print(f"  进度 {percent}% · {status}")

    result = wait_for_video_task(toapis, task_id, on_progress=_on_progress)
    result_path = case_dir / "result.mp4"
    download_file(result.video_url, result_path)
    print(f"  已保存: {result_path}")

    meta = {
        "source_video": str(source_video),
        "original": str(original_path),
        "duration_seconds": duration,
        "trimmed": trimmed,
        "input_mode": "full_video_v2v",
        "instruction_zh": INSTRUCTION_ZH,
        "instruction_en": INSTRUCTION_EN,
        "edit_category": "增加/增加实体",
        "task_id": task_id,
        "result": str(result_path),
        "result_url": result.video_url,
        "model": toapis.model,
        "mode": env.V2V_KLING_MODE,
    }
    (case_dir / "case_summary.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return meta


def main() -> int:
    _configure_stdio()
    for path in SOURCE_VIDEOS:
        if not path.is_file():
            print(f"缺少源视频: {path}")
            return 1

    toapis = load_toapis_config()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_root = _ROOT / "test" / "results" / f"kling_add_person_{stamp}"
    out_root.mkdir(parents=True, exist_ok=True)

    print(f"ToAPIs: {public_toapis_config(toapis)}")
    print(f"结果目录: {out_root}")
    print("输入模式: 全视频 V2V（禁止首帧图生视频）")
    print(f"测试指令: {INSTRUCTION_ZH}")

    cases: list[dict] = []
    errors: list[str] = []
    for index, source in enumerate(SOURCE_VIDEOS, start=1):
        print(f"\n===== [{index}/{len(SOURCE_VIDEOS)}] {source.name} =====")
        case_dir = out_root / source.stem
        try:
            duration = probe_video_duration(source)
            if duration + 1e-6 < env.V2V_KLING_MIN_DURATION_SECONDS:
                raise RuntimeError(
                    f"时长 {duration:.2f}s < {env.V2V_KLING_MIN_DURATION_SECONDS:.0f}s"
                )
            cases.append(run_one(source_video=source, case_dir=case_dir, toapis=toapis))
        except Exception as exc:  # noqa: BLE001
            print(f"  失败: {exc}")
            errors.append(f"{source.name}: {exc}")
            cases.append(
                {
                    "source_video": str(source),
                    "ok": False,
                    "error": str(exc),
                }
            )

    summary = {
        "output_dir": str(out_root),
        "input_mode": "full_video_v2v",
        "instruction_zh": INSTRUCTION_ZH,
        "instruction_en": INSTRUCTION_EN,
        "edit_category": "增加/增加实体（增加一个人）",
        "sources": [str(p) for p in SOURCE_VIDEOS],
        "succeeded": sum(1 for c in cases if c.get("result")),
        "failed": len(errors),
        "errors": errors,
        "cases": cases,
    }
    summary_path = out_root / "test_summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"\n测试结束：成功 {summary['succeeded']}/{len(SOURCE_VIDEOS)}，摘要 {summary_path}")
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
