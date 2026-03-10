import base64
import json
import os
import re
import sys
import tempfile
import threading
import uuid
from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

# Evita dependencia de extensao compilada opcional do charset_normalizer em builds PyInstaller.
os.environ.setdefault("CHARSET_NORMALIZER_USE_MYPYC", "0")

import pandas as pd
from flask import Flask, jsonify, redirect, render_template, request, send_file, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.utils import secure_filename

from services.flow_manager import FlowManager
from services.processor import process_batch
if getattr(sys, "frozen", False):
    EXEC_DIR = Path(sys.executable).resolve().parent
    RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", EXEC_DIR))
    candidates = []
    local_appdata = os.getenv("LOCALAPPDATA")
    if local_appdata:
        candidates.append(Path(local_appdata) / "LeitorNFS")
    candidates.append(Path.home() / "LeitorNFS")
    candidates.append(Path(tempfile.gettempdir()) / "LeitorNFS")

    DATA_DIR = EXEC_DIR
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            DATA_DIR = candidate
            break
        except Exception:  # noqa: BLE001
            continue
else:
    EXEC_DIR = Path(__file__).parent.resolve()
    RESOURCE_DIR = EXEC_DIR
    DATA_DIR = EXEC_DIR

UPLOAD_DIR = DATA_DIR / "uploads"
EXPORT_DIR = DATA_DIR / "exports"
READY_DIR = DATA_DIR / "prontos pra lancar"
LOG_DIR = DATA_DIR / "logs"
USERS_FILE = DATA_DIR / "users.json"
LOTES_STATUS_FILE = EXPORT_DIR / "lotes_status.json"
TEMPLATES_DIR = RESOURCE_DIR / "templates"
STATIC_DIR = RESOURCE_DIR / "static"

for folder in (UPLOAD_DIR, EXPORT_DIR, READY_DIR, LOG_DIR):
    folder.mkdir(parents=True, exist_ok=True)

FLOW_ORDER = ["despesas", "fiscal", "contabil"]
FLOW_LABELS = {
    "despesas": "Despesas",
    "fiscal": "Fiscal",
    "contabil": "Contábil",
}
FLOW_MANAGER = FlowManager(FLOW_ORDER, FLOW_LABELS)
ALLOWED_TIPO_PAGAMENTO = {"Boleto", "Deposito em C/C", "Adiantamento", "Carteira", "PIX"}
ALLOWED_FEDERAIS = {"IR", "PCC", "INSS", "INSS Patronal"}

DEFAULT_USERS = {
    "admin": {
        "username": "Admin",
        "password": "Admin",
        "is_admin": True,
        "flows": FLOW_ORDER,
    }
}

app = Flask(__name__, template_folder=str(TEMPLATES_DIR), static_folder=str(STATIC_DIR))
app.secret_key = "leitor-nfs-local-secret"
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024 * 1024  # 512MB

jobs = {}
jobs_lock = threading.Lock()
users_lock = threading.Lock()


