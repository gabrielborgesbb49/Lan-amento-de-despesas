from datetime import datetime
from pathlib import Path

import pandas as pd

from extractors.field_parser import EMPTY_FIELDS


def export_results(success_rows, error_rows, export_dir: Path):
    export_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"nfs_lote_{timestamp}.xlsx"
    filepath = export_dir / filename

    columns = list(EMPTY_FIELDS.keys())
    success_df = pd.DataFrame(success_rows)
    if success_df.empty:
        success_df = pd.DataFrame(columns=columns)
    else:
        success_df = success_df.reindex(columns=columns)

    errors_df = pd.DataFrame(error_rows)
    if errors_df.empty:
        errors_df = pd.DataFrame(columns=["nome_arquivo", "layout_identificado", "etapa", "mensagem_erro"])

    summary_df = pd.DataFrame(
        [
            {
                "total_pdfs": len(success_rows) + len(error_rows),
                "processados_sucesso": len(success_rows),
                "processados_erro": len(error_rows),
                "executado_em": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            }
        ]
    )

    with pd.ExcelWriter(filepath, engine="openpyxl") as writer:
        success_df.to_excel(writer, sheet_name="Notas processadas", index=False)
        errors_df.to_excel(writer, sheet_name="Erros", index=False)
        summary_df.to_excel(writer, sheet_name="Resumo", index=False)

    csv_filename = f"nfs_lote_{timestamp}.csv"
    csv_path = export_dir / csv_filename
    success_df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    return {
        "export_filename": filename,
        "export_path": str(filepath),
        "csv_filename": csv_filename,
        "csv_path": str(csv_path),
    }
