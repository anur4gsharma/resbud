"""Generate the 8 diverse research-project test fixtures for the Resbud real-world QA campaign.

Generates:
- High-resolution domain-authentic figures (PNG, JPG, WebP; landscape and portrait).
- Real DOCX source documents (with headings, paragraphs, tables, references).
- Real multi-page PDF source documents (with FlateDecode text streams, tables, math).
- Rich TXT research dossiers.
- Structured JSON fixture bundles (paper_1.json .. paper_8.json) matching GenerationRequest.
- Malformed / edge-case assets for Phase 12 (corrupted DOCX, corrupted PDF, corrupted PNG, empty TXT, oversized TXT).
"""

from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from docx import Document as DocxDocument
from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas as pdf_canvas

ROOT = Path(__file__).resolve().parent / "campaign_fixtures"


def ensure_dirs() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / "figures").mkdir(exist_ok=True)
    (ROOT / "documents").mkdir(exist_ok=True)
    (ROOT / "edge_cases").mkdir(exist_ok=True)
    (ROOT / "requests").mkdir(exist_ok=True)


def data_uri_for(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    mime = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "webp": "image/webp",
    }.get(ext, "image/png")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def save_diagram_boxes(
    path: Path,
    title: str,
    boxes: list[tuple[str, str]],
    figsize: tuple[float, float] = (10, 4.2),
    vertical: bool = False,
) -> Path:
    fig, ax = plt.subplots(figsize=figsize, dpi=180)
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 10)
    ax.axis("off")
    ax.set_title(title, fontsize=12, fontweight="bold", pad=10)

    n = len(boxes)
    if not vertical:
        w = 8.4 / n - 0.35
        for idx, (heading, sub) in enumerate(boxes):
            x = 0.8 + idx * (w + 0.4)
            rect = plt.Rectangle((x, 3.2), w, 3.8, facecolor="#E8F1F8", edgecolor="#1B4F72", linewidth=1.6)
            ax.add_patch(rect)
            ax.text(x + w / 2, 5.7, heading, ha="center", va="center", fontsize=9.5, fontweight="bold", color="#0F2C44")
            ax.text(x + w / 2, 4.3, sub, ha="center", va="center", fontsize=7.8, color="#2C3E50", wrap=True)
            if idx < n - 1:
                ax.annotate("", xy=(x + w + 0.38, 5.1), xytext=(x + w + 0.02, 5.1),
                            arrowprops=dict(arrowstyle="->", lw=1.8, color="#1B4F72"))
    else:
        h = 7.8 / n - 0.35
        for idx, (heading, sub) in enumerate(boxes):
            y = 8.5 - idx * (h + 0.4) - h
            rect = plt.Rectangle((1.2, y), 7.6, h, facecolor="#EAF7F3", edgecolor="#0E6251", linewidth=1.6)
            ax.add_patch(rect)
            ax.text(5.0, y + h * 0.65, heading, ha="center", va="center", fontsize=9.5, fontweight="bold", color="#0B3B2E")
            ax.text(5.0, y + h * 0.30, sub, ha="center", va="center", fontsize=7.8, color="#1F4E43")
            if idx < n - 1:
                ax.annotate("", xy=(5.0, y - 0.36), xytext=(5.0, y - 0.02),
                            arrowprops=dict(arrowstyle="->", lw=1.8, color="#0E6251"))

    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)
    return path


