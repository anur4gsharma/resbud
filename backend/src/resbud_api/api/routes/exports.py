"""Paper document export endpoint."""

import faulthandler
import logging
import sys
import time
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from resbud_api.api.routes.generations import ERROR_RESPONSES, REQUEST_ID_HEADER
from resbud_api.core.auth import get_current_user
from resbud_api.core.rate_limit import check_rate_limit
from resbud_api.domain.models import PaperDraft
from resbud_api.services.docx_export import DOCX_MEDIA_TYPE, export_paper_docx, safe_docx_filename
from resbud_api.services.pdf_export import PDF_MEDIA_TYPE, export_paper_pdf, safe_pdf_filename

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/exports",
    tags=["export"],
    dependencies=[Depends(get_current_user), Depends(check_rate_limit)],
)
EXPORT_ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    status: details
    for status, details in ERROR_RESPONSES.items()
    if status != 502 and status != 503 and status != 504
}


@router.post(
    "/docx",
    operation_id="exportDocx",
    response_class=Response,
    responses={
        **EXPORT_ERROR_RESPONSES,
        200: {
            "description": "Generated DOCX document; not stored by the server.",
            "headers": {
                **REQUEST_ID_HEADER,
                "Content-Disposition": {"schema": {"type": "string"}},
            },
            "content": {
                DOCX_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
            },
        },
    },
)
async def export_docx(
    paper: PaperDraft,
    layout: str | None = None,
    include_review_notes_appendix: bool | None = None,
    template: str | None = None,
) -> Response:
    effective_layout = layout or getattr(paper, "page_layout", "single_column")
    effective_template = template or getattr(paper, "document_template", "default")
    effective_notes = (
        include_review_notes_appendix
        if include_review_notes_appendix is not None
        else getattr(paper, "include_review_notes_appendix", False)
    )
    content = export_paper_docx(
        paper,
        layout=effective_layout,
        include_review_notes_appendix=effective_notes,
        template_id=effective_template,
    )
    filename = safe_docx_filename(paper.title)
    return Response(
        content=content,
        media_type=DOCX_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post(
    "/pdf",
    operation_id="exportPdf",
    response_class=Response,
    responses={
        **EXPORT_ERROR_RESPONSES,
        200: {
            "description": "Generated academic PDF document; not stored by the server.",
            "headers": {
                **REQUEST_ID_HEADER,
                "Content-Disposition": {"schema": {"type": "string"}},
            },
            "content": {
                PDF_MEDIA_TYPE: {"schema": {"type": "string", "format": "binary"}},
            },
        },
    },
)
async def export_pdf(
    paper: PaperDraft,
    layout: str | None = None,
    include_review_notes_appendix: bool | None = None,
    template: str | None = None,
) -> Response:
    effective_layout = layout or getattr(paper, "page_layout", "single_column")
    effective_template = template or getattr(paper, "document_template", None)
    effective_notes = (
        include_review_notes_appendix
        if include_review_notes_appendix is not None
        else getattr(paper, "include_review_notes_appendix", False)
    )
    t0 = time.monotonic()
    logger.info(
        "export_pdf start layout=%s template=%s sections=%d figures=%d",
        effective_layout,
        effective_template,
        len(paper.sections),
        len(paper.figures or []),
    )
    faulthandler.dump_traceback_later(15, repeat=True, file=sys.stderr)
    try:
        content = export_paper_pdf(
            paper,
            layout=effective_layout,
            include_review_notes_appendix=effective_notes,
            template_id=effective_template,
        )
    finally:
        faulthandler.cancel_dump_traceback_later()
    logger.info(
        "export_pdf done bytes=%d elapsed=%.2fs",
        len(content),
        time.monotonic() - t0,
    )
    filename = safe_pdf_filename(paper.title)
    return Response(
        content=content,
        media_type=PDF_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
