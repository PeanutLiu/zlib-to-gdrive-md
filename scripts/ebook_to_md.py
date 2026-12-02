#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通用电子书转 Markdown 工具 (支持 EPUB / PDF(文字版 & 扫描版自动OCR) / TXT / DOCX)
用法:
    python ebook_to_md.py <输入文件路径> [--out <输出.md路径>] [--inspect] [--dpi 200] [--workers 4]
"""

import argparse
import concurrent.futures
import json
import os
import re
import sys
import time
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag


def clean_whitespace(text: str) -> str:
    """清理多余空行和行尾空白"""
    lines = [line.rstrip() for line in text.splitlines()]
    result = "\n".join(lines)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()


def merge_cjk_lines(lines: list[str]) -> str:
    """将 OCR 或 PDF 提取的碎行智能合并为自然段落"""
    cleaned = [ln.strip() for ln in lines if ln and ln.strip()]
    if not cleaned:
        return ""
    paragraphs: list[str] = []
    buf = ""
    end_punct = set("。！？；：…」』”》】）.!?;:")
    for ln in cleaned:
        # 跳过孤立的纯数字页码行
        if re.fullmatch(r"\d{1,4}", ln):
            continue
        if not buf:
            buf = ln
        elif buf[-1] in end_punct or len(ln) <= 12 and re.match(r"^[第壹貳參肆伍陸柒捌玖拾一二三四五六七八九十\d]", ln):
            paragraphs.append(buf)
            buf = ln
        else:
            # 中文直接拼接，英文之间补空格
            if re.search(r"[A-Za-z0-9]$", buf) and re.match(r"^[A-Za-z0-9]", ln):
                buf += " " + ln
            else:
                buf += ln
    if buf:
        paragraphs.append(buf)
    return "\n\n".join(paragraphs)


def html_to_markdown(html: str) -> str:
    """将 HTML 片段转为干净的 Markdown"""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav"]):
        tag.decompose()

    body = soup.body or soup
    out: list[str] = []

    def walk(node):
        if isinstance(node, NavigableString):
            text = str(node)
            if text.strip():
                out.append(text)
            return
        if not isinstance(node, Tag):
            return
        name = node.name.lower()
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(name[1])
            txt = " ".join(node.get_text(" ", strip=True).split())
            if txt:
                out.append(f"\n\n{'#' * level} {txt}\n\n")
        elif name == "p":
            txt = "".join(node.strings).strip()
            txt = re.sub(r"[ \t]+", " ", txt)
            if txt:
                out.append(f"\n\n{txt}\n\n")
        elif name == "br":
            out.append("\n")
        elif name == "hr":
            out.append("\n\n---\n\n")
        elif name == "blockquote":
            txt = node.get_text("\n", strip=True)
            if txt:
                quoted = "\n".join(f"> {line}" for line in txt.splitlines())
                out.append(f"\n\n{quoted}\n\n")
        elif name in ("ul", "ol"):
            items = node.find_all("li", recursive=False)
            lines = []
            for idx, li in enumerate(items, 1):
                txt = " ".join(li.get_text(" ", strip=True).split())
                if txt:
                    prefix = f"{idx}. " if name == "ol" else "- "
                    lines.append(f"{prefix}{txt}")
            if lines:
                out.append("\n\n" + "\n".join(lines) + "\n\n")
        elif name == "table":
            rows = node.find_all("tr")
            md_rows = []
            for r_idx, tr in enumerate(rows):
                cells = [
                    " ".join(c.get_text(" ", strip=True).split()).replace("|", "\\|")
                    for c in tr.find_all(["th", "td"])
                ]
                if not cells:
                    continue
                md_rows.append("| " + " | ".join(cells) + " |")
                if r_idx == 0:
                    md_rows.append("| " + " | ".join(["---"] * len(cells)) + " |")
            if md_rows:
                out.append("\n\n" + "\n".join(md_rows) + "\n\n")
        elif name in ("div", "section", "article", "main", "body", "span"):
            for child in node.children:
                walk(child)
        else:
            txt = " ".join(node.get_text(" ", strip=True).split())
            if txt:
                out.append(txt)

    for child in body.children:
        walk(child)

    return clean_whitespace("".join(out))


def convert_epub(input_path: Path) -> tuple[str, dict]:
    """解析 EPUB 文件为 Markdown（按 OPF spine 顺序）"""
    with zipfile.ZipFile(input_path, "r") as zf:
        container_xml = zf.read("META-INF/container.xml")
        root = ET.fromstring(container_xml)
        ns = {"c": "urn:oasis:names:tc:opendocument:xmlns:container"}
        opf_path = root.find(".//c:rootfile", ns).attrib["full-path"]
        opf_dir = Path(opf_path).parent

        opf_root = ET.fromstring(zf.read(opf_path))
        opf_ns = {"opf": "http://www.idpf.org/2007/opf", "dc": "http://purl.org/dc/elements/1.1/"}

        title_el = opf_root.find(".//dc:title", opf_ns)
        author_el = opf_root.find(".//dc:creator", opf_ns)
        title = title_el.text.strip() if title_el is not None and title_el.text else input_path.stem
        author = author_el.text.strip() if author_el is not None and author_el.text else ""

        manifest = {}
        for item in opf_root.findall(".//opf:manifest/opf:item", opf_ns):
            manifest[item.attrib["id"]] = item.attrib["href"]

        sections = [f"# {title}"]
        if author:
            sections.append(f"**作者**：{author}")
        sections.append("---")

        spine_count = 0
        for itemref in opf_root.findall(".//opf:spine/opf:itemref", opf_ns):
            idref = itemref.attrib.get("idref")
            href = manifest.get(idref)
            if not href:
                continue
            full_href = (opf_dir / href).as_posix() if str(opf_dir) != "." else href
            try:
                raw = zf.read(full_href)
            except KeyError:
                continue
            text = raw.decode("utf-8", errors="replace")
            md = html_to_markdown(text)
            if md:
                sections.append(md)
                spine_count += 1

    meta = {"format": "epub", "title": title, "author": author, "sections": spine_count}
    return clean_whitespace("\n\n".join(sections)), meta


def inspect_pdf(input_path: Path) -> dict:
    """检查 PDF 页数、目录、文本层覆盖率，判断是否为扫描版"""
    import pymupdf

    doc = pymupdf.open(str(input_path))
    total_pages = len(doc)
    toc = doc.get_toc()
    sample_indices = sorted(
        set(
            [
                int(total_pages * r)
                for r in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)
                if 0 <= int(total_pages * r) < total_pages
            ]
        )
    )
    text_pages = 0
    total_chars = 0
    for idx in sample_indices:
        t = doc[idx].get_text("text").strip()
        total_chars += len(t)
        if len(t) >= 30:
            text_pages += 1
    doc.close()

    avg_chars = total_chars / max(len(sample_indices), 1)
    is_scanned = text_pages == 0 or avg_chars < 20
    return {
        "format": "pdf",
        "pages": total_pages,
        "toc_entries": len(toc),
        "sample_pages": len(sample_indices),
        "sample_text_pages": text_pages,
        "avg_chars_per_sample_page": round(avg_chars, 1),
        "is_scanned": is_scanned,
    }


_WORKER_OCR = None
_WORKER_DOC = None
_WORKER_DPI = 160


def _init_ocr_worker(pdf_path: str, dpi: int):
    """每个子进程启动时仅初始化一次 RapidOCR 模型与 PDF 句柄"""
    global _WORKER_OCR, _WORKER_DOC, _WORKER_DPI
    os.environ["OMP_NUM_THREADS"] = "2"
    os.environ["OPENBLAS_NUM_THREADS"] = "2"
    import pymupdf
    from rapidocr_onnxruntime import RapidOCR

    try:
        _WORKER_OCR = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
    except TypeError:
        _WORKER_OCR = RapidOCR()
    _WORKER_DOC = pymupdf.open(pdf_path)
    _WORKER_DPI = dpi


def _ocr_worker_chunk(page_indices: list[int]) -> list[tuple[int, str]]:
    """子进程复用已加载模型识别一批页码"""
    results: list[tuple[int, str]] = []
    for idx in page_indices:
        pix = _WORKER_DOC[idx].get_pixmap(dpi=_WORKER_DPI)
        res, _ = _WORKER_OCR(pix.tobytes("png"))
        lines = [r[1] for r in (res or []) if r and len(r) >= 2]
        results.append((idx, merge_cjk_lines(lines)))
    return results


def convert_pdf(input_path: Path, dpi: int = 160, workers: int = 8) -> tuple[str, dict]:
    """将 PDF（文字版或扫描版）转为 Markdown，并结合目录书签分章节（扫描版支持断点续传）"""
    import pymupdf

    info = inspect_pdf(input_path)
    doc = pymupdf.open(str(input_path))
    raw_title = (doc.metadata or {}).get("title") or ""
    raw_author = (doc.metadata or {}).get("author") or ""
    spam_pat = re.compile(r"(QQ|微信|下载器|联系作者|http://|https://|www\.)", re.IGNORECASE)
    if not raw_title.strip() or spam_pat.search(raw_title):
        m_name = re.match(r"^(.*?)\s*\(([^()]+)\)$", input_path.stem)
        if m_name:
            title = m_name.group(1).strip()
            author = m_name.group(2).strip()
        else:
            title = input_path.stem
            author = ""
    else:
        title = raw_title.strip()
        author = "" if spam_pat.search(raw_author) else raw_author.strip()
    toc = doc.get_toc()
    total_pages = len(doc)

    # 按页码映射目录标题（1-based page -> list of (level, title)）
    toc_by_page: dict[int, list[tuple[int, str]]] = {}
    for level, t_title, page_num in toc:
        if page_num >= 1:
            toc_by_page.setdefault(page_num, []).append((min(max(level + 1, 2), 6), t_title.strip()))

    page_texts: dict[int, str] = {}

    if not info["is_scanned"]:
        for page_idx in range(total_pages):
            text = doc[page_idx].get_text("text").strip()
            if text:
                page_texts[page_idx] = merge_cjk_lines(text.splitlines())
        doc.close()
        info["method"] = "pymupdf_text"
    else:
        doc.close()
        cache_path = input_path.with_suffix(".ocr_cache.jsonl")
        if cache_path.exists():
            with cache_path.open("r", encoding="utf-8") as cf:
                for line in cf:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        page_texts[int(rec["page"])] = rec["text"]
                    except Exception:
                        continue

        remaining = [i for i in range(total_pages) if i not in page_texts]
        t0 = time.time()
        num_workers = max(1, min(workers, os.cpu_count() or 2))
        batch_size = 5
        chunks = [
            remaining[i : i + batch_size]
            for i in range(0, len(remaining), batch_size)
        ]
        done_pages = len(page_texts)
        print(
            f"[OCR] 启动 {num_workers} 进程识别剩余 {len(remaining)}/{total_pages} 页 (已完成 {done_pages} 页, DPI={dpi})...",
            file=sys.stderr,
            flush=True,
        )
        if chunks:
            with cache_path.open("a", encoding="utf-8") as cf:
                with concurrent.futures.ProcessPoolExecutor(
                    max_workers=num_workers,
                    initializer=_init_ocr_worker,
                    initargs=(str(input_path), dpi),
                ) as ex:
                    futures = [ex.submit(_ocr_worker_chunk, ch) for ch in chunks]
                    for fut in concurrent.futures.as_completed(futures):
                        chunk_res = fut.result()
                        for idx, txt in chunk_res:
                            page_texts[idx] = txt
                            cf.write(json.dumps({"page": idx, "text": txt}, ensure_ascii=False) + "\n")
                        cf.flush()
                        done_pages += len(chunk_res)
                        if done_pages % 25 == 0 or done_pages == total_pages:
                            elapsed = time.time() - t0
                            pct = done_pages * 100 / total_pages
                            print(
                                f"[OCR] 进度: {done_pages}/{total_pages} ({pct:.1f}%) - 已耗时 {elapsed:.1f}s",
                                file=sys.stderr,
                                flush=True,
                            )
        # 全部完成后清理缓存
        if len(page_texts) >= total_pages and cache_path.exists():
            try:
                cache_path.unlink()
            except OSError:
                pass
        info["method"] = "rapidocr_onnxruntime"
        info["dpi"] = dpi
        info["ocr_seconds"] = round(time.time() - t0, 1)

    parts = [f"# {title}"]
    if author:
        parts.append(f"**作者**：{author}")
    if toc:
        parts.append("## 目录\n")
        toc_lines = []
        for level, t_title, page_num in toc:
            indent = "  " * max(level - 1, 0)
            toc_lines.append(f"{indent}- {t_title.strip()} (p.{page_num})")
        parts.append("\n".join(toc_lines))
    parts.append("---")

    for page_idx in range(total_pages):
        page_num = page_idx + 1
        if page_num in toc_by_page:
            for lvl, heading in toc_by_page[page_num]:
                parts.append(f"{'#' * lvl} {heading}")
        txt = page_texts.get(page_idx, "")
        if txt:
            parts.append(txt)

    info["title"] = title
    info["author"] = author
    info["non_empty_pages"] = len(page_texts)
    return clean_whitespace("\n\n".join(parts)), info


def convert_docx(input_path: Path) -> tuple[str, dict]:
    """零依赖解析 DOCX 为 Markdown"""
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    with zipfile.ZipFile(input_path, "r") as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
    parts = [f"# {input_path.stem}", "---"]
    for p in root.findall(".//w:body/w:p", ns):
        pstyle = p.find("./w:pPr/w:pStyle", ns)
        style_val = pstyle.attrib.get(f"{{{ns['w']}}}val", "") if pstyle is not None else ""
        text = "".join(t.text or "" for t in p.findall(".//w:t", ns)).strip()
        if not text:
            continue
        m = re.match(r"Heading(\d)", style_val, re.IGNORECASE)
        if m:
            lvl = min(int(m.group(1)) + 1, 6)
            parts.append(f"{'#' * lvl} {text}")
        else:
            parts.append(text)
    return clean_whitespace("\n\n".join(parts)), {"format": "docx", "title": input_path.stem}


def convert_txt(input_path: Path) -> tuple[str, dict]:
    """自动识别编码将 TXT 转为 Markdown"""
    raw = input_path.read_bytes()
    text = None
    used_enc = "utf-8"
    for enc in ("utf-8-sig", "utf-8", "gb18030", "big5"):
        try:
            text = raw.decode(enc)
            used_enc = enc
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")
    md = f"# {input_path.stem}\n\n---\n\n{clean_whitespace(text)}"
    return md, {"format": "txt", "encoding": used_enc, "title": input_path.stem}


def main():
    parser = argparse.ArgumentParser(description="将电子书转换为 Markdown")
    parser.add_argument("input", help="输入电子书路径 (epub/pdf/docx/txt)")
    parser.add_argument("--out", help="输出 .md 文件路径（默认同目录同名 .md）")
    parser.add_argument("--inspect", action="store_true", help="仅检查文件信息（PDF 可检测是否为扫描版）")
    parser.add_argument("--dpi", type=int, default=160, help="扫描版 PDF OCR 渲染 DPI（默认 160）")
    parser.add_argument("--workers", type=int, default=8, help="扫描版 PDF OCR 并行进程数（默认 8）")
    args = parser.parse_args()

    in_path = Path(args.input).resolve()
    if not in_path.exists():
        print(json.dumps({"ok": False, "error": f"文件不存在: {in_path}"}, ensure_ascii=False))
        sys.exit(1)

    ext = in_path.suffix.lower()
    if args.inspect and ext == ".pdf":
        print(json.dumps({"ok": True, **inspect_pdf(in_path)}, ensure_ascii=False))
        return

    if ext == ".epub":
        md, meta = convert_epub(in_path)
    elif ext == ".pdf":
        md, meta = convert_pdf(in_path, dpi=args.dpi, workers=args.workers)
    elif ext == ".docx":
        md, meta = convert_docx(in_path)
    elif ext == ".txt":
        md, meta = convert_txt(in_path)
    else:
        print(json.dumps({"ok": False, "error": f"暂不支持的格式: {ext}"}, ensure_ascii=False))
        sys.exit(1)

    out_path = Path(args.out).resolve() if args.out else in_path.with_suffix(".md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")

    print(
        json.dumps(
            {
                "ok": True,
                "output": str(out_path),
                "chars": len(md),
                "bytes": out_path.stat().st_size,
                **meta,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
