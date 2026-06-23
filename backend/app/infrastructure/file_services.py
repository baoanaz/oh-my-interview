import hashlib
import mimetypes
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

from docx import Document
from pypdf import PdfReader

from app.core.errors import BusinessError, ErrorCode


MAX_KNOWLEDGE_BASE_FILE_SIZE = 50 * 1024 * 1024
MAX_RESUME_FILE_SIZE = 10 * 1024 * 1024
SUPPORTED_KNOWLEDGE_BASE_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".txt",
    ".md",
    ".markdown",
    ".mdown",
}
SUPPORTED_RESUME_EXTENSIONS = SUPPORTED_KNOWLEDGE_BASE_EXTENSIONS


@dataclass(frozen=True)
class StoredFile:
    key: str
    url: str


class FileHashService:
    def calculate_hash(self, data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()


class FileValidationService:
    def validate_knowledge_base_file(
        self,
        *,
        filename: str,
        content_type: str | None,
        content: bytes,
    ) -> None:
        if not content:
            raise BusinessError(ErrorCode.BAD_REQUEST, "请选择要上传的知识库文件")
        if len(content) > MAX_KNOWLEDGE_BASE_FILE_SIZE:
            raise BusinessError(ErrorCode.BAD_REQUEST, "文件大小超过限制")
        if not self.is_knowledge_base_file(content_type, filename):
            detected = content_type or "application/octet-stream"
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"不支持的文件类型: {detected}，支持的类型：PDF、DOCX、DOC、TXT、MD等",
            )

    def is_knowledge_base_file(self, content_type: str | None, filename: str) -> bool:
        suffix = Path(filename).suffix.lower()
        if suffix in SUPPORTED_KNOWLEDGE_BASE_EXTENSIONS:
            return True
        if content_type is None:
            return False
        lower_content_type = content_type.lower()
        return (
            "pdf" in lower_content_type
            or "msword" in lower_content_type
            or "wordprocessingml" in lower_content_type
            or "text/plain" in lower_content_type
            or "text/markdown" in lower_content_type
            or "text/x-markdown" in lower_content_type
            or "text/x-web-markdown" in lower_content_type
            or "application/rtf" in lower_content_type
        )

    def validate_resume_file(
        self,
        *,
        filename: str,
        content_type: str | None,
        content: bytes,
    ) -> None:
        if not content:
            raise BusinessError(ErrorCode.BAD_REQUEST, "请选择要上传的简历文件")
        if len(content) > MAX_RESUME_FILE_SIZE:
            raise BusinessError(ErrorCode.BAD_REQUEST, "简历文件大小不能超过 10MB")
        if not self.is_knowledge_base_file(content_type, filename):
            detected = content_type or "application/octet-stream"
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"不支持的简历文件类型: {detected}，支持的类型：PDF、DOCX、DOC、TXT、MD",
            )


class ContentTypeDetectionService:
    def detect_content_type(
        self,
        *,
        filename: str,
        content_type: str | None,
        content: bytes,
    ) -> str:
        suffix = Path(filename).suffix.lower()
        if content.startswith(b"%PDF"):
            return "application/pdf"
        if suffix == ".docx":
            return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        if suffix == ".doc":
            return "application/msword"
        if suffix in {".md", ".markdown", ".mdown"}:
            return "text/markdown"
        if suffix == ".txt":
            return "text/plain"
        guessed, _ = mimetypes.guess_type(filename)
        return guessed or content_type or "application/octet-stream"


class TextCleaningService:
    def clean_text(self, text: str) -> str:
        normalized = text.replace("\r\n", "\n").replace("\r", "\n")
        normalized = re.sub(r"[ \t\f\v]+", " ", normalized)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized)
        return normalized.strip()


