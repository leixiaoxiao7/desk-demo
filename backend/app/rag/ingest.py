"""RAG knowledge base ingestion.

Usage:
    python -m app.rag.ingest
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import numpy as np
from pathlib import Path

from app.domain import load_clinic
from app.rag.chunker import chunk_markdown
from app.deps import get_deps
from app.config import settings


def _hash_file(path: Path) -> str:
    """Compute SHA256 hash of file content."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _generate_doctors_md(clinic_path: Path) -> str:
    """Generate doctors.md from clinic.json.

    Args:
        clinic_path: Path to clinic.json

    Returns:
        Markdown content
    """
    clinic = load_clinic(clinic_path)

    lines = ["# 醫生資料", "", "## 中文", ""]

    # Group doctors by branch
    branches_map = {b.id: b for b in clinic.branches}

    for doctor in clinic.doctors:
        branch = branches_map.get(doctor.branch)
        branch_name = branch.name.yue if branch else doctor.branch

        lines.append(f"### {doctor.name.yue}")
        lines.append(f"- **分店**：{branch_name}")
        lines.append(f"- **專科**：{doctor.specialty}")

        # Languages
        lang_names = []
        for lang in doctor.languages:
            if lang == "yue":
                lang_names.append("廣東話")
            elif lang == "en":
                lang_names.append("英文")
            elif lang == "zh":
                lang_names.append("普通話")
        lines.append(f"- **語言**：{', '.join(lang_names)}")

        # Services
        service_names = []
        for svc_id in doctor.services:
            svc = clinic.get_service(svc_id)
            if svc:
                service_names.append(svc.name.yue)
        lines.append(f"- **服務**：{', '.join(service_names)}")

        # Schedule
        schedule_parts = []
        days_map = {
            "mon": "星期一", "tue": "星期二", "wed": "星期三",
            "thu": "星期四", "fri": "星期五", "sat": "星期六", "sun": "星期日"
        }
        for day, parts in doctor.schedule.items():
            day_name = days_map.get(day, day)
            if parts:
                parts_str = "、".join("上午" if p == "am" else "下午" for p in parts)
                schedule_parts.append(f"{day_name}{parts_str}")
        if schedule_parts:
            lines.append(f"- **應診時間**：{'; '.join(schedule_parts)}")

        # Bio / 履歷
        bio_yue = doctor.profile.get("yue")
        if bio_yue:
            lines.append(f"- **履歷**：{bio_yue}")

        lines.append("")

    # English section
    lines.append("## English")
    lines.append("")

    for doctor in clinic.doctors:
        branch = branches_map.get(doctor.branch)
        branch_name = branch.name.en if branch else doctor.branch

        lines.append(f"### {doctor.name.en}")
        lines.append(f"- **Branch**: {branch_name}")
        lines.append(f"- **Specialty**: {doctor.specialty}")

        # Languages
        lang_names = []
        for lang in doctor.languages:
            if lang == "yue":
                lang_names.append("Cantonese")
            elif lang == "en":
                lang_names.append("English")
            elif lang == "zh":
                lang_names.append("Mandarin")
        lines.append(f"- **Languages**: {', '.join(lang_names)}")

        # Services
        service_names = []
        for svc_id in doctor.services:
            svc = clinic.get_service(svc_id)
            if svc:
                service_names.append(svc.name.en)
        lines.append(f"- **Services**: {', '.join(service_names)}")

        # Schedule
        schedule_parts = []
        days_map = {
            "mon": "Monday", "tue": "Tuesday", "wed": "Wednesday",
            "thu": "Thursday", "fri": "Friday", "sat": "Saturday", "sun": "Sunday"
        }
        for day, parts in doctor.schedule.items():
            day_name = days_map.get(day, day)
            if parts:
                parts_str = ", ".join("morning" if p == "am" else "afternoon" for p in parts)
                schedule_parts.append(f"{day_name} {parts_str}")
        if schedule_parts:
            lines.append(f"- **Consultation hours**: {'; '.join(schedule_parts)}")

        # Bio
        bio_en = doctor.profile.get("en")
        if bio_en:
            lines.append(f"- **Profile**: {bio_en}")

        lines.append("")

    return "\n".join(lines)


