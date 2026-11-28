"""Execute Phase 4 (Live 8-Paper Generation) & Phase 10 (DOCX/PDF Exports) against https://resbud-api.onrender.com.

Runs sequentially with bounded pacing to avoid rate-limit interference.
Saves raw JSON, DOCX, and PDF outputs under test_assets/campaign_outputs/paper_N/.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parent
FIXTURES_DIR = ROOT / "campaign_fixtures" / "requests"
OUT_DIR = ROOT / "campaign_outputs"
BASE_URL = "https://resbud-api.onrender.com"


def mint_test_jwt() -> str:
    """Mint a short-lived HS256 JWT using the documented private beta test key."""
    md = (ROOT.parent / "docs" / "25-android-release.md").read_text(encoding="utf-8")
    m = re.search(r'SECRET = "([^"]+)"', md)
    if not m:
        raise RuntimeError("Could not locate test signing key in docs/25-android-release.md")
    secret = m.group(1)

    def b64url(data: bytes) -> str:
        return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")

    hdr = b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    now = int(time.time())
    pay = b64url(
        json.dumps(
            {
                "sub": "qa-campaign@resbud.org",
                "iss": "https://resbud-api.onrender.com/auth",
                "aud": "resbud-production",
                "exp": now + 86400,
                "nbf": now - 10,
                "iat": now,
            },
            separators=(",", ":"),
        ).encode()
    )
    sig = hmac.new(secret.encode("utf-8"), f"{hdr}.{pay}".encode("ascii"), hashlib.sha256).digest()
    return f"{hdr}.{pay}.{b64url(sig)}"


def analyze_paper_metrics(req: dict[str, Any], gen_resp: dict[str, Any]) -> dict[str, Any]:
    paper = gen_resp["paper"]
    sections = paper.get("sections", [])
    words_per_section = {s["id"]: len(s["content"].split()) for s in sections}
    abstract_words = len(paper.get("abstract", "").split())
    body_words = sum(words_per_section.values())
    all_text = paper.get("abstract", "") + "\n" + "\n".join(s["content"] for s in sections)

    # Count equations ($...$, $$...$$, \[...\], \begin{equation|align})
    display_eqs = re.findall(r"\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]|\\begin\{(?:equation|align|gather)\*?\}[\s\S]*?\\end\{(?:equation|align|gather)\*?\}", all_text)
    stripped_display = re.sub(r"\$\$[\s\S]*?\$\$|\\\[[\s\S]*?\\\]", " ", all_text)
    inline_eqs = re.findall(r"\$[^$\n]+\$", stripped_display)

    # Count citations [1], [ref_...], (Author, 2020)
    bracket_cites = re.findall(r"\[(?:\d+(?:\s*,\s*\d+)*|ref_[A-Za-z0-9_-]+|[A-Za-z0-9_-]+)\]", all_text)
    apa_cites = re.findall(r"\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.)?(?:,\s*\d{4})?\)", all_text)

    fig_markers = re.findall(r"!\[([^\]]*)\]\(([^)]+)\)", all_text)
    fig_mentions = re.findall(r"\bFig(?:ure)?\.?\s*\d+", all_text, flags=re.IGNORECASE)

    return {
        "requested_word_count": req["preferences"]["target_word_count"],
        "actual_body_words": body_words,
        "abstract_words": abstract_words,
        "actual_total_words": body_words + abstract_words,
        "words_per_section": words_per_section,
        "section_count": len(sections),
        "figure_count_in_paper": len(paper.get("figures") or []),
        "figure_markers_in_text": len(fig_markers),
        "figure_mentions_in_text": len(fig_mentions),
        "display_equations": len(display_eqs),
        "inline_equations": len(inline_eqs),
        "bracket_citations": len(bracket_cites),
        "apa_citations": len(apa_cites),
        "reference_count": len(paper.get("references") or []),
        "review_warnings": gen_resp.get("review_warnings", []),
        "meta": gen_resp.get("meta", {}),
    }


def export_doc(
    client: httpx.Client,
    headers: dict[str, str],
    paper: dict[str, Any],
    kind: str,
    out_path: Path,
    layout: str | None = None,
    include_notes: bool | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {}
    if layout is not None:
        params["layout"] = layout
    if include_notes is not None:
        params["include_review_notes_appendix"] = str(include_notes).lower()
    t0 = time.perf_counter()
    r = client.post(f"{BASE_URL}/api/v1/exports/{kind}", headers=headers, json=paper, params=params)
    dt = time.perf_counter() - t0
    info: dict[str, Any] = {
        "status_code": r.status_code,
        "duration_s": round(dt, 2),
        "bytes": len(r.content),
        "request_id": r.headers.get("x-request-id"),
        "path": str(out_path),
    }
    if r.status_code == 200:
        out_path.write_bytes(r.content)
        if kind == "docx":
            with zipfile.ZipFile(out_path, "r") as zf:
                names = zf.namelist()
                doc_xml = zf.read("word/document.xml").decode("utf-8", errors="replace")
                info["zip_valid"] = True
                info["media_files"] = [n for n in names if n.startswith("word/media/")]
                info["omml_oMath"] = doc_xml.count("<m:oMath>") + doc_xml.count("<m:oMath ")
                info["omml_oMathPara"] = doc_xml.count("<m:oMathPara")
                info["omml_fractions"] = doc_xml.count("<m:f>")
                info["omml_superscripts"] = doc_xml.count("<m:sSup>")
                info["omml_subscripts"] = doc_xml.count("<m:sSub>")
                info["tables"] = doc_xml.count("<w:tbl>")
        else:
            info["pdf_header_valid"] = r.content.startswith(b"%PDF-")
            from pypdf import PdfReader
            reader = PdfReader(str(out_path))
            info["pdf_pages"] = len(reader.pages)
    else:
        info["error"] = r.text[:400]
    return info


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    token = mint_test_jwt()
    headers = {"Authorization": f"Bearer {token}"}
    client = httpx.Client(timeout=360.0)

    health = client.get(f"{BASE_URL}/health/ready")
    print("Backend ready:", health.status_code, health.text)

    summary: list[dict[str, Any]] = []

    for idx in range(1, 9):
        name = f"paper_{idx}"
        req_path = FIXTURES_DIR / f"{name}.json"
        req = json.loads(req_path.read_text(encoding="utf-8"))
        pdir = OUT_DIR / name
        pdir.mkdir(parents=True, exist_ok=True)

        print(f"\n=== Generating {name}: {req['project']['title']} ===")
        t0 = time.perf_counter()
        resp = client.post(f"{BASE_URL}/api/v1/generations", headers=headers, json=req)
        gen_time = time.perf_counter() - t0
        req_id = resp.headers.get("x-request-id")

        if resp.status_code != 200:
            print(f"  FAILED HTTP {resp.status_code} ({gen_time:.2f}s) req_id={req_id}: {resp.text[:400]}")
            summary.append({
                "paper": name,
                "title": req["project"]["title"],
                "status": "FAILED",
                "http_status": resp.status_code,
                "duration_s": round(gen_time, 2),
                "request_id": req_id,
                "error": resp.text[:500],
            })
            time.sleep(2)
            continue

        gen_data = resp.json()
        (pdir / "generation_response.json").write_text(json.dumps(gen_data, indent=2), encoding="utf-8")
        metrics = analyze_paper_metrics(req, gen_data)
        print(
            f"  OK ({gen_time:.2f}s) | req_words={metrics['requested_word_count']} actual={metrics['actual_total_words']} "
            f"| secs={metrics['section_count']} figs={metrics['figure_count_in_paper']} "
            f"| disp_eq={metrics['display_equations']} inl_eq={metrics['inline_equations']} "
            f"| refs={metrics['reference_count']} warns={len(metrics['review_warnings'])}"
        )

        paper = gen_data["paper"]
        exports: dict[str, Any] = {}
        exports["docx"] = export_doc(client, headers, paper, "docx", pdir / f"{name}.docx")
        exports["pdf"] = export_doc(client, headers, paper, "pdf", pdir / f"{name}.pdf")

        # Additional layout / review-notes checks required by Phases 4, 6, 10
        if idx == 1:
            exports["docx_single_col"] = export_doc(
                client, headers, paper, "docx", pdir / f"{name}_single_col.docx", layout="single_column"
            )
            exports["pdf_single_col"] = export_doc(
                client, headers, paper, "pdf", pdir / f"{name}_single_col.pdf", layout="single_column"
            )
        if idx == 3:
            exports["docx_two_col"] = export_doc(
                client, headers, paper, "docx", pdir / f"{name}_two_col.docx", layout="two_column_academic"
            )
            exports["pdf_two_col"] = export_doc(
                client, headers, paper, "pdf", pdir / f"{name}_two_col.pdf", layout="two_column_academic"
            )
        if idx == 6:
            exports["docx_no_notes"] = export_doc(
                client, headers, paper, "docx", pdir / f"{name}_no_notes.docx", include_notes=False
            )
            exports["pdf_no_notes"] = export_doc(
                client, headers, paper, "pdf", pdir / f"{name}_no_notes.pdf", include_notes=False
            )

        print("  Exports:", {k: (v["status_code"], v["bytes"], v.get("omml_oMath", v.get("pdf_pages"))) for k, v in exports.items()})

        summary.append({
            "paper": name,
            "title": paper["title"],
            "status": "PASSED",
            "duration_s": round(gen_time, 2),
            "request_id": req_id,
            "generation_id": gen_data.get("generation_id"),
            "template": paper.get("document_template"),
            "layout": paper.get("page_layout"),
            "citation_style": req["preferences"]["citation_style"],
            "author_count": len(paper.get("authors") or []),
            "metrics": metrics,
            "exports": exports,
        })
        time.sleep(2.5)

    summary_path = OUT_DIR / "campaign_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSaved campaign summary to {summary_path}")


if __name__ == "__main__":
    main()