def create_all_figures() -> dict[str, Path]:
    figs: dict[str, Path] = {}
    fdir = ROOT / "figures"

    # Paper 1 figures
    figs["p1_arch"] = save_diagram_boxes(
        fdir / "p1_posture_architecture.png",
        "Desk-Mounted Posture Monitoring Pipeline (MediaPipe Pose)",
        [
            ("RGB Camera\n640x480 @ 30fps", "Desk-mounted USB\nsensor input"),
            ("MediaPipe Pose\nBlazePose Lite", "33 3D landmarks\n(nose, ears, shoulders)"),
            ("Calibration\nNeutral Baseline", "10s seated neutral\nreference vector"),
            ("Metric Engine\nAngles & Tilt", "theta_neck, phi_sh\nS_posture score"),
            ("Advisory UI\nHaptic/Toast", "Threshold alerts &\ndrift timeline"),
        ],
    )
    # Paper 1 application screenshot (simulated UI capture)
    p1_ui = fdir / "p1_app_screenshot.jpg"
    img = Image.new("RGB", (720, 960), "#F4F6F9")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 720, 96], fill="#134E4A")
    d.text((28, 34), "PostureGuard Desk Monitor - Live Session (Synthetic Demo)", fill="white")
    d.rectangle([32, 128, 688, 430], fill="#FFFFFF", outline="#CBD5E1", width=2)
    d.text((52, 150), "Real-Time Landmark Overlay (Calibrated)", fill="#0F172A")
    d.line([360, 200, 345, 290, 260, 320], fill="#0D9488", width=5)
    d.line([345, 290, 440, 320], fill="#0D9488", width=5)
    d.ellipse([342, 182, 378, 218], fill="#F59E0B", outline="#92400E")
    d.rectangle([32, 460, 688, 700], fill="#FFFFFF", outline="#CBD5E1", width=2)
    d.text((52, 482), "Neck Inclination: 14.2 deg (Target <= 15 deg) [GOOD]", fill="#047857")
    d.text((52, 526), "Shoulder Tilt: 2.8 deg (Target <= 5 deg) [GOOD]", fill="#047857")
    d.text((52, 570), "Forward Head Offset: 3.1 cm | Alert Threshold: 18 deg", fill="#334155")
    d.text((52, 614), "Advisory Log: 10:14 Slight slouch warning (synthetic)", fill="#B45309")
    img.save(p1_ui, format="JPEG", quality=92)
    figs["p1_ui"] = p1_ui

    # Paper 1 posture results plot
    p1_res = fdir / "p1_posture_results.png"
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=180)
    sessions = ["Baseline", "Week 1", "Week 2", "Week 3"]
    good_pct = [54.2, 68.5, 76.1, 82.4]
    slouch_pct = [45.8, 31.5, 23.9, 17.6]
    x = np.arange(len(sessions))
    ax.bar(x - 0.18, good_pct, 0.34, label="Aligned Posture (%)", color="#0D9488")
    ax.bar(x + 0.18, slouch_pct, 0.34, label="Slouch Duration (%)", color="#E11D48")
    ax.set_xticks(x)
    ax.set_xticklabels(sessions)
    ax.set_ylabel("Session Time (%)")
    ax.set_title("Pilot Posture Alignment Over Time (Synthetic Cohort, n=12)")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(p1_res, dpi=180)
    plt.close(fig)
    figs["p1_results"] = p1_res

    # Paper 2 figures (RAG)
    figs["p2_arch"] = save_diagram_boxes(
        fdir / "p2_rag_architecture.png",
        "Hybrid Sparse + Dense Retrieval with Reciprocal Rank Fusion (RRF)",
        [
            ("User Query q", "Evidence-seeking\nQA prompt"),
            ("Sparse BM25\nTop-k=50", "Lexical term\nweighting"),
            ("Dense Bi-Encoder\nTop-k=50", "Cosine similarity\nin R^768"),
            ("RRF Fusion\n1/(k + r_i)", "Rank aggregation\n(k=60)"),
            ("Grounded QA\nTop-5 Context", "Cited evidence\nsynthesis"),
        ],
    )
    p2_chart = fdir / "p2_retrieval_comparison.png"
    fig, ax = plt.subplots(figsize=(6.4, 4.0), dpi=180)
    methods = ["BM25", "Dense", "Hybrid-RRF"]
    mrr = [0.612, 0.678, 0.744]
    ndcg = [0.584, 0.651, 0.721]
    recall = [0.745, 0.810, 0.876]
    x = np.arange(len(methods))
    w = 0.24
    ax.bar(x - w, mrr, w, label="MRR@10", color="#1D4ED8")
    ax.bar(x, ndcg, w, label="nDCG@10", color="#0F766E")
    ax.bar(x + w, recall, w, label="Recall@20", color="#D97706")
    ax.set_xticks(x)
    ax.set_xticklabels(methods)
    ax.set_ylim(0, 1.0)
    ax.set_ylabel("Score (Synthetic Benchmark)")
    ax.set_title("Retrieval Quality Across Paradigms (Synthetic QA Benchmark)")
    ax.legend(frameon=False)
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(p2_chart, dpi=180)
    plt.close(fig)
    figs["p2_chart"] = p2_chart

    # Paper 4 figures (ML Imbalanced)
    p4_roc = fdir / "p4_roc_curves.png"
    fig, ax = plt.subplots(figsize=(6.0, 4.2), dpi=180)
    fpr = np.linspace(0, 1, 100)
    for name, power, auc_val, col in [
        ("Gradient Boosting", 0.22, "0.931", "#0F766E"),
        ("Random Forest", 0.28, "0.912", "#1D4ED8"),
        ("SVM (RBF)", 0.36, "0.874", "#9333EA"),
        ("Logistic Regression", 0.45, "0.821", "#D97706"),
        ("Decision Tree", 0.56, "0.768", "#DC2626"),
    ]:
        tpr = fpr ** power
        ax.plot(fpr, tpr, label=f"{name} (AUC={auc_val})", color=col, lw=2)
    ax.plot([0, 1], [0, 1], "k--", alpha=0.4)
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate")
    ax.set_title("ROC Curves on Imbalanced Tabular Benchmark (Synthetic)")
    ax.legend(loc="lower right", fontsize=8, frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(p4_roc, dpi=180)
    plt.close(fig)
    figs["p4_roc"] = p4_roc

    p4_cm = fdir / "p4_confusion_matrix.png"
    cm = np.array([[1842, 38], [64, 256]])
    fig, ax = plt.subplots(figsize=(5.2, 4.2), dpi=180)
    im = ax.imshow(cm, cmap="Blues")
    ax.set_xticks([0, 1])
    ax.set_yticks([0, 1])
    ax.set_xticklabels(["Pred Neg (0)", "Pred Pos (1)"])
    ax.set_yticklabels(["True Neg (0)", "True Pos (1)"])
    for i in range(2):
        for j in range(2):
            ax.text(j, i, str(cm[i, j]), ha="center", va="center",
                    color="white" if cm[i, j] > 900 else "black", fontsize=12, fontweight="bold")
    ax.set_title("Gradient Boosting Confusion Matrix (Synthetic, n=2200)")
    fig.colorbar(im, ax=ax, fraction=0.046)
    fig.tight_layout()
    fig.savefig(p4_cm, dpi=180)
    plt.close(fig)
    figs["p4_cm"] = p4_cm

    p4_bar = fdir / "p4_f1_comparison.webp"
    fig, ax = plt.subplots(figsize=(6.0, 3.8), dpi=160)
    models = ["LogReg", "DecTree", "SVM", "RF", "GBDT"]
    f1_vals = [0.642, 0.598, 0.729, 0.794, 0.834]
    ax.barh(models, f1_vals, color="#0284C7")
    ax.set_xlim(0, 1.0)
    ax.set_xlabel("Macro-F1 Score (Synthetic)")
    ax.set_title("Minority-Class F1 Comparison (14.5% Positive Class)")
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    tmp_png = fdir / "_tmp_p4.png"
    fig.savefig(tmp_png, dpi=160)
    plt.close(fig)
    Image.open(tmp_png).convert("RGB").save(p4_bar, format="WEBP", quality=90)
    tmp_png.unlink()
    figs["p4_bar"] = p4_bar

    # Paper 5 figures (Distributed Systems)
    figs["p5_seq"] = save_diagram_boxes(
        fdir / "p5_sequence_diagram.png",
        "Optimistic Locking Sequence in Async Job Coordinator",
        [
            ("1. Claim Job\nrev = r_k", "Worker reads job\nrevision token"),
            ("2. CAS Update\nWHERE rev=r_k", "Atomic compare-and-\nset lease grant"),
            ("3. Execute Task\nidempotency_key", "Bounded execution\nwith heartbeat"),
            ("4. Commit Result\nrev = r_k + 1", "Verify epoch & write\nfinal state"),
        ],
    )
    figs["p5_fsm"] = save_diagram_boxes(
        fdir / "p5_state_machine.png",
        "Asynchronous Job Lifecycle State-Machine",
        [
            ("QUEUED", "Enqueued with\nidempotency digest"),
            ("LEASED", "Active worker lease\nwith TTL & rev"),
            ("RETRY_BACKOFF", "Exponential backoff\nwith full jitter"),
            ("COMPLETED / DLQ", "Terminal committed\nor dead-letter"),
        ],
        figsize=(5.5, 7.2),
        vertical=True,
    )

    # Paper 7 figures (6 figures, PNG/JPG/WebP, portrait & landscape)
    figs["p7_f1"] = save_diagram_boxes(
        fdir / "p7_edge_architecture.png",
        "Multimodal Edge Computing System Architecture",
        [
            ("Sensor Tier\nCamera + IMU", "Time-synced raw\nstreams"),
            ("Edge Preproc\nROI + Quantize", "On-device tensor\nprep"),
            ("Fusion Core\nCross-Modal", "Late-fusion\nattention"),
            ("Cloud Sync\nDelta Telemetry", "Bandwidth-aware\nupload"),
        ],
    )
    figs["p7_f2"] = save_diagram_boxes(
        fdir / "p7_processing_flowchart.png",
        "Event-Triggered Inference Flowchart",
        [
            ("Frame Arrival", "30 FPS DMA buffer"),
            ("Motion Gate", "Frame delta > tau"),
            ("Multimodal Infer", "Vision + Audio INT8"),
            ("Alert Dispatch", "Local + MQTT sink"),
        ],
        figsize=(5.2, 7.0),
        vertical=True,
    )
    p7_f3 = fdir / "p7_latency_chart.png"
    fig, ax = plt.subplots(figsize=(6.4, 3.8), dpi=180)
    loads = [10, 20, 30, 40, 50]
    p50 = [18.4, 21.2, 26.5, 34.1, 48.0]
    p99 = [29.0, 35.4, 44.8, 61.2, 89.5]
    ax.plot(loads, p50, "o-", label="p50 Latency (ms)", color="#0F766E")
    ax.plot(loads, p99, "s--", label="p99 Latency (ms)", color="#DC2626")
    ax.set_xlabel("Concurrent Stream Rate (FPS)")
    ax.set_ylabel("End-to-End Latency (ms)")
    ax.set_title("Edge Inference Latency Under Load (Synthetic Profile)")
    ax.legend(frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(p7_f3, dpi=180)
    plt.close(fig)
    figs["p7_f3"] = p7_f3

    p7_f4 = fdir / "p7_energy_throughput.jpg"
    fig, ax = plt.subplots(figsize=(6.2, 3.8), dpi=160)
    modes = ["FP32", "FP16", "INT8-PTQ", "INT8-QAT"]
    fps = [14.2, 29.8, 46.5, 48.1]
    ax.bar(modes, fps, color=["#64748B", "#2563EB", "#0D9488", "#059669"])
    ax.set_ylabel("Throughput (FPS)")
    ax.set_title("Quantization Throughput Scaling on Edge SoC (Synthetic)")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    tmp4 = fdir / "_tmp_p7_4.png"
    fig.savefig(tmp4, dpi=160)
    plt.close(fig)
    Image.open(tmp4).convert("RGB").save(p7_f4, format="JPEG", quality=92)
    tmp4.unlink()
    figs["p7_f4"] = p7_f4

    p7_f5 = fdir / "p7_dashboard_screenshot.webp"
    im5 = Image.new("RGB", (600, 820), "#0F172A")
    d5 = ImageDraw.Draw(im5)
    d5.rectangle([20, 20, 580, 90], fill="#1E293B")
    d5.text((36, 44), "EdgeNode Telemetry Monitor v2.1 (Portrait)", fill="#F8FAFC")
    d5.rectangle([20, 110, 580, 360], fill="#1E293B", outline="#14B8A6", width=2)
    d5.text((36, 132), "Thermal Envelope: 61.4 C | Power: 11.8 W", fill="#5EEAD4")
    d5.text((36, 174), "Queue Depth: 2 frames | Drops: 0.00%", fill="#E2E8F0")
    d5.rectangle([20, 380, 580, 780], fill="#1E293B", outline="#38BDF8", width=2)
    d5.text((36, 404), "Active Sensors: RGB-0, IMU-0, Mic-Array", fill="#BAE6FD")
    im5.save(p7_f5, format="WEBP", quality=90)
    figs["p7_f5"] = p7_f5

    p7_f6 = fdir / "p7_bandwidth_tradeoff.png"
    fig, ax = plt.subplots(figsize=(6.2, 3.8), dpi=180)
    ax.plot([1, 2, 4, 8], [18.2, 9.4, 4.9, 2.6], "o-", color="#7C3AED", label="Uplink Bandwidth (Mbps)")
    ax.set_xlabel("Edge Aggregation Interval (s)")
    ax.set_ylabel("Uplink Rate (Mbps)")
    ax.set_title("Edge-to-Cloud Bandwidth Reduction (Synthetic)")
    ax.legend(frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(p7_f6, dpi=180)
    plt.close(fig)
    figs["p7_f6"] = p7_f6

    # Paper 8 figures
    figs["p8_arch"] = save_diagram_boxes(
        fdir / "p8_doc_pipeline.png",
        "AI-Assisted Academic Document Processing Pipeline",
        [
            ("Multi-Format Ingest\nTXT / DOCX / PDF", "Unified structural\ntext extraction"),
            ("Conflict & Gap\nAnalyzer", "Cross-source fact\nconsistency check"),
            ("Section Planner\n& Grounding", "Budgeted prose +\nMathML/OMML"),
            ("Dual Exporter\nDOCX + PDF", "IEEE/APA layout\n& visual QA"),
        ],
    )
    p8_chart = fdir / "p8_extraction_accuracy.png"
    fig, ax = plt.subplots(figsize=(6.2, 3.8), dpi=180)
    formats = ["UTF-8 TXT", "Clean DOCX", "Digital PDF", "Mixed Bundle"]
    acc = [99.4, 96.8, 88.5, 91.4]
    ax.bar(formats, acc, color=["#0D9488", "#0284C7", "#D97706", "#4F46E5"])
    ax.set_ylim(70, 102)
    ax.set_ylabel("Section Boundary F1 (%)")
    ax.set_title("Document Ingestion Accuracy Across Source Formats (Synthetic)")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(p8_chart, dpi=180)
    plt.close(fig)
    figs["p8_chart"] = p8_chart

    return figs


def create_source_documents() -> dict[str, Path]:
    ddir = ROOT / "documents"
    docs: dict[str, Path] = {}

    # Paper 2 TXT dossier
    p2_txt = ddir / "paper2_rag_dossier.txt"
    p2_txt.write_text(
        """# A Controlled Evaluation of Sparse, Dense, and Hybrid Retrieval for Evidence-Grounded Question Answering

## Research Field
Information Retrieval and Retrieval-Augmented Generation (RAG)

## Problem Statement
Evidence-grounded question answering systems suffer from retrieval blind spots: lexical BM25 fails on semantic paraphrases while dense bi-encoder retrieval underperforms on rare entities, exact identifiers, and numeric constraints. We evaluate whether Reciprocal Rank Fusion (RRF) combining sparse BM25 and dense bi-encoder retrieval improves answer grounding on controlled QA benchmarks.

## Objectives
- Implement a reproducible retrieval harness comparing BM25, dense bi-encoder, and Hybrid-RRF pipelines over an identical corpus snapshot.
- Formalize ranking evaluation metrics (MRR@10, nDCG@10, Recall@20) and statistical paired significance tests.
- Quantify retrieval latency and grounding fidelity using clearly labelled synthetic benchmark splits.

## Methodology
Given a document corpus $C = \\{d_1, \\dots, d_N\\}$ and query $q$, sparse scoring computes BM25 with parameters $k_1 = 1.5$ and $b = 0.75$:
$$\\text{BM25}(q, d) = \\sum_{t \\in q} \\text{IDF}(t) \\cdot \\frac{f(t, d) \\cdot (k_1 + 1)}{f(t, d) + k_1 \\cdot (1 - b + b \\cdot \\frac{|d|}{\\text{avgdl}})}$$
Dense scoring projects queries and passages into $\\mathbb{R}^{768}$ via normalized bi-encoder embeddings $E_q(q)$ and $E_d(d)$ with cosine similarity $s_{\\text{dense}}(q, d) = \\langle E_q(q), E_d(d) \\rangle$.
Hybrid retrieval merges the top-$k=50$ candidate lists via Reciprocal Rank Fusion with smoothing constant $k_{\\text{rrf}} = 60$:
$$\\text{RRF}(d) = \\sum_{m \\in \\{\\text{BM25}, \\text{Dense}\\}} \\frac{1}{k_{\\text{rrf}} + r_m(d)}$$
Retrieval effectiveness is measured via Mean Reciprocal Rank ($\\text{MRR}@10$), Normalized Discounted Cumulative Gain ($\\text{nDCG}@10$), and Recall@$20$.

## Corpus and Experimental Setup (Synthetic Benchmark)
Notice: The following benchmark numbers are explicitly SYNTHETIC test values constructed for controlled QA pipeline evaluation.
Corpus specification: 12,000 synthetic technical passages segmented into 256-token windows with 32-token overlap; 300 synthetic multi-hop and entity-dense queries.
Hardware: Single NVIDIA L4 24GB GPU, FAISS IndexFlatIP for dense vectors, Lucene BM25 index.

## Results (Synthetic Benchmark)
| Method | MRR@10 | nDCG@10 | Recall@20 | Mean Latency (ms) |
|---|---|---|---|---|
| BM25 (k1=1.5, b=0.75) | 0.612 | 0.584 | 0.745 | 11.4 |
| Dense Bi-Encoder (768-d) | 0.678 | 0.651 | 0.810 | 24.8 |
| Hybrid-RRF (k_rrf=60) | 0.744 | 0.721 | 0.876 | 37.9 |

On synthetic entity-heavy queries, Hybrid-RRF achieved +13.2% Recall@20 over BM25 and +6.6% over Dense retrieval (paired bootstrap $p < 0.01$).

## Limitations
All evaluated scores in this fixture are synthetic benchmark figures; real-world domain shift, noisy OCR corpora, and dynamic index updates are not yet empirically measured on live user traffic.

## References
[1] S. Robertson and H. Zaragoza, "The Probabilistic Relevance Framework: BM25 and Beyond," Foundations and Trends in Information Retrieval, vol. 3, no. 4, pp. 333-389, 2009.
[2] V. Karpukhin et al., "Dense Passage Retrieval for Open-Domain Question Answering," in Proc. EMNLP, 2020, pp. 6769-6781.
[3] G. V. Cormack, C. L. A. Clarke, and S. Buettcher, "Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods," in Proc. ACM SIGIR, 2009, pp. 758-759.
[4] P. Lewis et al., "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks," in Adv. Neural Inf. Process. Syst. (NeurIPS), vol. 33, 2020, pp. 9459-9474.
""",
        encoding="utf-8",
    )
    docs["p2_txt"] = p2_txt

    # Paper 3 DOCX source (Software Engineering - Local-First Persistence)
    p3_docx = ddir / "paper3_local_first_persistence.docx"
    d3 = DocxDocument()
    d3.add_heading("An Evaluation of Local-First Persistence Architectures for Offline-Capable Mobile Applications", level=1)
    d3.add_heading("Research Field", level=2)
    d3.add_paragraph("Software Engineering and Mobile Data Persistence Systems")
    d3.add_heading("Problem Statement", level=2)
    d3.add_paragraph(
        "Offline-capable mobile drafting applications require transactional guarantees across structured metadata "
        "and large binary media assets. Naively storing base64 image blobs inside JSON columns inflates database "
        "sizes and degrades query latency, whereas uncoordinated filesystem writes risk orphaned assets or partial "
        "state corruption on abrupt OS process termination."
    )
    d3.add_heading("Objectives", level=2)
    d3.add_paragraph("- Evaluate SQLite ACID transaction boundaries paired with file-backed asset storage and blob fallbacks.")
    d3.add_paragraph("- Measure crash recovery invariants across schema migrations from v1 to v3.")
    d3.add_paragraph("- Formulate deterministic consistency checks preventing orphaned figure keys and corrupted drafts.")
    d3.add_heading("Methodology", level=2)
    d3.add_paragraph(
        "We evaluate a three-table relational schema (projects, paper_versions, project_figures) augmented with "
        "a content-addressed storage abstraction (ProjectImageStorage). Structured edits execute inside SQLite "
        "BEGIN IMMEDIATE transactions with foreign_keys=ON. Version snapshots are append-only, preserving every "
        "historical version_number with explicit origin tags ('generation', 'section_acceptance', 'manual_edit', 'import'). "
        "Image binaries are written to local application storage with deterministic fallback to project_image_blobs "
        "when platform directory channels are unavailable."
    )
    tbl = d3.add_table(rows=4, cols=3)
    tbl.rows[0].cells[0].text = "Persistence Strategy"
    tbl.rows[0].cells[1].text = "Crash Safety"
    tbl.rows[0].cells[2].text = "Read Latency (Synthetic)"
    tbl.rows[1].cells[0].text = "Inline Base64 JSON"
    tbl.rows[1].cells[1].text = "Atomic but high bloat"
    tbl.rows[1].cells[2].text = "142 ms"
    tbl.rows[2].cells[0].text = "Uncoordinated File + DB"
    tbl.rows[2].cells[1].text = "Orphan risk on kill"
    tbl.rows[2].cells[2].text = "18 ms"
    tbl.rows[3].cells[0].text = "Transactional Meta + Storage Key"
    tbl.rows[3].cells[1].text = "ACID + Blob Fallback"
    tbl.rows[3].cells[2].text = "21 ms"
    d3.add_heading("Results", level=2)
    d3.add_paragraph(
        "In synthetic crash-recovery simulations across 500 interrupted save cycles, transactional metadata coupled "
        "with fallback blob persistence preserved 100% of committed manuscript versions without destroying prior snapshots. "
        "Schema migration tests from v1 to v3 retained 100% of legacy drafts and figure bindings."
    )
    d3.add_heading("Limitations", level=2)
    d3.add_paragraph(
        "Synthetic test harnesses approximate OS process death; long-term flash wear and multi-device conflict "
        "resolution under CRDT sync remain out of scope for purely local-first single-device storage."
    )
    d3.add_heading("References", level=2)
    d3.add_paragraph("Kleppmann, M., Wiggins, A., van Hardenberg, P., & McGranaghan, M. (2019). Local-first software: You own your data, in spite of the cloud. Proceedings of ACM SIGPLAN Onward!, 154-178.")
    d3.add_paragraph("Hipp, D. R. (2020). SQLite Write-Ahead Logging and Atomic Commit. SQLite Technical Architecture Note.")
    d3.add_paragraph("Chis, A., & Nierstrasz, O. (2021). Moldable offline storage patterns in mobile engineering. Journal of Systems and Software, 174, 110891.")
    d3.save(p3_docx)
    docs["p3_docx"] = p3_docx

    # Paper 8 Mixed Input: TXT + DOCX + multi-page PDF with deliberate conflict
    p8_txt = ddir / "paper8_notes.txt"
    p8_txt.write_text(
        """# Design and Evaluation of an AI-Assisted Academic Document Processing System

## Research Field
Document Engineering and Applied Artificial Intelligence

## Problem Statement
Academic authors draft manuscripts from heterogeneous sources including plain-text lab notes, Word documents, PDFs, and visual figures. Naive concatenation duplicates content and hides conflicting measurements across files.

## Dataset and Evaluation (Note A)
dataset size: 1200 documents across 4 academic templates.
accuracy: 91.4% section boundary F1 on mixed bundles.
Latency: 1.8 seconds average extraction time per multi-document dossier.

## Equations
We score structural alignment between extracted segments $s_i$ and target schema sections $t_j$ using cosine TF-IDF similarity and penalty weight $\\lambda = 0.25$:
$$J(s_i, t_j) = \\text{sim}(s_i, t_j) - \\lambda \\cdot \\text{conflict}(s_i, t_j)$$

## Limitations
Scanned image-only PDFs without embedded text layers cannot be parsed by pure stream decoders without optical character recognition (OCR).
""",
        encoding="utf-8",
    )
    docs["p8_txt"] = p8_txt

    p8_docx = ddir / "paper8_methodology.docx"
    d8 = DocxDocument()
    d8.add_heading("System Architecture and Extraction Specification", level=1)
    d8.add_paragraph(
        "The mixed-input ingestion pipeline processes UTF-8 text, OpenXML DOCX packages, digital PDF streams, "
        "and raster images. In this Word specification, dataset size: 1850 documents and accuracy: 88.2% "
        "were recorded on a noisier benchmark split, intentionally differing from Note A for conflict detection."
    )
    t8 = d8.add_table(rows=3, cols=3)
    t8.rows[0].cells[0].text = "Component"
    t8.rows[0].cells[1].text = "Input Format"
    t8.rows[0].cells[2].text = "Validation Rule"
    t8.rows[1].cells[0].text = "ZIP/XML Parser"
    t8.rows[1].cells[1].text = "DOCX"
    t8.rows[1].cells[2].text = "Reject DTD/encrypted CFB, max 1000 entries"
    t8.rows[2].cells[0].text = "Stream Decoder"
    t8.rows[2].cells[1].text = "PDF"
    t8.rows[2].cells[2].text = "FlateDecode Tj/TJ text extraction, reject /Encrypt"
    d8.save(p8_docx)
    docs["p8_docx"] = p8_docx

    # Multi-page PDF for Paper 8 & Phase 3 PDF upload test
    p8_pdf = ddir / "paper8_benchmark_report.pdf"
    c = pdf_canvas.Canvas(str(p8_pdf), pagesize=letter)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, 740, "Technical Appendix: Academic Document Extraction Benchmark (Page 1)")
    c.setFont("Helvetica", 10.5)
    y = 710
    page1_lines = [
        "1. Overview: This multi-page PDF evaluates paragraph reconstruction, table parsing,",
        "and mathematical expression preservation across digital PDF sources.",
        "2. Mathematical Formulation: Let P_valid denote valid extraction probability:",
        "P_valid = (1 / N) * sum_{i=1}^N I(edit_dist(y_hat_i, y_i) <= tau).",
        "3. Observed Failure Modes: CJK or custom CID-encoded glyphs without ToUnicode maps",
        "and scanned bitmap PDFs yield empty stream text without OCR.",
        "Table 1: Format Breakdown | UTF-8 TXT: 99.4% | DOCX: 96.8% | PDF: 88.5%.",
    ]
    for line in page1_lines:
        c.drawString(72, y, line)
        y -= 18
    c.showPage()
    c.setFont("Helvetica-Bold", 14)
    c.drawString(72, 740, "Technical Appendix: Page 2 - Reference & Integrity Checks")
    c.setFont("Helvetica", 10.5)
    y = 710
    page2_lines = [
        "4. Conflict Provenance: Cross-source verification compares labeled metrics across",
        "uploaded TXT, DOCX, and PDF payloads before manuscript synthesis.",
        "5. Synthetic Benchmark Note: All timing and accuracy figures in this appendix are",
        "synthetic evaluation measurements for pipeline verification.",
    ]
    for line in page2_lines:
        c.drawString(72, y, line)
        y -= 18
    c.save()
    docs["p8_pdf"] = p8_pdf

    # Edge-case malformed files for Phase 12
    edir = ROOT / "edge_cases"
    (edir / "empty.txt").write_bytes(b"")
    (edir / "corrupted.docx").write_bytes(b"PK\x03\x04NOT_A_VALID_DOCX_ARCHIVE")
    (edir / "corrupted.pdf").write_bytes(b"%PDF-1.7\n%corrupted-stream-no-text\n%%EOF")
    (edir / "not_a_pdf.pdf").write_bytes(b"THIS IS NOT A PDF")
    (edir / "corrupted.png").write_bytes(b"\x89PNG\r\n\x1a\nCORRUPT")
    (edir / "oversized.txt").write_text("A" * 55000, encoding="utf-8")

    return docs


def build_requests(figs: dict[str, Path], docs: dict[str, Path]) -> list[tuple[str, dict[str, Any]]]:
    reqs: list[tuple[str, dict[str, Any]]] = []

    # Paper 1 — CV / AI (IEEE Conference, 5 authors, multiple affiliations, 3 figures, equations)
    p1_affs = [
        {"id": "aff_1", "department": "Department of Computer Vision", "institution": "Carnegie Institute of Technology", "city": "Pittsburgh", "state": "PA", "country": "USA"},
        {"id": "aff_2", "department": "Human-Computer Interaction Lab", "institution": "Pacific Technical University", "city": "Seattle", "state": "WA", "country": "USA"},
        {"id": "aff_3", "department": "Biomedical Ergonomics Group", "institution": "Zurich Applied Sciences", "city": "Zurich", "country": "Switzerland"},
    ]
    p1_authors = [
        {"id": "a1", "name": "Dr. Aarav Mehta", "order": 1, "affiliation_ids": ["aff_1"], "email": "amehta@cit.edu", "is_corresponding": True},
        {"id": "a2", "name": "Sofia Lindqvist", "order": 2, "affiliation_ids": ["aff_1", "aff_2"], "email": "slindqvist@ptu.edu", "is_corresponding": False},
        {"id": "a3", "name": "Kenji Takahashi", "order": 3, "affiliation_ids": ["aff_2"], "is_corresponding": False},  # missing optional email
        {"id": "a4", "name": "Dr. Clara Weiss", "order": 4, "affiliation_ids": ["aff_3"], "email": "clara.weiss@zas.ch", "is_corresponding": False},
        {"id": "a5", "name": "David Okafor", "order": 5, "affiliation_ids": ["aff_3"], "email": "d.okafor@zas.ch", "is_corresponding": False},
    ]
    p1_refs = [
        {"id": "ref_lugaresi2019", "text": "C. Lugaresi et al., \"MediaPipe: A framework for building perception pipelines,\" arXiv:1906.08172, 2019."},
        {"id": "ref_bazarevsky2020", "text": "V. Bazarevsky et al., \"BlazePose: On-device real-time body pose tracking,\" CVPR Workshop on Computer Vision for Augmented and Virtual Reality, 2020."},
        {"id": "ref_mcallister2021", "text": "R. McAllister and L. Chen, \"Ergonomic neck flexion thresholds in prolonged desk work,\" Applied Ergonomics, vol. 94, pp. 103412, 2021."},
        {"id": "ref_singh2022", "text": "P. Singh and A. Kumar, \"Camera-based sitting posture classification using skeletal geometry,\" IEEE Sensors Journal, vol. 22, no. 11, pp. 10845-10854, 2022."},
    ]
    p1_source = """
Smart Desk-Mounted Posture Monitoring and Personalized Advisory Using Human Pose Estimation

1. Research Problem & Context
Prolonged desk work induces forward head posture (FHP) and thoracic kyphosis. Wearable inertial sensors require charging and compliance, whereas uncalibrated monocular cameras suffer from perspective distortion across desk geometries.

2. Methodology (MediaPipe Pose & Calibration)
We mount a 640x480 RGB webcam at 30 FPS above the monitor bezel. MediaPipe BlazePose extracts 33 3D body landmarks including nose $p_0$, left/right ears $(p_7, p_8)$, and left/right shoulders $(p_{11}, p_{12})$.
During a 10-second neutral calibration phase, the system computes baseline neck midpoint $m_s = \\frac{1}{2}(p_{11} + p_{12})$ and baseline head vector $v_0 = p_{\\text{ear}} - m_s$.
Instantaneous neck inclination angle $\\theta_{\\text{neck}}(t)$ and shoulder tilt $\\phi_{\\text{sh}}(t)$ are formulated as:
$$\\theta_{\\text{neck}}(t) = \\arccos\\left(\\frac{\\langle v(t), v_0 \\rangle}{\\|v(t)\\|_2 \\|v_0\\|_2}\\right)$$
$$\\phi_{\\text{sh}}(t) = \\arctan2\\left(|y_{11}(t) - y_{12}(t)|, |x_{11}(t) - x_{12}(t)|\\right)$$
A personalized composite posture risk score $S_p(t) = w_1 \\frac{\\theta_{\\text{neck}}(t)}{\\theta_{\\text{crit}}} + w_2 \\frac{\\phi_{\\text{sh}}(t)}{\\phi_{\\text{crit}}}$ triggers threshold-based advisory alerts when $S_p(t) > 1.0$ sustained for $T_w = 15$ seconds, where $\\theta_{\\text{crit}} = 18^\\circ$ and $\\phi_{\\text{crit}} = 5^\\circ$.

3. Experimental Setup & Synthetic Participant Cohort Data
Note: Participant metrics below are synthetic pilot test values generated for software evaluation.
Cohort: 12 synthetic participants over 4 weeks (Baseline, Week 1, Week 2, Week 3), 45-minute desk sessions.
- Baseline aligned posture: 54.2%, slouch duration: 45.8%, mean neck angle: 21.4 deg.
- Week 1 aligned posture: 68.5%, slouch duration: 31.5%, mean neck angle: 17.8 deg.
- Week 2 aligned posture: 76.1%, slouch duration: 23.9%, mean neck angle: 15.6 deg.
- Week 3 aligned posture: 82.4%, slouch duration: 17.6%, mean neck angle: 13.9 deg.
Processing latency: 22.4 ms/frame on laptop CPU (89.3% classification F1 against goniometer reference in synthetic validation).

4. Limitations
Single-view monocular depth ambiguity under extreme yaw rotation (>35 deg), occlusion from tall mugs or microphones, and synthetic pilot cohort data without IRB clinical trial validation.
""".strip()

    reqs.append(("paper_1", {
        "schema_version": 1,
        "project": {
            "title": "Smart Desk-Mounted Posture Monitoring and Personalized Advisory Using Human Pose Estimation",
            "research_field": "Computer Vision and Human-Centered AI",
            "research_question": "Can a calibrated desk-mounted MediaPipe Pose pipeline accurately quantify neck inclination and shoulder tilt to reduce slouch duration via personalized threshold alerts?",
            "objectives": [
                "Formulate calibrated 3D landmark posture metrics from monocular MediaPipe Pose keypoints",
                "Design a 10-second neutral baseline calibration and sustained threshold advisory engine",
                "Evaluate synthetic longitudinal posture adherence and frame processing latency",
            ],
            "claimed_contribution": "A calibration-normalized monocular MediaPipe posture monitoring pipeline achieving 22.4 ms/frame latency and reducing synthetic cohort slouch duration from 45.8% to 17.6% over three weeks.",
            "methodology_status": "provided",
            "methodology": "Desk-mounted 30 FPS RGB input processed with MediaPipe BlazePose 33-landmark extraction, 10s neutral calibration vector normalization, neck inclination theta_neck and shoulder tilt phi_sh equations, and sustained 15s threshold classification.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "Synthetic pilot cohort of n=12 participants across 4 weekly 45-minute desk sessions recorded at 640x480 30 FPS.",
            "results_status": "provided",
            "results": "Synthetic aligned posture improved from 54.2% at baseline to 82.4% at Week 3 (slouch reduced from 45.8% to 17.6%); frame latency averaged 22.4 ms with 89.3% synthetic posture F1.",
            "limitations_status": "provided",
            "limitations": "Monocular depth ambiguity at head yaw >35 deg, desk object occlusion, and reliance on synthetic pilot cohort data without clinical trial verification.",
        },
        "source_draft": p1_source,
        "references": p1_refs,
        "preferences": {
            "target_word_count": 2500,
            "desired_sections": ["introduction", "related_work", "methodology", "experimental_results", "discussion", "conclusion"],
            "citation_style": "ieee",
            "page_layout": "two_column_academic",
            "document_template": "ieee_conference",
            "authors": p1_authors,
            "affiliations": p1_affs,
            "figures": [
                {
                    "id": "fig_1",
                    "filename": figs["p1_arch"].name,
                    "caption": "Fig. 1: End-to-end desk-mounted MediaPipe Pose posture monitoring and advisory architecture.",
                    "data_uri": data_uri_for(figs["p1_arch"]),
                    "category": "architecture_diagram",
                    "related_section": "methodology",
                    "column_span": "full_width",
                    "figure_order": 1,
                },
                {
                    "id": "fig_2",
                    "filename": figs["p1_ui"].name,
                    "caption": "Fig. 2: PostureGuard desktop application screenshot showing live landmark overlay and neck inclination readout.",
                    "data_uri": data_uri_for(figs["p1_ui"]),
                    "category": "screenshot",
                    "related_section": "methodology",
                    "column_span": "column_width",
                    "figure_order": 2,
                },
                {
                    "id": "fig_3",
                    "filename": figs["p1_results"].name,
                    "caption": "Fig. 3: Aligned posture vs. slouch duration across baseline and Weeks 1-3 (synthetic cohort, n=12).",
                    "data_uri": data_uri_for(figs["p1_results"]),
                    "category": "experimental_result",
                    "related_section": "experimental_results",
                    "column_span": "column_width",
                    "figure_order": 3,
                },
            ],
            "include_review_notes_appendix": False,
        },
    }))

    # Paper 2 — IR / RAG (IEEE Conference, 1 author, native OMML equations, tables, TXT dossier)
    p2_source = docs["p2_txt"].read_text(encoding="utf-8")
    reqs.append(("paper_2", {
        "schema_version": 1,
        "project": {
            "title": "A Controlled Evaluation of Sparse, Dense, and Hybrid Retrieval for Evidence-Grounded Question Answering",
            "research_field": "Information Retrieval and Retrieval-Augmented Generation",
            "research_question": "To what extent does Reciprocal Rank Fusion over BM25 and dense bi-encoder retrieval improve MRR@10, nDCG@10, and Recall@20 on evidence-grounded QA?",
            "objectives": [
                "Compare sparse BM25, dense bi-encoder, and Hybrid-RRF on a controlled 12,000-passage synthetic corpus",
                "Formulate exact ranking and fusion metrics using formal mathematical notation",
                "Measure retrieval latency vs. grounding recall trade-offs",
            ],
            "claimed_contribution": "A controlled empirical characterization showing Hybrid-RRF (k_rrf=60) lifts synthetic Recall@20 to 0.876 (+13.2% over BM25) at 37.9 ms mean latency.",
            "methodology_status": "provided",
            "methodology": "BM25 (k1=1.5, b=0.75) lexical scoring paired with 768-d dense cosine bi-encoder retrieval merged via Reciprocal Rank Fusion (k_rrf=60) over top-50 candidates.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "Synthetic corpus of 12,000 256-token passages and 300 synthetic multi-hop and entity-dense QA queries.",
            "results_status": "provided",
            "results": "Synthetic results: BM25 achieves MRR@10=0.612, nDCG@10=0.584, Recall@20=0.745 (11.4 ms); Dense achieves 0.678, 0.651, 0.810 (24.8 ms); Hybrid-RRF achieves 0.744, 0.721, 0.876 (37.9 ms).",
            "limitations_status": "provided",
            "limitations": "Benchmark figures are explicitly synthetic; real-world noisy OCR documents and live traffic shifts are not measured.",
        },
        "source_draft": p2_source,
        "references": [
            {"id": "ref_robertson2009", "text": "S. Robertson and H. Zaragoza, \"The Probabilistic Relevance Framework: BM25 and Beyond,\" Found. Trends Inf. Retr., vol. 3, no. 4, pp. 333-389, 2009."},
            {"id": "ref_karpukhin2020", "text": "V. Karpukhin et al., \"Dense Passage Retrieval for Open-Domain Question Answering,\" in Proc. EMNLP, 2020, pp. 6769-6781."},
            {"id": "ref_cormack2009", "text": "G. V. Cormack, C. L. A. Clarke, and S. Buettcher, \"Reciprocal Rank Fusion Outperforms Condorcet and Individual Rank Learning Methods,\" in Proc. ACM SIGIR, 2009, pp. 758-759."},
            {"id": "ref_lewis2020", "text": "P. Lewis et al., \"Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks,\" in Adv. Neural Inf. Process. Syst., vol. 33, 2020, pp. 9459-9474."},
        ],
        "preferences": {
            "target_word_count": 2500,
            "desired_sections": ["introduction", "related_work", "methodology", "results", "discussion", "conclusion"],
            "citation_style": "ieee",
            "page_layout": "two_column_academic",
            "document_template": "ieee_conference",
            "authors": [
                {"id": "a1", "name": "Dr. Nisha Kulkarni", "order": 1, "affiliation_ids": ["aff_ir"], "email": "nisha.kulkarni@irlab.org", "is_corresponding": True},
            ],
            "affiliations": [
                {"id": "aff_ir", "department": "Information Retrieval Research Group", "institution": "National Institute of Computing", "city": "Bengaluru", "country": "India"},
            ],
            "figures": [
                {
                    "id": "fig_1",
                    "filename": figs["p2_arch"].name,
                    "caption": "Fig. 1: Hybrid sparse-dense retrieval pipeline using Reciprocal Rank Fusion.",
                    "data_uri": data_uri_for(figs["p2_arch"]),
                    "category": "architecture_diagram",
                    "related_section": "methodology",
                    "column_span": "full_width",
                    "figure_order": 1,
                },
                {
                    "id": "fig_2",
                    "filename": figs["p2_chart"].name,
                    "caption": "Fig. 2: Comparative retrieval scores (MRR@10, nDCG@10, Recall@20) on synthetic QA benchmark.",
                    "data_uri": data_uri_for(figs["p2_chart"]),
                    "category": "graph",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 2,
                },
            ],
            "include_review_notes_appendix": False,
        },
    }))

    # Paper 3 — Software Engineering (Standard single-column, 2 authors, APA 7th, DOCX import)
    d3_loaded = DocxDocument(str(docs["p3_docx"]))
    p3_extracted = "\n\n".join(p.text for p in d3_loaded.paragraphs if p.text.strip())
    for tbl in d3_loaded.tables:
        for row in tbl.rows:
            p3_extracted += "\n" + " | ".join(c.text.strip() for c in row.cells)
    reqs.append(("paper_3", {
        "schema_version": 1,
        "project": {
            "title": "An Evaluation of Local-First Persistence Architectures for Offline-Capable Mobile Applications",
            "research_field": "Software Engineering and Mobile Systems",
            "research_question": "How do transactional SQLite metadata tables paired with file-backed asset storage and blob fallbacks compare against inline JSON blobs and uncoordinated file writes for mobile crash safety and read latency?",
            "objectives": [
                "Evaluate SQLite ACID transactions with foreign-key enforcement and append-only versioning",
                "Compare crash safety and orphaned-asset prevention across three mobile storage patterns",
                "Verify zero-loss schema migrations from v1 to v3",
            ],
            "claimed_contribution": "An empirical architectural evaluation showing transactional relational metadata with file-backed storage and SQLite blob fallback delivers 21 ms synthetic read latency and 100% crash-recovery preservation across 500 simulated kills.",
            "methodology_status": "provided",
            "methodology": "Three-table SQLite schema (projects, paper_versions, project_figures) with BEGIN IMMEDIATE transactions, append-only version numbers, ProjectImageStorage filesystem abstraction, and SQLite project_image_blobs fallback.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "500 synthetic interrupted-save crash-recovery simulations and v1->v3 schema migration datasets.",
            "results_status": "provided",
            "results": "Transactional metadata + storage key yielded 21 ms synthetic read latency (vs 142 ms inline base64 JSON) with 100% snapshot preservation across 500 simulated interrupted saves and 0 orphaned records.",
            "limitations_status": "provided",
            "limitations": "Crash harness simulates process termination in test environments; multi-device CRDT synchronization and hardware flash-controller power loss are not evaluated.",
        },
        "source_draft": p3_extracted,
        "references": [
            {"id": "kleppmann2019", "text": "Kleppmann, M., Wiggins, A., van Hardenberg, P., & McGranaghan, M. (2019). Local-first software: You own your data, in spite of the cloud. Proceedings of ACM SIGPLAN Onward!, 154-178."},
            {"id": "hipp2020", "text": "Hipp, D. R. (2020). SQLite Write-Ahead Logging and Atomic Commit. SQLite Technical Architecture Note."},
            {"id": "chis2021", "text": "Chis, A., & Nierstrasz, O. (2021). Moldable offline storage patterns in mobile engineering. Journal of Systems and Software, 174, 110891."},
        ],
        "preferences": {
            "target_word_count": 2000,
            "desired_sections": ["introduction", "related_work", "methodology", "results", "discussion", "conclusion"],
            "citation_style": "apa_7",
            "page_layout": "single_column",
            "document_template": "default",
            "authors": [
                {"id": "a1", "name": "Dr. Hannah Brooks", "order": 1, "affiliation_ids": ["aff_se1"], "email": "h.brooks@northbridge.ac.uk", "is_corresponding": True},
                {"id": "a2", "name": "Mateo Alvarez", "order": 2, "affiliation_ids": ["aff_se1"], "email": "m.alvarez@northbridge.ac.uk", "is_corresponding": False},
            ],
            "affiliations": [
                {"id": "aff_se1", "department": "Department of Software Systems", "institution": "Northbridge University", "city": "Edinburgh", "country": "UK"},
            ],
            "figures": None,
            "include_review_notes_appendix": False,
        },
    }))

    # Paper 4 — Machine Learning (IEEE Conference, 3 authors, equations, tables, 3 graphs in Results)
    p4_source = """
# Comparative Analysis of Classification Algorithms on Imbalanced Structured Datasets

## Research Problem
Severe class imbalance in structured tabular datasets degrades standard accuracy-driven classifiers, causing high false-negative rates on the minority positive class.

## Methodology & Mathematical Formulations
We benchmark five classifiers: Logistic Regression, Decision Tree (CART), Random Forest, RBF-Kernel SVM, and Gradient Boosted Decision Trees (GBDT).
For Logistic Regression, posterior probability is modeled via $\\hat{y}_i = \\sigma(w^\\top x_i + b) = \\frac{1}{1 + e^{-(w^\\top x_i + b)}}$ minimizing weighted binary cross-entropy:
$$\\mathcal{L}_{\\text{BCE}} = -\\frac{1}{N} \\sum_{i=1}^{N} \\left[ w_+ y_i \\log(\\hat{y}_i) + (1 - y_i) \\log(1 - \\hat{y}_i) \\right]$$
Decision trees minimize Gini impurity $G(D) = 1 - \\sum_{c \\in \\{0,1\\}} p_c^2$. Soft-margin SVM solves:
$$\\min_{w, b, \\xi} \\frac{1}{2} \\|w\\|_2^2 + C \\sum_{i=1}^{N} \\xi_i \\quad \\text{s.t.} \\quad y_i(w^\\top \\phi(x_i) + b) \\ge 1 - \\xi_i, \\; \\xi_i \\ge 0$$
Evaluation metrics include Precision $P = \\frac{TP}{TP+FP}$, Recall $R = \\frac{TP}{TP+FN}$, $F_1 = \\frac{2PR}{P+R}$, and ROC-AUC $= \\int_0^1 \\text{TPR}(\\text{FPR}^{-1}(t))\\,dt$.

## Dataset & Synthetic Experimental Results
Explicitly Synthetic Dataset Disclosure: All experimental measurements below come from a synthetic stratified tabular benchmark ($N = 11,000$ total; $2,200$ held-out test records; $14.5\\%$ minority positive class, 24 numeric and categorical features).
Results on synthetic test split ($n=2200$, 320 positive, 1880 negative):
- Logistic Regression: Precision 0.680, Recall 0.608, F1 0.642, ROC-AUC 0.821
- Decision Tree: Precision 0.615, Recall 0.582, F1 0.598, ROC-AUC 0.768
- SVM (RBF): Precision 0.765, Recall 0.696, F1 0.729, ROC-AUC 0.874
- Random Forest: Precision 0.831, Recall 0.760, F1 0.794, ROC-AUC 0.912
- Gradient Boosting (GBDT): Precision 0.871, Recall 0.800, F1 0.834, ROC-AUC 0.931 (TN=1842, FP=38, FN=64, TP=256)

## Limitations
Synthetic Gaussian/tabular feature distributions omit real-world missingness mechanisms, label noise, and concept drift; hyperparameter search was restricted to 5-fold stratified cross-validation.
""".strip()
    reqs.append(("paper_4", {
        "schema_version": 1,
        "project": {
            "title": "Comparative Analysis of Classification Algorithms on Imbalanced Structured Datasets",
            "research_field": "Machine Learning and Statistical Pattern Recognition",
            "research_question": "How do linear, kernel, and tree-ensemble classifiers compare in minority-class F1 and ROC-AUC under 14.5% structured class imbalance?",
            "objectives": [
                "Formalize weighted cross-entropy, Gini impurity, soft-margin SVM, and ROC-AUC integral metrics",
                "Benchmark five classical and ensemble classifiers on a synthetic 14.5%-positive tabular split",
                "Inspect confusion matrix trade-offs for minority-class recall vs. false positives",
            ],
            "claimed_contribution": "A controlled synthetic benchmark demonstrating GBDT attains 0.834 F1 and 0.931 ROC-AUC with TN=1842, FP=38, FN=64, TP=256 under 14.5% class imbalance.",
            "methodology_status": "provided",
            "methodology": "5-fold stratified evaluation comparing Logistic Regression, CART Decision Tree, Random Forest, RBF SVM, and Gradient Boosting using precision, recall, F1, ROC-AUC, and confusion matrix inspection.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "Synthetic stratified tabular dataset (N=11,000 total, n=2,200 test records, 24 features, 14.5% positive minority class).",
            "results_status": "provided",
            "results": "Synthetic test performance: GBDT achieved Precision=0.871, Recall=0.800, F1=0.834, ROC-AUC=0.931; Random Forest F1=0.794 (AUC 0.912); SVM F1=0.729 (AUC 0.874); LogReg F1=0.642 (AUC 0.821); Decision Tree F1=0.598 (AUC 0.768).",
            "limitations_status": "provided",
            "limitations": "Relies on synthetic tabular distributions without real-world label noise or temporal concept drift.",
        },
        "source_draft": p4_source,
        "references": [
            {"id": "ref_chawla2002", "text": "N. V. Chawla, K. W. Bowyer, L. O. Hall, and W. P. Kegelmeyer, \"SMOTE: Synthetic minority over-sampling technique,\" J. Artif. Intell. Res., vol. 16, pp. 321-357, 2002."},
            {"id": "ref_breiman2001", "text": "L. Breiman, \"Random forests,\" Machine Learning, vol. 45, no. 1, pp. 5-32, 2001."},
            {"id": "ref_friedman2001", "text": "J. H. Friedman, \"Greedy function approximation: A gradient boosting machine,\" Ann. Statist., vol. 29, no. 5, pp. 1189-1232, 2001."},
            {"id": "ref_he2009", "text": "H. He and E. A. Garcia, \"Learning from imbalanced data,\" IEEE Trans. Knowl. Data Eng., vol. 21, no. 9, pp. 1263-1284, 2009."},
            {"id": "ref_cortes1995", "text": "C. Cortes and V. Vapnik, \"Support-vector networks,\" Machine Learning, vol. 20, no. 3, pp. 273-297, 1995."},
        ],
        "preferences": {
            "target_word_count": 2500,
            "desired_sections": ["introduction", "related_work", "methodology", "results", "discussion", "conclusion"],
            "citation_style": "ieee",
            "page_layout": "two_column_academic",
            "document_template": "ieee_conference",
            "authors": [
                {"id": "a1", "name": "Priya Nair", "order": 1, "affiliation_ids": ["aff_ml1"], "email": "pnair@mlinst.edu", "is_corresponding": True},
                {"id": "a2", "name": "Lucas Moreau", "order": 2, "affiliation_ids": ["aff_ml2"], "email": "l.moreau@epfl-sim.ch", "is_corresponding": False},
                {"id": "a3", "name": "Dr. Samuel Kim", "order": 3, "affiliation_ids": ["aff_ml1"], "email": "skim@mlinst.edu", "is_corresponding": False},
            ],
            "affiliations": [
                {"id": "aff_ml1", "department": "School of Data Science", "institution": "Metro Institute of Technology", "city": "Boston", "state": "MA", "country": "USA"},
                {"id": "aff_ml2", "department": "Statistical Learning Lab", "institution": "Alpine Polytechnic", "city": "Lausanne", "country": "Switzerland"},
            ],
            "figures": [
                {
                    "id": "fig_1",
                    "filename": figs["p4_roc"].name,
                    "caption": "Fig. 1: Receiver Operating Characteristic (ROC) curves across five classifiers on the synthetic imbalanced benchmark.",
                    "data_uri": data_uri_for(figs["p4_roc"]),
                    "category": "graph",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 1,
                },
                {
                    "id": "fig_2",
                    "filename": figs["p4_cm"].name,
                    "caption": "Fig. 2: Gradient Boosting confusion matrix on held-out synthetic test split (n=2200).",
                    "data_uri": data_uri_for(figs["p4_cm"]),
                    "category": "experimental_result",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 2,
                },
                {
                    "id": "fig_3",
                    "filename": figs["p4_bar"].name,
                    "caption": "Fig. 3: Minority-class Macro-F1 comparison across baseline and ensemble models.",
                    "data_uri": data_uri_for(figs["p4_bar"]),
                    "category": "graph",
                    "related_section": "results",
                    "column_span": "full_width",
                    "figure_order": 3,
                },
            ],
            "include_review_notes_appendix": False,
        },
    }))

    # Paper 5 — Distributed Systems (two_column_academic with template='default', 8 authors, long identifiers, aligned equations)
    p5_affs = [
        {"id": "aff_s1", "department": "Distributed Systems Group", "institution": "Pacific Cloud Lab", "city": "San Jose", "country": "USA"},
        {"id": "aff_s2", "department": "School of Computing", "institution": "Northern Tech University", "city": "Toronto", "country": "Canada"},
        {"id": "aff_s3", "department": "Reliability Engineering", "institution": "Nordic Systems AB", "city": "Stockholm", "country": "Sweden"},
    ]
    p5_authors = [
        {"id": f"a{i}", "name": nm, "order": i, "affiliation_ids": [f"aff_s{((i-1)%3)+1}"], "email": f"author{i}@dist-sys.org" if i <= 6 else None, "is_corresponding": i == 1}
        for i, nm in enumerate([
            "Dr. Viktor Petrov", "Ananya Rao", "Liam O'Connor", "Mei-Ling Zhou",
            "Carlos Mendez", "Fatima Al-Mansoor", "Jonas Lind", "Rachel Vance",
        ], 1)
    ]
    p5_source = """
# Optimistic Concurrency Control and Fault Recovery in Asynchronous Job Processing Systems

## System Model & Long Code Identifiers
Asynchronous job workers claim queued tasks through `acquireJobLeaseWithOptimisticRevisionCheck`, validate execution uniqueness against `AsyncWorkerIdempotencyTokenRegistry`, and recover stale leases via `DistributedDeadLetterQueueRecoveryCoordinator`.

## Formal Equations (Optimistic Locking & Backoff)
Let $r_k \\in \\mathbb{N}$ denote the monotonically increasing revision identifier of job $j$. A lease transition succeeds with probability $P_{\\text{commit}} = (1 - p_{\\text{contend}})^{m-1}$ under $m$ competing pollers.
Backoff delay at retry attempt $n$ with full jitter follows:
$$\\begin{aligned}
\\Delta_n &= \\min\\left(\\Delta_{\\max}, \\Delta_0 \\cdot 2^{n}\\right) \\\\
\\tau_n &\\sim \\mathcal{U}(0, \\Delta_n)
\\end{aligned}$$
Under steady arrival rate $\\lambda$ and mean service time $E[S] = \\int_0^\\infty t f_S(t)\\,dt$, Little's Law bounds mean queue occupancy $L = \\lambda \\cdot W$.

## Synthetic Fault-Injection Evaluation
Synthetic fault-injection trace over 10,000 simulated jobs (note: synthetic simulation metrics, not production cluster telemetry):
- Duplicate execution rate without idempotency registry: 3.84% under simulated partition delays.
- Duplicate execution rate with `acquireJobLeaseWithOptimisticRevisionCheck` + `AsyncWorkerIdempotencyTokenRegistry`: 0.00% (0 duplicates across 10,000 jobs).
- Mean lease recovery latency after worker crash: 4.21 s (TTL=4.0 s, p99=4.87 s).

## Limitations
Synthetic discrete-event fault injection assumes bounded clock skew ($\\delta_{\\text{clk}} < 50\\text{ ms}$) across worker nodes and does not model Byzantine coordinator faults.
""".strip()
    reqs.append(("paper_5", {
        "schema_version": 1,
        "project": {
            "title": "Optimistic Concurrency Control and Fault Recovery in Asynchronous Job Processing Systems",
            "research_field": "Distributed Systems and Fault-Tolerant Computing",
            "research_question": "Can monotonic revision identifiers and idempotency token registries eliminate duplicate side-effects during lease-expiry races in asynchronous job queues?",
            "objectives": [
                "Design compare-and-set lease acquisition using monotonic revision tokens",
                "Integrate idempotency guards and jittered exponential backoff retry policies",
                "Evaluate duplicate suppression and crash recovery latency under synthetic fault injection",
            ],
            "claimed_contribution": "An optimistic concurrency protocol (`acquireJobLeaseWithOptimisticRevisionCheck`) achieving 0.00% duplicate execution across 10,000 synthetic fault-injected jobs with 4.21 s mean lease recovery.",
            "methodology_status": "provided",
            "methodology": "Monotonic revision CAS lease protocol coupled with AsyncWorkerIdempotencyTokenRegistry, full-jitter exponential backoff, and DistributedDeadLetterQueueRecoveryCoordinator.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "Synthetic discrete-event fault-injection workload of 10,000 asynchronous jobs with simulated partition delays and worker kills.",
            "results_status": "provided",
            "results": "Synthetic fault-injection results: 0.00% duplicate commits across 10,000 jobs (down from 3.84% baseline) with 4.21 s mean recovery latency (p99=4.87 s) at 4.0 s lease TTL.",
            "limitations_status": "provided",
            "limitations": "Assumes bounded clock skew (<50 ms) and crash-stop rather than Byzantine faults; evaluated on synthetic simulation traces.",
        },
        "source_draft": p5_source,
        "references": [
            {"id": "ref_kung1981", "text": "H. T. Kung and J. T. Robinson, \"On optimistic methods for concurrency control,\" ACM Trans. Database Syst., vol. 6, no. 2, pp. 213-226, 1981."},
            {"id": "ref_gray1993", "text": "J. Gray and A. Reuter, Transaction Processing: Concepts and Techniques. Morgan Kaufmann, 1993."},
            {"id": "ref_brooker2015", "text": "M. Brooker, \"Exponential backoff and jitter,\" AWS Architecture Blog, 2015."},
        ],
        "preferences": {
            "target_word_count": 3500,
            "desired_sections": ["introduction", "related_work", "system_architecture", "methodology", "results", "discussion", "conclusion"],
            "citation_style": "ieee",
            "page_layout": "two_column_academic",
            "document_template": "default",
            "authors": p5_authors,
            "affiliations": p5_affs,
            "figures": [
                {
                    "id": "fig_1",
                    "filename": figs["p5_seq"].name,
                    "caption": "Fig. 1: Sequence diagram of compare-and-set revision checking and idempotent result commit.",
                    "data_uri": data_uri_for(figs["p5_seq"]),
                    "category": "architecture_diagram",
                    "related_section": "system_architecture",
                    "column_span": "full_width",
                    "figure_order": 1,
                },
                {
                    "id": "fig_2",
                    "filename": figs["p5_fsm"].name,
                    "caption": "Fig. 2: Job lifecycle state machine illustrating lease expiry, jittered backoff, and dead-letter transition.",
                    "data_uri": data_uri_for(figs["p5_fsm"]),
                    "category": "flowchart",
                    "related_section": "methodology",
                    "column_span": "column_width",
                    "figure_order": 2,
                },
            ],
            "include_review_notes_appendix": True,
        },
    }))

    # Paper 6 — Incomplete Research Project (no results, 0 references, review notes enabled)
    p6_source = """
# An Edge-Based Vision System for Real-Time Environmental Monitoring

## Research Background
Remote watershed and riparian zones require low-power continuous monitoring for illegal dumping, turbidity anomalies, and invasive vegetation growth without reliable cellular backhaul.

## Proposed Hardware & Software Design
The proposed sensor node pairs a solar-charged 12V LiFePO4 battery pack with an NVIDIA Jetson Orin Nano 8GB module, an IMX219 CSI camera inside an IP67 enclosure, and a LoRaWAN telemetry radio.
We propose comparing YOLOv8n and MobileNetV3-SSD quantized to INT8 via TensorRT for on-device frame filtering before transmitting metadata summaries.

## Data Collection Plan
Field deployment is planned across three riparian stations for 60 days using 5-minute interval captures annotated by two domain specialists.

## Experimental Status
No field deployment has occurred yet. No benchmark images, precision/recall figures, power draw measurements, or detection results have been collected.

## Known Limitations
Thermal throttling inside sealed IP67 enclosures during summer noon peaks and nighttime illumination constraints without active IR strobes.
""".strip()
    reqs.append(("paper_6", {
        "schema_version": 1,
        "project": {
            "title": "An Edge-Based Vision System for Real-Time Environmental Monitoring",
            "research_field": "Embedded Vision and Environmental Sensing",
            "research_question": "How can a solar-powered edge vision node perform low-bandwidth environmental anomaly detection without continuous cloud video streaming?",
            "objectives": [
                "Specify an IP67 solar-powered Jetson Orin Nano hardware architecture",
                "Define a 60-day multi-station data collection and annotation protocol",
                "Establish an INT8 model evaluation plan comparing YOLOv8n and MobileNetV3-SSD",
            ],
            "claimed_contribution": "A field-ready hardware and evaluation protocol for autonomous edge environmental monitoring prior to empirical deployment.",
            "methodology_status": "provided",
            "methodology": "Proposed Jetson Orin Nano + IMX219 CSI camera solar node running TensorRT INT8 YOLOv8n vs MobileNetV3-SSD with LoRaWAN alert telemetry and 60-day planned field capture.",
            "dataset_or_materials_status": "not_available",
            "results_status": "not_collected",
            "limitations_status": "provided",
            "limitations": "Thermal throttling in sealed IP67 housings, low-light nocturnal degradation without IR illumination, and complete absence of field validation data.",
        },
        "source_draft": p6_source,
        "references": [],
        "preferences": {
            "target_word_count": 1200,
            "desired_sections": ["introduction", "methodology", "results", "limitations", "conclusion"],
            "citation_style": "user_supplied",
            "page_layout": "single_column",
            "document_template": "default",
            "authors": [
                {"id": "a1", "name": "Dr. Maya Deshmukh", "order": 1, "affiliation_ids": ["aff_env"], "email": "maya.d@ecotech.edu", "is_corresponding": True},
                {"id": "a2", "name": "Noah Bennett", "order": 2, "affiliation_ids": ["aff_env"], "is_corresponding": False},
            ],
            "affiliations": [
                {"id": "aff_env", "department": "Environmental Computing Lab", "institution": "Cascade State University", "city": "Portland", "state": "OR", "country": "USA"},
            ],
            "figures": None,
            "include_review_notes_appendix": True,
        },
    }))

    # Paper 7 — Image-First Research Input (6 figures across PNG/JPG/WebP, portrait+landscape, short notes)
    p7_notes = """
Architecture and Performance Evaluation of a Multimodal Edge Computing System

Short Research Notes:
We integrate synchronized RGB camera, 6-axis IMU, and microphone-array streams on an edge SoC using cross-modal late-fusion attention. Motion gating suppresses idle inference frames, while INT8 quantization-aware training (QAT) reaches 48.1 FPS (synthetic profile). An aggregation window trades uplink bandwidth (down to 2.6 Mbps at 8s interval, synthetic) against alert latency. Six visual artifacts carry the primary system design, execution flow, latency scaling, quantization throughput, live telemetry UI, and bandwidth trade-off evidence.
""".strip()
    reqs.append(("paper_7", {
        "schema_version": 1,
        "project": {
            "title": "Architecture and Performance Evaluation of a Multimodal Edge Computing System",
            "research_field": "Edge AI and Multimodal Embedded Systems",
            "research_question": "How do event-triggered motion gating, INT8 quantization, and temporal aggregation impact throughput, latency, and uplink bandwidth in a multimodal edge node?",
            "objectives": [
                "Design a four-tier sensor-to-cloud multimodal edge architecture",
                "Evaluate synthetic p50/p99 latency scaling and INT8 QAT throughput",
                "Quantify uplink bandwidth reduction via edge temporal aggregation",
            ],
            "claimed_contribution": "A multimodal edge computing design combining motion gating and INT8-QAT fusion reaching 48.1 FPS and reducing synthetic uplink bandwidth to 2.6 Mbps.",
            "methodology_status": "provided",
            "methodology": "Time-synchronized RGB/IMU/audio ingestion, ROI preprocessing, motion-gated event triggering, cross-modal late fusion in INT8, and delta cloud sync.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "Six system diagrams, telemetry screenshots, and synthetic performance benchmarks (10-50 FPS load sweep, FP32/FP16/INT8 modes).",
            "results_status": "provided",
            "results": "Synthetic metrics: INT8-QAT yields 48.1 FPS (vs 14.2 FP32), p50/p99 latency stays at 26.5/44.8 ms at 30 FPS, and 8s aggregation reduces uplink to 2.6 Mbps; EdgeNode thermal reading 61.4 C at 11.8 W.",
            "limitations_status": "provided",
            "limitations": "Benchmark curves reflect synthetic profiling rather than multi-month outdoor thermal stress testing.",
        },
        "source_draft": p7_notes,
        "references": [
            {"id": "ref_shi2016", "text": "W. Shi, J. Cao, Q. Zhang, Y. Li, and L. Xu, \"Edge computing: Vision and challenges,\" IEEE Internet Things J., vol. 3, no. 5, pp. 637-646, 2016."},
            {"id": "ref_jacob2018", "text": "B. Jacob et al., \"Quantization and training of neural networks for efficient integer-arithmetic-only inference,\" in Proc. IEEE CVPR, 2018, pp. 2704-2713."},
        ],
        "preferences": {
            "target_word_count": 2000,
            "desired_sections": ["introduction", "system_architecture", "methodology", "results", "discussion", "conclusion"],
            "citation_style": "ieee",
            "page_layout": "two_column_academic",
            "document_template": "ieee_conference",
            "authors": [
                {"id": "a1", "name": "Dr. Tariq Hassan", "order": 1, "affiliation_ids": ["aff_e1"], "email": "thassan@edge-ai.org", "is_corresponding": True},
                {"id": "a2", "name": "Claire Dubois", "order": 2, "affiliation_ids": ["aff_e1"], "email": "cdubois@edge-ai.org", "is_corresponding": False},
            ],
            "affiliations": [
                {"id": "aff_e1", "department": "Embedded Intelligence Lab", "institution": "Mediterranean Tech", "city": "Nice", "country": "France"},
            ],
            "figures": [
                {
                    "id": "fig_1",
                    "filename": figs["p7_f1"].name,
                    "caption": "Fig. 1: Four-tier multimodal edge computing architecture from sensor ingestion to delta cloud sync.",
                    "description": "Architecture block diagram showing sensor tier, edge preprocessing, cross-modal fusion, and cloud sync.",
                    "data_uri": data_uri_for(figs["p7_f1"]),
                    "category": "architecture_diagram",
                    "related_section": "system_architecture",
                    "column_span": "full_width",
                    "figure_order": 1,
                },
                {
                    "id": "fig_2",
                    "filename": figs["p7_f2"].name,
                    "caption": "Fig. 2: Event-triggered inference flowchart illustrating motion gating and INT8 multimodal dispatch.",
                    "description": "Vertical flowchart of frame arrival, motion gate threshold, multimodal inference, and MQTT alert dispatch.",
                    "data_uri": data_uri_for(figs["p7_f2"]),
                    "category": "flowchart",
                    "related_section": "methodology",
                    "column_span": "column_width",
                    "figure_order": 2,
                },
                {
                    "id": "fig_3",
                    "filename": figs["p7_f3"].name,
                    "caption": "Fig. 3: End-to-end p50 and p99 inference latency across concurrent frame rates (synthetic profile).",
                    "description": "Line chart comparing p50 and p99 latency from 10 to 50 FPS.",
                    "data_uri": data_uri_for(figs["p7_f3"]),
                    "category": "graph",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 3,
                },
                {
                    "id": "fig_4",
                    "filename": figs["p7_f4"].name,
                    "caption": "Fig. 4: Quantization throughput scaling across FP32, FP16, INT8-PTQ, and INT8-QAT (synthetic).",
                    "description": "Bar chart showing throughput scaling up to 48.1 FPS with INT8-QAT.",
                    "data_uri": data_uri_for(figs["p7_f4"]),
                    "category": "experimental_result",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 4,
                },
                {
                    "id": "fig_5",
                    "filename": figs["p7_f5"].name,
                    "caption": "Fig. 5: EdgeNode Telemetry Monitor UI screenshot reporting 61.4 C thermal load and 11.8 W power.",
                    "description": "Portrait application screenshot of EdgeNode Telemetry Monitor v2.1.",
                    "data_uri": data_uri_for(figs["p7_f5"]),
                    "category": "screenshot",
                    "related_section": "system_architecture",
                    "column_span": "column_width",
                    "figure_order": 5,
                },
                {
                    "id": "fig_6",
                    "filename": figs["p7_f6"].name,
                    "caption": "Fig. 6: Uplink bandwidth reduction versus edge temporal aggregation interval (synthetic).",
                    "description": "Line plot showing uplink dropping from 18.2 Mbps to 2.6 Mbps at 8s aggregation.",
                    "data_uri": data_uri_for(figs["p7_f6"]),
                    "category": "graph",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 6,
                },
            ],
            "include_review_notes_appendix": False,
        },
    }))

    # Paper 8 — Complex Mixed-Input Research (TXT + DOCX + PDF + 2 figures + 20 references + conflicting fact)
    from pypdf import PdfReader
    pdf_reader = PdfReader(str(docs["p8_pdf"]))
    p8_pdf_text = "\n\n".join((page.extract_text() or "").strip() for page in pdf_reader.pages)
    d8_doc = DocxDocument(str(docs["p8_docx"]))
    p8_docx_text = "\n\n".join(p.text for p in d8_doc.paragraphs if p.text.strip())
    for t in d8_doc.tables:
        for r in t.rows:
            p8_docx_text += "\n" + " | ".join(c.text.strip() for c in r.cells)
    p8_combined = (
        f"=== SOURCE FILE: {docs['p8_txt'].name} ===\n{docs['p8_txt'].read_text(encoding='utf-8')}\n\n"
        f"=== SOURCE FILE: {docs['p8_docx'].name} ===\n{p8_docx_text}\n\n"
        f"=== SOURCE FILE: {docs['p8_pdf'].name} ===\n{p8_pdf_text}"
    )
    p8_refs = [
        {"id": f"ref_{i:02d}", "text": f"A. Researcher{i} and B. Coauthor{i}, \"Document structure extraction study {i},\" in Proc. Document Engineering Conf., vol. {i}, 202{i%5}, pp. {10*i}-{10*i+12}."}
        for i in range(1, 19)
    ]
    # Add 1 incomplete/placeholder ref & 1 near-duplicate check in 20 refs
    p8_refs.append({"id": "ref_19", "text": "C. Author19, \"PDF table parsing survey,\" ACM Comput. Surv., 2023."})
    p8_refs.append({"id": "ref_20", "text": "A. Researcher1 and B. Coauthor1, \"Document structure extraction study 1,\" in Proc. Document Engineering Conf., vol. 1, 2021, pp. 10-22."})

    reqs.append(("paper_8", {
        "schema_version": 1,
        "project": {
            "title": "Design and Evaluation of an AI-Assisted Academic Document Processing System",
            "research_field": "Document Engineering and Applied Artificial Intelligence",
            "research_question": "How can a multi-format academic document ingestion pipeline preserve structural fidelity and detect cross-source factual conflicts across TXT, DOCX, PDF, and figure inputs?",
            "objectives": [
                "Unify UTF-8 TXT, OpenXML DOCX, and FlateDecode PDF extraction under bounded memory limits",
                "Detect contradictory labeled facts across heterogeneous input files prior to synthesis",
                "Evaluate section boundary F1 and dual DOCX/PDF academic layout export",
            ],
            "claimed_contribution": "A conflict-aware multi-format ingestion and synthesis architecture preserving equations, tables, and figures across DOCX and PDF outputs.",
            "methodology_status": "provided",
            "methodology": "Modular ZIP/XML DOCX parser, PDF stream decoder, TF-IDF conflict scoring J(s_i, t_j), and deterministic labeled-metric conflict verification.",
            "dataset_or_materials_status": "provided",
            "dataset_or_materials": "Mixed TXT, DOCX, and multi-page PDF dossiers (conflicting synthetic benchmark splits: 1200 vs 1850 documents).",
            "results_status": "provided",
            "results": "Synthetic boundary F1: UTF-8 TXT 99.4%, DOCX 96.8%, Digital PDF 88.5%, Mixed Bundle 91.4% (vs 88.2% on noisier DOCX split).",
            "limitations_status": "provided",
            "limitations": "Scanned image-only PDFs without embedded text streams require external OCR; cross-source conflict detection uses regex-labeled fact patterns.",
        },
        "source_draft": p8_combined,
        "references": p8_refs,
        "preferences": {
            "target_word_count": 3000,
            "desired_sections": ["introduction", "related_work", "methodology", "results", "discussion", "conclusion"],
            "citation_style": "ieee",
            "page_layout": "two_column_academic",
            "document_template": "ieee_conference",
            "authors": [
                {"id": "a1", "name": "Dr. Elena Carter", "order": 1, "affiliation_ids": ["aff_d1"], "email": "ecarter@doceng.org", "is_corresponding": True},
                {"id": "a2", "name": "Rohan Verma", "order": 2, "affiliation_ids": ["aff_d1", "aff_d2"], "email": "rverma@doceng.org", "is_corresponding": False},
                {"id": "a3", "name": "Sora Takahashi", "order": 3, "affiliation_ids": ["aff_d2"], "email": "sora.t@tokyo-ai.jp", "is_corresponding": False},
                {"id": "a4", "name": "Grace Kim", "order": 4, "affiliation_ids": ["aff_d2"], "email": "gkim@tokyo-ai.jp", "is_corresponding": False},
            ],
            "affiliations": [
                {"id": "aff_d1", "department": "Document Intelligence Lab", "institution": "Midwest Computing Institute", "city": "Chicago", "state": "IL", "country": "USA"},
                {"id": "aff_d2", "department": "NLP Systems Group", "institution": "Tokyo Applied University", "city": "Tokyo", "country": "Japan"},
            ],
            "figures": [
                {
                    "id": "fig_1",
                    "filename": figs["p8_arch"].name,
                    "caption": "Fig. 1: Multi-format ingestion, conflict detection, and dual DOCX/PDF export pipeline.",
                    "data_uri": data_uri_for(figs["p8_arch"]),
                    "category": "architecture_diagram",
                    "related_section": "methodology",
                    "column_span": "full_width",
                    "figure_order": 1,
                },
                {
                    "id": "fig_2",
                    "filename": figs["p8_chart"].name,
                    "caption": "Fig. 2: Synthetic section boundary F1 across TXT, DOCX, PDF, and Mixed input bundles.",
                    "data_uri": data_uri_for(figs["p8_chart"]),
                    "category": "graph",
                    "related_section": "results",
                    "column_span": "column_width",
                    "figure_order": 2,
                },
            ],
            "include_review_notes_appendix": True,
        },
    }))

    return reqs


def main() -> None:
    ensure_dirs()
    figs = create_all_figures()
    docs = create_source_documents()
    reqs = build_requests(figs, docs)
    for name, payload in reqs:
        out_path = ROOT / "requests" / f"{name}.json"
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"Wrote {out_path} ({out_path.stat().st_size:,} bytes)")
    print(f"Generated {len(figs)} figures, {len(docs)} documents, {len(reqs)} requests.")


if __name__ == "__main__":
    main()
