from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Document, ExtractedInvoice
from app.services.extractor import ExtractedInvoiceSchema

TOLERANCE = Decimal("0.01")


def _make_error(
    rule_code: str,
    severity: str,
    field_name: str | None,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "rule_code": rule_code,
        "severity": severity,
        "field_name": field_name,
        "message": message,
        "details": details or {},
    }


def _to_decimal(
    val: Any,
    errors: list[dict[str, Any]] | None = None,
    field_name: str | None = None,
) -> Decimal | None:
    if val is None:
        return None

    if isinstance(val, bool):
        if errors is not None:
            errors.append(
                _make_error(
                    "INVALID_NUMERIC",
                    "error",
                    field_name,
                    f"Field '{field_name}' has invalid boolean value instead of a number.",
                    {"value": val},
                )
            )
        return None

    if isinstance(val, float) and (math.isnan(val) or math.isinf(val)):
        if errors is not None:
            errors.append(
                _make_error(
                    "INVALID_NUMERIC",
                    "error",
                    field_name,
                    f"Field '{field_name}' is NaN or infinite.",
                    {"value": str(val)},
                )
            )
        return None

    try:
        raw_str = str(val).strip()
        if not raw_str:
            return None
        return Decimal(raw_str)
    except (InvalidOperation, ValueError):
        if errors is not None:
            errors.append(
                _make_error(
                    "INVALID_NUMERIC",
                    "error",
                    field_name,
                    f"Field '{field_name}' has unparseable numeric value '{val}'.",
                    {"value": str(val)},
                )
            )
        return None


def _is_valid_iso_date(date_str: str) -> bool:
    cleaned = date_str.strip()
    if len(cleaned) != 10:
        return False
    try:
        datetime.strptime(cleaned, "%Y-%m-%d")
        return True
    except ValueError:
        return False


