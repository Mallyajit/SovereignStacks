"""
=============================================================================
  MRPL Sovereign AI Workbench — P&ID Document Registry
  =====================================================
  Missing Link #2 Fix: Maps equipment tags to their P&ID documents.

  When the text agent detects a fault on "P-1102A", it queries this
  registry to discover that P-1102A lives on CDU_PID_Sheet_14A.pdf page 3,
  and THEN triggers the Vision Agent with that specific file path.
=============================================================================
"""

from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger("MRPL.REGISTRY")


# ─────────────────────────────────────────────────────────────────────────────
# Document Registry  (would be backed by a DB table in production)
# ─────────────────────────────────────────────────────────────────────────────

_DOCUMENT_REGISTRY: dict[str, dict] = {
    # ── CDU-14 Equipment ──
    "P-1102A": {
        "document": "CDU_PID_Sheet_14A.pdf",
        "page": 3,
        "unit": "CDU-14",
        "drawing_number": "MRPL-CDU14-PID-003",
        "revision": "Rev. 7",
        "last_updated": "2025-11-15",
        "related_tags": ["P-1102B", "MOV-112", "FCV-115", "PSV-1102", "LG-1102"],
    },
    "P-1102B": {
        "document": "CDU_PID_Sheet_14A.pdf",
        "page": 3,
        "unit": "CDU-14",
        "drawing_number": "MRPL-CDU14-PID-003",
        "revision": "Rev. 7",
        "last_updated": "2025-11-15",
        "related_tags": ["P-1102A", "MOV-113", "FCV-115"],
    },
    # ── VDU-15 Equipment ──
    "H-201": {
        "document": "VDU_PID_Sheet_15B.pdf",
        "page": 7,
        "unit": "VDU-15",
        "drawing_number": "MRPL-VDU15-PID-007",
        "revision": "Rev. 5",
        "last_updated": "2025-09-20",
        "related_tags": ["BMS-201", "XV-201A", "XV-201B", "FCV-201", "TSHH-201"],
    },
    # ── CCR-16 Equipment ──
    "K-301": {
        "document": "CCR_PID_Sheet_16C.pdf",
        "page": 2,
        "unit": "CCR-16",
        "drawing_number": "MRPL-CCR16-PID-002",
        "revision": "Rev. 4",
        "last_updated": "2026-01-10",
        "related_tags": ["MOV-301", "MOV-302", "PSV-301", "XV-301", "KO-301"],
    },
}


def lookup_pid_document(equipment_tag: str) -> Optional[dict]:
    """
    Look up the P&ID document information for an equipment tag.

    Args:
        equipment_tag: The equipment tag (e.g., "P-1102A").

    Returns:
        Dictionary with document path, page, unit, and related tags.
        None if the tag is not found in the registry.
    """
    result = _DOCUMENT_REGISTRY.get(equipment_tag)
    if result is None:
        logger.warning(
            f"[DOC-REGISTRY] No P&ID document found for tag: {equipment_tag}"
        )
        return None

    logger.info(
        f"[DOC-REGISTRY] Found P&ID for {equipment_tag}: "
        f"{result['document']} page {result['page']} ({result['unit']})"
    )
    return result


def list_all_registered_tags() -> list[str]:
    """Return all equipment tags registered in the document registry."""
    return list(_DOCUMENT_REGISTRY.keys())
