"""Deep deterministic QA audit of all 8 live-generated manuscripts, DOCX XML, OMML, figures, citations, and PDFs."""

from __future__ import annotations

import json
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
FIX_DIR = ROOT / "campaign_fixtures" / "requests"
OUT_DIR = ROOT / "campaign_outputs"
RENDER_DIR = OUT_DIR / "rendered_pages"


def audit_paper(idx: int) -> dict[str, Any]:
    name = f"paper_{idx}"
    req = json.loads((FIX_DIR / f"{name}.json").read_text(encoding="utf-8"))
    resp = json.loads((OUT_DIR / name / "generation_response.json").read_text(encoding="utf-8"))
    paper = resp["paper"]
    sections = paper["sections"]
    abstract = paper["abstract"]

    # 1. Section & completeness checks
    sec_stats = []
    seen_paragraphs: dict[str, int] = {}
    duplicate_paragraphs = 0
    prompt_leaks = []
    placeholder_hits = []
    raw_md_leaks = []
    for s in sections:
        text = s["content"]
        words = len(text.split())
        paras = [p.strip() for p in text.split("\n\n") if p.strip()]
        for p in paras:
            if len(p) > 80:
                seen_paragraphs[p] = seen_paragraphs.get(p, 0) + 1
                if seen_paragraphs[p] > 1:
                    duplicate_paragraphs += 1
        if re.search(r"SYSTEM_INSTRUCTIONS|Return exactly one valid JSON|academic_purpose|style_invariants", text, re.I):
            prompt_leaks.append(s["id"])
        if re.search(r"\[(TODO|TBD|Insert your|citation needed|Draft)\b", text, re.I):
            placeholder_hits.append(s["id"])
        # Unpaired ** or ``` code fences
        if "```" in text:
            raw_md_leaks.append((s["id"], "code_fence"))
        sec_stats.append({
            "id": s["id"],
            "heading": s["heading"],
            "words": words,
            "state": s["state"],
        })

    all_body = "\n\n".join(s["content"] for s in sections)
    full_text = abstract + "\n\n" + all_body

    # 2. References & citations
    supplied_refs = req["references"]
    paper_refs = paper["references"]
    ref_ids = [r["id"] for r in paper_refs]
    # Check bracket citations [1], [2], [ref_...]
    cited_nums = set(int(m) for m in re.findall(r"\[(\d+)\]", all_body))
    cited_ids = set(re.findall(r"\[(ref_[A-Za-z0-9_-]+|[a-z]+\d{4})\]", all_body))
    apa_cites = re.findall(r"\([A-Z][A-Za-z\-]+(?:\s+(?:&|and)\s+[A-Z][A-Za-z\-]+|\s+et\s+al\.)?,\s*\d{4}\)", all_body)
    # Check if raw ref IDs like [ref_lugaresi2019] leaked unmapped in IEEE mode
    unmapped_ref_ids = [rid for rid in ref_ids if f"[{rid}]" in all_body]
    orphaned_refs = []
    for i, r in enumerate(paper_refs, 1):
        used = (i in cited_nums) or (r["id"] in cited_ids) or any(
            tok in all_body for tok in [r["text"].split(",")[0].split(".")[-1].strip()] if len(tok) > 3
        )
        if not used:
            orphaned_refs.append(r["id"])

    # Check invented DOIs
    supplied_dois = set(re.findall(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", json.dumps(supplied_refs)))
    output_dois = set(re.findall(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", full_text + json.dumps(paper_refs)))
    invented_dois = sorted(output_dois - supplied_dois)

    # 3. Figures placement check
    fig_audit = []
    for fig in paper.get("figures") or []:
        fid = fig["id"]
        rel_sec = fig.get("related_section")
        marker_secs = [s["id"] for s in sections if f"({fid})" in s["content"] or f"[{fid}]" in s["content"]]
        fnum = fig.get("figure_order")
        mention_secs = [
            s["id"] for s in sections
            if re.search(rf"\bFig(?:ure)?\.?\s*{fnum}\b", s["content"], re.I)
        ]
        fig_audit.append({
            "id": fid,
            "order": fnum,
            "category": fig.get("category"),
            "column_span": fig.get("column_span"),
            "related_section": rel_sec,
            "marker_in_sections": marker_secs,
            "mentioned_in_sections": mention_secs,
            "placement_status": fig.get("placement_status"),
        })

    # 4. Inspect DOCX XML & PDF text for leaks
    docx_path = OUT_DIR / name / f"{name}.docx"
    pdf_path = OUT_DIR / name / f"{name}.pdf"

    docx_info: dict[str, Any] = {}
    with zipfile.ZipFile(docx_path, "r") as zf:
        doc_xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
        media = [n for n in zf.namelist() if n.startswith("word/media/")]
        root = ET.fromstring(doc_xml)
        visible_text = "".join(root.itertext())
        raw_dollar_leaks = len(re.findall(r"\$[^$\n]{1,60}\$", visible_text))
        raw_md_image_leaks = len(re.findall(r"!\[[^\]]*\]\([^)]+\)", visible_text))
        raw_bold_leaks = visible_text.count("**")
        docx_info = {
            "bytes": docx_path.stat().st_size,
            "media_count": len(media),
            "omml_oMath": doc_xml.count("<m:oMath>") + doc_xml.count("<m:oMath "),
            "omml_oMathPara": doc_xml.count("<m:oMathPara"),
            "raw_dollar_leaks": raw_dollar_leaks,
            "raw_md_image_leaks": raw_md_image_leaks,
            "raw_bold_leaks": raw_bold_leaks,
            "has_review_notes_heading": "Editorial & Research Integrity Review Notes" in visible_text or "Review Notes" in visible_text,
        }

    reader = PdfReader(str(pdf_path))
    pdf_text = "\n".join((p.extract_text() or "") for p in reader.pages)
    pdf_info = {
        "bytes": pdf_path.stat().st_size,
        "pages": len(reader.pages),
        "raw_dollar_leaks": len(re.findall(r"\$[^$\n]{1,60}\$", pdf_text)),
        "raw_md_image_leaks": len(re.findall(r"!\[[^\]]*\]\([^)]+\)", pdf_text)),
        "raw_bold_leaks": pdf_text.count("**"),
        "has_review_notes": "Review Notes" in pdf_text or "Editorial" in pdf_text,
    }

    # Render PDF pages to PNG for visual inspection (pages 1..max 5)
    p_render = RENDER_DIR / name
    p_render.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["pdftoppm", "-png", "-r", "120", str(pdf_path), str(p_render / "pdf_page")],
        check=True,
    )

    # Render DOCX via LibreOffice -> PDF -> PNG for visual inspection on representative papers (1, 2, 4, 6, 7)
    lo_pages = 0
    if idx in (1, 2, 4, 6, 7):
        subprocess.run(
            ["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", str(p_render), str(docx_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        lo_pdf = p_render / f"{name}.pdf"
        if lo_pdf.exists():
            lo_pages = len(PdfReader(str(lo_pdf)).pages)
            subprocess.run(
                ["pdftoppm", "-png", "-r", "120", str(lo_pdf), str(p_render / "docx_lo_page")],
                check=True,
            )

    return {
        "paper": name,
        "title": paper["title"],
        "template": paper.get("document_template"),
        "layout": paper.get("page_layout"),
        "citation_style": req["preferences"]["citation_style"],
        "authors_in_paper": len(paper.get("authors") or []),
        "meta": resp.get("meta", {}),
        "abstract_words": len(abstract.split()),
        "sections": sec_stats,
        "duplicate_paragraphs": duplicate_paragraphs,
        "prompt_leaks": prompt_leaks,
        "placeholder_hits": placeholder_hits,
        "raw_md_leaks": raw_md_leaks,
        "supplied_refs": len(supplied_refs),
        "paper_refs": len(paper_refs),
        "cited_nums": sorted(cited_nums),
        "unmapped_ref_ids": unmapped_ref_ids,
        "apa_cites_count": len(apa_cites),
        "orphaned_refs": orphaned_refs,
        "invented_dois": invented_dois,
        "warnings": [(w["code"], w.get("section_id"), w["message"]) for w in resp.get("review_warnings", [])],
        "figures": fig_audit,
        "docx": docx_info,
        "pdf": pdf_info,
        "libreoffice_docx_pages": lo_pages,
    }


def main() -> None:
    RENDER_DIR.mkdir(parents=True, exist_ok=True)
    report = [audit_paper(i) for i in range(1, 9)]
    out_file = OUT_DIR / "deep_audit_report.json"
    out_file.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {out_file}")
    for r in report:
        print(
            f"\n[{r['paper']}] {r['title'][:60]}...\n"
            f"  words={r['meta'].get('generated_words')}/{r['meta'].get('requested_words')} "
            f"status={r['meta'].get('completion_status')} dup_paras={r['duplicate_paragraphs']} "
            f"placeholders={r['placeholder_hits']} unmapped_refs={r['unmapped_ref_ids']} "
            f"orphans={len(r['orphaned_refs'])} apa_cites={r['apa_cites_count']}\n"
            f"  docx={r['docx']} | pdf={r['pdf']} | lo_pages={r['libreoffice_docx_pages']}\n"
            f"  warnings={len(r['warnings'])}: {[w[0] for w in r['warnings']]}\n"
            f"  figures={[(f['id'], f['related_section'], f['marker_in_sections'], f['mentioned_in_sections']) for f in r['figures']]}"
        )


if __name__ == "__main__":
    main()
