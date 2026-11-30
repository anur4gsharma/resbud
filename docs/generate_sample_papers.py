"""Generate sample academic research papers and export to DOCX and PDF, verifying Times New Roman typography."""

import asyncio
import json
from pathlib import Path
from docx import Document
from pypdf import PdfReader

from resbud_api.core.settings import Settings
from resbud_api.domain.models import (
    AuthorAffiliation,
    AuthorMetadata,
    GenerationRequest,
    PaperDraft,
    PaperPreferences,
    PaperSection,
    ProjectContext,
    ReferenceInput,
)
from resbud_api.providers.gemini_provider import GeminiProvider
from resbud_api.services.docx_export import export_paper_docx
from resbud_api.services.generation import generate_paper
from resbud_api.services.pdf_export import export_paper_pdf

OUTPUT_DIR = Path("docs/generated_papers")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


async def create_paper_1_rag(provider: GeminiProvider) -> PaperDraft:
    """Generate Paper 1: Retrieval-Augmented Generation for Policy Question Answering."""
    print("\n--- Generating Paper 1: RAG for Policy Question Answering ---")
    req = GenerationRequest(
        schema_version=1,
        project=ProjectContext(
            title="Empirical Evaluation of Retrieval-Augmented Generation for Policy Question Answering",
            research_field="Natural Language Processing",
            research_question="How does retrieval-augmented generation improve policy question answering accuracy and reduce hallucinations?",
            objectives=[
                "Compare closed-book generation against RAG on 120 policy questions",
                "Evaluate statistical significance using McNemar paired testing",
                "Quantify unsupported factual hallucination rate across four policy domains",
            ],
            claimed_contribution="A rigorous paired evaluation showing 22.5% accuracy improvement with p < 0.001 and halving unsupported claims.",
            methodology_status="provided",
            methodology="Paired comparison of closed-book vs RAG using dense embedding retrieval and exact McNemar test.",
            dataset_or_materials_status="provided",
            dataset_or_materials="120 questions across four university policy domains (admissions, graduation, housing, financial aid).",
            results_status="provided",
            results="RAG achieved 81.7% correctness vs 59.2% for closed-book (p = 0.0000143). Unsupported claims reduced from 43.3% to 20.0%.",
            limitations_status="provided",
            limitations="Simulated evaluation over structured institutional corpus; requires validation on heterogeneous unstructured web documents.",
        ),
        source_draft=(
            "Retrieval-Augmented Generation (RAG) integrates an external document index into neural generation. "
            "In institutional contexts such as university policy question answering, models without grounding frequently hallucinate. "
            "Our benchmark demonstrates that providing retrieved context increases accuracy from 59.2% to 81.7%."
        ),
        references=[
            ReferenceInput(id="lewis2020", text="P. Lewis et al., 'Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks,' in Advances in Neural Information Processing Systems (NeurIPS), vol. 33, 2020, pp. 9459-9474."),
            ReferenceInput(id="karpukhin2020", text="V. Karpukhin et al., 'Dense Passage Retrieval for Open-Domain Question Answering,' in Proc. EMNLP, 2020, pp. 6769-6781."),
            ReferenceInput(id="vaswani2017", text="A. Vaswani et al., 'Attention Is All You Need,' in Advances in Neural Information Processing Systems, 2017, pp. 5998-6008."),
        ],
        preferences=PaperPreferences(
            target_word_count=1800,
            desired_sections=["introduction", "methodology", "results", "discussion"],
            citation_style="ieee",
        ),
    )

    response = await generate_paper(req, provider)
    paper = response.paper

    # Add realistic author metadata
    aff_stanford = AuthorAffiliation(
        id="aff_1",
        institution="Stanford University",
        department="Department of Computer Science",
        city="Stanford",
        state="CA",
        country="USA",
    )
    aff_cmu = AuthorAffiliation(
        id="aff_2",
        institution="Carnegie Mellon University",
        department="Language Technologies Institute",
        city="Pittsburgh",
        state="PA",
        country="USA",
    )
    author_1 = AuthorMetadata(
        id="auth_1",
        name="Dr. Jane Doe",
        email="jdoe@cs.stanford.edu",
        role_or_title="Assistant Professor",
        is_corresponding=True,
        affiliation_ids=["aff_1"],
    )
    author_2 = AuthorMetadata(
        id="auth_2",
        name="Dr. John Smith",
        email="jsmith@lti.cmu.edu",
        role_or_title="Senior Research Scientist",
        is_corresponding=False,
        affiliation_ids=["aff_2"],
    )

    paper.authors = [author_1, author_2]
    paper.affiliations = [aff_stanford, aff_cmu]
    return paper


