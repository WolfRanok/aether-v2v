"""通用视频分片下载器的离线测试，不访问真实仓库或下载大文件。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from io import BytesIO
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scr"
for path in (ROOT, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import env  # noqa: E402
from video_download.models import ShardInfo  # noqa: E402
from video_download.models import DownloadSummary  # noqa: E402
from video_download.cli import main as cli_main  # noqa: E402
from video_download.pipeline import run_download  # noqa: E402
from video_download.registry import available_sources, create_source  # noqa: E402
from video_download.sources.huggingface import HuggingFaceShardedSource  # noqa: E402
from video_download.sources.huggingface import ChineseDownloadProgress  # noqa: E402
from video_download.sources.openvidhd import OpenVidHdSource  # noqa: E402
from video_download.sources.uco3d import Uco3dSource  # noqa: E402


class FakeSource:
    """用小字节文件模拟远端分片、失败和强制重下行为。"""

    name = "fake"

    def __init__(
        self,
        output_dir: Path,
        shards: list[ShardInfo],
        failures: set[str] | None = None,
    ) -> None:
        self.output_dir = output_dir
        self.shards = shards
        self.failures = failures or set()
        self.calls: list[tuple[str, bool]] = []

    def discover_shards(self) -> list[ShardInfo]:
        """返回测试预设的远端清单。"""

        return list(self.shards)

    def download_shard(
        self,
        shard: ShardInfo,
        output_dir: Path,
        *,
        force: bool = False,
    ) -> Path:
        """写入指定大小的小文件，或按名称模拟下载错误。"""

        self.calls.append((shard.name, force))
        if shard.name in self.failures:
            raise OSError("模拟网络失败")
        path = output_dir / shard.name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x" * (shard.size or 1))
        return path


def sample_shards() -> list[ShardInfo]:
    """构造三个按编号排列、大小不同的模拟分片。"""

    return [
        ShardInfo("shard_0001.tar.gz", 1, 1),
        ShardInfo("shard_0002.tar.gz", 2, 2),
        ShardInfo("shard_0003.tar.gz", 3, 3),
    ]


class DownloadPipelineTests(unittest.TestCase):
    """验证新增数量、跳过、修复、失败、耗尽与全量行为。"""

    def test_count_skips_complete_and_downloads_new_shard(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "shard_0001.tar.gz").write_bytes(b"x")
            source = FakeSource(output, sample_shards())
            summary = run_download(source, count=1, show_progress=False)
            self.assertEqual(summary.already_complete, 1)
            self.assertEqual(summary.downloaded, 1)
            self.assertEqual(summary.remaining, 1)
            self.assertEqual(source.calls, [("shard_0002.tar.gz", False)])
            self.assertTrue(summary.target_met)

    def test_wrong_size_file_is_force_downloaded(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            (output / "shard_0002.tar.gz").write_bytes(b"wrong")
            source = FakeSource(output, sample_shards()[1:2])
            summary = run_download(source, count=1, show_progress=False)
            self.assertEqual(source.calls, [("shard_0002.tar.gz", True)])
            self.assertEqual(summary.downloaded, 1)
            self.assertEqual((output / "shard_0002.tar.gz").stat().st_size, 2)

    def test_unknown_size_uses_nonempty_completion_rule(self) -> None:
        """无清单大小的来源应跳过非空文件，并重新下载零字节文件。"""

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            complete = ShardInfo("response-sized-1.tar", None, 1)
            pending = ShardInfo("response-sized-2.tar", None, 2)
            (output / complete.name).write_bytes(b"complete")
            (output / pending.name).write_bytes(b"")
            source = FakeSource(output, [complete, pending])
            summary = run_download(source, count=1, show_progress=False)
            self.assertEqual(summary.already_complete, 1)
            self.assertEqual(summary.downloaded, 1)
            self.assertEqual(source.calls, [(pending.name, True)])

    def test_missing_count_downloads_all_remaining(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            source = FakeSource(output, sample_shards())
            summary = run_download(source, workers=2, show_progress=False)
            self.assertEqual(summary.downloaded, 3)
            self.assertEqual(summary.remaining, 0)
            self.assertTrue(summary.target_met)

    def test_failure_is_reported_and_does_not_stop_other_shards(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            source = FakeSource(output, sample_shards(), {"shard_0002.tar.gz"})
            summary = run_download(source, show_progress=False)
            self.assertEqual(summary.downloaded, 2)
            self.assertEqual(summary.failed, 1)
            self.assertEqual(summary.remaining, 1)
            self.assertFalse(summary.target_met)
            self.assertIn("shard_0002.tar.gz", summary.failures[0])

    def test_requested_new_count_exceeding_remaining_is_unmet(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            source = FakeSource(output, sample_shards()[:2])
            summary = run_download(source, count=3, show_progress=False)
            self.assertEqual(summary.downloaded, 2)
            self.assertFalse(summary.target_met)

    def test_invalid_count_and_workers_are_rejected_before_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            source = FakeSource(Path(directory), sample_shards())
            with self.assertRaises(ValueError):
                run_download(source, count=0, show_progress=False)
            with self.assertRaises(ValueError):
                run_download(source, workers=0, show_progress=False)

    def test_discovery_network_error_is_converted_to_runtime_error(self) -> None:
        """远端客户端异常应转为通用初始化错误，避免入口泄漏堆栈。"""

        with tempfile.TemporaryDirectory() as directory:
            source = FakeSource(Path(directory), sample_shards())
            source.discover_shards = lambda: (_ for _ in ()).throw(OSError("offline"))
            with self.assertRaisesRegex(RuntimeError, "远端分片清单"):
                run_download(source, show_progress=False)

    def test_source_can_require_explicit_count(self) -> None:
        """超大来源可在访问远端前强制要求用户提供下载数量。"""

        with tempfile.TemporaryDirectory() as directory:
            source = FakeSource(Path(directory), sample_shards())
            source.requires_count = True
            with self.assertRaisesRegex(ValueError, "必须显式提供 --count"):
                run_download(source, show_progress=False)
            self.assertEqual(source.calls, [])


class HuggingFaceSourceTests(unittest.TestCase):
    """验证 Hugging Face 清单动态过滤及编号排序，不依赖卡片中的总数。"""

    def test_discovery_filters_and_numerically_sorts_shards(self) -> None:
        entries = [
            SimpleNamespace(path="README.md", size=100),
            SimpleNamespace(path="shard_0116.tar.gz", size=30),
            SimpleNamespace(path="shard_0002.tar.gz", size=20),
            SimpleNamespace(path="nested/shard_0001.tar.gz", size=10),
            SimpleNamespace(path="shard_0001.tar.gz", size=10),
        ]

        class FakeApi:
            """记录调用参数并返回乱序仓库条目。"""

            def __init__(self) -> None:
                self.kwargs = None

            def list_repo_tree(self, repo_id, **kwargs):
                self.kwargs = (repo_id, kwargs)
                return entries

        api = FakeApi()
        source = HuggingFaceShardedSource(
            name="fixture",
            repo_id="owner/repo",
            revision="main",
            shard_pattern=r"^shard_(\d{4})\.tar\.gz$",
            output_dir=Path("unused"),
            api=api,
        )
        shards = source.discover_shards()
        self.assertEqual([item.name for item in shards], [
            "shard_0001.tar.gz",
            "shard_0002.tar.gz",
            "shard_0116.tar.gz",
        ])
        self.assertEqual(api.kwargs[0], "owner/repo")
        self.assertTrue(api.kwargs[1]["expand"])

    def test_huggingface_download_uses_chinese_progress_class(self) -> None:
        """单文件下载必须把自定义中文进度条传给官方客户端。"""

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            target = output / "shard_0001.tar.gz"
            target.write_bytes(b"x")
            source = HuggingFaceShardedSource(
                name="fixture",
                repo_id="owner/repo",
                revision="main",
                shard_pattern=r"^shard_(\d{4})\.tar\.gz$",
                output_dir=output,
                api=object(),
            )
            with patch(
                "video_download.sources.huggingface.hf_hub_download",
                return_value=str(target),
            ) as mocked:
                source.download_shard(ShardInfo(target.name, 1, 1), output)
        self.assertIs(mocked.call_args.kwargs["tqdm_class"], ChineseDownloadProgress)


class Uco3dSourceTests(unittest.TestCase):
    """验证 uCO3D 只从官方清单发现 RGB ZIP，不混入其他模态。"""

    def test_manifest_filters_rgb_archives_and_sorts_by_part_number(self) -> None:
        payload = {
            "rgb_videos": {
                "furniture": {
                    "part_rgb_videos_0002.zip": {
                        "filename": "part_rgb_videos_0002.zip",
                        "file_size_bytes": 20,
                    }
                },
                "stationery": {
                    "part_rgb_videos_0001.zip": {
                        "filename": "part_rgb_videos_0001.zip",
                        "file_size_bytes": 10,
                    }
                },
            },
            "depth_maps": {
                "furniture": {
                    "part_depth_maps_0001.zip": {
                        "filename": "part_depth_maps_0001.zip",
                        "file_size_bytes": 99,
                    }
                }
            },
        }

        class FakeResponse:
            """模拟 requests 响应并返回官方清单结构。"""

            def raise_for_status(self) -> None:
                """模拟成功的 HTTP 状态。"""

            def json(self):
                """返回测试清单。"""

                return payload

        class FakeSession:
            """记录清单 URL 和超时配置。"""

            def __init__(self) -> None:
                self.call = None

            def get(self, url, *, timeout):
                self.call = (url, timeout)
                return FakeResponse()

        session = FakeSession()
        with tempfile.TemporaryDirectory() as directory:
            source = Uco3dSource(output_dir=Path(directory), session=session)
            shards = source.discover_shards()
        self.assertEqual(
            [item.name for item in shards],
            ["part_rgb_videos_0001.zip", "part_rgb_videos_0002.zip"],
        )
        self.assertEqual([item.size for item in shards], [10, 20])
        self.assertTrue(source.requires_count)
        self.assertIn("category_to_archives.json", session.call[0])


def _small_zip_bytes(filename: str = "video.mp4") -> bytes:
    """在内存中创建可读取的小型 ZIP，用于模拟 OpenVidHD 逻辑归档。"""

    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(filename, b"mock-video")
    return buffer.getvalue()


class FakeOpenVidApi:
    """返回指定 OpenVidHD 仓库条目的轻量清单客户端。"""

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.kwargs = None

    def list_repo_tree(self, repo_id, **kwargs):
        """记录查询范围，并返回包含文件大小的模拟条目。"""

        self.kwargs = (repo_id, kwargs)
        return [SimpleNamespace(path=name, size=len(data)) for name, data in self.files.items()]


class FakeOpenVidDownloader:
    """把内存字节写入 local_dir，模拟 Hugging Face 的目录保留行为。"""

    def __init__(self, files: dict[str, bytes], fail_on: str | None = None) -> None:
        self.files = files
        self.fail_on = fail_on
        self.calls: list[str] = []

    def __call__(self, *, filename, local_dir, **kwargs):
        """写入远端文件，或按配置模拟某个物理分段下载失败。"""

        del kwargs
        self.calls.append(filename)
        if filename == self.fail_on:
            raise OSError("模拟 OpenVidHD 分段下载失败")
        target = Path(local_dir) / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(self.files[filename])
        return str(target)


class OpenVidHdSourceTests(unittest.TestCase):
    """验证 OpenVidHD 按逻辑 ZIP 发现、拼接、清理和续跑。"""

    def _files(self) -> tuple[dict[str, bytes], bytes, bytes]:
        """构造一个直接 ZIP、一个两段 ZIP、映射表和无关文件。"""

        direct_zip = _small_zip_bytes("direct.mp4")
        split_zip = _small_zip_bytes("split.mp4")
        boundary = len(split_zip) // 2
        files = {
            "OpenVidHD/OpenVidHD.json": b"[]",
            "OpenVidHD/OpenVidHD_part_10.zip": direct_zip,
            "OpenVidHD/OpenVidHD_part_2_part_ab": split_zip[boundary:],
            "OpenVidHD/OpenVidHD_part_2_part_aa": split_zip[:boundary],
            "OpenVidHD/README.md": b"ignored",
        }
        return files, direct_zip, split_zip

    def test_discovery_groups_remote_parts_and_sorts_logical_archives(self) -> None:
        files, direct_zip, split_zip = self._files()
        api = FakeOpenVidApi(files)
        with tempfile.TemporaryDirectory() as directory:
            source = OpenVidHdSource(output_dir=Path(directory), api=api)
            shards = source.discover_shards()

        self.assertEqual([item.name for item in shards], [
            "OpenVidHD_part_2.zip",
            "OpenVidHD_part_10.zip",
        ])
        self.assertEqual([item.size for item in shards], [len(split_zip), len(direct_zip)])
        self.assertEqual(len(shards[0].remote_files), 2)
        self.assertEqual(api.kwargs[1]["path_in_repo"], "OpenVidHD")
        self.assertFalse(api.kwargs[1]["recursive"])
        self.assertTrue(source.requires_count)

    def test_count_uses_complete_logical_zip_and_saves_manifest(self) -> None:
        files, direct_zip, split_zip = self._files()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            # 编号 2 已完整，因此 --count=1 应下载编号 10，而不是把物理段计数。
            (output / "OpenVidHD_part_2.zip").write_bytes(split_zip)
            downloader = FakeOpenVidDownloader(files)
            source = OpenVidHdSource(
                output_dir=output,
                api=FakeOpenVidApi(files),
                downloader=downloader,
            )
            summary = run_download(source, count=1, show_progress=False)

            self.assertEqual(summary.already_complete, 1)
            self.assertEqual(summary.downloaded, 1)
            self.assertEqual((output / "OpenVidHD_part_10.zip").read_bytes(), direct_zip)
            self.assertEqual((output / "OpenVidHD.json").read_bytes(), b"[]")
            self.assertNotIn("OpenVidHD/OpenVidHD.json", [item.name for item in source.discover_shards()])

    def test_split_archive_is_merged_and_physical_parts_are_removed(self) -> None:
        files, _, split_zip = self._files()
        # 本用例只保留编号 2，确保一次下载对应一个复合逻辑分片。
        files.pop("OpenVidHD/OpenVidHD_part_10.zip")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            source = OpenVidHdSource(
                output_dir=output,
                api=FakeOpenVidApi(files),
                downloader=FakeOpenVidDownloader(files),
            )
            summary = run_download(source, count=1, show_progress=False)

            self.assertEqual(summary.downloaded, 1)
            self.assertEqual((output / "OpenVidHD_part_2.zip").read_bytes(), split_zip)
            staging = output / env.OPENVIDHD_TEMP_DIRNAME / "OpenVidHD"
            self.assertFalse((staging / "OpenVidHD_part_2_part_aa").exists())
            self.assertFalse((staging / "OpenVidHD_part_2_part_ab").exists())

    def test_failed_split_is_retained_and_reused_on_next_run(self) -> None:
        files, _, split_zip = self._files()
        files.pop("OpenVidHD/OpenVidHD_part_10.zip")
        failed_name = "OpenVidHD/OpenVidHD_part_2_part_ab"
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            failing = FakeOpenVidDownloader(files, fail_on=failed_name)
            source = OpenVidHdSource(
                output_dir=output,
                api=FakeOpenVidApi(files),
                downloader=failing,
            )
            first = run_download(source, count=1, show_progress=False)
            retained = (
                output
                / env.OPENVIDHD_TEMP_DIRNAME
                / "OpenVidHD"
                / "OpenVidHD_part_2_part_aa"
            )
            self.assertEqual(first.failed, 1)
            self.assertTrue(retained.is_file())

            succeeding = FakeOpenVidDownloader(files)
            source._downloader = succeeding
            second = run_download(source, count=1, show_progress=False)
            self.assertEqual(second.downloaded, 1)
            self.assertEqual((output / "OpenVidHD_part_2.zip").read_bytes(), split_zip)
            self.assertNotIn("OpenVidHD/OpenVidHD_part_2_part_aa", succeeding.calls)


class RegistryAndEntryTests(unittest.TestCase):
    """验证来源注册、未知来源提示和入口的跨工作目录可用性。"""

    def test_acav100m_is_registered_and_unknown_source_lists_choices(self) -> None:
        self.assertIn("acav100m", available_sources())
        self.assertIn("openvidhd", available_sources())
        self.assertIn("sav", available_sources())
        self.assertIn("uco3d", available_sources())
        source = create_source("ACAV100M")
        self.assertEqual(source.name, "acav100m")
        with self.assertRaisesRegex(ValueError, "acav100m"):
            create_source("missing")

    def test_default_output_is_anchored_to_project_root(self) -> None:
        self.assertEqual(
            env.ACAV100M_DOWNLOAD_DIR.resolve(),
            (ROOT / "download_data" / "acav100m").resolve(),
        )
        self.assertEqual(
            env.UCO3D_DOWNLOAD_DIR.resolve(),
            (ROOT / "download_data" / "uco3d").resolve(),
        )
        self.assertEqual(
            env.OPENVIDHD_DOWNLOAD_DIR.resolve(),
            (ROOT / "download_data" / "openvidhd").resolve(),
        )
        self.assertEqual(
            env.SAV_DOWNLOAD_DIR.resolve(),
            (ROOT / "download_data" / "SA-V").resolve(),
        )

    def test_entry_help_works_outside_project_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(ROOT / "download_videos.py"), "--help"],
                cwd=directory,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
                check=False,
            )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--source", result.stdout)
        self.assertIn("--count", result.stdout)

    def test_cli_returns_one_for_unknown_source(self) -> None:
        """未知来源应输出可用来源并返回初始化错误码 1。"""

        output = StringIO()
        with redirect_stdout(output):
            code = cli_main(["--source", "missing", "--count", "1"])
        self.assertEqual(code, 1)
        self.assertIn("acav100m", output.getvalue())

    def test_sav_requires_count_and_links_before_network(self) -> None:
        """SA-V 缺少任一必填参数时应返回配置错误且不读取链接表。"""

        with redirect_stdout(StringIO()):
            missing_count = cli_main(["--source", "sav", "--links", "missing.txt"])
            missing_links = cli_main(["--source", "sav", "--count", "1"])
        self.assertEqual(missing_count, 1)
        self.assertEqual(missing_links, 1)

    def test_links_is_rejected_for_other_sources(self) -> None:
        """来源专用链接表参数不得静默影响 Hugging Face 来源。"""

        with redirect_stdout(StringIO()):
            code = cli_main([
                "--source",
                "acav100m",
                "--count",
                "1",
                "--links",
                "links.txt",
            ])
        self.assertEqual(code, 1)

    def test_cli_returns_two_when_requested_count_is_unmet(self) -> None:
        """下载失败或分片耗尽导致新增数不足时应返回退出码 2。"""

        summary = DownloadSummary(
            source="acav100m",
            discovered=2,
            already_complete=0,
            selected=2,
            downloaded=2,
            failed=0,
            remaining=0,
            requested=3,
        )
        with (
            patch("video_download.cli.create_source", return_value=object()),
            patch("video_download.cli.run_download", return_value=summary),
            redirect_stdout(StringIO()),
        ):
            code = cli_main(["--count", "3"])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