class DocumentParseService:
    def __init__(self, text_cleaning_service: TextCleaningService | None = None) -> None:
        self.text_cleaning_service = text_cleaning_service or TextCleaningService()

    def parse_content(
        self,
        *,
        content: bytes,
        filename: str,
        content_type: str | None,
    ) -> str:
        suffix = Path(filename).suffix.lower()
        try:
            if suffix in {".txt", ".md", ".markdown", ".mdown"} or self._is_text_content_type(content_type):
                parsed = self._parse_text(content)
            elif suffix == ".pdf" or self._is_pdf_content_type(content_type):
                parsed = self._parse_pdf(content)
            elif suffix == ".docx" or self._is_docx_content_type(content_type):
                parsed = self._parse_docx(content)
            elif suffix == ".doc":
                raise BusinessError(
                    ErrorCode.KNOWLEDGE_BASE_PARSE_FAILED,
                    "DOC 文件解析暂未迁移，请先转换为 DOCX、PDF、TXT 或 MD",
                )
            else:
                raise BusinessError(
                    ErrorCode.KNOWLEDGE_BASE_PARSE_FAILED,
                    "不支持的知识库文件格式",
                )
        except BusinessError:
            raise
        except Exception as exc:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_PARSE_FAILED,
                f"文件解析失败: {exc}",
            ) from exc

        cleaned = self.text_cleaning_service.clean_text(parsed)
        if not cleaned:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_PARSE_FAILED,
                "无法从文件中提取文本内容，请确保文件格式正确",
            )
        return cleaned

    def _parse_text(self, content: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        return content.decode("utf-8", errors="ignore")

    def _parse_pdf(self, content: bytes) -> str:
        reader = PdfReader(BytesIO(content))
        return "\n".join(page.extract_text() or "" for page in reader.pages)

    def _parse_docx(self, content: bytes) -> str:
        try:
            document = Document(BytesIO(content))
        except BadZipFile as exc:
            raise BusinessError(
                ErrorCode.KNOWLEDGE_BASE_PARSE_FAILED,
                "DOCX 文件格式错误或已损坏",
            ) from exc
        paragraphs = [paragraph.text for paragraph in document.paragraphs]
        table_text = [
            cell.text
            for table in document.tables
            for row in table.rows
            for cell in row.cells
        ]
        return "\n".join(paragraphs + table_text)

    def _is_text_content_type(self, content_type: str | None) -> bool:
        if content_type is None:
            return False
        return content_type.lower().startswith("text/")

    def _is_pdf_content_type(self, content_type: str | None) -> bool:
        return content_type is not None and "pdf" in content_type.lower()

    def _is_docx_content_type(self, content_type: str | None) -> bool:
        return content_type is not None and "wordprocessingml" in content_type.lower()


class LocalFileStorageService:
    def __init__(self, root: Path) -> None:
        self.root = root

    def upload_knowledge_base(
        self,
        *,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        key = self._generate_file_key("knowledgebases", filename)
        return self._upload_file(key, content)

    def upload_resume(
        self,
        *,
        filename: str,
        content: bytes,
    ) -> StoredFile:
        key = self._generate_file_key("resumes", filename)
        return self._upload_file(key, content)

    def _upload_file(self, key: str, content: bytes) -> StoredFile:
        target = self._resolve_key(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
            temp.write(content)
            temp_path = Path(temp.name)
        temp_path.replace(target)
        return StoredFile(key=key, url=f"local://{key}")

    def _generate_file_key(self, prefix: str, filename: str) -> str:
        date_path = datetime.now().strftime("%Y/%m/%d")
        safe_filename = self._safe_filename(filename)
        return f"{prefix}/{date_path}/{uuid.uuid4().hex}_{safe_filename}"

    def download_file(self, file_key: str) -> bytes:
        target = self._resolve_key(file_key)
        if not target.exists() or not target.is_file():
            raise BusinessError(ErrorCode.STORAGE_DOWNLOAD_FAILED, f"文件不存在: {file_key}")
        try:
            return target.read_bytes()
        except OSError as exc:
            raise BusinessError(ErrorCode.STORAGE_DOWNLOAD_FAILED, "文件下载失败") from exc

    def delete_knowledge_base(self, file_key: str | None) -> None:
        if file_key is None or not file_key.strip():
            return
        target = self._resolve_key(file_key)
        if not target.exists():
            return
        try:
            target.unlink()
            self._prune_empty_parents(target.parent)
        except OSError as exc:
            raise BusinessError(ErrorCode.STORAGE_DELETE_FAILED, "文件删除失败") from exc

    def _safe_filename(self, filename: str) -> str:
        name = Path(filename).name.strip() or "upload"
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
        return safe[:160] or "upload"

    def _resolve_key(self, file_key: str) -> Path:
        normalized = Path(file_key)
        if normalized.is_absolute() or ".." in normalized.parts:
            raise BusinessError(ErrorCode.STORAGE_DOWNLOAD_FAILED, "文件路径非法")
        root = self.root.resolve()
        target = (root / normalized).resolve()
        if not target.is_relative_to(root):
            raise BusinessError(ErrorCode.STORAGE_DOWNLOAD_FAILED, "文件路径非法")
        return target

    def _prune_empty_parents(self, start: Path) -> None:
        root = self.root.resolve()
        current = start.resolve()
        while current != root and current.is_relative_to(root):
            try:
                current.rmdir()
            except OSError:
                return
            current = current.parent

    def clear_all(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)