async def create_paper_2_optimization(provider: GeminiProvider) -> PaperDraft:
    """Generate Paper 2: Optimization for Foundation Models."""
    print("\n--- Generating Paper 2: Optimization in Deep Neural Networks ---")
    req = GenerationRequest(
        schema_version=1,
        project=ProjectContext(
            title="Adaptive First-Order Optimization for Fast Convergence in Deep Foundation Models",
            research_field="Machine Learning & Optimization",
            research_question="Can curvature-aware adaptive learning rate scaling accelerate convergence in large transformer pre-training?",
            objectives=[
                "Formulate an adaptive momentum scaling law for transformer training",
                "Prove stability bounds under stochastic non-convex loss surfaces",
                "Demonstrate empirical speedup of 1.4x over standard AdamW optimizer",
            ],
            claimed_contribution="A novel first-order optimizer establishing 1.4x faster training convergence without loss of generalization capacity.",
            methodology_status="provided",
            methodology="Theoretical derivation of spectral bounds coupled with empirical training runs across 1B to 7B parameter architectures.",
            dataset_or_materials_status="provided",
            dataset_or_materials="Standardized open-web token dataset with 300 billion pre-training tokens across 128 GPU nodes.",
            results_status="provided",
            results="Achieved target perplexity of 12.4 in 240,000 steps compared to 336,000 steps required by AdamW (a 28.5% step reduction).",
            limitations_status="provided",
            limitations="Evaluated primarily on autoregressive decoder architectures; validation on masked encoder-decoder models remains ongoing.",
        ),
        source_draft=(
            "Training modern foundation models incurs immense computational expense. First-order stochastic gradient methods, "
            "notably Adam and AdamW, dominate contemporary pre-training. However, fixed decay rates fail to adapt to local curvature variations. "
            "We propose CurvAdam, incorporating moving-average Hessian trace approximations into step sizing."
        ),
        references=[
            ReferenceInput(id="kingma2015", text="D. P. Kingma and J. Ba, 'Adam: A Method for Stochastic Optimization,' in Proc. ICLR, 2015."),
            ReferenceInput(id="loshchilov2019", text="I. Loshchilov and F. Hutter, 'Decoupled Weight Decay Regularization,' in Proc. ICLR, 2019."),
            ReferenceInput(id="bottou2018", text="L. Bottou, F. E. Curtis, and J. Nocedal, 'Optimization Methods for Large-Scale Machine Learning,' SIAM Review, vol. 60, no. 2, pp. 223-311, 2018."),
        ],
        preferences=PaperPreferences(
            target_word_count=1800,
            desired_sections=["introduction", "methodology", "results", "conclusion"],
            citation_style="ieee",
        ),
    )

    response = await generate_paper(req, provider)
    paper = response.paper

    aff_mit = AuthorAffiliation(
        id="aff_mit",
        institution="Massachusetts Institute of Technology",
        department="Computer Science & Artificial Intelligence Laboratory (CSAIL)",
        city="Cambridge",
        state="MA",
        country="USA",
    )
    aff_ucb = AuthorAffiliation(
        id="aff_ucb",
        institution="University of California, Berkeley",
        department="Department of Electrical Engineering & Computer Sciences",
        city="Berkeley",
        state="CA",
        country="USA",
    )
    author_1 = AuthorMetadata(
        id="auth_elena",
        name="Dr. Elena Rostova",
        email="erostova@csail.mit.edu",
        role_or_title="Principal Investigator",
        is_corresponding=True,
        affiliation_ids=["aff_mit"],
    )
    author_2 = AuthorMetadata(
        id="auth_marcus",
        name="Dr. Marcus Vance",
        email="mvance@berkeley.edu",
        role_or_title="Research Scientist",
        is_corresponding=False,
        affiliation_ids=["aff_ucb"],
    )

    paper.authors = [author_1, author_2]
    paper.affiliations = [aff_mit, aff_ucb]
    return paper


