"""ToAPIs 视频客户端：上传、Kling 视频编辑提交与轮询。"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import requests

import env
from v2v.config import ToApisConfig


@dataclass(frozen=True)
class VideoGenerationResult:
    """视频生成终态结果。"""

    task_id: str
    video_url: str
    video_format: str
    raw: dict[str, Any]


class ToApisVideoError(RuntimeError):
    """ToAPIs 视频接口错误。"""


def _headers(config: ToApisConfig) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {config.api_key}",
        "Content-Type": "application/json",
    }


def _endpoint(config: ToApisConfig, path: str) -> str:
    return f"{config.base_url.rstrip('/')}{path}"


def _raise_for_payload(response: requests.Response) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise ToApisVideoError(
            f"ToAPIs 返回非 JSON（HTTP {response.status_code}）: {response.text[:200]}"
        ) from exc

    if response.status_code >= 400 or payload.get("error"):
        error = payload.get("error") if isinstance(payload.get("error"), dict) else payload
        code = error.get("code", response.status_code)
        message = error.get("message") or str(payload)
        text = f"{code} {message}".casefold()
        if "privacyinformation" in text or "real person" in text:
            raise ToApisVideoError(
                f"ToAPIs 错误 [{code}]: {message}\n"
                "提示：Seedance-2 会拦截疑似真人出镜的参考视频。"
                "可换非真人素材，或按 ToAPIs Seedance-2 真人人像素材流程先认证再引用。"
            )
        raise ToApisVideoError(f"ToAPIs 错误 [{code}]: {message}")
    if not isinstance(payload, dict):
        raise ToApisVideoError("ToAPIs 响应顶层不是对象")
    return payload


def get_token_balance(config: ToApisConfig) -> dict[str, Any]:
    """查询当前 API Key 余额，用于低成本连通性验证。"""

    response = requests.get(
        _endpoint(config, "/v1/balance"),
        headers=_headers(config),
        timeout=env.V2V_API_TIMEOUT_SECONDS,
    )
    payload = response.json()
    if response.status_code >= 400:
        if isinstance(payload, dict) and payload.get("error"):
            error = payload["error"]
            code = error.get("code", response.status_code)
            message = error.get("message") or str(payload)
            raise ToApisVideoError(f"ToAPIs 错误 [{code}]: {message}")
        raise ToApisVideoError(f"ToAPIs HTTP {response.status_code}: {payload}")

    if not isinstance(payload, dict):
        raise ToApisVideoError("ToAPIs 余额响应不是对象")
    if payload.get("success") is False:
        raise ToApisVideoError(f"ToAPIs 余额查询失败: {payload.get('message') or payload}")
    return payload


def _extract_upload_url(payload: dict[str, Any], *, kind: str) -> str:
    url = payload.get("url")
    data = payload.get("data")
    if not url and isinstance(data, dict):
        url = data.get("url")
    if not isinstance(url, str) or not url.startswith("http"):
        raise ToApisVideoError(f"上传{kind}未返回 URL: {payload}")
    return url


def upload_image(config: ToApisConfig, image_path: Path) -> str:
    """上传本地图片并返回公开 URL。"""

    if not image_path.is_file():
        raise FileNotFoundError(f"图片不存在: {image_path}")

    mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp",
    }.get(image_path.suffix.lower(), "application/octet-stream")

    with image_path.open("rb") as handle:
        response = requests.post(
            _endpoint(config, env.TOAPIS_IMAGE_UPLOAD_PATH),
            headers={"Authorization": f"Bearer {config.api_key}"},
            files={"file": (image_path.name, handle, mime)},
            timeout=env.V2V_API_TIMEOUT_SECONDS,
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise ToApisVideoError(
            f"ToAPIs 返回非 JSON（HTTP {response.status_code}）: {response.text[:200]}"
        ) from exc
    if response.status_code >= 400:
        raise ToApisVideoError(f"上传图片失败 HTTP {response.status_code}: {payload}")
    if isinstance(payload, dict) and payload.get("success") is False:
        raise ToApisVideoError(f"上传图片失败: {payload.get('message') or payload}")
    if not isinstance(payload, dict):
        raise ToApisVideoError("上传图片响应不是对象")
    return _extract_upload_url(payload, kind="图片")


def upload_video(config: ToApisConfig, video_path: Path) -> str:
    """上传本地视频并返回公开 URL，供 video_list 真·视频编辑使用。"""

    if not video_path.is_file():
        raise FileNotFoundError(f"视频不存在: {video_path}")

    mime = {
        ".mp4": "video/mp4",
        ".webm": "video/webm",
        ".mov": "video/quicktime",
    }.get(video_path.suffix.lower(), "application/octet-stream")

    with video_path.open("rb") as handle:
        response = requests.post(
            _endpoint(config, env.TOAPIS_VIDEO_UPLOAD_PATH),
            headers={"Authorization": f"Bearer {config.api_key}"},
            files={"file": (video_path.name, handle, mime)},
            timeout=env.V2V_API_TIMEOUT_SECONDS,
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise ToApisVideoError(
            f"ToAPIs 返回非 JSON（HTTP {response.status_code}）: {response.text[:200]}"
        ) from exc
    if response.status_code >= 400:
        raise ToApisVideoError(f"上传视频失败 HTTP {response.status_code}: {payload}")
    if isinstance(payload, dict) and payload.get("success") is False:
        raise ToApisVideoError(f"上传视频失败: {payload.get('message') or payload}")
    if not isinstance(payload, dict):
        raise ToApisVideoError("上传视频响应不是对象")
    return _extract_upload_url(payload, kind="视频")


def download_file(url: str, output_path: Path) -> Path:
    """下载远程文件到本地路径。"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(
        url,
        stream=True,
        timeout=env.V2V_DOWNLOAD_TIMEOUT_SECONDS,
    ) as response:
        response.raise_for_status()
        with output_path.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=1024 * 256):
                if chunk:
                    handle.write(chunk)
    if not output_path.is_file() or output_path.stat().st_size <= 0:
        raise ToApisVideoError(f"下载结果为空: {output_path}")
    return output_path


