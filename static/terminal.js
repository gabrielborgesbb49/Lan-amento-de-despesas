(function () {
  var FED_CHOICES = ["IR", "PCC", "INSS", "INSS Patronal"];
  var PAGAMENTO_CHOICES = ["", "Boleto", "Deposito em C/C", "Adiantamento", "Carteira", "PIX"];
  var FLOW_LABELS = {
    despesas: "Despesas",
    fiscal: "Fiscal",
    contabil: "Contabil",
  };

  var boot = window.TERMINAL_BOOT || {};

  var fileSubtitle = document.getElementById("fileSubtitle");
  var statusPillText = document.getElementById("statusPillText");
  var statusBar = document.getElementById("statusBar");
  var batchDate = document.getElementById("batchDate");
  var flowLabel = document.getElementById("flowLabel");
  var flowHint = document.getElementById("flowHint");
  var tableHead = document.getElementById("notesHead");
  var tableBody = document.getElementById("notesTableBody");
  var notesTable = document.getElementById("notesTable");
  var flowButtons = document.getElementById("flowButtons");

  var statTotal = document.getElementById("statTotal");
  var statPending = document.getElementById("statPending");
  var statValidated = document.getElementById("statValidated");
  var statAmount = document.getElementById("statAmount");

  var reloadBtn = document.getElementById("reloadBtn");
  var exportBtn = document.getElementById("exportBtn");
  var validateBatchBtn = document.getElementById("validateBatchBtn");
  var completeFlowBtn = document.getElementById("completeFlowBtn");
  var finalizeLoteBtn = document.getElementById("finalizeLoteBtn");
  var readyLaunchBtn = document.getElementById("readyLaunchBtn");

  var state = {
    exportFilename: boot.activeExport || "",
    activeFlow: boot.activeFlow || "despesas",
    allowedFlows: boot.allowedFlows || [],
    rows: [],
    rowStates: {},
    flowPermissions: {
      can_edit_despesas: false,
      can_edit_iss: false,
      can_edit_federais: false,
    },
    flowProgress: {
      despesas_done: false,
      fiscal_done: false,
      contabil_done: false,
      finalizado: false,
      pronto_lancamento: false,
    },
    loteLabel: "Lote",
    downloadReadyFilename: "",
    downloadReadyExists: false,
  };

  function setStatus(msg) {
    statusBar.textContent = msg || "";
  }

  function xhr(method, url, body, callback) {
    var req = new XMLHttpRequest();
    req.open(method, url, true);
    req.setRequestHeader("Accept", "application/json");
    if (body) {
      req.setRequestHeader("Content-Type", "application/json");
    }

    req.onreadystatechange = function () {
      if (req.readyState !== 4) {
        return;
      }

      var data;
      try {
        data = JSON.parse(req.responseText || "{}");
      } catch (e) {
        data = { error: req.responseText || "Resposta invalida" };
      }

      callback(null, {
        ok: req.status >= 200 && req.status < 300,
        status: req.status,
        data: data,
      });
    };

    req.onerror = function () {
      callback(new Error("Falha de rede"));
    };

    req.send(body ? JSON.stringify(body) : null);
  }

  function applySelectColor(selectEl) {
    selectEl.classList.remove("select-sim");
    selectEl.classList.remove("select-nao");
    if (selectEl.value === "Sim") {
      selectEl.classList.add("select-sim");
    } else {
      selectEl.classList.add("select-nao");
    }
  }

  function updateStats(data) {
    var total = data.total || state.rows.length || 0;
    var validated = 0;
    var i;

    for (i = 0; i < state.rows.length; i += 1) {
      if (state.rows[i].is_validated) {
        validated += 1;
      }
    }

    statTotal.textContent = String(total);
    statValidated.textContent = String(validated);
    statPending.textContent = String(Math.max(total - validated, 0));
    statAmount.textContent = data.valor_total || "0,00";
    statusPillText.textContent = FLOW_LABELS[state.activeFlow] + " | " + validated + " validadas";
  }

  function createCell(text, className) {
    var td = document.createElement("td");
    td.textContent = text || "";
    if (className) {
      td.className = className;
    }
    return td;
  }

  function createPersonCell(name, municipio, kind) {
    var td = document.createElement("td");
    td.className = "person-cell" + (kind ? (" " + kind) : "");
    var nm = document.createElement("div");
    nm.className = "person-name";
    nm.textContent = name || "-";
    var dc = document.createElement("div");
    dc.className = "person-doc";
    dc.textContent = municipio || "-";
    td.appendChild(nm);
    td.appendChild(dc);
    return td;
  }

  function setTableMode(modeClass) {
    if (!notesTable) {
      return;
    }
    notesTable.classList.remove("flow-despesas");
    notesTable.classList.remove("flow-fiscal-contabil");
    notesTable.classList.add(modeClass);
  }

  function createPdfCell(link) {
    var td = document.createElement("td");
    if (!link) {
      td.textContent = "PDF nao localizado";
      return td;
    }

    var a = document.createElement("a");
    a.href = link;
    a.target = "_blank";
    a.rel = "noopener";
    a.className = "pdf-btn";
    a.textContent = "Abrir";
    td.appendChild(a);
    return td;
  }

  function createTaxCell(tags) {
    var td = document.createElement("td");
    var wrap = document.createElement("div");
    wrap.className = "tax-tags";

    if (!tags || !tags.length) {
      wrap.textContent = "-";
      td.appendChild(wrap);
      return td;
    }

    tags.forEach(function (tag) {
      var span = document.createElement("span");
      span.className = "tax-tag";
      span.textContent = tag.tipo + " R$ " + tag.valor;
      wrap.appendChild(span);
    });

    td.appendChild(wrap);
    return td;
  }

  function getRowState(rowId) {
    return state.rowStates[rowId];
  }

  function saveRowValidation(rowState) {
    var payload = {
      export_filename: state.exportFilename,
      flow: state.activeFlow,
      row_id: rowState.row_id,
      retencao_iss: rowState.retencao_iss,
      retencao_federais: rowState.retencao_federais,
      federais_itens: rowState.federais_itens,
      tipo_pagamento: rowState.tipo_pagamento,
      vencimento: rowState.vencimento,
      ocorrencia_lancar: rowState.ocorrencia_lancar,
    };

    xhr("POST", "/api/terminal-validation", payload, function (err, res) {
      if (err) {
        setStatus("Erro ao salvar nota " + (rowState.numero_nota || rowState.row_id));
        return;
      }
      if (!res.ok) {
        setStatus("Erro ao salvar: " + (res.data.error || ("HTTP " + res.status)));
        return;
      }
      rowState.is_validated = true;
      setStatus("Salvo: nota " + (rowState.numero_nota || rowState.row_id));
      updateStats({ total: state.rows.length, valor_total: statAmount.textContent });
    });
  }

  function renderHead(headers) {
    tableHead.innerHTML = "";
    var tr = document.createElement("tr");
    headers.forEach(function (h) {
      var th = document.createElement("th");
      th.textContent = h.text;
      if (h.className) {
        th.className = h.className;
      }
      tr.appendChild(th);
    });
    tableHead.appendChild(tr);
  }

  function renderFlowButtons() {
    flowButtons.innerHTML = "";
    ["despesas", "fiscal", "contabil"].forEach(function (flow) {
      var a = document.createElement("a");
      a.className = "flow-btn";
      if (state.activeFlow === flow) {
        a.className += " active";
      }
      if (state.allowedFlows.indexOf(flow) < 0) {
        a.className += " locked";
      }

      var url = "/terminal?flow=" + encodeURIComponent(flow);
      if (state.exportFilename) {
        url += "&export=" + encodeURIComponent(state.exportFilename);
      }
      a.href = url;
      a.textContent = FLOW_LABELS[flow];
      flowButtons.appendChild(a);
    });
  }

  function renderDespesasRows(rows) {
    setTableMode("flow-despesas");
    renderHead([
      { text: "Nº Nota" },
      { text: "Emitente" },
      { text: "Destinatario" },
      { text: "Valor NF" },
      { text: "Tipo de pagamento" },
      { text: "Vencimento" },
      { text: "Ocorrencia a lancar" },
      { text: "PDF" }
    ]);

    tableBody.innerHTML = "";
    state.rowStates = {};

    rows.forEach(function (row) {
      var rowState = {
        row_id: row.row_id,
        numero_nota: row.numero_nota,
        tipo_pagamento: row.tipo_pagamento || "",
        vencimento: row.vencimento || "",
        ocorrencia_lancar: row.ocorrencia_lancar || "",
        retencao_iss: row.retencao_iss || "Nao",
        retencao_federais: row.retencao_federais || "Nao",
        federais_itens: row.federais_itens || [],
        is_validated: !!row.is_validated,
      };
      state.rowStates[row.row_id] = rowState;

      var tr = document.createElement("tr");
      tr.appendChild(createCell(row.numero_nota || "-", "nota-number"));
      tr.appendChild(createPersonCell(row.emitente, row.emitente_municipio, "emitente"));
      tr.appendChild(createPersonCell(row.destinatario, row.destinatario_municipio, "destinatario"));
      tr.appendChild(createCell("R$ " + (row.valor_nf || "0,00"), "money"));

      var tdTipo = document.createElement("td");
      var selectTipo = document.createElement("select");
      PAGAMENTO_CHOICES.forEach(function (item) {
        var option = document.createElement("option");
        option.value = item;
        option.textContent = item || "Selecione";
        if (item === rowState.tipo_pagamento) {
          option.selected = true;
        }
        selectTipo.appendChild(option);
      });
      selectTipo.disabled = !state.flowPermissions.can_edit_despesas;
      selectTipo.addEventListener("change", function () {
        rowState.tipo_pagamento = selectTipo.value;
        saveRowValidation(rowState);
      });
      tdTipo.appendChild(selectTipo);
      tr.appendChild(tdTipo);

      var tdVenc = document.createElement("td");
      var inputVenc = document.createElement("input");
      inputVenc.type = "text";
      inputVenc.placeholder = "dd/mm/aaaa";
      inputVenc.className = "input-field";
      inputVenc.value = rowState.vencimento;
      inputVenc.disabled = !state.flowPermissions.can_edit_despesas;
      inputVenc.addEventListener("change", function () {
        rowState.vencimento = inputVenc.value.trim();
        saveRowValidation(rowState);
      });
      tdVenc.appendChild(inputVenc);
      tr.appendChild(tdVenc);

      var tdOc = document.createElement("td");
      var txt = document.createElement("textarea");
      txt.className = "text-field";
      txt.value = rowState.ocorrencia_lancar;
      txt.disabled = !state.flowPermissions.can_edit_despesas;
      txt.addEventListener("change", function () {
        rowState.ocorrencia_lancar = txt.value.trim();
        saveRowValidation(rowState);
      });
      tdOc.appendChild(txt);
      tr.appendChild(tdOc);

      tr.appendChild(createPdfCell(row.pdf_link));
      tableBody.appendChild(tr);
    });
  }

  function renderFiscalContabilRows(rows) {
    setTableMode("flow-fiscal-contabil");
    renderHead([
      { text: "Retencao ISS", className: "sticky sticky-1" },
      { text: "Retencoes Federais", className: "sticky sticky-2" },
      { text: "Nº Nota" },
      { text: "Emitente" },
      { text: "Destinatario" },
      { text: "Valor NF" },
      { text: "Impostos" },
      { text: "Cod. Verificacao" },
      { text: "Cod. Servico" },
      { text: "PDF" }
    ]);

    tableBody.innerHTML = "";
    state.rowStates = {};

    rows.forEach(function (row) {
      var rowState = {
        row_id: row.row_id,
        numero_nota: row.numero_nota,
        retencao_iss: row.retencao_iss || "Nao",
        retencao_federais: row.retencao_federais || "Nao",
        federais_itens: (row.federais_itens || []).slice(0),
        tipo_pagamento: row.tipo_pagamento || "",
        vencimento: row.vencimento || "",
        ocorrencia_lancar: row.ocorrencia_lancar || "",
        is_validated: !!row.is_validated,
      };
      state.rowStates[row.row_id] = rowState;

      var tr = document.createElement("tr");

      var tdIss = document.createElement("td");
      tdIss.className = "sticky sticky-1";
      var issSelect = document.createElement("select");
      ["Nao", "Sim"].forEach(function (opt) {
        var o = document.createElement("option");
        o.value = opt;
        o.textContent = opt;
        if (rowState.retencao_iss === opt) {
          o.selected = true;
        }
        issSelect.appendChild(o);
      });
      applySelectColor(issSelect);
      issSelect.disabled = !state.flowPermissions.can_edit_iss;
      issSelect.addEventListener("change", function () {
        rowState.retencao_iss = issSelect.value;
        applySelectColor(issSelect);
        saveRowValidation(rowState);
      });
      tdIss.appendChild(issSelect);
      tr.appendChild(tdIss);

      var tdFed = document.createElement("td");
      tdFed.className = "sticky sticky-2";
      var fedSelect = document.createElement("select");
      ["Nao", "Sim"].forEach(function (opt) {
        var o2 = document.createElement("option");
        o2.value = opt;
        o2.textContent = opt;
        if (rowState.retencao_federais === opt) {
          o2.selected = true;
        }
        fedSelect.appendChild(o2);
      });
      applySelectColor(fedSelect);
      fedSelect.disabled = !state.flowPermissions.can_edit_federais;
      tdFed.appendChild(fedSelect);

      var box = document.createElement("div");
      box.className = "federais-box" + (rowState.retencao_federais === "Sim" ? "" : " hidden");
      FED_CHOICES.forEach(function (choice) {
        var label = document.createElement("label");
        var input = document.createElement("input");
        input.type = "checkbox";
        input.value = choice;
        input.checked = rowState.federais_itens.indexOf(choice) >= 0;
        input.disabled = !state.flowPermissions.can_edit_federais;

        input.addEventListener("change", function () {
          var exists = rowState.federais_itens.indexOf(choice) >= 0;
          if (input.checked && !exists) {
            rowState.federais_itens.push(choice);
          }
          if (!input.checked && exists) {
            rowState.federais_itens = rowState.federais_itens.filter(function (it) {
              return it !== choice;
            });
          }
          saveRowValidation(rowState);
        });

        label.appendChild(input);
        label.appendChild(document.createTextNode(choice));
        box.appendChild(label);
      });
      tdFed.appendChild(box);
      tr.appendChild(tdFed);

      fedSelect.addEventListener("change", function () {
        rowState.retencao_federais = fedSelect.value;
        applySelectColor(fedSelect);
        if (fedSelect.value === "Sim") {
          box.classList.remove("hidden");
        } else {
          box.classList.add("hidden");
          rowState.federais_itens = [];
          var checks = box.querySelectorAll("input[type='checkbox']");
          var i;
          for (i = 0; i < checks.length; i += 1) {
            checks[i].checked = false;
          }
        }
        saveRowValidation(rowState);
      });

      tr.appendChild(createCell(row.numero_nota || "-", "nota-number"));
      tr.appendChild(createPersonCell(row.emitente, row.emitente_municipio, "emitente"));
      tr.appendChild(createPersonCell(row.destinatario, row.destinatario_municipio, "destinatario"));
      tr.appendChild(createCell("R$ " + (row.valor_nf || "0,00"), "money"));
      tr.appendChild(createTaxCell(row.impostos_tags));

      var tdCodV = document.createElement("td");
      var mono = document.createElement("span");
      mono.className = "tag-mono";
      mono.textContent = row.codigo_verificacao || "-";
      tdCodV.appendChild(mono);
      tr.appendChild(tdCodV);

      var tdCodS = document.createElement("td");
      var b = document.createElement("span");
      b.className = "badge-gray";
      b.textContent = row.codigo_servico || "-";
      tdCodS.appendChild(b);
      tr.appendChild(tdCodS);

      tr.appendChild(createPdfCell(row.pdf_link));
      tableBody.appendChild(tr);
    });
  }

  function renderRows(rows) {
    if (state.activeFlow === "despesas") {
      renderDespesasRows(rows);
    } else {
      renderFiscalContabilRows(rows);
    }
  }

  function updateHeader(data) {
    fileSubtitle.textContent = "Arquivo: " + (data.export_filename || "-");
    batchDate.textContent = (data.lote_label || "Lote") + " | " + (data.lote_datetime || "--/--/---- --:--");
    flowLabel.textContent = "Fluxo atual: " + (data.flow_label || "-");

    if (state.activeFlow === "despesas") {
      flowHint.textContent = "Despesas: preencher Tipo de pagamento, Vencimento e Ocorrencia a lancar.";
    } else if (state.activeFlow === "fiscal") {
      flowHint.textContent = "Fiscal: edicao apenas de Retencao ISS.";
    } else {
      flowHint.textContent = "Contabil: edicao apenas de Retencoes Federais.";
    }
  }

  function applyButtonsPermissions() {
    var canEditCurrent = state.flowPermissions.can_edit_despesas || state.flowPermissions.can_edit_iss || state.flowPermissions.can_edit_federais;
    validateBatchBtn.disabled = !canEditCurrent;
    completeFlowBtn.disabled = false;

    finalizeLoteBtn.disabled = state.flowProgress.finalizado;
    exportBtn.style.display = state.flowProgress.finalizado ? "inline-flex" : "none";

    if (state.flowProgress.finalizado && state.allowedFlows.indexOf("despesas") >= 0 && !state.flowProgress.pronto_lancamento) {
      readyLaunchBtn.disabled = false;
      readyLaunchBtn.style.display = "inline-flex";
    } else {
      readyLaunchBtn.disabled = true;
      readyLaunchBtn.style.display = "none";
    }
  }

  function loadData() {
    setStatus("Carregando notas...");
    var url = "/api/terminal-data?flow=" + encodeURIComponent(state.activeFlow);
    if (state.exportFilename) {
      url += "&export=" + encodeURIComponent(state.exportFilename);
    }

    xhr("GET", url, null, function (err, res) {
      if (err) {
        setStatus("Backend offline. Abra por http://127.0.0.1:5000/terminal.");
        return;
      }
      if (!res.ok) {
        setStatus("Erro: " + (res.data.error || ("HTTP " + res.status)));
        return;
      }

      state.exportFilename = res.data.export_filename || "";
      state.activeFlow = res.data.flow || state.activeFlow;
      state.rows = res.data.rows || [];
      state.flowPermissions = res.data.flow_permissions || state.flowPermissions;
      state.flowProgress = res.data.flow_progress || state.flowProgress;
      state.loteLabel = res.data.lote_label || "Lote";
      state.downloadReadyFilename = res.data.download_ready_filename || "";
      state.downloadReadyExists = !!res.data.download_ready_exists;

      renderFlowButtons();
      updateHeader(res.data);
      renderRows(state.rows);
      updateStats(res.data);
      applyButtonsPermissions();
      setStatus("Pronto para validar");
    });
  }

  function downloadFinalizedLote() {
    if (!state.exportFilename) {
      setStatus("Lote nao localizado para download.");
      return;
    }
    if (!state.flowProgress.finalizado) {
      setStatus("O download aparece apenas apos finalizar o fluxo completo.");
      return;
    }

    var kind = state.downloadReadyExists ? "pronto" : "export";
    var filename = state.downloadReadyExists ? state.downloadReadyFilename : state.exportFilename;
    var url = "/api/lote/download/" + encodeURIComponent(kind) + "/" + encodeURIComponent(filename);
    window.open(url, "_blank");
    setStatus("Download iniciado.");
  }

  function saveFlowBatch() {
    if (!state.rows.length) {
      setStatus("Nenhuma nota para salvar.");
      return;
    }

    var items = [];
    state.rows.forEach(function (row) {
      var rowState = getRowState(row.row_id);
      if (!rowState) {
        return;
      }
      items.push({
        row_id: rowState.row_id,
        retencao_iss: rowState.retencao_iss,
        retencao_federais: rowState.retencao_federais,
        federais_itens: rowState.federais_itens,
        tipo_pagamento: rowState.tipo_pagamento,
        vencimento: rowState.vencimento,
        ocorrencia_lancar: rowState.ocorrencia_lancar
      });
    });

    xhr("POST", "/api/terminal-validation-batch", {
      export_filename: state.exportFilename,
      flow: state.activeFlow,
      items: items
    }, function (err, res) {
      if (err) {
        setStatus("Erro ao salvar fluxo.");
        return;
      }
      if (!res.ok) {
        setStatus("Erro: " + (res.data.error || ("HTTP " + res.status)));
        return;
      }
      setStatus("Fluxo salvo com sucesso.");
      loadData();
    });
  }

  function completeFlow() {
    xhr("POST", "/api/lote/complete-flow", {
      export_filename: state.exportFilename,
      flow: state.activeFlow
    }, function (err, res) {
      if (err) {
        setStatus("Erro ao concluir fluxo.");
        return;
      }
      if (!res.ok) {
        setStatus("Erro: " + (res.data.error || ("HTTP " + res.status)));
        return;
      }

      var data = res.data || {};
      setStatus(data.message || "Fluxo concluido.");

      if (data.next_flow && state.allowedFlows.indexOf(data.next_flow) >= 0) {
        setTimeout(function () {
          var target = "/terminal?flow=" + encodeURIComponent(data.next_flow);
          if (state.exportFilename) {
            target += "&export=" + encodeURIComponent(state.exportFilename);
          }
          window.location.href = target;
        }, 700);
        return;
      }

      loadData();
    });
  }

  function finalizeLote() {
    xhr("POST", "/api/lote/finalize", {
      export_filename: state.exportFilename
    }, function (err, res) {
      if (err) {
        setStatus("Erro ao finalizar lote.");
        return;
      }
      if (!res.ok) {
        if (res.data && res.data.pending) {
          setStatus("Fluxos pendentes: " + res.data.pending.join(", "));
        } else {
          setStatus("Erro: " + (res.data.error || ("HTTP " + res.status)));
        }
        return;
      }

      setStatus(res.data.message || "Lote finalizado");
      loadData();
    });
  }

  function setReadyLaunch() {
    xhr("POST", "/api/lote/ready-launch", {
      export_filename: state.exportFilename
    }, function (err, res) {
      if (err) {
        setStatus("Erro ao marcar pronto para lancamento.");
        return;
      }
      if (!res.ok) {
        setStatus("Erro: " + (res.data.error || ("HTTP " + res.status)));
        return;
      }
      setStatus("Pronto para lancamento.");
      loadData();
    });
  }

  reloadBtn.addEventListener("click", loadData);
  exportBtn.addEventListener("click", downloadFinalizedLote);
  validateBatchBtn.addEventListener("click", saveFlowBatch);
  completeFlowBtn.addEventListener("click", completeFlow);
  finalizeLoteBtn.addEventListener("click", finalizeLote);
  readyLaunchBtn.addEventListener("click", setReadyLaunch);

  xhr("GET", "/api/health", null, function (err, res) {
    if (err || !res.ok) {
      setStatus("Backend nao respondeu. Inicie app.py e abra por http://127.0.0.1:5000/terminal.");
      return;
    }
    loadData();
  });
})();
