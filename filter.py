"""多数据集视频技术筛选入口。

输入路径必须由命令行提供；默认将合格视频写入 data/<输入目录名>。
业务实现位于 scr/video_filter，入口只负责可移植导入路径和控制台编码。
"""

from __future__ import annotations

import sys
from pathlib import Path


_ROOT = Path(__file__).resolve().parent
_SRC = _ROOT / "scr"
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))


def _configure_stdio() -> None:
    """在 Windows 等环境中统一使用 UTF-8 输出中文进度与错误。"""

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def main() -> int:
    """加载独立 CLI 并返回标准退出码。"""

    _configure_stdio()
    from video_filter.cli import main as cli_main

    return cli_main()


if __name__ == "__main__":
    raise SystemExit(main())