def validate_invoice(
    db: Session,
    document_id: UUID,
    invoice: ExtractedInvoiceSchema,
) -> tuple[bool, list[dict[str, Any]]]:
    errors: list[dict[str, Any]] = []

    # Rule 1: MISSING_REQUIRED_FIELD
    required_fields: tuple[tuple[str, Any], ...] = (
        ("invoice_number", invoice.invoice_number),
        ("supplier_name", invoice.supplier_name),
        ("total", invoice.total),
        ("currency", invoice.currency),
    )
    for field_name, value in required_fields:
        is_missing = value is None or (isinstance(value, str) and not value.strip())
        if is_missing:
            errors.append(
                _make_error(
                    "MISSING_REQUIRED_FIELD",
                    "error",
                    field_name,
                    f"Required field '{field_name}' is missing or null.",
                )
            )

    # Rule 2: INVALID_NUMERIC (and invoice_date YYYY-MM-DD validation)
    subtotal_dec = _to_decimal(invoice.subtotal, errors=errors, field_name="subtotal")
    tax_dec = _to_decimal(invoice.tax, errors=errors, field_name="tax")
    total_dec = _to_decimal(invoice.total, errors=errors, field_name="total")

    for field_name, dec_val in (
        ("subtotal", subtotal_dec),
        ("tax", tax_dec),
        ("total", total_dec),
    ):
        if dec_val is not None and dec_val < Decimal("0"):
            errors.append(
                _make_error(
                    "INVALID_NUMERIC",
                    "error",
                    field_name,
                    f"Field '{field_name}' cannot be negative ({dec_val}).",
                    {"value": str(dec_val)},
                )
            )

    if invoice.invoice_date is not None and invoice.invoice_date.strip():
        if not _is_valid_iso_date(invoice.invoice_date):
            errors.append(
                _make_error(
                    "INVALID_NUMERIC",
                    "error",
                    "invoice_date",
                    f"Field 'invoice_date' must be in YYYY-MM-DD format, got '{invoice.invoice_date}'.",
                    {"value": invoice.invoice_date},
                )
            )

    parsed_items: list[tuple[int, Decimal | None, Decimal | None, Decimal | None]] = []
    for idx, item in enumerate(invoice.line_items):
        qty_dec = _to_decimal(
            item.quantity, errors=errors, field_name=f"line_items[{idx}].quantity"
        )
        price_dec = _to_decimal(
            item.unit_price, errors=errors, field_name=f"line_items[{idx}].unit_price"
        )
        line_total_dec = _to_decimal(
            item.line_total, errors=errors, field_name=f"line_items[{idx}].line_total"
        )

        for col_name, col_val in (
            ("quantity", qty_dec),
            ("unit_price", price_dec),
            ("line_total", line_total_dec),
        ):
            if col_val is not None and col_val < Decimal("0"):
                errors.append(
                    _make_error(
                        "INVALID_NUMERIC",
                        "error",
                        f"line_items[{idx}].{col_name}",
                        f"Line item {idx} field '{col_name}' cannot be negative ({col_val}).",
                        {"line_index": idx, "value": str(col_val)},
                    )
                )

        parsed_items.append((idx, qty_dec, price_dec, line_total_dec))

    # Rule 3: LINE_ITEM_MATH_MISMATCH
    valid_line_totals: list[Decimal] = []
    for idx, qty_dec, price_dec, line_total_dec in parsed_items:
        if qty_dec is not None and price_dec is not None and line_total_dec is not None:
            expected_line_total = qty_dec * price_dec
            if abs(expected_line_total - line_total_dec) > TOLERANCE:
                errors.append(
                    _make_error(
                        "LINE_ITEM_MATH_MISMATCH",
                        "error",
                        f"line_items[{idx}].line_total",
                        (
                            f"Line item {idx}: quantity ({qty_dec}) * unit_price ({price_dec}) "
                            f"= {expected_line_total:.2f}, differs from line_total ({line_total_dec})."
                        ),
                        {
                            "line_index": idx,
                            "quantity": str(qty_dec),
                            "unit_price": str(price_dec),
                            "expected_line_total": str(expected_line_total),
                            "actual_line_total": str(line_total_dec),
                        },
                    )
                )
        if line_total_dec is not None:
            valid_line_totals.append(line_total_dec)

    if valid_line_totals and subtotal_dec is not None:
        summed_lines = sum(valid_line_totals, Decimal("0"))
        if abs(summed_lines - subtotal_dec) > TOLERANCE:
            errors.append(
                _make_error(
                    "LINE_ITEM_MATH_MISMATCH",
                    "error",
                    "subtotal",
                    (
                        f"Sum of line item totals ({summed_lines}) differs from "
                        f"invoice subtotal ({subtotal_dec})."
                    ),
                    {
                        "line_items_sum": str(summed_lines),
                        "subtotal": str(subtotal_dec),
                        "difference": str(abs(summed_lines - subtotal_dec)),
                    },
                )
            )

    # Rule 4: TOTAL_MATH_MISMATCH
    if subtotal_dec is not None and total_dec is not None:
        if tax_dec is None:
            if abs(subtotal_dec - total_dec) > TOLERANCE:
                errors.append(
                    _make_error(
                        "TOTAL_MATH_MISMATCH",
                        "error",
                        "total",
                        (
                            f"Tax is missing while subtotal ({subtotal_dec}) does not "
                            f"equal total ({total_dec})."
                        ),
                        {
                            "subtotal": str(subtotal_dec),
                            "tax": None,
                            "total": str(total_dec),
                        },
                    )
                )
        else:
            expected_total = subtotal_dec + tax_dec
            if abs(expected_total - total_dec) > TOLERANCE:
                errors.append(
                    _make_error(
                        "TOTAL_MATH_MISMATCH",
                        "error",
                        "total",
                        (
                            f"subtotal ({subtotal_dec}) + tax ({tax_dec}) = {expected_total}, "
                            f"differs from total ({total_dec})."
                        ),
                        {
                            "subtotal": str(subtotal_dec),
                            "tax": str(tax_dec),
                            "expected_total": str(expected_total),
                            "actual_total": str(total_dec),
                        },
                    )
                )

    inv_num_norm = (
        invoice.invoice_number.strip().lower()
        if invoice.invoice_number and invoice.invoice_number.strip()
        else None
    )
    supplier_norm = (
        invoice.supplier_name.strip().lower()
        if invoice.supplier_name and invoice.supplier_name.strip()
        else None
    )

    # Rule 5: DUPLICATE_INVOICE
    if inv_num_norm and supplier_norm:
        duplicates = (
            db.query(ExtractedInvoice)
            .filter(
                ExtractedInvoice.document_id != document_id,
                func.lower(func.trim(ExtractedInvoice.invoice_number)) == inv_num_norm,
                func.lower(func.trim(ExtractedInvoice.supplier_name)) == supplier_norm,
            )
            .all()
        )
        if duplicates:
            matching_doc_ids = [str(dup.document_id) for dup in duplicates]
            errors.append(
                _make_error(
                    "DUPLICATE_INVOICE",
                    "warning",
                    "invoice_number",
                    (
                        f"Duplicate invoice '{invoice.invoice_number}' from supplier "
                        f"'{invoice.supplier_name}' found in {len(matching_doc_ids)} other document(s)."
                    ),
                    {
                        "invoice_number": invoice.invoice_number,
                        "supplier_name": invoice.supplier_name,
                        "matching_document_ids": matching_doc_ids,
                    },
                )
            )

    # Rule 6: CROSS_VERIFICATION_MISMATCH (PDF-to-PDF and PDF-to-Excel/CSV)
    if inv_num_norm:
        cross_matches = (
            db.query(ExtractedInvoice, Document)
            .join(Document, ExtractedInvoice.document_id == Document.id)
            .filter(
                ExtractedInvoice.document_id != document_id,
                func.lower(func.trim(ExtractedInvoice.invoice_number)) == inv_num_norm,
            )
            .all()
        )
        for other_inv, other_doc in cross_matches:
            other_total = _to_decimal(other_inv.total)
            other_subtotal = _to_decimal(other_inv.subtotal)

            if (
                total_dec is not None
                and other_total is not None
                and abs(other_total - total_dec) > TOLERANCE
            ):
                errors.append(
                    _make_error(
                        "CROSS_VERIFICATION_MISMATCH",
                        "error",
                        "total",
                        (
                            f"Cross-verification mismatch for invoice '{invoice.invoice_number}': "
                            f"total {total_dec} differs from {other_doc.file_type.upper()} "
                            f"document '{other_doc.original_filename}' ({other_total})."
                        ),
                        {
                            "document_id": str(document_id),
                            "other_document_id": str(other_doc.id),
                            "other_file_type": other_doc.file_type,
                            "other_filename": other_doc.original_filename,
                            "invoice_number": invoice.invoice_number,
                            "current_total": str(total_dec),
                            "other_total": str(other_total),
                        },
                    )
                )

            if (
                subtotal_dec is not None
                and other_subtotal is not None
                and abs(other_subtotal - subtotal_dec) > TOLERANCE
            ):
                errors.append(
                    _make_error(
                        "CROSS_VERIFICATION_MISMATCH",
                        "error",
                        "subtotal",
                        (
                            f"Cross-verification mismatch for invoice '{invoice.invoice_number}': "
                            f"subtotal {subtotal_dec} differs from {other_doc.file_type.upper()} "
                            f"document '{other_doc.original_filename}' ({other_subtotal})."
                        ),
                        {
                            "document_id": str(document_id),
                            "other_document_id": str(other_doc.id),
                            "other_file_type": other_doc.file_type,
                            "other_filename": other_doc.original_filename,
                            "invoice_number": invoice.invoice_number,
                            "current_subtotal": str(subtotal_dec),
                            "other_subtotal": str(other_subtotal),
                        },
                    )
                )

            if (
                supplier_norm
                and other_inv.supplier_name
                and other_inv.supplier_name.strip().lower() != supplier_norm
            ):
                errors.append(
                    _make_error(
                        "CROSS_VERIFICATION_MISMATCH",
                        "error",
                        "supplier_name",
                        (
                            f"Cross-verification mismatch for invoice '{invoice.invoice_number}': "
                            f"supplier '{invoice.supplier_name}' differs from "
                            f"{other_doc.file_type.upper()} document '{other_doc.original_filename}' "
                            f"('{other_inv.supplier_name}')."
                        ),
                        {
                            "document_id": str(document_id),
                            "other_document_id": str(other_doc.id),
                            "other_file_type": other_doc.file_type,
                            "other_filename": other_doc.original_filename,
                            "invoice_number": invoice.invoice_number,
                            "current_supplier": invoice.supplier_name,
                            "other_supplier": other_inv.supplier_name,
                        },
                    )
                )

    return len(errors) > 0, errors
