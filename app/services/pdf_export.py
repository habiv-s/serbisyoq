"""Pure-Python PDF 1.4 generator for DOLE Compliance & Operational Reports (zero external deps)."""

from __future__ import annotations

import polars as pl


def _escape_pdf_text(text: str) -> str:
    ascii_safe = str(text or "").encode("latin-1", "replace").decode("latin-1")
    return ascii_safe.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def generate_dole_pdf_bytes(df: pl.DataFrame, metrics: dict, period_label: str = "All Dates") -> bytes:
    """Build a valid multi-page PDF 1.4 report containing KPI summary + transaction rows."""
    lines: list[tuple[str, int, str]] = [
        ("F2", 14, "SerbisyoQ - Public Employment Service Office (PESO)"),
        ("F2", 11, f"DOLE Compliance & Operational Report ({period_label})"),
        ("F1", 9, "-" * 92),
        (
            "F1",
            10,
            f"Total: {metrics['total_tickets']}   Completed: {metrics['completed_tickets']}   "
            f"Skipped: {metrics['skipped_tickets']}   Cancelled: {metrics['cancelled_tickets']}",
        ),
        (
            "F1",
            10,
            f"Avg Wait: {metrics['avg_wait_minutes']} min   "
            f"Avg Processing: {metrics['avg_service_minutes']} min   "
            f"Skip Rate: {metrics['skip_rate_pct']}%",
        ),
        ("F1", 9, "-" * 92),
        ("F2", 10, "By Service Category:"),
    ]

    for cat in metrics.get("by_category", []):
        lines.append(
            (
                "F1",
                9,
                f"  [{cat['category_code']}] {str(cat['category_name'])[:48]:48s} | "
                f"Total: {cat['total']:3d} | Done: {cat['completed']:3d} | Skip: {cat['skipped']:2d}",
            )
        )

    lines.append(("F1", 9, "-" * 92))
    lines.append(("F2", 10, "Transaction Records:"))
    lines.append(("F2", 8, f"{'Ticket':8s} {'Date':11s} {'Status':11s} {'Applicant':26s} {'Category':28s}"))

    for row in df.to_dicts()[:250]:
        lines.append(
            (
                "F1",
                8,
                f"{str(row.get('queue_number', ''))[:8]:8s} "
                f"{str(row.get('queue_date', ''))[:10]:11s} "
                f"{str(row.get('status', ''))[:10]:11s} "
                f"{str(row.get('applicant_name', ''))[:25]:26s} "
                f"{str(row.get('category_name', ''))[:28]:28s}",
            )
        )

    # Paginate (~48 lines per A4 page)
    pages_lines = [lines[i : i + 46] for i in range(0, len(lines), 46)] or [lines]

    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_regular = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    font_bold = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold >>")

    page_obj_ids: list[int] = []
    content_obj_ids: list[int] = []

    for page in pages_lines:
        cmds = ["BT", "36 800 Td"]
        first = True
        for font_key, size, txt in page:
            if not first:
                cmds.append("0 -15 Td")
            first = False
            cmds.append(f"/{font_key} {size} Tf ({_escape_pdf_text(txt)}) Tj")
        cmds.append("ET")
        stream_bytes = "\n".join(cmds).encode("latin-1")
        cid = add_obj(
            f"<< /Length {len(stream_bytes)} >>\nstream\n".encode("latin-1")
            + stream_bytes
            + b"\nendstream"
        )
        content_obj_ids.append(cid)

    pages_placeholder_id = add_obj(b"")  # filled after page objects exist

    for cid in content_obj_ids:
        pid = add_obj(
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R "
            f"/MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 {font_regular} 0 R /F2 {font_bold} 0 R >> >> "
            f"/Contents {cid} 0 R >>".encode("latin-1")
        )
        page_obj_ids.append(pid)

    kids = " ".join(f"{pid} 0 R" for pid in page_obj_ids)
    objects[pages_placeholder_id - 1] = (
        f"<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_ids)} >>".encode("latin-1")
    )
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_id} 0 R >>".encode("latin-1"))

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{idx} 0 obj\n".encode("latin-1"))
        out.extend(obj)
        out.extend(b"\nendobj\n")

    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    out.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)
