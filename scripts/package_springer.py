#!/usr/bin/env python3
"""
Build the Springer LNCS 17411 submission package from the verified workspace:
  1. Parses Starting Pages from proceedings.toc and paper folder mapping from proceedings.tex.
  2. Updates submission/toc.csv with Starting Page and Submission Folder Number (17411<NNNN>).
  3. Stages clean folders in dist/17411/:
       - frontmatter/   (front-matter sources + front-matter.pdf)
       - 17411<NNNN>/   (all 24 paper folders, build artefacts stripped)
  4. Creates dist/17411.zip (standard ZIP archive).
  5. Creates the separate unzipped PDF-only folder dist/17411-pdfs/
     containing 17411<NNNN>.pdf for each paper (plus frontmatter.pdf).

Does NOT modify or rename papers/p<id>/ so local `make` targets continue to work.
"""

from __future__ import annotations

import csv
import re
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOLUME = "17411"
SKIP_SUFFIXES = {".aux", ".log", ".out", ".toc", ".blg", ".fls", ".fdb_latexmk", ".synctex.gz"}
SKIP_NAMES = {".DS_Store", "__MACOSX"}


def parse_toc_pages(toc_path: Path) -> dict[str, int]:
    text = toc_path.read_text(encoding="utf-8")
    pages: dict[str, int] = {}
    for kind, title, page in re.findall(r"\\contentsline \{(part|title)\}\{([^}]+)\}\{(\d+)\}", text):
        if kind == "title":
            pages[title.strip()] = int(page)
    return pages


def parse_tex_mapping(tex_path: Path) -> list[tuple[str, str]]:
    """Return list of (folder_rel_path, paper_title) in proceedings order."""
    text = tex_path.read_text(encoding="utf-8")
    entries: list[tuple[str, str]] = []
    for pdf_path, title in re.findall(r"^\\includepaper\{([^}]+)\}\{([^}]+)\}", text, flags=re.M):
        folder = str(Path(pdf_path).parent)
        entries.append((folder, title.strip()))
    return entries


def copy_clean_dir(src: Path, dst: Path) -> int:
    dst.mkdir(parents=True, exist_ok=True)
    count = 0
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        if any(part in SKIP_NAMES for part in rel.parts):
            continue
        if item.is_dir():
            continue
        if item.suffix in SKIP_SUFFIXES or item.name.endswith("~"):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, target)
        count += 1
    return count


def main() -> None:
    toc_pages = parse_toc_pages(ROOT / "proceedings.toc")
    tex_entries = parse_tex_mapping(ROOT / "proceedings.tex")

    if len(tex_entries) != 24:
        raise SystemExit(f"Expected 24 papers in proceedings.tex, found {len(tex_entries)}")

    # Map title -> (source_folder, start_page, folder_code)
    records: list[dict] = []
    for folder, title in tex_entries:
        if title not in toc_pages:
            raise SystemExit(f"Title not found in proceedings.toc: {title}")
        sp = toc_pages[title]
        code = f"{VOLUME}{sp:04d}"
        records.append({"src": ROOT / folder, "title": title, "start_page": sp, "code": code})

    by_title = {r["title"].lower(): r for r in records}

    # Update submission/toc.csv
    toc_csv_path = ROOT / "submission" / "toc.csv"
    with toc_csv_path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)

    for row in rows:
        t = (row.get("Paper Title") or "").strip().lower()
        if t not in by_title:
            raise SystemExit(f"CSV title not matched in proceedings.tex: {row.get('Paper Title')}")
        rec = by_title[t]
        row["Starting Page"] = str(rec["start_page"])
        row["Submission Folder Number"] = rec["code"]

    with toc_csv_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[OK] Updated submission/toc.csv ({len(rows)} rows with Starting Page & Folder Number)")

    # Prepare dist/
    dist = ROOT / "dist"
    stage = dist / VOLUME
    pdf_only = dist / f"{VOLUME}-pdfs"
    zip_path = dist / f"{VOLUME}.zip"

    for p in (stage, pdf_only):
        if p.exists():
            shutil.rmtree(p)
    if zip_path.exists():
        zip_path.unlink()

    stage.mkdir(parents=True, exist_ok=True)
    pdf_only.mkdir(parents=True, exist_ok=True)

    # Copy frontmatter/
    fm_files = copy_clean_dir(ROOT / "front-matter", stage / "frontmatter")
    fm_pdf = ROOT / "front-matter" / "front-matter.pdf"
    if fm_pdf.exists():
        shutil.copy2(fm_pdf, pdf_only / f"{VOLUME}_frontmatter.pdf")
    print(f"[OK] Staged frontmatter/ ({fm_files} files)")

    # Copy each paper folder and PDF-only copy
    total_files = fm_files
    for rec in records:
        dst = stage / rec["code"]
        n = copy_clean_dir(rec["src"], dst)
        total_files += n
        paper_pdf = rec["src"] / "paper.pdf"
        if not paper_pdf.exists():
            raise SystemExit(f"Missing paper.pdf in {rec['src']}")
        shutil.copy2(paper_pdf, pdf_only / f"{rec['code']}.pdf")
        print(f"  {rec['code']}  p.{rec['start_page']:3d}  <- {rec['src'].name:6s}  ({n:2d} files)")

    # Build dist/17411.zip (preserving top-level 17411/ folder)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file_path in sorted(stage.rglob("*")):
            if file_path.is_file():
                zf.write(file_path, arcname=file_path.relative_to(dist))

    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print(f"[OK] Built {zip_path.relative_to(ROOT)} ({total_files} files, {size_mb:.1f} MB)")
    print(f"[OK] Built {pdf_only.relative_to(ROOT)}/ ({len(list(pdf_only.glob('*.pdf')))} PDFs)")


if __name__ == "__main__":
    main()