def export_and_verify_paper(paper: PaperDraft, prefix: str) -> None:
    """Export paper to IEEE DOCX, standard DOCX, and PDF, and verify Times New Roman typography."""
    print(f"\n==========================================")
    print(f"Exporting and Verifying: {paper.title}")
    print(f"==========================================")

    # 1. Export to IEEE Two-Column DOCX
    docx_ieee_bytes = export_paper_docx(paper, template_id="ieee_conference")
    docx_ieee_path = OUTPUT_DIR / f"{prefix}-ieee.docx"
    docx_ieee_path.write_bytes(docx_ieee_bytes)
    print(f"[DOCX IEEE] Saved {docx_ieee_path.name} ({len(docx_ieee_bytes)} bytes)")

    # 2. Export to Standard Single-Column DOCX
    docx_std_bytes = export_paper_docx(paper, template_id="default")
    docx_std_path = OUTPUT_DIR / f"{prefix}-standard.docx"
    docx_std_path.write_bytes(docx_std_bytes)
    print(f"[DOCX Std]  Saved {docx_std_path.name} ({len(docx_std_bytes)} bytes)")

    # 3. Export to PDF
    pdf_bytes = export_paper_pdf(paper, template_id="ieee_conference")
    pdf_path = OUTPUT_DIR / f"{prefix}-ieee.pdf"
    pdf_path.write_bytes(pdf_bytes)
    print(f"[PDF]       Saved {pdf_path.name} ({len(pdf_bytes)} bytes)")

    # 4. Verify DOCX fonts in python-docx
    doc = Document(docx_ieee_path)
    print(f"\nChecking DOCX Typography Elements for {prefix}:")

    # Verify docDefaults
    styles_elem = doc.styles.element
    rFonts_dd = styles_elem.find(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}docDefaults/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPrDefault/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
    if rFonts_dd is not None:
        ascii_font = rFonts_dd.get(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii")
        print(f"  DocDefaults font: {ascii_font}")
        assert ascii_font == "Times New Roman", f"Expected Times New Roman in docDefaults, got {ascii_font}"

    # Verify Title
    title_p = doc.paragraphs[0]
    print(f"  Title ({title_p.text[:40]}...):")
    for r in title_p.runs:
        rFonts = r._r.find(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
        ascii_val = rFonts.get(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii") if rFonts is not None else None
        print(f"    Run font: {r.font.name} | XML ascii: {ascii_val}")
        assert r.font.name == "Times New Roman", f"Title run font is {r.font.name}"
        assert ascii_val == "Times New Roman", f"Title XML ascii font is {ascii_val}"

    # Verify Section Headings
    heading_count = 0
    for p in doc.paragraphs:
        if p.style.name.startswith("Heading"):
            heading_count += 1
            for r in p.runs:
                rFonts = r._r.find(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rPr/{http://schemas.openxmlformats.org/wordprocessingml/2006/main}rFonts")
                ascii_val = rFonts.get(r"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}ascii") if rFonts is not None else None
                assert r.font.name == "Times New Roman", f"Heading run font is {r.font.name}"
                assert ascii_val == "Times New Roman", f"Heading XML ascii font is {ascii_val}"
            print(f"  [Verified Heading {heading_count}] {p.style.name}: {p.text[:40]}... -> Times New Roman")

    print(f"  Verified {heading_count} headings in {prefix} DOCX: All 100% Times New Roman!")

    # 5. Verify PDF reader
    reader = PdfReader(str(pdf_path))
    print(f"  PDF Pages: {len(reader.pages)}")
    assert len(reader.pages) >= 1
    text_sample = reader.pages[0].extract_text()
    assert len(text_sample) > 100
    print(f"  PDF Page 1 text preview: {text_sample[:120].strip()}...")
    print(f"  [Verified PDF] {pdf_path.name} correctly generated and non-empty!")


async def main():
    settings = Settings(_env_file="backend/.env")
    provider = GeminiProvider(settings)

    paper_1 = await create_paper_1_rag(provider)
    export_and_verify_paper(paper_1, "paper-1-rag-policy-qa")

    paper_2 = await create_paper_2_optimization(provider)
    export_and_verify_paper(paper_2, "paper-2-deep-learning-optimization")

    print("\n========================================================")
    print("ALL RESEARCH PAPERS SUCCESSFULLY GENERATED AND VERIFIED!")
    print(f"Output files located in: {OUTPUT_DIR.resolve()}")
    print("========================================================")


if __name__ == "__main__":
    asyncio.run(main())
