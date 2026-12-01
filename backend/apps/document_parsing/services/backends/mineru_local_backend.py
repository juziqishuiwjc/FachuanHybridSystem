"""MinerU 本地自托管后端实现（mineru-kit api-server，MinerU V1 协议）"""

import logging
import tempfile
import time
import urllib.parse
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx

from apps.core.http.httpx_clients import get_sync_http_client
from apps.core.services.system_config_service import SystemConfigService
from apps.document_parsing.exceptions import MineruAPIError, ParsingTimeoutError
from apps.document_parsing.protocols.document_parser_protocol import ParsedDocument, TextExtractionResult
from apps.document_parsing.services.backends._page_artifacts import (
    clean_page_artifacts,
    collect_header_texts,
    normalize_text,
)

logger = logging.getLogger(__name__)
_config_service = SystemConfigService()


class MineruLocalBackend:
    """MinerU 本地自托管后端

    通过 HTTP 调用自托管的 MinerU 解析服务（mineru-kit api-server，MinerU V1 协议），
    文件全程不经过任何第三方云平台。服务端启动方式：

        mineru-kit api-server --host 127.0.0.1 --port 8765 --tier basic

    容器内经 host.docker.internal 访问宿主机服务；地址由 SystemConfig 的
    MINERU_LOCAL_API_URL 配置，默认 http://host.docker.internal:8765。
    """

    DEFAULT_API_URL = "http://host.docker.internal:8765"
    POLL_INTERVAL = 3  # 轮询间隔（秒）

    # 后端能力声明：本地解析单文件也需要数十秒到数分钟，走异步任务队列
    requires_async_execution: bool = True

    def __init__(
        self,
        api_url: str | None = None,
        timeout: int = 60,
        poll_timeout: int = 1800,
    ):
        """初始化 MinerU 本地后端

        Args:
            api_url: 自托管 MinerU 服务基础地址。
                     未提供时从 SystemConfig 的 MINERU_LOCAL_API_URL 读取，
                     仍未配置则使用 DEFAULT_API_URL。
            timeout: 单次 HTTP 请求超时时间（秒）
            poll_timeout: 解析任务总轮询超时时间（秒）
        """
        configured = _config_service.get_value_internal("MINERU_LOCAL_API_URL")
        self.api_url = (api_url or configured or self.DEFAULT_API_URL).rstrip("/")
        self.timeout = timeout
        self.poll_timeout = poll_timeout

        logger.info(
            "初始化 MinerU 本地后端: api_url=%s http_timeout=%ds poll_timeout=%ds",
            self.api_url,
            self.timeout,
            self.poll_timeout,
        )

    def parse_document(
        self,
        file_path: str,
        file_type: str = "pdf",
        extract_tables: bool = True,
        extract_images: bool = False,
        return_markdown: bool = False,
        **kwargs: Any,
    ) -> ParsedDocument:
        """通过自托管 MinerU 服务解析文档

        Args:
            file_path: 文件路径
            file_type: 文件类型
            extract_tables: 是否提取表格（MinerU 默认提取）
            extract_images: 是否提取图片
            return_markdown: 是否返回 Markdown
            **kwargs: 其他参数

        Returns:
            ParsedDocument 解析结果
        """
        file_path_obj = Path(file_path)
        if not file_path_obj.exists():
            raise FileNotFoundError(f"文件不存在: {file_path}")

        start_time = time.time()
        logger.info("开始 MinerU 本地解析: %s", file_path)

        try:
            task_id = self._create_task_and_upload(file_path_obj)
            result_url = self._poll_task_result(task_id)
            parsed = self._parse_result_zip(
                result_url,
                task_id=task_id,
                duration_s=time.time() - start_time,
                return_markdown=return_markdown,
                extract_images=extract_images,
            )

            logger.info(
                "MinerU 本地解析完成: %s (%.2fs, %d 字符)",
                file_path,
                time.time() - start_time,
                len(parsed.text),
            )
            return parsed

        except (MineruAPIError, ParsingTimeoutError):
            raise
        except Exception as e:
            logger.error("MinerU 本地解析失败: %s - %s", file_path, str(e))
            raise MineruAPIError(f"MinerU 本地解析失败: {e}") from e

    def extract_text(
        self,
        file_path: str,
        max_length: int | None = None,
        **kwargs: Any,
    ) -> TextExtractionResult:
        """提取文档纯文本

        Args:
            file_path: 文件路径
            max_length: 最大文本长度

        Returns:
            TextExtractionResult 提取结果
        """
        try:
            parsed = self.parse_document(
                file_path=file_path,
                extract_tables=False,
                extract_images=False,
                return_markdown=False,
                **kwargs,
            )

            text = parsed.text
            if max_length and len(text) > max_length:
                text = text[:max_length]

            return TextExtractionResult(
                text=text,
                success=True,
                method="mineru_local",
                metadata=parsed.metadata,
            )

        except Exception as e:
            logger.error("MinerU 本地文本提取失败: %s - %s", file_path, str(e))
            return TextExtractionResult(
                text="",
                success=False,
                method="mineru_local",
                metadata={"error": str(e)},
            )

    def get_supported_formats(self) -> list[str]:
        """获取支持的文件格式"""
        return ["pdf", "doc", "docx", "ppt", "pptx", "xls", "xlsx", "jpg", "jpeg", "png"]

    def _rebase_url(self, url: str) -> str:
        """把服务返回的绝对 URL 重写到当前 api_url 基地址上

        api-server 按「它看到的 Host」生成上传/下载链接（默认 127.0.0.1:port）。
        容器内经 host.docker.internal 访问时，127.0.0.1 不可达，
        因此保留路径、把 scheme+netloc 替换为 api_url 的对应部分。
        """
        parts = urllib.parse.urlsplit(url)
        api = urllib.parse.urlsplit(self.api_url)
        return urllib.parse.urlunparse(
            (api.scheme, api.netloc, parts.path, "", parts.query, parts.fragment)
        )

    def _create_task_and_upload(self, file_path_obj: Path) -> str:
        """创建解析任务并上传文件

        Args:
            file_path_obj: 本地文件路径对象

        Returns:
            task_id（用于轮询结果）
        """
        file_name = file_path_obj.name
        file_bytes = file_path_obj.read_bytes()

        client = get_sync_http_client()
        payload = {
            "output_formats": ["default"],
            "files": [{"file_name": file_name, "bytes": len(file_bytes)}],
        }

        try:
            response = client.post(
                f"{self.api_url}/v1/tasks",
                json=payload,
                timeout=self.timeout,
            )
            response.raise_for_status()
            task = response.json()
        except httpx.HTTPStatusError as e:
            body = e.response.text[:300] if e.response is not None else ""
            raise MineruAPIError(f"创建任务被拒绝 (HTTP {e.response.status_code}): {body}") from e
        except httpx.HTTPError as e:
            raise MineruAPIError(
                f"无法连接 MinerU 本地服务 ({self.api_url})，"
                f"请确认宿主机已启动: mineru-kit api-server --port 8765。错误: {e}"
            ) from e

        task_id = task.get("task_id")
        if not task_id:
            raise MineruAPIError(f"创建任务失败: 响应缺少 task_id: {str(task)[:200]}")

        files = task.get("files") or []
        if not files:
            raise MineruAPIError("创建任务失败: 响应缺少 files")
        upload = files[0].get("upload") or {}
        upload_url = self._rebase_url(upload.get("url") or "")
        if not upload_url:
            raise MineruAPIError("创建任务失败: 响应缺少上传链接")

        upload_headers = upload.get("headers") or {}
        upload_response = client.put(
            upload_url,
            content=file_bytes,
            headers=upload_headers,
            timeout=self.timeout,
        )
        upload_response.raise_for_status()

        logger.info("文件上传成功: %s (task_id=%s)", file_name, task_id)
        return str(task_id)

    def _poll_task_result(self, task_id: str) -> str:
        """轮询任务直到完成，返回结果文件下载地址

        Args:
            task_id: 任务 ID

        Returns:
            result_url（结果 ZIP 下载地址）

        Raises:
            ParsingTimeoutError: 轮询超时
            MineruAPIError: 任务失败
        """
        client = get_sync_http_client()
        url = f"{self.api_url}/v1/tasks/{task_id}"
        start_time = time.time()

        while True:
            elapsed = time.time() - start_time
            if elapsed > self.poll_timeout:
                raise ParsingTimeoutError(f"任务超时 ({self.poll_timeout}秒): task_id={task_id}")

            try:
                response = client.get(url, timeout=self.timeout)
                response.raise_for_status()
                task = response.json()
            except httpx.HTTPError as e:
                logger.warning("轮询请求失败: %s，将重试", e)
                time.sleep(self.POLL_INTERVAL)
                continue

            status = task.get("status", "")
            files = task.get("files") or []
            file_result: dict = files[0] if files else {}
            file_status = file_result.get("status", "")

            if status in ("completed", "partial") or file_status == "completed":
                result_url = self._rebase_url(file_result.get("result_url") or "")
                if not result_url:
                    raise MineruAPIError(f"任务完成但缺少 result_url: {str(task)[:200]}")
                logger.info("MinerU 本地任务完成: %s (%.1fs)", task_id, elapsed)
                return str(result_url)

            if status in ("failed", "canceled") or file_status in ("failed", "canceled"):
                error = file_result.get("error") or {}
                err_msg = error.get("message") or status or "未知错误"
                raise MineruAPIError(f"任务失败: {err_msg}")

            logger.debug(
                "任务进行中: task_id=%s (status=%s, elapsed=%.1fs)",
                task_id,
                status,
                elapsed,
            )
            time.sleep(self.POLL_INTERVAL)

    def _parse_result_zip(
        self,
        result_url: str,
        task_id: str,
        duration_s: float,
        return_markdown: bool = False,
        extract_images: bool = False,
    ) -> ParsedDocument:
        """下载并解析结果 ZIP 文件

        Args:
            result_url: 结果 ZIP 下载地址
            task_id: 任务 ID（写入元数据）
            duration_s: 解析耗时（写入元数据）
            return_markdown: 是否包含 Markdown
            extract_images: 是否提取图片

        Returns:
            ParsedDocument 解析结果
        """
        client = get_sync_http_client()

        try:
            response = client.get(result_url, timeout=self.timeout)
            response.raise_for_status()

            with tempfile.TemporaryDirectory() as tmp_dir:
                zip_path = Path(tmp_dir) / "result.zip"
                zip_path.write_bytes(response.content)

                with zipfile.ZipFile(zip_path, "r") as zf:
                    zf.extractall(tmp_dir)

                # 查找关键文件（本地结果包：markdown.md / structured_content.json / images/）
                md_file = None
                content_list_file = None
                image_files: list[Path] = []

                for f in Path(tmp_dir).rglob("*"):
                    if f.suffix == ".md":
                        md_file = f
                    elif f.name in ("structured_content.json",) or f.name.endswith("_content_list.json"):
                        content_list_file = f
                    elif f.suffix in (".jpg", ".jpeg", ".png"):
                        image_files.append(f)

                # 收集已知页眉文本（用于清理 markdown 残留）
                header_texts: list[str] = []
                if content_list_file:
                    header_texts = self._collect_header_texts_from_content_list(content_list_file)

                # 提取文本（content list 为空/解析失败时回退到清理后的 markdown）
                text = ""
                if content_list_file:
                    text = self._extract_text_from_content_list(content_list_file)
                if not text and md_file:
                    text = clean_page_artifacts(md_file.read_text(encoding="utf-8"), exclude_lines=header_texts)

                # 提取 Markdown
                markdown = None
                if return_markdown and md_file:
                    markdown = clean_page_artifacts(md_file.read_text(encoding="utf-8"), exclude_lines=header_texts)

                # 提取图片路径
                images = None
                if extract_images:
                    images = [str(f) for f in image_files]

                metadata = {
                    "task_id": task_id,
                    "duration_s": round(duration_s, 2),
                    "has_images": len(image_files) > 0,
                    "image_count": len(image_files),
                }

                return ParsedDocument(
                    text=text,
                    markdown=markdown,
                    images=images,
                    metadata=metadata,
                    parse_method="mineru_local",
                )

        except zipfile.BadZipFile as e:
            raise MineruAPIError(f"结果 ZIP 文件损坏: {e}") from e
        except Exception as e:
            raise MineruAPIError(f"解析结果失败: {e}") from e

    def _iter_blocks(self, obj: Any) -> Iterator[dict[str, Any]]:
        """递归遍历 content list JSON，产出所有带 type 的内容块

        兼容两种结构：
        - 云端 ``*_content_list.json``：平铺 ``list[dict]``，文本字段为 ``text``
        - 本地 ``structured_content.json``：``{"pages": [{"blocks": [...]}]}``，
          文本字段为 ``content``
        """
        if isinstance(obj, dict):
            if "type" in obj:
                yield obj
            for value in obj.values():
                yield from self._iter_blocks(value)
        elif isinstance(obj, list):
            for item in obj:
                yield from self._iter_blocks(item)

    @staticmethod
    def _block_text(block: dict[str, Any]) -> str:
        """读取内容块的文本（兼容 content / text 两种字段名）"""
        return str(block.get("content") or block.get("text") or "")

    def _extract_text_from_content_list(self, content_list_path: Path) -> str:
        """从 content list JSON 提取文本（排除页眉页脚）

        MinerU 将页眉识别为 header 类型、页脚为 footer，部分页眉会被误识别为
        text 类型。通过归一化匹配（去除标点后比较）过滤被误识别的页眉。

        Args:
            content_list_path: content list JSON 文件路径

        Returns:
            提取的文本（不含页眉页脚）
        """
        import json

        try:
            with open(content_list_path, encoding="utf-8") as f:
                content_list = json.load(f)

            blocks = list(self._iter_blocks(content_list))

            excluded_norm: set[str] = set()
            for block in blocks:
                if block.get("type") in ("header", "footer"):
                    text = self._block_text(block).strip()
                    if text:
                        excluded_norm.add(normalize_text(text))

            texts = []
            for block in blocks:
                block_type = block.get("type", "")
                block_text = self._block_text(block)

                if block_type == "text" and block_text:
                    if normalize_text(block_text) in excluded_norm:
                        continue
                    texts.append(block_text)

            return "\n".join(texts)

        except Exception as e:
            logger.warning("解析 content list JSON 失败: %s", e)
            return ""

    def _collect_header_texts_from_content_list(self, content_list_path: Path) -> list[str]:
        """从 content list JSON 收集 header 类型的文本（用于清理 markdown）"""
        import json

        try:
            with open(content_list_path, encoding="utf-8") as f:
                content_list = json.load(f)
        except Exception as e:
            logger.warning("读取 content list JSON 失败: %s", e)
            return []

        blocks = self._iter_blocks(content_list)
        return collect_header_texts(
            [b for b in blocks if b.get("type") == "header"],
            header_type="header",
        )
