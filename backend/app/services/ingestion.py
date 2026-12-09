from __future__ import annotations

import gc
import math
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

import cv2
import pymupdf
import numpy as np
import pandas as pd
import pytesseract
from PIL import Image, ImageSequence, UnidentifiedImageError

from app.core.config import settings

# Guard against decompression bombs on malformed/malicious images
Image.MAX_IMAGE_PIXELS = 50_000_000

ExtractionMethod = Literal["digital_pdf", "ocr", "spreadsheet"]


class DocumentProcessingError(Exception):
    def __init__(self, error_code: str, message: str) -> None:
        self.error_code = error_code
        self.message = message
        super().__init__(f"[{error_code}] {message}")


@dataclass(slots=True)
class PageContent:
    page_number: int
    text: str
    method: ExtractionMethod


@dataclass
class IngestionResult:
    file_type: str
    page_count: int
    raw_text: str
    pages: list[PageContent] = field(default_factory=list)
    spreadsheet_rows: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _compute_skew_angle(gray_image: np.ndarray) -> float:
    _, thresh = cv2.threshold(
        gray_image, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU
    )
    coords = cv2.findNonZero(thresh)
    if coords is None or len(coords) < 20:
        return 0.0

    rect = cv2.minAreaRect(coords)
    (_, _), (width, height), angle = rect

    if width == 0 or height == 0:
        return 0.0

    # Normalize OpenCV minAreaRect angle to [-45, 45] relative to horizontal text lines.
    if width < height:
        angle = angle - 90.0
    if angle > 45.0:
        angle = angle - 90.0
    elif angle < -45.0:
        angle = angle + 90.0

    return float(angle)


def preprocess_image_for_ocr(pil_image: Image.Image) -> np.ndarray:
    rgb_image = pil_image.convert("RGB") if pil_image.mode != "RGB" else pil_image
    bgr = cv2.cvtColor(np.array(rgb_image), cv2.COLOR_RGB2BGR)

    height, width = bgr.shape[:2]
    if width < 1200 and width > 0:
        scale = 2.0 if width < 800 else 1.5
        bgr = cv2.resize(
            bgr,
            (int(width * scale), int(height * scale)),
            interpolation=cv2.INTER_CUBIC,
        )

    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    denoised = cv2.fastNlMeansDenoising(
        gray, None, h=10, templateWindowSize=7, searchWindowSize=21
    )

    angle = _compute_skew_angle(denoised)
    if 0.5 < abs(angle) < 15.0:
        h, w = denoised.shape[:2]
        center = (w / 2.0, h / 2.0)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        denoised = cv2.warpAffine(
            denoised,
            matrix,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=255,
        )

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(denoised)
    thresholded = cv2.adaptiveThreshold(
        enhanced,
        255,
        cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
        cv2.THRESH_BINARY,
        31,
        11,
    )
    return thresholded


def run_ocr_on_image(pil_image: Image.Image) -> str:
    try:
        processed_img = preprocess_image_for_ocr(pil_image)
        text = pytesseract.image_to_string(processed_img, config="--oem 3 --psm 6")
        return text.strip()
    except (pytesseract.TesseractError, RuntimeError, OSError) as exc:
        raise DocumentProcessingError("OCR_FAILED", f"OCR processing failed: {exc}") from exc


def process_image_file(file_path: Path) -> IngestionResult:
    pages: list[PageContent] = []
    warnings: list[str] = []
    text_blocks: list[str] = []

    try:
        with Image.open(file_path) as img:
            for idx, frame in enumerate(ImageSequence.Iterator(img), start=1):
                try:
                    frame_rgb = frame.convert("RGB")
                except (
                    UnidentifiedImageError,
                    Image.DecompressionBombError,
                    OSError,
                ) as exc:
                    raise DocumentProcessingError(
                        "CORRUPTED_FILE", f"Corrupted image frame {idx}: {exc}"
                    ) from exc

                try:
                    text = run_ocr_on_image(frame_rgb)
                finally:
                    del frame_rgb

                pages.append(PageContent(page_number=idx, text=text, method="ocr"))
                text_blocks.append(f"--- Page {idx} ---\n{text}")
    except DocumentProcessingError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise DocumentProcessingError(
            "CORRUPTED_FILE", f"Invalid or corrupted image file: {exc}"
        ) from exc

    if not pages:
        raise DocumentProcessingError("EMPTY_CONTENT", "Image contains 0 frames")

    raw_text = "\n\n".join(text_blocks).strip()
    if not any(p.text.strip() for p in pages):
        warnings.append("NO_TEXT_EXTRACTED")

    ext = file_path.suffix.lower().lstrip(".")
    normalized_type = "jpg" if ext == "jpeg" else ("tiff" if ext == "tif" else ext)

    return IngestionResult(
        file_type=normalized_type or "image",
        page_count=len(pages),
        raw_text=raw_text,
        pages=pages,
        spreadsheet_rows=[],
        warnings=warnings,
    )


