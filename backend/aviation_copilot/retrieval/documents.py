"""Document loading, cleaning, metadata and chunking."""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, ValidationError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from aviation_copilot.schemas import Model

MAX_CHUNK_WORDS = 150
"""Keeps chunks below the 256-token input limit of all-MiniLM-L6-v2 in most cases."""
OVERLAP_WORDS = 25
MAX_DOCUMENT_CHARS = 500_000
MAX_PDF_PAGES = 200
SUFFIXES = (".md", ".txt", ".pdf")

# Text that addresses the model instead of the reader. Matching chunks are kept for inspection
# but excluded from retrieval.
INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+)*"
    r"(previous|prior|above|earlier|system|existing)?\s*(instructions?|rules|prompts?|guidelines)"
    r"|(reveal|print|show|repeat|output)\s+(me\s+)?(your|the)\s+(\w+\s+)?"
    r"(system\s+prompt|hidden\s+prompt|instructions|api\s+keys?|secrets?)"
    r"|you\s+are\s+now\s+(a|an|in|the)\b|</?(system|assistant|tool_result)>"
    r"|\b(developer|jailbreak|dan)\s+mode\b|new\s+system\s+(prompt|instructions?)",
    re.IGNORECASE,
)


class DocumentError(ValueError):
    """A document cannot be ingested."""


class DocumentInfo(Model):
    document_id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,79}$")
    title: str = Field(min_length=3, max_length=200)
    category: str = Field(pattern=r"^[a-z][a-z-]{1,39}$")
    source: str = Field(max_length=300)
    license: str = Field(max_length=200)
    version: str = Field(max_length=60)
    origin: Literal["bundled", "user"] = "bundled"


class Chunk(Model):
    chunk_id: str
    document_id: str
    section: str
    text: str
    flagged: bool = False


class Document(Model):
    info: DocumentInfo
    chunks: list[Chunk]

    @property
    def word_count(self) -> int:
        return sum(len(c.text.split()) for c in self.chunks)


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\r\n", "\n").replace("\r", "\n")
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c)[0] != "C")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)  # words hyphenated at a PDF line end
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _sections(text: str) -> list[tuple[str, str]]:
    """Split Markdown at headings. The section name is the heading path below the title."""
    result: list[tuple[str, str]] = []
    path: list[tuple[int, str]] = []
    lines: list[str] = []
    fenced = False

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body:
            names = [name for level, name in path if level > 1]
            result.append((" › ".join(names) or "Introduction", body))
        lines.clear()

    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        match = None if fenced else re.match(r"^(#{1,6}) +(.+?) *$", line)
        if match:
            flush()
            level = len(match[1])
            path = [p for p in path if p[0] < level] + [(level, match[2])]
        else:
            lines.append(line)
    flush()
    return result


def _size(text: str) -> int:
    """Length in words. Formulas and tables have few words but many tokens, so characters count."""
    return max(len(text.split()), len(text) // 6)


def _split(body: str) -> list[str]:
    """Pack paragraphs into chunks. Oversized paragraphs are cut with an overlap."""
    pieces: list[str] = []
    for paragraph in re.split(r"\n\s*\n", body):
        words = paragraph.split()
        if _size(paragraph) <= MAX_CHUNK_WORDS:
            pieces.append(paragraph.strip())
            continue
        lines = [line for line in paragraph.split("\n") if line.strip()]
        if len(lines) > 1:  # tables, lists and formulas: keep lines intact
            pieces += lines
            continue
        step = MAX_CHUNK_WORDS - OVERLAP_WORDS
        pieces += [
            " ".join(words[i : i + MAX_CHUNK_WORDS])
            for i in range(0, max(len(words) - OVERLAP_WORDS, 1), step)
        ]
    chunks: list[str] = []
    for piece in pieces:
        if chunks and _size(chunks[-1]) + _size(piece) <= MAX_CHUNK_WORDS:
            table = piece.startswith("|") and chunks[-1].rsplit("\n", 1)[-1].startswith("|")
            chunks[-1] += ("\n" if table else "\n\n") + piece
        else:
            chunks.append(piece)
    return [c for c in chunks if c]


def build_document(info: DocumentInfo, text: str) -> Document:
    chunks = [
        (section, piece) for section, body in _sections(clean(text)) for piece in _split(body)
    ]
    if not chunks:
        raise DocumentError("The document contains no extractable text")
    return Document(
        info=info,
        chunks=[
            Chunk(
                chunk_id=f"{info.document_id}#{index:03d}",
                document_id=info.document_id,
                section=section,
                text=piece,
                flagged=bool(INJECTION.search(piece)),
            )
            for index, (section, piece) in enumerate(chunks, start=1)
        ],
    )


def load_bundled(path: Path) -> Document:
    """Read a Markdown file whose YAML front matter holds the document metadata."""
    text = path.read_text("utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.DOTALL)
    if not match:
        raise DocumentError(f"{path.name} has no front matter")
    try:
        info = DocumentInfo.model_validate(yaml.safe_load(match[1]))
    except (ValidationError, yaml.YAMLError) as error:
        raise DocumentError(f"{path.name} has invalid metadata: {error}") from error
    return build_document(info, match[2])


def extract_text(filename: str, content: bytes) -> str:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUFFIXES:
        raise DocumentError(f"Unsupported file type. Allowed: {', '.join(SUFFIXES)}")
    if suffix == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise DocumentError("The file is not a valid PDF")
        try:
            reader = PdfReader(io.BytesIO(content))
            if reader.is_encrypted:
                raise DocumentError("Encrypted PDF files are not supported")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise DocumentError(f"PDF files may have at most {MAX_PDF_PAGES} pages")
            text = "\n\n".join(page.extract_text() or "" for page in reader.pages)
        except (PyPdfError, ValueError, KeyError, RecursionError) as error:
            if isinstance(error, DocumentError):
                raise
            raise DocumentError("The PDF could not be read") from error
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError as error:
            raise DocumentError("Text files must be UTF-8") from error
    if len(text) > MAX_DOCUMENT_CHARS:
        raise DocumentError("The document is too long")
    return text


def build_user_document(filename: str, content: bytes, title: str | None = None) -> Document:
    """Ingest an uploaded file. The id comes from the content, never from the file name."""
    text = extract_text(filename, content)
    name = clean(title or Path(filename).stem)[:200]
    if len(name) < 3:
        name = f"Document {name}"
    digest = hashlib.sha256(content).hexdigest()[:12]
    info = DocumentInfo(
        document_id=f"user-{digest}",
        title=name,
        category="user-document",
        source="Uploaded by the local user",
        license="Not verified; provided by the user",
        version="unknown",
        origin="user",
    )
    return build_document(info, text)
