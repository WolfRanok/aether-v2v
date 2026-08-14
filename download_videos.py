"""视频数据分片下载入口。

入口只负责准备导入路径、统一控制台编码并调用 ``scr/video_download`` 中的业务 CLI。
"""

from __future__ import annotations

import sys
from pathlib import Path


_ROOT = Path(__file__).resolve().parent
_SRC = _ROOT / "scr"
for _path in (_ROOT, _SRC):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


def _configure_stdio() -> None:
    """在 Windows 等环境中统一使用 UTF-8 输出中文进度与错误。"""

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")


def main() -> int:
    """加载视频下载 CLI 并返回标准退出码。"""

    _configure_stdio()
    from video_download.cli import main as cli_main

    return cli_main()


if __name__ == "__main__":
    raise SystemExit(main())