def process_pdf_file(file_path: Path) -> IngestionResult:
    pages: list[PageContent] = []
    warnings: list[str] = []
    text_blocks: list[str] = []

    try:
        doc = pymupdf.open(file_path)
    except (pymupdf.FileDataError, RuntimeError, ValueError, OSError) as exc:
        raise DocumentProcessingError(
            "CORRUPTED_FILE", f"Invalid or corrupted PDF file: {exc}"
        ) from exc

    try:
        with doc:
            if doc.is_encrypted:
                raise DocumentProcessingError(
                    "ENCRYPTED_PDF", "Password-protected PDFs are not supported"
                )
            if doc.page_count == 0:
                raise DocumentProcessingError("EMPTY_CONTENT", "PDF contains 0 pages")
            if doc.page_count > settings.MAX_PDF_PAGES:
                raise DocumentProcessingError(
                    "PAGE_LIMIT_EXCEEDED",
                    f"PDF exceeds max {settings.MAX_PDF_PAGES} pages",
                )

            total_pages = doc.page_count
            for idx in range(total_pages):
                page = doc.load_page(idx)
                try:
                    digital_text = page.get_text("text").strip()
                    method: ExtractionMethod = "digital_pdf"
                    final_text = digital_text

                    if len(digital_text) < 40:
                        pix = page.get_pixmap(dpi=200, alpha=False)
                        try:
                            pil_img = Image.frombytes(
                                "RGB", [pix.width, pix.height], pix.samples
                            )
                        finally:
                            del pix

                        try:
                            ocr_text = run_ocr_on_image(pil_img)
                        finally:
                            del pil_img

                        final_text = ocr_text if ocr_text else digital_text
                        method = "ocr"

                    page_num = idx + 1
                    pages.append(
                        PageContent(page_number=page_num, text=final_text, method=method)
                    )
                    text_blocks.append(f"--- Page {page_num} ---\n{final_text}")
                finally:
                    del page

                if (idx + 1) % 100 == 0:
                    gc.collect()
    except DocumentProcessingError:
        raise
    except (pymupdf.FileDataError, RuntimeError, ValueError, OSError) as exc:
        raise DocumentProcessingError(
            "CORRUPTED_FILE", f"Failed while reading PDF content: {exc}"
        ) from exc

    if not any(p.text.strip() for p in pages):
        raise DocumentProcessingError(
            "EMPTY_CONTENT", "No text could be extracted from the PDF"
        )

    return IngestionResult(
        file_type="pdf",
        page_count=len(pages),
        raw_text="\n\n".join(text_blocks).strip(),
        pages=pages,
        spreadsheet_rows=[],
        warnings=warnings,
    )