def _load_json_file(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save_json_file(path: Path, payload: dict):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_users(raw: dict) -> dict:
    if not raw:
        return dict(DEFAULT_USERS)

    users = {}
    if isinstance(raw, dict) and "users" in raw and isinstance(raw["users"], list):
        for item in raw["users"]:
            if not isinstance(item, dict):
                continue
            username = str(item.get("username", "")).strip()
            password = str(item.get("password", "")).strip()
            flows = item.get("flows") or []
            is_admin = bool(item.get("is_admin", False))
            if not username or not password:
                continue
            if not isinstance(flows, list):
                flows = []
            flows = [flow for flow in flows if flow in FLOW_ORDER]
            if not flows:
                flows = ["despesas"]
            users[username.lower()] = {
                "username": username,
                "password": password,
                "is_admin": is_admin,
                "flows": flows,
            }

    if not users:
        users = dict(DEFAULT_USERS)

    if "admin" not in users:
        users["admin"] = dict(DEFAULT_USERS["admin"])

    return users


def _users_to_payload(users: dict) -> dict:
    out = []
    for _, user in sorted(users.items(), key=lambda x: x[1]["username"].lower()):
        out.append(
            {
                "username": user["username"],
                "password": user["password"],
                "is_admin": bool(user.get("is_admin", False)),
                "flows": user.get("flows") or [],
            }
        )
    return {"users": out}


def _load_users() -> dict:
    raw = _load_json_file(USERS_FILE)
    users = _normalize_users(raw)
    _save_json_file(USERS_FILE, _users_to_payload(users))
    return users


def _save_users(users: dict):
    _save_json_file(USERS_FILE, _users_to_payload(users))


USERS = _load_users()


def _password_matches(user: dict, password: str) -> bool:
    stored = str(user.get("password", ""))
    informed = str(password or "")
    if stored == informed:
        return True
    return stored.lower() == "admin" and informed.lower() == "admin"


def _is_api_request() -> bool:
    return request.path.startswith("/api/")


def _session_user():
    key = session.get("user_key")
    if not key:
        return None
    with users_lock:
        user = USERS.get(key)
        if not user:
            return None
        return {
            "key": key,
            "username": user["username"],
            "is_admin": bool(user.get("is_admin", False)),
            "flows": user.get("flows") or [],
        }


def _allowed_flows_for_user() -> list:
    info = _session_user()
    if not info:
        return []
    return info["flows"]


def _can_access_flow(flow: str) -> bool:
    return flow in _allowed_flows_for_user()


def login_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if not _session_user():
            if _is_api_request():
                return jsonify({"error": "Nao autenticado."}), 401
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapped


def admin_required(view_func):
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = _session_user()
        if not user:
            if _is_api_request():
                return jsonify({"error": "Nao autenticado."}), 401
            return redirect(url_for("login"))
        if not user["is_admin"]:
            return jsonify({"error": "Apenas Admin."}), 403
        return view_func(*args, **kwargs)

    return wrapped


def _job_update(job_id, payload):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job.update(payload)


def _append_job_log(job_id, message):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        timestamp = datetime.now().strftime("%H:%M:%S")
        job.setdefault("logs", []).append(f"[{timestamp}] {message}")


def _latest_export_file():
    files = sorted(EXPORT_DIR.glob("nfs_lote_*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    return files[0] if files else None


def _resolve_export_file(export_name: str | None):
    if export_name:
        candidate = EXPORT_DIR / secure_filename(export_name)
        if candidate.exists() and candidate.suffix.lower() == ".xlsx":
            return candidate
    return _latest_export_file()


def _validation_file_for(export_file: Path):
    return EXPORT_DIR / f"validacao_{export_file.stem}.json"


def _load_validation(export_file: Path):
    return _load_json_file(_validation_file_for(export_file))


def _save_validation(export_file: Path, payload: dict):
    _save_json_file(_validation_file_for(export_file), payload)


def _load_lotes_status() -> dict:
    return _load_json_file(LOTES_STATUS_FILE)


def _save_lotes_status(payload: dict):
    _save_json_file(LOTES_STATUS_FILE, payload)


def _ensure_lote_entry(status_data: dict, export_file: Path):
    key = export_file.name
    if key not in status_data:
        status_data[key] = {
            "export_filename": key,
            "despesas_done": False,
            "fiscal_done": False,
            "contabil_done": False,
            "finalizado": False,
            "pronto_lancamento": False,
            "ready_launch_filename": "",
            "created_at": datetime.fromtimestamp(export_file.stat().st_mtime).isoformat(),
            "updated_at": datetime.now().isoformat(),
        }
    else:
        entry = status_data[key]
        entry.setdefault("ready_launch_filename", "")


def _sync_lotes_with_exports() -> dict:
    status_data = _load_lotes_status()
    exports = sorted(EXPORT_DIR.glob("nfs_lote_*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    for export_file in exports:
        _ensure_lote_entry(status_data, export_file)
    _save_lotes_status(status_data)
    return status_data


def _lote_number_map(exports: list[Path]) -> dict[str, int]:
    return FLOW_MANAGER.lote_number_map(exports)


def _remove_file_if_exists(path: Path) -> bool:
    if not path.exists():
        return False
    try:
        path.unlink()
        return True
    except Exception:  # noqa: BLE001
        return False


def _delete_lote_history(export_filename: str, status_data: dict | None = None) -> tuple[bool, int]:
    safe_name = secure_filename(export_filename or "")
    if not safe_name:
        return False, 0

    export_path = (EXPORT_DIR / safe_name).resolve()
    try:
        export_path.relative_to(EXPORT_DIR.resolve())
    except ValueError:
        return False, 0

    if export_path.suffix.lower() != ".xlsx" or not export_path.exists():
        return False, 0

    local_status = status_data if status_data is not None else _load_lotes_status()
    entry = local_status.pop(export_path.name, {})

    removed_count = 0
    stem = export_path.stem
    targets = [
        export_path,
        EXPORT_DIR / f"{stem}.csv",
        EXPORT_DIR / f"validacao_{stem}.json",
    ]

    ready_filename = str(entry.get("ready_launch_filename", "")).strip()
    if ready_filename:
        targets.append(READY_DIR / secure_filename(ready_filename))
    else:
        targets.append(READY_DIR / f"pronto_lancamento_{stem}.xlsx")

    for target in targets:
        if _remove_file_if_exists(target):
            removed_count += 1

    if status_data is None:
        _save_lotes_status(local_status)

    return True, removed_count


def _clear_lotes_history() -> dict:
    status_data = _load_lotes_status()
    exports = sorted(EXPORT_DIR.glob("nfs_lote_*.xlsx"), key=lambda p: p.stat().st_mtime)
    removed_lotes = 0
    removed_files = 0

    for export_file in exports:
        deleted, count = _delete_lote_history(export_file.name, status_data=status_data)
        if deleted:
            removed_lotes += 1
            removed_files += count

    orphan_patterns = [
        EXPORT_DIR.glob("nfs_lote_*.csv"),
        EXPORT_DIR.glob("validacao_nfs_lote_*.json"),
        READY_DIR.glob("pronto_lancamento_nfs_lote_*.xlsx"),
    ]
    for pattern in orphan_patterns:
        for file_path in pattern:
            if _remove_file_if_exists(file_path):
                removed_files += 1

    _save_lotes_status(status_data)
    return {"removed_lotes": removed_lotes, "removed_files": removed_files}


def _pending_flows(entry: dict) -> list:
    return FLOW_MANAGER.pending_flows(entry)


def _status_text_for_lote(entry: dict) -> str:
    return FLOW_MANAGER.status_text(entry)


def _next_flow(flow: str):
    return FLOW_MANAGER.next_flow(flow)


def _parse_decimal(value) -> Decimal:
    text = str(value or "").strip()
    if not text or text.lower() == "nan":
        return Decimal("0")
    text = text.replace("R$", "").replace("%", "").strip()
    if "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation:
        return Decimal("0")


def _format_br(value) -> str:
    dec = _parse_decimal(value)
    raw = f"{dec:.2f}"
    inteiro, frac = raw.split(".")
    inteiro_fmt = f"{int(inteiro):,}".replace(",", ".")
    return f"{inteiro_fmt},{frac}"


def _collect_tax_items(row: dict):
    items = []
    mapping = [
        ("ISS", "valor_iss"),
        ("IR", "valor_ir"),
        ("CSLL", "valor_csll"),
        ("COFINS", "valor_cofins"),
        ("PIS", "valor_pis"),
    ]
    for label, key in mapping:
        raw = row.get(key)
        if _parse_decimal(raw) > 0:
            items.append({"tipo": label, "valor": _format_br(raw)})
    return items


def _default_federais(row: dict):
    items = []
    if _parse_decimal(row.get("valor_ir")) > 0:
        items.append("IR")

    pcc_base = _parse_decimal(row.get("valor_pis")) + _parse_decimal(row.get("valor_cofins")) + _parse_decimal(row.get("valor_csll"))
    if pcc_base > 0:
        items.append("PCC")

    if _parse_decimal(row.get("valor_inss")) > 0:
        items.append("INSS")
    if _parse_decimal(row.get("valor_cpp")) > 0:
        items.append("INSS Patronal")

    return items


def _find_pdf_by_name(filename: str):
    if not filename:
        return None
    matches = list(UPLOAD_DIR.rglob(filename))
    return matches[0] if matches else None


def _encode_pdf_token(path: Path):
    return base64.urlsafe_b64encode(str(path).encode("utf-8")).decode("ascii")


def _decode_pdf_token(token: str):
    try:
        decoded = base64.urlsafe_b64decode(token.encode("ascii")).decode("utf-8")
    except Exception:  # noqa: BLE001
        return None

    path = Path(decoded).resolve()
    try:
        path.relative_to(UPLOAD_DIR.resolve())
    except ValueError:
        return None

    if not path.exists() or path.suffix.lower() != ".pdf":
        return None
    return path


def _row_id(row: dict, idx: int):
    file_name = str(row.get("nome_arquivo_pdf", "")).strip()
    num = str(row.get("numero_nota", "")).strip()
    return f"{idx}::{file_name}::{num}"


def _format_datetime_br(dt: datetime) -> str:
    return dt.strftime("%d/%m/%Y %H:%M")


def _clean_party_name(raw_value: str) -> str:
    text = re.sub(r"\s+", " ", str(raw_value or "")).strip()
    if not text:
        return ""

    lower = text.lower()
    markers = [
        " endereço",
        " endereco",
        " cep",
        " município",
        " municipio",
        " inscrição",
        " inscricao",
        " cnpj",
        " cpf",
        " e-mail",
        " email",
    ]
    cut_at = len(text)
    for marker in markers:
        found = lower.find(marker)
        if found != -1 and found < cut_at:
            cut_at = found

    cleaned = text[:cut_at].strip(" -:;,.")
    return cleaned or text


def _extract_municipio_from_text(raw_value: str) -> str:
    text = str(raw_value or "")
    match = re.search(r"munic[ií]pio\s*[:\-]?\s*([A-Za-zÀ-ÿ\s\-]+)", text, re.IGNORECASE)
    if not match:
        return ""
    city = re.sub(r"\s+", " ", match.group(1) or "").strip(" -:;,.")
    city = re.split(r"\b(?:uf|e-mail|email|cep|cpf|cnpj)\b", city, maxsplit=1, flags=re.IGNORECASE)[0]
    return city.strip(" -:;,.")


def _clean_city(raw_value: str, fallback_text: str = "") -> str:
    city = re.sub(r"\s+", " ", str(raw_value or "")).strip()
    if city:
        city = re.sub(r"^(munic[ií]pio)\s*[:\-]?\s*", "", city, flags=re.IGNORECASE)
        city = re.split(r"\b(?:uf|e-mail|email|cep|cpf|cnpj)\b", city, maxsplit=1, flags=re.IGNORECASE)[0]
        city = city.strip(" -:;,.")
        if city:
            return city
    return _extract_municipio_from_text(fallback_text)


def _build_lote_label(export_file: Path, lote_numbers: dict[str, int]) -> str:
    return FLOW_MANAGER.build_lote_label(export_file, lote_numbers)


def _resolve_downloadable_path(kind: str, filename: str) -> Path | None:
    safe_name = secure_filename(filename or "")
    if not safe_name:
        return None

    base_dir = EXPORT_DIR if kind == "export" else READY_DIR if kind == "pronto" else None
    if base_dir is None:
        return None

    candidate = (base_dir / safe_name).resolve()
    try:
        candidate.relative_to(base_dir.resolve())
    except ValueError:
        return None
    if not candidate.exists():
        return None
    return candidate


def _generate_ready_launch_file(export_file: Path, lote_label: str) -> Path:
    lote_pronto_label = f"{lote_label} - Pronto pra lançar"
    df = pd.read_excel(export_file, sheet_name="Notas processadas").fillna("")
    validations = _load_validation(export_file)

    iss_retem_values = []
    federais_retem_values = []
    retem_ir_values = []
    retem_pcc_values = []
    retem_inss_values = []
    retem_inss_patronal_values = []
    vencimento_values = []
    observacoes_values = []
    tipo_pagamento_values = []

    def _sim_nao(condition: bool) -> str:
        return "Sim" if condition else "Nao"

    records = df.to_dict(orient="records")
    for idx, row in enumerate(records, start=1):
        rid = _row_id(row, idx)
        saved = validations.get(rid, {})
        defaults_federais = _default_federais(row)

        ret_iss = str(saved.get("retencao_iss") or str(row.get("iss_retido", "")).strip() or "Nao").strip()
        if ret_iss not in {"Sim", "Nao"}:
            ret_iss = "Nao"

        ret_federais = str(saved.get("retencao_federais") or ("Sim" if defaults_federais else "Nao")).strip()
        if ret_federais not in {"Sim", "Nao"}:
            ret_federais = "Nao"

        federais_itens = saved.get("federais_itens") or defaults_federais
        federais_itens = [item for item in federais_itens if item in ALLOWED_FEDERAIS]
        if ret_federais == "Nao":
            federais_itens = []

        iss_retem_values.append(ret_iss)
        federais_retem_values.append(ret_federais)
        retem_ir_values.append(_sim_nao("IR" in federais_itens))
        retem_pcc_values.append(_sim_nao("PCC" in federais_itens))
        retem_inss_values.append(_sim_nao("INSS" in federais_itens))
        retem_inss_patronal_values.append(_sim_nao("INSS Patronal" in federais_itens))
        vencimento_values.append(str(saved.get("vencimento", "")).strip())
        observacoes_values.append(str(saved.get("ocorrencia_lancar", "")).strip())
        tipo_pagamento_values.append(str(saved.get("tipo_pagamento", "")).strip())

    pronto_filename = f"pronto_lancamento_{export_file.stem}.xlsx"
    pronto_path = READY_DIR / pronto_filename

    ready_df = df.copy()
    ready_df["Lote"] = lote_pronto_label
    ready_df["ISS retem?"] = iss_retem_values
    ready_df["Impostos Federais retem?"] = federais_retem_values
    ready_df["Retem IR?"] = retem_ir_values
    ready_df["Retem PCC?"] = retem_pcc_values
    ready_df["Retem INSS?"] = retem_inss_values
    ready_df["Retem INSS Patronal?"] = retem_inss_patronal_values
    ready_df["Vencimento"] = vencimento_values
    ready_df["Observacoes"] = observacoes_values
    ready_df["Tipo de pagamento"] = tipo_pagamento_values

    resumo_df = pd.DataFrame(
        [
            {
                "lote": lote_pronto_label,
                "arquivo_origem": export_file.name,
                "total_notas": len(records),
                "gerado_em": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            }
        ]
    )

    with pd.ExcelWriter(pronto_path, engine="openpyxl") as writer:
        ready_df.to_excel(writer, sheet_name="Prontos para lancar", index=False)
        resumo_df.to_excel(writer, sheet_name="Resumo", index=False)

    return pronto_path


def _run_job(job_id, saved_files):
    try:
        _job_update(job_id, {"status": "running"})
        result = process_batch(
            file_paths=saved_files,
            export_dir=EXPORT_DIR,
            log_dir=LOG_DIR,
            progress_callback=lambda p: _job_update(job_id, p),
            log_callback=lambda m: _append_job_log(job_id, m),
        )
        _sync_lotes_with_exports()
        _job_update(
            job_id,
            {
                "status": "done",
                "finished_at": datetime.now().isoformat(),
                "result": result,
                "download_token": result.get("export_filename"),
            },
        )
    except Exception as exc:  # noqa: BLE001
        _append_job_log(job_id, f"Falha inesperada: {exc}")
        _job_update(job_id, {"status": "failed", "error": str(exc)})


@app.route("/login", methods=["GET", "POST"])
def login():
    if _session_user():
        return redirect(url_for("index"))

    error = ""
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = (request.form.get("password") or "").strip()
        key = username.lower()
        with users_lock:
            user = USERS.get(key)
        if user and _password_matches(user, password):
            session["user_key"] = key
            return redirect(url_for("index"))
        error = "Usuario ou senha invalidos."

    return render_template("login.html", error=error)


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
@login_required
def index():
    user = _session_user()
    return render_template(
        "index.html",
        current_user=user["username"],
        current_role="admin" if user["is_admin"] else "usuario",
        is_admin=user["is_admin"],
    )


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "service": "leitor-nfs"})


@app.get("/terminal")
@login_required
def terminal_view():
    user = _session_user()
    allowed_flows = user["flows"]
    flow = request.args.get("flow", allowed_flows[0] if allowed_flows else "despesas")

    if flow not in FLOW_ORDER:
        flow = allowed_flows[0] if allowed_flows else "despesas"
    if flow not in allowed_flows:
        flow = allowed_flows[0] if allowed_flows else "despesas"

    export_name = request.args.get("export", "")

    return render_template(
        "terminal.html",
        current_user=user["username"],
        current_role="admin" if user["is_admin"] else "usuario",
        allowed_flows=allowed_flows,
        active_flow=flow,
        active_export=export_name,
        is_admin=user["is_admin"],
    )


@app.errorhandler(RequestEntityTooLarge)
def handle_file_too_large(_exc):
    return jsonify({"error": "Upload excedeu 512MB por lote. Envie menos arquivos por vez."}), 413


@app.post("/api/process")
@login_required
def start_process():
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "Nenhum arquivo enviado."}), 400

    job_id = str(uuid.uuid4())
    target_dir = UPLOAD_DIR / job_id
    target_dir.mkdir(parents=True, exist_ok=True)

    saved_files = []
    for file_storage in files:
        if not file_storage or not file_storage.filename:
            continue
        filename = secure_filename(file_storage.filename)
        if not filename.lower().endswith(".pdf"):
            continue
        destination = target_dir / filename
        if destination.exists():
            destination = target_dir / f"{destination.stem}_{uuid.uuid4().hex[:8]}{destination.suffix}"
        file_storage.save(destination)
        saved_files.append(str(destination))

    if not saved_files:
        return jsonify({"error": "Nenhum PDF valido enviado."}), 400

    with jobs_lock:
        jobs[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "created_at": datetime.now().isoformat(),
            "total": len(saved_files),
            "processed": 0,
            "success": 0,
            "errors": 0,
            "current_file": "",
            "logs": [f"[{datetime.now().strftime('%H:%M:%S')}] Job criado."],
            "result": {},
        }

    worker = threading.Thread(target=_run_job, args=(job_id, saved_files), daemon=True)
    worker.start()

    return jsonify({"job_id": job_id})


@app.get("/api/status/<job_id>")
@login_required
def job_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "Job nao encontrado."}), 404
        return jsonify(job)