def _generate_branches_md(clinic_path: Path) -> str:
    """Generate branches.md from clinic.json.

    Args:
        clinic_path: Path to clinic.json

    Returns:
        Markdown content
    """
    clinic = load_clinic(clinic_path)

    lines = ["# 分店資料", "", "## 中文", ""]

    for branch in clinic.branches:
        lines.append(f"### {branch.name.yue}")
        lines.append(f"- **地址**：{branch.address.yue}")
        lines.append("")

    lines.append("## English")
    lines.append("")

    for branch in clinic.branches:
        lines.append(f"### {branch.name.en}")
        lines.append(f"- **Address**: {branch.address.en}")
        lines.append("")

    return "\n".join(lines)


async def ingest() -> None:
    """Ingest knowledge base files and build index."""
    backend_dir = Path(__file__).parent.parent.parent
    kb_dir = backend_dir / "data" / "kb"
    index_dir = backend_dir / "data" / "index"
    clinic_path = backend_dir / "data" / "clinic.json"

    # Ensure directories exist
    kb_dir.mkdir(parents=True, exist_ok=True)
    index_dir.mkdir(parents=True, exist_ok=True)

    # Generate doctors.md and branches.md
    print("Generating doctors.md and branches.md from clinic.json...")
    doctors_md = _generate_doctors_md(clinic_path)
    branches_md = _generate_branches_md(clinic_path)

    (kb_dir / "doctors.md").write_text(doctors_md, encoding="utf-8")
    (kb_dir / "branches.md").write_text(branches_md, encoding="utf-8")
    print(f"  ✓ Generated {kb_dir / 'doctors.md'}")
    print(f"  ✓ Generated {kb_dir / 'branches.md'}")

    # Get all markdown files
    md_files = sorted(kb_dir.glob("*.md"))
    print(f"\nFound {len(md_files)} knowledge base files:")
    for f in md_files:
        print(f"  - {f.name}")

    # Chunk all files
    print("\nChunking documents...")
    all_chunks = []
    file_hashes = {}

    for md_file in md_files:
        content = md_file.read_text(encoding="utf-8")
        doc_id = md_file.stem
        chunks = chunk_markdown(doc_id, content)
        all_chunks.extend(chunks)
        file_hashes[doc_id] = _hash_file(md_file)
        print(f"  {doc_id}: {len(chunks)} chunks")

    print(f"\nTotal chunks: {len(all_chunks)}")

    # Create embedder
    print(f"\nInitializing embedder (provider_mode={settings.provider_mode})...")
    deps = get_deps()
    embedder = deps.embedder
    print(f"  Embedder: {embedder.name}")
    print(f"  Dimension: {embedder.dim}")

    # Embed all chunks
    print("\nEmbedding chunks...")
    vectors = []
    chunk_metadata = []

    for i, chunk in enumerate(all_chunks):
        if (i + 1) % 10 == 0 or (i + 1) == len(all_chunks):
            print(f"  Progress: {i + 1}/{len(all_chunks)}")

        # HashEmbedder expects a list of texts
        vec_batch = await embedder.embed([chunk.text])
        vec = vec_batch[0]  # Get the single vector
        vectors.append(vec)

        chunk_metadata.append({
            "doc_id": chunk.doc_id,
            "title": chunk.title,
            "section_lang": chunk.section_lang,
            "text": chunk.text,
        })

    # Stack vectors
    vectors_array = np.vstack(vectors)

    # Save to disk
    npy_path = index_dir / "kb.npy"
    meta_path = index_dir / "kb_meta.json"

    print(f"\nSaving index...")
    np.save(npy_path, vectors_array)
    print(f"  ✓ Saved {npy_path}")

    metadata = {
        "embedder_name": embedder.name,
        "embedder_dim": embedder.dim,
        "file_hashes": file_hashes,
        "chunks": chunk_metadata,
        "num_chunks": len(all_chunks),
    }

    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, ensure_ascii=False, indent=2)
    print(f"  ✓ Saved {meta_path}")

    print(f"\n✅ Ingestion complete!")
    print(f"   {len(all_chunks)} chunks embedded")
    print(f"   Index saved to {index_dir}")


def main():
    """Main entry point for ingest script."""
    asyncio.run(ingest())


if __name__ == "__main__":
    main()