def _normalize_cell_value(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass

    if isinstance(value, (pd.Timestamp, datetime, date)):
        return value.isoformat()
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        num = float(value)
        return None if (math.isnan(num) or math.isinf(num)) else num
    if isinstance(value, float):
        return None if (math.isnan(value) or math.isinf(value)) else value
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def _dataframe_to_records_and_text(
    df: pd.DataFrame, sheet_name: str
) -> tuple[list[dict[str, Any]], str]:
    cleaned = df.dropna(how="all").dropna(axis=1, how="all")
    if cleaned.empty:
        return [], ""

    cleaned = cleaned.copy()
    cleaned.columns = [str(col).strip() for col in cleaned.columns]

    records: list[dict[str, Any]] = []
    for raw_row in cleaned.to_dict(orient="records"):
        normalized_row = {
            str(k): _normalize_cell_value(v) for k, v in raw_row.items()
        }
        normalized_row["_sheet"] = sheet_name
        records.append(normalized_row)

    text_body = cleaned.fillna("").to_csv(index=False).strip()
    formatted_text = f"[Sheet: {sheet_name}]\n{text_body}"
    return records, formatted_text


def process_spreadsheet_file(file_path: Path, file_type: str) -> IngestionResult:
    ftype = file_type.lower().lstrip(".")
    pages: list[PageContent] = []
    warnings: list[str] = []
    spreadsheet_rows: list[dict[str, Any]] = []
    text_blocks: list[str] = []

    if ftype in ("xlsx", "xls"):
        engine = "openpyxl" if ftype == "xlsx" else "xlrd"
        try:
            with pd.ExcelFile(file_path, engine=engine) as excel_file:
                for sheet_idx, sheet_name in enumerate(excel_file.sheet_names, start=1):
                    df = pd.read_excel(excel_file, sheet_name=sheet_name)
                    records, sheet_text = _dataframe_to_records_and_text(
                        df, str(sheet_name)
                    )
                    if not records:
                        warnings.append(f"Empty sheet skipped: {sheet_name}")
                        continue

                    spreadsheet_rows.extend(records)
                    pages.append(
                        PageContent(
                            page_number=sheet_idx,
                            text=sheet_text,
                            method="spreadsheet",
                        )
                    )
                    text_blocks.append(f"--- Sheet: {sheet_name} ---\n{sheet_text}")
        except DocumentProcessingError:
            raise
        except (zipfile.BadZipFile, ValueError, OSError, Exception) as exc:
            raise DocumentProcessingError(
                "CORRUPTED_FILE", f"Invalid or corrupted {ftype.upper()} file: {exc}"
            ) from exc

        if not pages:
            raise DocumentProcessingError(
                "EMPTY_CONTENT", "Spreadsheet contains no non-empty sheets"
            )

        return IngestionResult(
            file_type=ftype,
            page_count=len(pages),
            raw_text="\n\n".join(text_blocks).strip(),
            pages=pages,
            spreadsheet_rows=spreadsheet_rows,
            warnings=warnings,
        )

    if ftype == "csv":
        df_csv: pd.DataFrame | None = None
        last_decode_error: Exception | None = None

        for encoding in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
            try:
                df_csv = pd.read_csv(
                    file_path, sep=None, engine="python", encoding=encoding
                )
                break
            except UnicodeDecodeError as exc:
                last_decode_error = exc
                continue
            except pd.errors.EmptyDataError as exc:
                raise DocumentProcessingError(
                    "EMPTY_CONTENT", "CSV file contains no data"
                ) from exc
            except (pd.errors.ParserError, ValueError, OSError) as exc:
                raise DocumentProcessingError(
                    "CORRUPTED_FILE", f"Invalid or corrupted CSV file: {exc}"
                ) from exc

        if df_csv is None:
            raise DocumentProcessingError(
                "CORRUPTED_FILE",
                f"Unable to decode CSV file: {last_decode_error}",
            )

        records, sheet_text = _dataframe_to_records_and_text(df_csv, "csv")
        if not records:
            raise DocumentProcessingError(
                "EMPTY_CONTENT", "CSV file contains no usable rows"
            )

        pages.append(PageContent(page_number=1, text=sheet_text, method="spreadsheet"))
        return IngestionResult(
            file_type="csv",
            page_count=1,
            raw_text=f"--- Sheet: csv ---\n{sheet_text}",
            pages=pages,
            spreadsheet_rows=records,
            warnings=warnings,
        )

    raise DocumentProcessingError(
        "UNSUPPORTED_FORMAT", f"Unsupported spreadsheet format: {file_type}"
    )


def ingest_document(file_path: Path, file_type: str) -> IngestionResult:
    if not file_path.exists() or not file_path.is_file():
        raise DocumentProcessingError(
            "CORRUPTED_FILE", f"Document file not found: {file_path}"
        )

    normalized = file_type.lower().lstrip(".")
    if normalized == "pdf":
        return process_pdf_file(file_path)
    if normalized in ("jpg", "jpeg", "png", "tiff", "tif"):
        return process_image_file(file_path)
    if normalized in ("xlsx", "xls", "csv"):
        return process_spreadsheet_file(file_path, normalized)

    raise DocumentProcessingError(
        "UNSUPPORTED_FORMAT", f"Unsupported document format: {file_type}"
    )
