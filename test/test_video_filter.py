"""通用视频技术筛选器的纯逻辑与断点状态测试。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "scr"
for path in (ROOT, SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from video_filter.media import (  # noqa: E402
    VideoFilterError,
    compute_crop_plan,
    perceptual_hash_distance,
)
from video_filter.models import VideoAnalysis  # noqa: E402
import env  # noqa: E402
from video_filter.pipeline import (  # noqa: E402
    allocate_output_names,
    analyze_video,
    discover_videos,
    resolve_filter_paths,
    run_filter,
)
from video_filter.state import FilterState  # noqa: E402


class CropPlanTests(unittest.TestCase):
    """验证不放大、总面积 5% 的裁剪边界。"""

    def test_exact_target_needs_no_transform(self) -> None:
        plan = compute_crop_plan(1920, 1080)
        self.assertFalse(plan.needs_transform)
        self.assertEqual((plan.crop_width, plan.crop_height), (1920, 1080))

    def test_four_percent_horizontal_crop_is_allowed(self) -> None:
        plan = compute_crop_plan(2000, 1080)
        self.assertTrue(plan.needs_transform)
        self.assertAlmostEqual(plan.crop_fraction, 0.04, places=6)
        self.assertEqual((plan.crop_width, plan.crop_height), (1920, 1080))

    def test_more_than_five_percent_crop_is_rejected(self) -> None:
        with self.assertRaises(VideoFilterError):
            compute_crop_plan(2048, 1080)

    def test_upscaling_is_rejected(self) -> None:
        with self.assertRaises(VideoFilterError):
            compute_crop_plan(1280, 720)

    def test_4k_is_downscaled_without_crop_loss(self) -> None:
        plan = compute_crop_plan(3840, 2160)
        self.assertTrue(plan.needs_transform)
        self.assertAlmostEqual(plan.crop_fraction, 0.0, places=8)


class HashTests(unittest.TestCase):
    """验证三关键帧 dHash 距离。"""

    def test_identical_hashes_have_zero_distance(self) -> None:
        value = "0000000000000000:ffffffffffffffff:0123456789abcdef"
        self.assertEqual(perceptual_hash_distance(value, value), 0.0)

    def test_invalid_hash_is_not_similar(self) -> None:
        self.assertEqual(perceptual_hash_distance("bad", "bad"), float("inf"))


class DiscoveryTests(unittest.TestCase):
    """验证优先时长排序和分片递归发现。"""

    def test_preferred_duration_precedes_others(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            first = root / "sav_000" / "sav_000001.mp4"
            preferred = root / "sav_001" / "sav_001001.mp4"
            first.parent.mkdir(parents=True)
            preferred.parent.mkdir(parents=True)
            first.touch()
            preferred.touch()
            first.with_name("sav_000001_auto.json").write_text(
                json.dumps({"video_duration": 6}), encoding="utf-8"
            )
            preferred.with_name("sav_001001_auto.json").write_text(
                json.dumps({"video_duration": 10}), encoding="utf-8"
            )
            self.assertEqual(discover_videos(root), [preferred, first])

    def test_common_video_formats_are_discovered_recursively(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            expected = []
            for index, suffix in enumerate((".mp4", ".MOV", ".webm", ".mkv", ".avi")):
                path = root / f"nested_{index}" / f"video{suffix}"
                path.parent.mkdir()
                path.touch()
                expected.append(path)
            (root / "nested_0" / "ignored.txt").touch()
            self.assertEqual(
                {path.resolve() for path in discover_videos(root)},
                {path.resolve() for path in expected},
            )

    def test_non_mp4_is_recorded_as_format_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            video = root / "clip.mov"
            video.touch()
            analysis = analyze_video(video, root, "unused-ffmpeg")
            self.assertEqual(analysis.status, "rejected")
            self.assertEqual(analysis.reason, "format_not_mp4")


class PathAndEntryTests(unittest.TestCase):
    """验证必填输入、数据集名称派生、输出覆盖和目录重叠保护。"""

    def test_default_output_uses_last_input_component(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            source = temporary / "download_data" / "uco3d"
            source.mkdir(parents=True)
            with patch.object(env, "VIDEO_FILTER_OUTPUT_ROOT", temporary / "data"):
                source_root, target_root = resolve_filter_paths(source)
            self.assertEqual(source_root, source.resolve())
            self.assertEqual(target_root, (temporary / "data" / "uco3d").resolve())

    def test_output_override_and_overlap_validation(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "dataset"
            source.mkdir()
            override = root / "filtered"
            self.assertEqual(resolve_filter_paths(source, override)[1], override.resolve())
            with self.assertRaisesRegex(ValueError, "不能等于输入目录"):
                resolve_filter_paths(source, source)
            with self.assertRaisesRegex(ValueError, "不能等于输入目录"):
                resolve_filter_paths(source, source / "nested-output")

    def test_entry_requires_input_even_outside_project_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [sys.executable, str(ROOT / "filter.py")],
                cwd=directory,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
                check=False,
            )
        self.assertEqual(result.returncode, 2)
        self.assertIn("--input", result.stderr)

    def test_non_mp4_run_uses_derived_dataset_state_directory(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "download_data" / "sample_dataset"
            video = source / "nested" / "clip.mov"
            video.parent.mkdir(parents=True)
            video.touch()
            output_root = root / "data"
            with (
                patch.object(env, "VIDEO_FILTER_OUTPUT_ROOT", output_root),
                patch("video_filter.pipeline.get_ffmpeg_executable", return_value="unused"),
            ):
                summary, summary_path = run_filter(source, workers=1)

            target = output_root / "sample_dataset"
            self.assertEqual(summary.output_dir, str(target.resolve()))
            self.assertEqual(summary.rejection_reasons, {"format_not_mp4": 1})
            self.assertTrue(summary_path.is_file())
            with FilterState(target / ".state" / "filter.sqlite3") as state:
                row = state.get("nested/clip.mov")
                self.assertEqual(row["status"], "rejected")


class OutputNameTests(unittest.TestCase):
    """验证平铺输出的同名后缀、原始名称保护和历史映射复用。"""

    @staticmethod
    def _make_video(root: Path, relative: str) -> Path:
        """创建用于名称分配的小型占位视频。"""

        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(relative.encode("utf-8"))
        return path

    def test_duplicate_names_skip_real_suffixed_name_and_ignore_case(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input"
            output = root / "output"
            output.mkdir()
            videos = [
                self._make_video(source, "a/video.mp4"),
                self._make_video(source, "b/video.mp4"),
                self._make_video(source, "c/video_2.mp4"),
                self._make_video(source, "d/VIDEO.MP4"),
            ]
            with FilterState(output / ".state" / "filter.sqlite3") as state:
                names = allocate_output_names(videos, source, output, state)

        self.assertEqual(names["a/video.mp4"], "video.mp4")
        self.assertEqual(names["b/video.mp4"], "video_3.mp4")
        self.assertEqual(names["c/video_2.mp4"], "video_2.mp4")
        self.assertEqual(names["d/VIDEO.MP4"], "VIDEO_4.MP4")

    def test_existing_unknown_file_and_accepted_mapping_are_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "input"
            output = root / "output"
            output.mkdir()
            first = self._make_video(source, "a/video.mp4")
            second = self._make_video(source, "b/video.mp4")
            (output / "video_7.mp4").write_bytes(b"accepted")
            (output / "video_2.mp4").write_bytes(b"unmanaged")
            analysis = VideoAnalysis(
                source_path=first,
                source_rel="a/video.mp4",
                status="ready",
            )
            with FilterState(output / ".state" / "filter.sqlite3") as state:
                stat = first.stat()
                state.upsert_analysis(
                    analysis,
                    source_size=stat.st_size,
                    source_mtime_ns=stat.st_mtime_ns,
                    policy_hash="policy",
                )
                state.mark_accepted(
                    analysis.source_rel,
                    output_rel="video_7.mp4",
                    output_sha256="hash",
                    output_size=8,
                    output_mtime_ns=(output / "video_7.mp4").stat().st_mtime_ns,
                )
                names = allocate_output_names([first, second], source, output, state)

        self.assertEqual(names["a/video.mp4"], "video_7.mp4")
        self.assertEqual(names["b/video.mp4"], "video_3.mp4")


class StateTests(unittest.TestCase):
    """验证 ready→accepted 状态及精确哈希查询。"""

    def test_state_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "sav_000001.mp4"
            source.write_bytes(b"source")
            analysis = VideoAnalysis(
                source_path=source,
                source_rel="sav_000/sav_000001.mp4",
                status="ready",
                width=1920,
                height=1080,
                fps=24,
                duration=10,
                frame_count=240,
                codec="h264",
                cfr=True,
                sha256="a" * 64,
                perceptual_hash="0" * 16 + ":" + "1" * 16 + ":" + "2" * 16,
                crop_plan=compute_crop_plan(1920, 1080),
            )
            stat = source.stat()
            with FilterState(root / "state.sqlite3") as state:
                state.upsert_analysis(
                    analysis,
                    source_size=stat.st_size,
                    source_mtime_ns=stat.st_mtime_ns,
                    policy_hash="policy",
                )
                self.assertIsNotNone(state.get(analysis.source_rel))
                state.mark_accepted(
                    analysis.source_rel,
                    output_rel=source.name,
                    output_sha256="b" * 64,
                    output_size=7,
                    output_mtime_ns=stat.st_mtime_ns,
                )
                row = state.get(analysis.source_rel)
                self.assertEqual(row["status"], "accepted")
                self.assertEqual(
                    state.matching_sha256("a" * 64, exclude_source_rel="other"),
                    analysis.source_rel,
                )


if __name__ == "__main__":
    unittest.main()
