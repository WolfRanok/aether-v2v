"""Video2Video 项目唯一入口脚本。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# 保证从任意工作目录启动时都能 import env 与 scr/v2v
_ROOT = Path(__file__).resolve().parent
_SRC = _ROOT / "scr"
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _configure_stdio() -> None:
    """Windows 控制台 UTF-8 输出。"""

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Video2Video 局部实体编辑对数据生产入口",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=None,
        help="源视频目录（默认 data/dataset_test；最后一级目录名为数据集名）",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="最多处理 N 个视频；按文件名字典序取前 N 个合格视频（默认全部）",
    )
    parser.add_argument(
        "--resume",
        type=Path,
        default=None,
        metavar="BATCH_DIR",
        help="断点续跑：指向已有批次输出目录（如 output/2026-07-27/dataset_test_1）",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        metavar="N",
        help=(
            "并发处理样本数（默认 min(V2V_VIDEO_CONCURRENCY, V2V_VL_CONCURRENCY)，"
            "当前默认约 5）"
        ),
    )
    subparsers = parser.add_subparsers(dest="command")

    check = subparsers.add_parser(
        "check-config",
        help="验证 Qwen 与 ToAPIs 配置是否可用",
    )
    check.add_argument(
        "--skip-video-probe",
        action="store_true",
        help="只测 Qwen 文本探针与 ToAPIs 余额，不提交视频生成任务",
    )

    subparsers.add_parser(
        "run",
        help="批量处理源视频目录，生成编辑指令与结果视频",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)

    # 无子命令时默认执行批量 run
    command = args.command or "run"

    if command == "check-config":
        from v2v.connectivity import run_connectivity_check

        report = run_connectivity_check(skip_video_generation=args.skip_video_probe)
        if report.ok or (args.skip_video_probe and report.qwen_ok and report.toapis_balance_ok):
            print("\n配置检查通过。")
            return 0
        print("\n配置检查未完全通过：")
        for item in report.errors:
            print(f"  - {item}")
        return 1

    if command == "run":
        from v2v.pipeline_run import run_batch

        try:
            summary = run_batch(
                args.input,
                limit=args.limit,
                resume_dir=args.resume,
                workers=args.workers,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"错误: {exc}")
            return 1
        return 0 if summary.failed == 0 else 2

    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
