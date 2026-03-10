import logging
from datetime import datetime
from pathlib import Path
import re

from extractors.ocr_reader import read_pdf_with_ocr
from extractors.pdf_reader import read_pdf_native
from extractors.text_cleaner import is_text_insufficient, normalize_whitespace
from layouts.detector import detect_layout
from services.excel_exporter import export_results
from services.normalizer import normalize_record


def _build_logger(log_dir: Path):
    log_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger(f"nfs_processor_{datetime.now().timestamp()}")
    logger.setLevel(logging.INFO)

    file_name = f"process_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    handler = logging.FileHandler(log_dir / file_name, encoding="utf-8")
    formatter = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    logger.propagate = False

    return logger, file_name


def process_batch(file_paths, export_dir: Path, log_dir: Path, progress_callback=None, log_callback=None):
    logger, log_filename = _build_logger(log_dir)

    success_rows = []
    error_rows = []
    total = len(file_paths)

    for idx, file_path in enumerate(file_paths, start=1):
        file_name = Path(file_path).name
        current_layout = ""
        logger.info("Start processing %s", file_name)
        _safe_log(log_callback, f"Processando {file_name} ({idx}/{total})")

        _safe_progress(
            progress_callback,
            {
                "processed": idx - 1,
                "total": total,
                "current_file": file_name,
                "percent": int(((idx - 1) / total) * 100),
            },
        )

        try:
            extraction = read_pdf_native(file_path)
            text = normalize_whitespace(extraction.text)
            source = extraction.source
            used_ocr = False

            if is_text_insufficient(text):
                logger.info("Native extraction insufficient for %s. Starting OCR fallback.", file_name)
                _safe_log(log_callback, f"Texto insuficiente em {file_name}. Aplicando OCR local.")
                ocr_text = normalize_whitespace(read_pdf_with_ocr(file_path))
                if ocr_text:
                    text = ocr_text
                    source = "ocr_tesseract"
                    used_ocr = True

            if is_text_insufficient(text):
                raise ValueError("Texto insuficiente mesmo apos OCR fallback")

            layout_cls = detect_layout(text)
            current_layout = layout_cls.name
            parsed = layout_cls.extract(text)

            filled_count = sum(
                1
                for key, value in parsed.items()
                if value and key not in {"nome_arquivo_pdf", "layout_identificado", "origem_texto"}
            )
            if current_layout == "generico" and filled_count < 6:
                safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(file_name).stem)[:80]
                debug_file = log_dir / f"layout_debug_{safe_stem}.txt"
                debug_file.write_text(text, encoding="utf-8")
                logger.info("Layout debug saved: %s", debug_file.name)
                _safe_log(log_callback, f"Debug salvo para novo layout: {debug_file.name}")

            parsed["nome_arquivo_pdf"] = file_name
            parsed["layout_identificado"] = current_layout
            parsed["origem_texto"] = source
            if used_ocr:
                parsed["origem_texto"] = f"{source} (fallback)"

            normalized = normalize_record(parsed)
            success_rows.append(normalized)
            logger.info("Success: %s with layout=%s source=%s", file_name, current_layout, source)
            _safe_log(log_callback, f"Concluido: {file_name} | Layout: {current_layout} | Fonte: {source}")

            _safe_progress(
                progress_callback,
                {
                    "processed": idx,
                    "total": total,
                    "success": len(success_rows),
                    "errors": len(error_rows),
                    "current_file": file_name,
                    "percent": int((idx / total) * 100),
                },
            )

        except Exception as exc:  # noqa: BLE001
            logger.exception("Error processing %s", file_name)
            error_rows.append(
                {
                    "nome_arquivo": file_name,
                    "layout_identificado": current_layout or "nao identificado",
                    "etapa": _guess_stage(str(exc)),
                    "mensagem_erro": str(exc),
                }
            )
            _safe_log(log_callback, f"Erro em {file_name}: {exc}")
            _safe_progress(
                progress_callback,
                {
                    "processed": idx,
                    "total": total,
                    "success": len(success_rows),
                    "errors": len(error_rows),
                    "current_file": file_name,
                    "percent": int((idx / total) * 100),
                },
            )

    export_info = export_results(success_rows, error_rows, export_dir)
    _safe_log(log_callback, f"Planilha gerada: {export_info['export_filename']}")

    return {
        "success_rows": success_rows,
        "error_rows": error_rows,
        "summary": {
            "total": total,
            "success": len(success_rows),
            "errors": len(error_rows),
            "executed_at": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
        },
        "log_filename": log_filename,
        **export_info,
    }


def _safe_progress(callback, payload):
    if callback:
        callback(payload)


def _safe_log(callback, message):
    if callback:
        callback(message)


def _guess_stage(message: str) -> str:
    lowered = message.lower()
    if "ocr" in lowered:
        return "leitura_pdf"
    if "layout" in lowered:
        return "deteccao_layout"
    if "excel" in lowered or "openpyxl" in lowered:
        return "exportacao"
    if "texto insuficiente" in lowered:
        return "leitura_pdf"
    return "extracao_campos"
