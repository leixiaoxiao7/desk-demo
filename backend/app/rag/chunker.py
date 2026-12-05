"""Markdown chunking for RAG knowledge base."""
from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Chunk:
    """A chunk of text from a knowledge base document."""
    doc_id: str
    title: str
    section_lang: str  # "中文" or "English"
    text: str

    def __post_init__(self):
        """Validate chunk."""
        if not self.text.strip():
            raise ValueError("Chunk text cannot be empty")


def chunk_markdown(doc_id: str, content: str, max_chars: int = 400) -> list[Chunk]:
    """Split markdown document into chunks.

    Strategy:
    1. Split by ## and ### headers
    2. If a section exceeds max_chars, split by paragraphs
    3. Extract section language from ## 中文 or ## English headers

    Args:
        doc_id: Document identifier
        content: Markdown content
        max_chars: Maximum characters per chunk (default 400)

    Returns:
        List of Chunk objects
    """
    chunks = []

    # Split by headers (## or ###)
    # Pattern to match headers and capture level, title, and content
    pattern = r'^(#{2,3})\s+(.+?)$'

    lines = content.split('\n')
    current_section = None
    current_lang = None
    current_text_lines = []

    for line in lines:
        match = re.match(pattern, line)

        if match:
            # Save previous section if exists
            if current_section and current_text_lines:
                text = '\n'.join(current_text_lines).strip()
                if text:
                    # Check if section is too long
                    if len(text) > max_chars:
                        # Split by paragraphs
                        for para_chunk in _split_by_paragraphs(text, max_chars):
                            chunks.append(Chunk(
                                doc_id=doc_id,
                                title=current_section,
                                section_lang=current_lang or "",
                                text=para_chunk
                            ))
                    else:
                        chunks.append(Chunk(
                            doc_id=doc_id,
                            title=current_section,
                            section_lang=current_lang or "",
                            text=text
                        ))

            # Start new section
            level = match.group(1)
            title = match.group(2).strip()
            current_section = title
            current_text_lines = []

            # Detect language from ## 中文 or ## English
            if level == '##':
                if '中文' in title or '繁體' in title or '繁体' in title:
                    current_lang = "中文"
                elif 'English' in title or 'english' in title:
                    current_lang = "English"
        else:
            # Accumulate content lines
            if current_section:  # Only accumulate if we're in a section
                current_text_lines.append(line)

    # Don't forget the last section
    if current_section and current_text_lines:
        text = '\n'.join(current_text_lines).strip()
        if text:
            if len(text) > max_chars:
                for para_chunk in _split_by_paragraphs(text, max_chars):
                    chunks.append(Chunk(
                        doc_id=doc_id,
                        title=current_section,
                        section_lang=current_lang or "",
                        text=para_chunk
                    ))
            else:
                chunks.append(Chunk(
                    doc_id=doc_id,
                    title=current_section,
                    section_lang=current_lang or "",
                    text=text
                ))

    return chunks


def _split_by_paragraphs(text: str, max_chars: int) -> list[str]:
    """Split text by paragraphs to fit within max_chars.

    Args:
        text: Text to split
        max_chars: Maximum characters per chunk

    Returns:
        List of text chunks
    """
    # Split by blank lines (paragraphs)
    paragraphs = re.split(r'\n\s*\n', text)

    chunks = []
    current_chunk = []
    current_length = 0

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        para_len = len(para)

        # If single paragraph exceeds max, just take it as is
        if para_len > max_chars:
            if current_chunk:
                chunks.append('\n\n'.join(current_chunk))
                current_chunk = []
                current_length = 0
            chunks.append(para)
        elif current_length + para_len + 2 <= max_chars:  # +2 for \n\n
            current_chunk.append(para)
            current_length += para_len + 2
        else:
            # Start new chunk
            if current_chunk:
                chunks.append('\n\n'.join(current_chunk))
            current_chunk = [para]
            current_length = para_len

    # Don't forget the last chunk
    if current_chunk:
        chunks.append('\n\n'.join(current_chunk))

    return chunks