def submit_kling_video_edit(
    config: ToApisConfig,
    *,
    prompt: str,
    video_url: str,
    mode: str | None = None,
    refer_type: str | None = None,
    keep_original_sound: str | None = None,
    client_business_id: str | None = None,
) -> dict[str, Any]:
    """提交 Kling 真·视频编辑任务（整段源视频 + 指令）。

    refer_type=base 时时长跟源视频，不传 duration。
    prompt 中必须包含 <<<video_1>>> 占位符。
    """

    body: dict[str, Any] = {
        "model": config.model,
        "prompt": prompt,
        "mode": mode if mode is not None else env.V2V_KLING_MODE,
        "video_list": [
            {
                "video_url": video_url,
                "refer_type": refer_type if refer_type is not None else env.V2V_KLING_REFER_TYPE,
                "keep_original_sound": (
                    keep_original_sound
                    if keep_original_sound is not None
                    else env.V2V_KLING_KEEP_ORIGINAL_SOUND
                ),
            }
        ],
    }
    if client_business_id:
        body["client_business_id"] = client_business_id

    response = requests.post(
        _endpoint(config, env.TOAPIS_VIDEO_GENERATIONS_PATH),
        headers=_headers(config),
        json=body,
        timeout=env.V2V_API_TIMEOUT_SECONDS,
    )
    return _raise_for_payload(response)


def submit_video_generation(
    config: ToApisConfig,
    *,
    prompt: str,
    duration: int | None = None,
    aspect_ratio: str | None = None,
    mode: str | None = None,
    client_business_id: str | None = None,
) -> dict[str, Any]:
    """提交文生视频任务（主要用于连通性探针，非主编辑路径）。"""

    body: dict[str, Any] = {
        "model": config.model,
        "prompt": prompt,
        "duration": duration if duration is not None else env.V2V_VIDEO_DURATION,
        "aspect_ratio": aspect_ratio if aspect_ratio is not None else env.V2V_VIDEO_ASPECT_RATIO,
        "mode": mode if mode is not None else "std",
    }
    if client_business_id:
        body["client_business_id"] = client_business_id

    response = requests.post(
        _endpoint(config, env.TOAPIS_VIDEO_GENERATIONS_PATH),
        headers=_headers(config),
        json=body,
        timeout=env.V2V_API_TIMEOUT_SECONDS,
    )
    return _raise_for_payload(response)


def get_video_task(config: ToApisConfig, task_id: str) -> dict[str, Any]:
    """查询视频任务状态。"""

    response = requests.get(
        _endpoint(config, f"{env.TOAPIS_VIDEO_GENERATIONS_PATH}/{task_id}"),
        headers=_headers(config),
        timeout=env.V2V_API_TIMEOUT_SECONDS,
    )
    return _raise_for_payload(response)


def wait_for_video_task(
    config: ToApisConfig,
    task_id: str,
    *,
    initial_wait: float | None = None,
    interval: float | None = None,
    timeout: float | None = None,
    on_progress: Callable[[float | int | None, str], None] | None = None,
) -> VideoGenerationResult:
    """轮询视频任务直到完成、失败或超时。

    on_progress(percent, status) 可选，用于驱动进度条。
    """

    initial = initial_wait if initial_wait is not None else env.V2V_VIDEO_POLL_INITIAL_SECONDS
    poll_interval = interval if interval is not None else env.V2V_VIDEO_POLL_INTERVAL_SECONDS
    max_wait = timeout if timeout is not None else env.V2V_VIDEO_POLL_TIMEOUT_SECONDS

    time.sleep(initial)
    started = time.monotonic()
    while time.monotonic() - started < max_wait:
        payload = get_video_task(config, task_id)
        status = str(payload.get("status") or "")
        progress = payload.get("progress", 0)
        if on_progress is not None:
            on_progress(progress, status)
        else:
            from v2v.progress import log

            log(f"  [ToAPIs] 任务 {task_id} 状态={status} 进度={progress}%")

        if status == "completed":
            if on_progress is not None:
                on_progress(100, status)
            result = payload.get("result") or {}
            data = result.get("data") or []
            if not data:
                raise ToApisVideoError(f"任务已完成但缺少 result.data: {payload}")
            first = data[0]
            url = first.get("url")
            if not isinstance(url, str) or not url.startswith("http"):
                raise ToApisVideoError(f"任务已完成但缺少视频 URL: {payload}")
            return VideoGenerationResult(
                task_id=task_id,
                video_url=url,
                video_format=str(first.get("format") or "mp4"),
                raw=payload,
            )

        if status == "failed":
            error = payload.get("error") or {}
            message = error.get("message") if isinstance(error, dict) else str(error)
            raise ToApisVideoError(
                f"视频生成失败: {message or 'unknown'}; raw={payload}"
            )

        time.sleep(poll_interval + random.uniform(0, 1))

    raise TimeoutError(f"视频任务超时（>{max_wait}s）: {task_id}")