@app.get("/api/download/<job_id>")
@login_required
def download_export(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return jsonify({"error": "Job nao encontrado."}), 404
        token = job.get("download_token")

    if not token:
        return jsonify({"error": "Arquivo ainda nao disponivel."}), 400

    file_path = EXPORT_DIR / token
    if not file_path.exists():
        return jsonify({"error": "Arquivo de exportacao nao encontrado."}), 404

    return send_file(file_path, as_attachment=True)


@app.get("/api/lote/download/<kind>/<filename>")
@login_required
def download_lote_file(kind, filename):
    if kind == "pronto":
        safe_name = secure_filename(filename or "")
        export_name = safe_name
        if safe_name.startswith("pronto_lancamento_"):
            export_name = safe_name[len("pronto_lancamento_") :]

        export_file = _resolve_export_file(export_name)
        if export_file:
            status_data = _sync_lotes_with_exports()
            _ensure_lote_entry(status_data, export_file)
            lote_numbers = _lote_number_map(list(EXPORT_DIR.glob("nfs_lote_*.xlsx")))
            lote_label = _build_lote_label(export_file, lote_numbers)
            try:
                ready_file = _generate_ready_launch_file(export_file, lote_label)
                status_data[export_file.name]["ready_launch_filename"] = ready_file.name
                status_data[export_file.name]["updated_at"] = datetime.now().isoformat()
                _save_lotes_status(status_data)
                return send_file(ready_file, as_attachment=True)
            except Exception:  # noqa: BLE001
                pass

    file_path = _resolve_downloadable_path(kind, filename)
    if not file_path:
        return jsonify({"error": "Arquivo não encontrado para download."}), 404
    return send_file(file_path, as_attachment=True)


@app.get("/api/session")
@login_required
def session_info():
    user = _session_user()
    return jsonify(
        {
            "username": user["username"],
            "is_admin": user["is_admin"],
            "allowed_flows": user["flows"],
        }
    )


@app.get("/api/users")
@admin_required
def list_users():
    out = []
    with users_lock:
        for _, user in sorted(USERS.items(), key=lambda x: x[1]["username"].lower()):
            out.append(
                {
                    "username": user["username"],
                    "is_admin": bool(user.get("is_admin", False)),
                    "flows": user.get("flows") or [],
                }
            )
    return jsonify({"users": out})


@app.post("/api/users")
@admin_required
def create_user():
    payload = request.get_json(silent=True) or {}
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", "")).strip()
    flows = payload.get("flows") or []

    if not username or not password:
        return jsonify({"error": "Usuario e senha sao obrigatorios."}), 400
    if not isinstance(flows, list):
        return jsonify({"error": "flows deve ser lista."}), 400

    flows = [flow for flow in flows if flow in FLOW_ORDER]
    if not flows:
        return jsonify({"error": "Selecione ao menos uma permissao de fluxo."}), 400

    key = username.lower()
    with users_lock:
        if key in USERS:
            return jsonify({"error": "Usuario ja existe."}), 400

        USERS[key] = {
            "username": username,
            "password": password,
            "is_admin": False,
            "flows": flows,
        }
        _save_users(USERS)

    return jsonify({"ok": True})


@app.put("/api/users/<username>")
@admin_required
def update_user(username):
    payload = request.get_json(silent=True) or {}
    key = str(username or "").strip().lower()
    if not key:
        return jsonify({"error": "Usuario invalido."}), 400

    raw_flows = payload.get("flows")
    new_password = payload.get("password")

    with users_lock:
        user = USERS.get(key)
        if not user:
            return jsonify({"error": "Usuario nao encontrado."}), 404

        if raw_flows is not None:
            if not isinstance(raw_flows, list):
                return jsonify({"error": "flows deve ser lista."}), 400
            flows = [flow for flow in raw_flows if flow in FLOW_ORDER]
            if user.get("is_admin"):
                user["flows"] = list(FLOW_ORDER)
            else:
                if not flows:
                    return jsonify({"error": "Selecione ao menos uma permissao de fluxo."}), 400
                user["flows"] = flows

        if new_password is not None:
            password = str(new_password).strip()
            if not password:
                return jsonify({"error": "Senha nao pode ficar vazia."}), 400
            user["password"] = password

        _save_users(USERS)

    return jsonify({"ok": True})


@app.delete("/api/users/<username>")
@admin_required
def delete_user(username):
    key = str(username or "").strip().lower()
    if not key:
        return jsonify({"error": "Usuario invalido."}), 400

    current = _session_user()
    if current and current["key"] == key:
        return jsonify({"error": "Nao e permitido excluir o proprio usuario logado."}), 400

    with users_lock:
        user = USERS.get(key)
        if not user:
            return jsonify({"error": "Usuario nao encontrado."}), 404

        if user.get("is_admin"):
            admin_count = sum(1 for u in USERS.values() if u.get("is_admin"))
            if admin_count <= 1:
                return jsonify({"error": "Nao e permitido excluir o unico Admin do sistema."}), 400

        USERS.pop(key, None)
        _save_users(USERS)

    return jsonify({"ok": True})


@app.post("/api/change-password")
@login_required
def change_password():
    payload = request.get_json(silent=True) or {}
    current_password = str(payload.get("current_password", "")).strip()
    new_password = str(payload.get("new_password", "")).strip()

    if not current_password or not new_password:
        return jsonify({"error": "Senha atual e nova senha sao obrigatorias."}), 400

    user_info = _session_user()
    if not user_info:
        return jsonify({"error": "Nao autenticado."}), 401

    with users_lock:
        user = USERS.get(user_info["key"])
        if not user:
            return jsonify({"error": "Usuario nao encontrado."}), 404
        if not _password_matches(user, current_password):
            return jsonify({"error": "Senha atual incorreta."}), 400

        user["password"] = new_password
        _save_users(USERS)

    return jsonify({"ok": True, "message": "Senha alterada com sucesso."})

@app.get("/api/lotes")
@login_required
def list_lotes():
    user = _session_user()
    status_data = _sync_lotes_with_exports()
    lotes = []

    exports = sorted(EXPORT_DIR.glob("nfs_lote_*.xlsx"), key=lambda p: p.stat().st_mtime, reverse=True)
    lote_numbers = _lote_number_map(exports)
    for export_file in exports:
        entry = status_data.get(export_file.name, {})
        pending = _pending_flows(entry)
        flow_for_review = pending[0] if pending else "despesas"
        lote_label = _build_lote_label(export_file, lote_numbers)

        ready_filename = str(entry.get("ready_launch_filename", "")).strip()
        ready_exists = bool(ready_filename and (READY_DIR / ready_filename).exists())
        if ready_exists:
            download_kind = "pronto"
            download_filename = ready_filename
            download_label = "Baixar pronto"
        else:
            download_kind = "export"
            download_filename = export_file.name
            download_label = "Baixar lote"

        lotes.append(
            {
                "lote_numero": lote_numbers.get(export_file.name),
                "lote_label": lote_label,
                "export_filename": export_file.name,
                "created_at": _format_datetime_br(datetime.fromtimestamp(export_file.stat().st_mtime)),
                "status": _status_text_for_lote(entry),
                "despesas_done": bool(entry.get("despesas_done")),
                "fiscal_done": bool(entry.get("fiscal_done")),
                "contabil_done": bool(entry.get("contabil_done")),
                "finalizado": bool(entry.get("finalizado")),
                "pronto_lancamento": bool(entry.get("pronto_lancamento")),
                "ready_launch_filename": ready_filename,
                "pending_flows": pending,
                "review_link": f"/terminal?export={export_file.name}&flow={flow_for_review}",
                "can_pronto_lancamento": ("despesas" in user["flows"]),
                "download_kind": download_kind,
                "download_filename": download_filename,
                "download_label": download_label,
            }
        )

    return jsonify({"total": len(lotes), "lotes": lotes})


@app.delete("/api/lotes/<export_filename>")
@admin_required
def delete_lote_history(export_filename):
    deleted, removed_files = _delete_lote_history(export_filename)
    if not deleted:
        return jsonify({"error": "Lote nao encontrado para exclusao."}), 404
    return jsonify({"ok": True, "removed_files": removed_files})


@app.post("/api/lotes/clear")
@admin_required
def clear_lotes_history():
    summary = _clear_lotes_history()
    return jsonify({"ok": True, **summary})


@app.get("/api/terminal-data")
@login_required
def terminal_data():
    export_name = request.args.get("export")
    flow = request.args.get("flow", "despesas")

    if flow not in FLOW_ORDER:
        return jsonify({"error": "Fluxo invalido."}), 400
    if not _can_access_flow(flow):
        return jsonify({"error": "Sem permissao para este fluxo."}), 403

    export_file = _resolve_export_file(export_name)
    if not export_file:
        return jsonify({"error": "Nenhuma planilha de exportacao encontrada."}), 404

    status_data = _sync_lotes_with_exports()
    _ensure_lote_entry(status_data, export_file)
    _save_lotes_status(status_data)
    lote_entry = status_data.get(export_file.name, {})
    lote_numbers = _lote_number_map(list(EXPORT_DIR.glob("nfs_lote_*.xlsx")))
    lote_label = _build_lote_label(export_file, lote_numbers)

    try:
        df = pd.read_excel(export_file, sheet_name="Notas processadas").fillna("")
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Falha ao ler planilha: {exc}"}), 500

    validations = _load_validation(export_file)
    rows = []
    valor_total = Decimal("0")

    records = df.to_dict(orient="records")
    for idx, row in enumerate(records, start=1):
        rid = _row_id(row, idx)
        saved = validations.get(rid, {})
        defaults_federais = _default_federais(row)

        ret_iss = saved.get("retencao_iss") or (str(row.get("iss_retido", "")).strip() or "Nao")
        if ret_iss not in {"Sim", "Nao"}:
            ret_iss = "Nao"

        ret_federais = saved.get("retencao_federais") or ("Sim" if defaults_federais else "Nao")
        if ret_federais not in {"Sim", "Nao"}:
            ret_federais = "Nao"

        federais_itens = saved.get("federais_itens") or defaults_federais
        federais_itens = [item for item in federais_itens if item in ALLOWED_FEDERAIS]
        if ret_federais == "Nao":
            federais_itens = []

        tipo_pagamento = str(saved.get("tipo_pagamento", "")).strip()
        if tipo_pagamento not in ALLOWED_TIPO_PAGAMENTO:
            tipo_pagamento = ""

        vencimento = str(saved.get("vencimento", "")).strip()
        ocorrencia = str(saved.get("ocorrencia_lancar", "")).strip()

        pdf_path = _find_pdf_by_name(str(row.get("nome_arquivo_pdf", "")))
        pdf_token = _encode_pdf_token(pdf_path) if pdf_path else ""

        valor_nf = row.get("valor_bruto") or row.get("valor_liquido") or ""
        valor_nf_dec = _parse_decimal(valor_nf)
        valor_total += valor_nf_dec
        emitente_nome = _clean_party_name(row.get("prestador_razao_social", ""))
        destinatario_nome = _clean_party_name(row.get("tomador_razao_social", ""))
        emitente_municipio = _clean_city(row.get("prestador_municipio", ""), row.get("prestador_razao_social", ""))
        destinatario_municipio = _clean_city(row.get("tomador_municipio", ""), row.get("tomador_razao_social", ""))

        rows.append(
            {
                "row_id": rid,
                "numero_nota": str(row.get("numero_nota", "")),
                "emitente": emitente_nome,
                "emitente_municipio": emitente_municipio,
                "emitente_cnpj": str(row.get("prestador_cnpj", "")),
                "destinatario": destinatario_nome,
                "destinatario_municipio": destinatario_municipio,
                "destinatario_cnpj": str(row.get("tomador_cpf_cnpj", "")),
                "valor_nf": _format_br(valor_nf) if str(valor_nf).strip() else "",
                "impostos_tags": _collect_tax_items(row),
                "codigo_verificacao": str(row.get("codigo_verificacao", "")),
                "codigo_servico": str(row.get("codigo_servico", "")),
                "pdf_link": f"/api/open-pdf/{pdf_token}" if pdf_token else "",
                "nome_arquivo_pdf": str(row.get("nome_arquivo_pdf", "")),
                "retencao_iss": ret_iss,
                "retencao_federais": ret_federais,
                "federais_itens": federais_itens,
                "tipo_pagamento": tipo_pagamento,
                "vencimento": vencimento,
                "ocorrencia_lancar": ocorrencia,
                "is_validated": rid in validations,
            }
        )

    validated_count = sum(1 for row in rows if row["is_validated"])
    pending_count = len(rows) - validated_count
    lote_at = _format_datetime_br(datetime.fromtimestamp(export_file.stat().st_mtime))
    ready_filename = str(lote_entry.get("ready_launch_filename", "")).strip()
    ready_exists = bool(ready_filename and (READY_DIR / ready_filename).exists())

    flow_permissions = {
        "can_edit_despesas": flow == "despesas",
        "can_edit_iss": flow == "fiscal",
        "can_edit_federais": flow == "contabil",
    }

    return jsonify(
        {
            "export_filename": export_file.name,
            "lote_label": lote_label,
            "lote_datetime": lote_at,
            "flow": flow,
            "flow_label": FLOW_LABELS.get(flow, flow),
            "flow_permissions": flow_permissions,
            "flow_progress": {
                "despesas_done": bool(lote_entry.get("despesas_done")),
                "fiscal_done": bool(lote_entry.get("fiscal_done")),
                "contabil_done": bool(lote_entry.get("contabil_done")),
                "finalizado": bool(lote_entry.get("finalizado")),
                "pronto_lancamento": bool(lote_entry.get("pronto_lancamento")),
            },
            "download_ready_filename": ready_filename,
            "download_ready_exists": ready_exists,
            "total": len(rows),
            "validated_count": validated_count,
            "pending_count": pending_count,
            "valor_total": _format_br(valor_total),
            "rows": rows,
        }
    )


@app.post("/api/terminal-validation")
@login_required
def save_terminal_validation():
    payload = request.get_json(silent=True) or {}
    export_name = payload.get("export_filename")
    flow = str(payload.get("flow", "")).strip()
    row_id = str(payload.get("row_id", "")).strip()

    if flow not in FLOW_ORDER:
        return jsonify({"error": "Fluxo invalido."}), 400
    if not _can_access_flow(flow):
        return jsonify({"error": "Sem permissao para este fluxo."}), 403

    export_file = _resolve_export_file(export_name)
    if not export_file:
        return jsonify({"error": "Planilha nao encontrada para salvar validacao."}), 404
    if not row_id:
        return jsonify({"error": "row_id obrigatorio."}), 400

    validations = _load_validation(export_file)
    current = validations.get(row_id, {})

    if flow == "despesas":
        tipo_pagamento = str(payload.get("tipo_pagamento", "")).strip()
        vencimento = str(payload.get("vencimento", "")).strip()
        ocorrencia = str(payload.get("ocorrencia_lancar", "")).strip()

        if tipo_pagamento and tipo_pagamento not in ALLOWED_TIPO_PAGAMENTO:
            return jsonify({"error": "Tipo de pagamento invalido."}), 400

        current["tipo_pagamento"] = tipo_pagamento
        current["vencimento"] = vencimento
        current["ocorrencia_lancar"] = ocorrencia

    if flow == "fiscal":
        ret_iss = str(payload.get("retencao_iss", "Nao")).strip()
        if ret_iss not in {"Sim", "Nao"}:
            ret_iss = "Nao"
        current["retencao_iss"] = ret_iss

    if flow == "contabil":
        ret_federais = str(payload.get("retencao_federais", "Nao")).strip()
        if ret_federais not in {"Sim", "Nao"}:
            ret_federais = "Nao"
        federais_itens = payload.get("federais_itens") or []
        if not isinstance(federais_itens, list):
            federais_itens = []
        federais_itens = [item for item in federais_itens if item in ALLOWED_FEDERAIS]
        if ret_federais == "Nao":
            federais_itens = []

        current["retencao_federais"] = ret_federais
        current["federais_itens"] = federais_itens

    current["updated_at"] = datetime.now().isoformat()
    validations[row_id] = current
    _save_validation(export_file, validations)

    return jsonify({"ok": True})


@app.post("/api/terminal-validation-batch")
@login_required
def save_terminal_validation_batch():
    payload = request.get_json(silent=True) or {}
    export_name = payload.get("export_filename")
    flow = str(payload.get("flow", "")).strip()
    items = payload.get("items") or []

    if flow not in FLOW_ORDER:
        return jsonify({"error": "Fluxo invalido."}), 400
    if not _can_access_flow(flow):
        return jsonify({"error": "Sem permissao para este fluxo."}), 403
    if not isinstance(items, list):
        return jsonify({"error": "items deve ser uma lista."}), 400

    export_file = _resolve_export_file(export_name)
    if not export_file:
        return jsonify({"error": "Planilha nao encontrada para salvar validacao."}), 404

    validations = _load_validation(export_file)
    saved_count = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        row_id = str(item.get("row_id", "")).strip()
        if not row_id:
            continue

        current = validations.get(row_id, {})

        if flow == "despesas":
            tipo_pagamento = str(item.get("tipo_pagamento", "")).strip()
            vencimento = str(item.get("vencimento", "")).strip()
            ocorrencia = str(item.get("ocorrencia_lancar", "")).strip()

            if tipo_pagamento and tipo_pagamento not in ALLOWED_TIPO_PAGAMENTO:
                tipo_pagamento = ""

            current["tipo_pagamento"] = tipo_pagamento
            current["vencimento"] = vencimento
            current["ocorrencia_lancar"] = ocorrencia

        if flow == "fiscal":
            ret_iss = str(item.get("retencao_iss", "Nao")).strip()
            if ret_iss not in {"Sim", "Nao"}:
                ret_iss = "Nao"
            current["retencao_iss"] = ret_iss

        if flow == "contabil":
            ret_federais = str(item.get("retencao_federais", "Nao")).strip()
            if ret_federais not in {"Sim", "Nao"}:
                ret_federais = "Nao"
            federais_itens = item.get("federais_itens") or []
            if not isinstance(federais_itens, list):
                federais_itens = []
            federais_itens = [token for token in federais_itens if token in ALLOWED_FEDERAIS]
            if ret_federais == "Nao":
                federais_itens = []
            current["retencao_federais"] = ret_federais
            current["federais_itens"] = federais_itens

        current["updated_at"] = datetime.now().isoformat()
        validations[row_id] = current
        saved_count += 1

    _save_validation(export_file, validations)
    return jsonify({"ok": True, "saved": saved_count})

@app.post("/api/lote/complete-flow")
@login_required
def complete_flow():
    payload = request.get_json(silent=True) or {}
    export_name = payload.get("export_filename")
    flow = str(payload.get("flow", "")).strip()

    if flow not in FLOW_ORDER:
        return jsonify({"error": "Fluxo invalido."}), 400
    if not _can_access_flow(flow):
        return jsonify({"error": "Sem permissao para este fluxo."}), 403

    export_file = _resolve_export_file(export_name)
    if not export_file:
        return jsonify({"error": "Lote nao encontrado."}), 404

    status_data = _sync_lotes_with_exports()
    _ensure_lote_entry(status_data, export_file)
    entry = status_data[export_file.name]

    entry[f"{flow}_done"] = True
    entry["updated_at"] = datetime.now().isoformat()

    next_flow = _next_flow(flow)
    message = ""

    if next_flow == "fiscal":
        message = "Lote enviado para verificação do fiscal"
    elif next_flow == "contabil":
        message = "Lote enviado para verificação do contábil"
    else:
        entry["finalizado"] = True
        lote_numbers = _lote_number_map(list(EXPORT_DIR.glob("nfs_lote_*.xlsx")))
        lote_label = _build_lote_label(export_file, lote_numbers)
        try:
            ready_file = _generate_ready_launch_file(export_file, lote_label)
            entry["ready_launch_filename"] = ready_file.name
            message = "Lote finalizado e planilha pronta para lançamento gerada"
        except Exception as exc:  # noqa: BLE001
            message = f"Lote finalizado (falha ao gerar planilha de lançamento: {exc})"

    _save_lotes_status(status_data)

    return jsonify(
        {
            "ok": True,
            "next_flow": next_flow,
            "message": message,
            "flow_progress": {
                "despesas_done": bool(entry.get("despesas_done")),
                "fiscal_done": bool(entry.get("fiscal_done")),
                "contabil_done": bool(entry.get("contabil_done")),
                "finalizado": bool(entry.get("finalizado")),
                "pronto_lancamento": bool(entry.get("pronto_lancamento")),
            },
        }
    )


@app.post("/api/lote/finalize")
@login_required
def finalize_lote():
    payload = request.get_json(silent=True) or {}
    export_name = payload.get("export_filename")

    user = _session_user()
    if not user["is_admin"]:
        return jsonify({"error": "Apenas Admin pode finalizar lote."}), 403

    export_file = _resolve_export_file(export_name)
    if not export_file:
        return jsonify({"error": "Lote nao encontrado."}), 404

    status_data = _sync_lotes_with_exports()
    _ensure_lote_entry(status_data, export_file)
    entry = status_data[export_file.name]

    pending = _pending_flows(entry)
    if pending:
        labels = [FLOW_LABELS.get(flow, flow) for flow in pending]
        return jsonify({"error": "Ainda ha fluxos pendentes.", "pending": labels}), 400

    entry["finalizado"] = True
    entry["updated_at"] = datetime.now().isoformat()
    lote_numbers = _lote_number_map(list(EXPORT_DIR.glob("nfs_lote_*.xlsx")))
    lote_label = _build_lote_label(export_file, lote_numbers)
    try:
        ready_file = _generate_ready_launch_file(export_file, lote_label)
        entry["ready_launch_filename"] = ready_file.name
        message = "Lote finalizado e planilha pronta para lançamento gerada"
    except Exception as exc:  # noqa: BLE001
        message = f"Lote finalizado (falha ao gerar planilha de lançamento: {exc})"
    _save_lotes_status(status_data)

    return jsonify({"ok": True, "message": message})


@app.post("/api/lote/ready-launch")
@login_required
def ready_launch():
    payload = request.get_json(silent=True) or {}
    export_name = payload.get("export_filename")

    user = _session_user()
    if "despesas" not in user["flows"]:
        return jsonify({"error": "Apenas usuario com permissao Despesas pode usar este recurso."}), 403

    export_file = _resolve_export_file(export_name)
    if not export_file:
        return jsonify({"error": "Lote nao encontrado."}), 404

    status_data = _sync_lotes_with_exports()
    _ensure_lote_entry(status_data, export_file)
    entry = status_data[export_file.name]

    if not entry.get("finalizado"):
        return jsonify({"error": "Lote ainda nao finalizado."}), 400

    ready_filename = str(entry.get("ready_launch_filename", "")).strip()
    ready_exists = bool(ready_filename and (READY_DIR / ready_filename).exists())
    if not ready_exists:
        lote_numbers = _lote_number_map(list(EXPORT_DIR.glob("nfs_lote_*.xlsx")))
        lote_label = _build_lote_label(export_file, lote_numbers)
        try:
            ready_file = _generate_ready_launch_file(export_file, lote_label)
            entry["ready_launch_filename"] = ready_file.name
        except Exception:  # noqa: BLE001
            pass

    entry["pronto_lancamento"] = True
    entry["updated_at"] = datetime.now().isoformat()
    _save_lotes_status(status_data)

    return jsonify({"ok": True, "message": "Pronto para lançamento"})


@app.get("/api/open-pdf/<token>")
@login_required
def open_pdf(token):
    pdf_path = _decode_pdf_token(token)
    if not pdf_path:
        return jsonify({"error": "PDF nao encontrado."}), 404
    return send_file(pdf_path, mimetype="application/pdf", as_attachment=False)


if __name__ == "__main__":
    _sync_lotes_with_exports()
    debug_mode = not getattr(sys, "frozen", False)
    port = int(os.getenv("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=debug_mode)


