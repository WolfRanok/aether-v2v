"""SA-V 分片下载器的本地 HTTP 断点续传测试，不访问真实 CDN。"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scr"
for path in (ROOT, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import env  # noqa: E402
from video_download.pipeline import run_download  # noqa: E402
from video_download.sources.sav import (  # noqa: E402
    DownloadError,
    DownloadSettings,
    PartialMetadata,
    SavSource,
    ShardLink,
    download_sav_shard,
    load_shard_links,
    metadata_path,
    save_metadata,
)


CONTENT = (b"SA-V-local-test-" * 1024) + b"end"
SETTINGS = DownloadSettings(2, 2, 0, 0, 257)


class _ServerState:
    """保存本地模拟服务器的内容、验证器和故障开关。"""

    def __init__(self) -> None:
        self.content = CONTENT
        self.etag = '"etag-v1"'
        self.fail_once = False
        self.failed = False
        self.requests: list[dict[str, str | None]] = []


class _RangeHandler(BaseHTTPRequestHandler):
    """模拟支持 Range、If-Range、200 回退和 416 的 HTTP 服务。"""

    server: ThreadingHTTPServer

    def log_message(self, format: str, *args: object) -> None:
        """关闭测试服务器的访问日志，避免输出临时 URL。"""

    def do_GET(self) -> None:
        """根据请求头返回完整内容、部分内容或范围错误。"""

        state: _ServerState = self.server.state  # type: ignore[attr-defined]
        range_header = self.headers.get("Range")
        if_range = self.headers.get("If-Range")
        state.requests.append({"range": range_header, "if_range": if_range})
        start = 0
        partial = False
        if range_header and range_header.startswith("bytes=") and if_range == state.etag:
            start = int(range_header.removeprefix("bytes=").removesuffix("-"))
            if start >= len(state.content):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{len(state.content)}")
                self.end_headers()
                return
            partial = True

        body = state.content[start:] if partial else state.content
        self.send_response(206 if partial else 200)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("ETag", state.etag)
        if partial:
            self.send_header(
                "Content-Range", f"bytes {start}-{len(state.content) - 1}/{len(state.content)}"
            )
        self.end_headers()
        if state.fail_once and not state.failed:
            state.failed = True
            self.wfile.write(body[: len(body) // 2])
            self.wfile.flush()
            self.close_connection = True
            return
        self.wfile.write(body)


@contextmanager
def local_server(state: _ServerState):
    """在随机本地端口启动模拟 HTTP 服务并在测试后彻底关闭。"""

    server = ThreadingHTTPServer(("127.0.0.1", 0), _RangeHandler)
    server.state = state  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/shard?token=temporary"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def _write_link_table(
    path: Path,
    missing: int | None = None,
    duplicate: int | None = None,
    empty: int | None = None,
) -> None:
    """创建不含真实 CDN 地址的 56 分片测试链接表。"""

    lines = ["file_name\tcdn_link"]
    for number in range(56):
        if number == missing:
            continue
        url = "" if number == empty else f"http://localhost/{number}"
        lines.append(f"sav_{number:03d}.tar\t{url}")
        if number == duplicate:
            lines.append(f"sav_{number:03d}.tar\thttp://localhost/duplicate")
    lines.append("sav_test.tar\thttp://localhost/ignored")
    path.write_text("\n".join(lines), encoding="utf-8")


class LinkTableTests(unittest.TestCase):
    """验证链接筛选、连续性、重复项和空缺检测。"""

    def test_real_table_selects_exactly_all_training_shards(self) -> None:
        links = load_shard_links(ROOT / "docs" / "html" / "下载链接.txt")
        self.assertEqual(len(links), 56)
        self.assertEqual([link.number for link in links], list(range(56)))

    def test_duplicate_or_missing_shard_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "links.txt"
            _write_link_table(path, duplicate=12)
            with self.assertRaises(DownloadError):
                load_shard_links(path)
            _write_link_table(path, missing=12)
            with self.assertRaises(DownloadError):
                load_shard_links(path)

    def test_missing_columns_and_empty_link_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "links.txt"
            path.write_text("file_name\twrong_column\n", encoding="utf-8")
            with self.assertRaisesRegex(DownloadError, "file_name 和 cdn_link"):
                load_shard_links(path)
            _write_link_table(path, empty=12)
            with self.assertRaisesRegex(DownloadError, "sav_012.tar 下载链接为空"):
                load_shard_links(path)


class DownloadTests(unittest.TestCase):
    """通过本地服务验证新下载、续传、对象变化、416 和失败保留。"""

    def test_new_file_download_and_completed_file_skip(self) -> None:
        state = _ServerState()
        with tempfile.TemporaryDirectory() as directory, local_server(state) as url:
            output = Path(directory)
            shard = ShardLink(0, "sav_000.tar", url)
            result = download_sav_shard(shard, output, SETTINGS)
            self.assertEqual(result.status, "downloaded")
            self.assertEqual((output / shard.file_name).read_bytes(), CONTENT)
            skipped = download_sav_shard(shard, output, SETTINGS)
            self.assertEqual(skipped.status, "skipped")
            self.assertEqual(len(state.requests), 1)

    def test_206_resume_accepts_new_url_without_storing_it(self) -> None:
        state = _ServerState()
        with tempfile.TemporaryDirectory() as directory, local_server(state) as url:
            output = Path(directory)
            final = output / "sav_001.tar"
            part = Path(f"{final}.part")
            part.write_bytes(CONTENT[:3000])
            meta = metadata_path(part)
            save_metadata(meta, PartialMetadata(len(CONTENT), state.etag, None))
            changed_url = f"{url}&refreshed=yes"
            result = download_sav_shard(
                ShardLink(1, final.name, changed_url), output, SETTINGS
            )
            self.assertEqual(result.status, "resumed")
            self.assertEqual(final.read_bytes(), CONTENT)
            self.assertFalse(meta.exists())
            self.assertEqual(state.requests[0]["range"], "bytes=3000-")

    def test_etag_change_returns_200_and_restarts_safely(self) -> None:
        state = _ServerState()
        state.etag = '"etag-v2"'
        with tempfile.TemporaryDirectory() as directory, local_server(state) as url:
            output = Path(directory)
            final = output / "sav_002.tar"
            part = Path(f"{final}.part")
            part.write_bytes(b"old-object-prefix")
            save_metadata(
                metadata_path(part),
                PartialMetadata(99999, '"etag-v1"', None),
            )
            result = download_sav_shard(
                ShardLink(2, final.name, url), output, SETTINGS
            )
            self.assertEqual(result.status, "downloaded")
            self.assertEqual(final.read_bytes(), CONTENT)
            self.assertEqual(state.requests[0]["if_range"], '"etag-v1"')

    def test_416_with_complete_part_finalizes(self) -> None:
        state = _ServerState()
        with tempfile.TemporaryDirectory() as directory, local_server(state) as url:
            output = Path(directory)
            final = output / "sav_003.tar"
            part = Path(f"{final}.part")
            part.write_bytes(CONTENT)
            save_metadata(metadata_path(part), PartialMetadata(len(CONTENT), state.etag, None))
            result = download_sav_shard(
                ShardLink(3, final.name, url), output, SETTINGS
            )
            self.assertEqual(result.status, "resumed")
            self.assertEqual(final.read_bytes(), CONTENT)

    def test_interruption_keeps_partial_and_metadata(self) -> None:
        state = _ServerState()
        state.fail_once = True
        with tempfile.TemporaryDirectory() as directory, local_server(state) as url:
            output = Path(directory)
            final = output / "sav_004.tar"
            result = download_sav_shard(
                ShardLink(4, final.name, url), output, SETTINGS
            )
            self.assertEqual(result.status, "failed")
            part = Path(f"{final}.part")
            meta = metadata_path(part)
            self.assertTrue(part.is_file())
            self.assertGreater(part.stat().st_size, 0)
            payload = json.loads(meta.read_text(encoding="utf-8"))
            self.assertNotIn("url", payload)
            self.assertNotIn("http", meta.read_text(encoding="utf-8"))


class PathTests(unittest.TestCase):
    """验证 SA-V 适配器使用项目统一下载目录。"""

    def test_default_output_uses_shared_download_data_root(self) -> None:
        """SA-V 下载目录应与其他来源同处 download_data 下。"""

        self.assertEqual(
            env.SAV_DOWNLOAD_DIR.resolve(),
            (ROOT / "download_data" / "SA-V").resolve(),
        )


class SavSourceIntegrationTests(unittest.TestCase):
    """验证 SA-V 进入通用编排器后的未知大小、跳过和数量语义。"""

    def test_discovery_uses_unknown_sizes_and_numeric_order(self) -> None:
        source = SavSource(
            link_file=ROOT / "docs" / "html" / "下载链接.txt",
            progress_factory=None,
        )
        shards = source.discover_shards()
        self.assertEqual(len(shards), 56)
        self.assertEqual(shards[0].name, "sav_000.tar")
        self.assertEqual(shards[-1].name, "sav_055.tar")
        self.assertTrue(all(shard.size is None for shard in shards))

    def test_count_skips_nonempty_formal_tar(self) -> None:
        state = _ServerState()
        with (
            tempfile.TemporaryDirectory() as directory,
            tempfile.TemporaryDirectory() as links_directory,
            local_server(state) as url,
        ):
            output = Path(directory)
            links = Path(links_directory) / "links.txt"
            _write_link_table(links)
            source = SavSource(
                output_dir=output,
                link_file=links,
                progress_factory=None,
            )
            source._settings = SETTINGS
            (output / "sav_000.tar").write_bytes(b"already-complete")
            original_loader = source.discover_shards

            def discover_two():
                """解析真实格式，仅保留两个分片并将第二个指向本地服务。"""

                shards = original_loader()[:2]
                source._links_by_name["sav_001.tar"] = ShardLink(
                    1, "sav_001.tar", url
                )
                return shards

            source.discover_shards = discover_two
            summary = run_download(source, count=1, show_progress=False)

        self.assertEqual(summary.already_complete, 1)
        self.assertEqual(summary.downloaded, 1)
        self.assertEqual(summary.remaining, 0)


if __name__ == "__main__":
    unittest.main()
