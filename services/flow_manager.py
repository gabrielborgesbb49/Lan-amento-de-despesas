from pathlib import Path


class FlowManager:
    def __init__(self, flow_order: list[str], flow_labels: dict[str, str]):
        self.flow_order = flow_order
        self.flow_labels = flow_labels

    def lote_number_map(self, exports: list[Path]) -> dict[str, int]:
        ordered = sorted(exports, key=lambda p: p.stat().st_mtime)
        return {item.name: idx for idx, item in enumerate(ordered, start=1)}

    def pending_flows(self, entry: dict) -> list[str]:
        # Pendencia sequencial por cadeia:
        # so libera o proximo fluxo quando o anterior estiver concluido.
        if not entry.get("despesas_done"):
            return ["despesas"]
        if not entry.get("fiscal_done"):
            return ["fiscal"]
        if not entry.get("contabil_done"):
            return ["contabil"]
        return []

    def status_text(self, entry: dict) -> str:
        if entry.get("pronto_lancamento"):
            return "Pronto para lançamento"
        if entry.get("finalizado"):
            return "Lote finalizado"

        pending = self.pending_flows(entry)
        if pending:
            labels = ", ".join(self.flow_labels.get(flow, flow) for flow in pending)
            return f"Pendente no fluxo: {labels}"

        return "Aguardando finalização"

    def next_flow(self, flow: str):
        if flow not in self.flow_order:
            return None
        idx = self.flow_order.index(flow)
        if idx + 1 < len(self.flow_order):
            return self.flow_order[idx + 1]
        return None

    def build_lote_label(self, export_file: Path, lote_numbers: dict[str, int]) -> str:
        lote_numero = lote_numbers.get(export_file.name)
        if not lote_numero:
            return "Lote"
        return f"Lote {lote_numero}"

