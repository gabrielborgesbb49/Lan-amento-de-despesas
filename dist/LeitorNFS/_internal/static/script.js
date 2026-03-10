(function () {
  function byId(id) {
    return document.getElementById(id);
  }

  function textOrEmpty(v) {
    return v == null ? "" : String(v);
  }

  function parseJson(text) {
    try {
      return JSON.parse(text || "{}");
    } catch (e) {
      return { error: text || "Resposta invalida" };
    }
  }

  function apiRequest(method, url, body, onDone) {
    var xhr = new XMLHttpRequest();
    xhr.open(method, url, true);
    if (body && !(body instanceof FormData)) {
      xhr.setRequestHeader("Content-Type", "application/json");
    }

    xhr.onreadystatechange = function () {
      if (xhr.readyState !== 4) {
        return;
      }

      var contentType = xhr.getResponseHeader("Content-Type") || "";
      var data = contentType.indexOf("application/json") >= 0
        ? parseJson(xhr.responseText)
        : { error: xhr.responseText || ("HTTP " + xhr.status) };

      onDone(null, {
        ok: xhr.status >= 200 && xhr.status < 300,
        status: xhr.status,
        data: data,
      });
    };

    xhr.onerror = function () {
      onDone(new Error("Falha de rede"));
    };

    xhr.send(body || null);
  }

  function getCheckedValues(selector) {
    var checks = document.querySelectorAll(selector + ":checked");
    var values = [];
    var i;
    for (i = 0; i < checks.length; i += 1) {
      values.push(checks[i].value);
    }
    return values;
  }

  function setChecks(name, values, disabled) {
    var checks = document.querySelectorAll("input[name='" + name + "']");
    var valSet = {};
    var i;
    for (i = 0; i < values.length; i += 1) {
      valSet[values[i]] = true;
    }
    for (i = 0; i < checks.length; i += 1) {
      checks[i].checked = !!valSet[checks[i].value];
      checks[i].disabled = !!disabled;
    }
  }

  function init() {
    var boot = window.INDEX_BOOT || {};
    var isAdmin = !!boot.isAdmin;
    var currentUsername = String(boot.currentUsername || "").toLowerCase();

    var fileInput = byId("pdfFiles");
    var processBtn = byId("processBtn");
    var progressBar = byId("progressBar");
    var progressText = byId("progressText");
    var summaryText = byId("summaryText");
    var logPanel = byId("logPanel");
    var tableHead = document.querySelector("#resultTable thead");
    var tableBody = document.querySelector("#resultTable tbody");
    var lotesBody = byId("lotesBody");
    var refreshLotesBtn = byId("refreshLotesBtn");
    var clearLotesBtn = byId("clearLotesBtn");

    var userCreateForm = byId("userCreateForm");
    var usersBody = byId("usersBody");
    var userEditForm = byId("userEditForm");
    var editUsername = byId("editUsername");
    var editPassword = byId("editPassword");
    var cancelEditUserBtn = byId("cancelEditUserBtn");

    var changePasswordForm = byId("changePasswordForm");
    var currentPasswordField = byId("currentPassword");
    var newOwnPasswordField = byId("newOwnPassword");
    var confirmOwnPasswordField = byId("confirmOwnPassword");
    var changePasswordMessage = byId("changePasswordMessage");

    var pollingTimer = null;
    var usersCache = [];

    if (!fileInput || !processBtn || !progressBar || !progressText || !summaryText || !logPanel || !tableHead || !tableBody || !lotesBody || !refreshLotesBtn) {
      return;
    }

    function appendLog(line) {
      var div = document.createElement("div");
      div.textContent = textOrEmpty(line);
      logPanel.appendChild(div);
      logPanel.scrollTop = logPanel.scrollHeight;
    }

    function setChangePasswordMessage(text, isError) {
      if (!changePasswordMessage) {
        return;
      }
      changePasswordMessage.textContent = text || "";
      changePasswordMessage.classList.remove("msg-ok");
      changePasswordMessage.classList.remove("msg-error");
      if (!text) {
        return;
      }
      changePasswordMessage.classList.add(isError ? "msg-error" : "msg-ok");
    }

    function renderLogs(logs) {
      var i;
      logPanel.innerHTML = "";
      for (i = Math.max(0, logs.length - 200); i < logs.length; i += 1) {
        appendLog(logs[i]);
      }
    }

    function updateProgress(data) {
      var percent = data.percent || 0;
      var processed = data.processed || 0;
      var total = data.total || 0;
      var current = data.current_file || "-";

      progressBar.style.width = percent + "%";
      progressText.textContent = "Status: " + (data.status || "-") + " | " + processed + "/" + total + " | Arquivo atual: " + current;
    }

    function updateSummary(summary) {
      summaryText.textContent =
        "Total: " + (summary.total || 0) +
        " | Sucesso: " + (summary.success || 0) +
        " | Erros: " + (summary.errors || 0) +
        " | Execucao: " + (summary.executed_at || "-");
    }

    function renderPreview(rows) {
      var i;
      var j;
      tableHead.innerHTML = "";
      tableBody.innerHTML = "";

      if (!rows || !rows.length) {
        return;
      }

      var columns = Object.keys(rows[0]);
      var trHead = document.createElement("tr");
      for (i = 0; i < columns.length; i += 1) {
        var th = document.createElement("th");
        th.textContent = columns[i];
        trHead.appendChild(th);
      }
      tableHead.appendChild(trHead);

      var maxRows = Math.min(rows.length, 20);
      for (i = 0; i < maxRows; i += 1) {
        var tr = document.createElement("tr");
        var row = rows[i];
        for (j = 0; j < columns.length; j += 1) {
          var col = columns[j];
          var td = document.createElement("td");
          td.textContent = textOrEmpty(row[col]);
          tr.appendChild(td);
        }
        tableBody.appendChild(tr);
      }
    }

    function resetUI() {
      progressBar.style.width = "0%";
      progressText.textContent = "Iniciando...";
      summaryText.textContent = "";
      logPanel.innerHTML = "";
      tableHead.innerHTML = "";
      tableBody.innerHTML = "";
    }

    function setBusy(busy) {
      processBtn.disabled = !!busy;
      processBtn.textContent = busy ? "Processando..." : "Processar";
    }

    function stopPolling() {
      if (pollingTimer) {
        clearInterval(pollingTimer);
        pollingTimer = null;
      }
    }

    function flowBadge(done) {
      var span = document.createElement("span");
      span.className = "status-pill " + (done ? "status-ok" : "status-warn");
      span.textContent = done ? "Concluido" : "Pendente";
      return span;
    }

    function renderLotes(lotes) {
      lotesBody.innerHTML = "";

      if (!lotes || !lotes.length) {
        var empty = document.createElement("tr");
        var td = document.createElement("td");
        td.colSpan = 9;
        td.textContent = "Nenhum lote encontrado.";
        empty.appendChild(td);
        lotesBody.appendChild(empty);
        return;
      }

      lotes.forEach(function (lote) {
        var tr = document.createElement("tr");

        function tdText(value) {
          var td = document.createElement("td");
          td.textContent = value;
          return td;
        }

        tr.appendChild(tdText(lote.lote_label || lote.export_filename || "-"));
        tr.appendChild(tdText(lote.created_at || "-"));

        var tdStatus = document.createElement("td");
        var status = document.createElement("span");
        status.className = "status-pill " + ((lote.finalizado || lote.pronto_lancamento) ? "status-ok" : "status-warn");
        status.textContent = lote.status || "-";
        tdStatus.appendChild(status);
        tr.appendChild(tdStatus);

        var tdDesp = document.createElement("td");
        tdDesp.appendChild(flowBadge(!!lote.despesas_done));
        tr.appendChild(tdDesp);

        var tdFiscal = document.createElement("td");
        tdFiscal.appendChild(flowBadge(!!lote.fiscal_done));
        tr.appendChild(tdFiscal);

        var tdCont = document.createElement("td");
        tdCont.appendChild(flowBadge(!!lote.contabil_done));
        tr.appendChild(tdCont);

        var tdFim = document.createElement("td");
        tdFim.appendChild(flowBadge(!!lote.finalizado));
        tr.appendChild(tdFim);

        var tdReview = document.createElement("td");
        var a = document.createElement("a");
        a.className = "button";
        a.style.padding = "6px 10px";
        a.href = lote.review_link || "#";
        a.title = "Revisar lote";
        a.textContent = "Ver";
        tdReview.appendChild(a);
        tr.appendChild(tdReview);

        var tdDownload = document.createElement("td");
        var dl = document.createElement("a");
        dl.className = "button secondary";
        dl.style.padding = "6px 10px";
        if (lote.download_filename || lote.export_filename) {
          dl.href = "/api/lote/download/" +
            encodeURIComponent(lote.download_kind || "export") + "/" +
            encodeURIComponent(lote.download_filename || lote.export_filename || "");
          dl.title = "Baixar planilha";
          dl.textContent = lote.download_label || "Baixar";
        } else {
          dl.href = "#";
          dl.textContent = "-";
          dl.style.pointerEvents = "none";
          dl.style.opacity = "0.5";
        }
        tdDownload.appendChild(dl);
        tr.appendChild(tdDownload);

        lotesBody.appendChild(tr);
      });
    }

    function loadLotes() {
      apiRequest("GET", "/api/lotes", null, function (err, res) {
        if (err) {
          appendLog("Erro ao carregar historico de lotes.");
          return;
        }
        if (!res.ok) {
          appendLog("Erro no historico: " + ((res.data && res.data.error) || ("HTTP " + res.status)));
          return;
        }
        renderLotes((res.data && res.data.lotes) || []);
      });
    }

    function findUserByUsername(username) {
      var key = String(username || "").toLowerCase();
      var i;
      for (i = 0; i < usersCache.length; i += 1) {
        if (String(usersCache[i].username || "").toLowerCase() === key) {
          return usersCache[i];
        }
      }
      return null;
    }

    function hideUserEditForm() {
      if (!userEditForm) {
        return;
      }
      userEditForm.classList.add("hidden");
      if (editUsername) {
        editUsername.value = "";
      }
      if (editPassword) {
        editPassword.value = "";
      }
      setChecks("editPermFlow", [], false);
    }

    function openUserEditForm(user) {
      if (!userEditForm || !editUsername) {
        return;
      }
      editUsername.value = user.username || "";
      if (editPassword) {
        editPassword.value = "";
      }

      var flows = user.flows || [];
      setChecks("editPermFlow", flows, !!user.is_admin);
      userEditForm.classList.remove("hidden");
      appendLog("Editando usuario: " + user.username);
      if (user.is_admin) {
        appendLog("Permissoes do Admin nao podem ser alteradas.");
      }
    }

    function renderUsers(users) {
      if (!usersBody) {
        return;
      }

      usersCache = users || [];
      usersBody.innerHTML = "";

      if (!usersCache.length) {
        var empty = document.createElement("tr");
        var td = document.createElement("td");
        td.colSpan = 3;
        td.textContent = "Nenhum usuario cadastrado.";
        empty.appendChild(td);
        usersBody.appendChild(empty);
        return;
      }

      usersCache.forEach(function (user) {
        var tr = document.createElement("tr");

        var tdName = document.createElement("td");
        tdName.textContent = user.username + (user.is_admin ? " (Admin)" : "");
        tr.appendChild(tdName);

        var tdFlows = document.createElement("td");
        tdFlows.textContent = (user.flows || []).join(", ");
        tr.appendChild(tdFlows);

        var tdActions = document.createElement("td");
        var actions = document.createElement("div");
        actions.className = "table-actions";

        var editBtn = document.createElement("button");
        editBtn.type = "button";
        editBtn.className = "mini-btn";
        editBtn.textContent = "Editar";
        editBtn.addEventListener("click", function () {
          openUserEditForm(user);
        });
        actions.appendChild(editBtn);

        var deleteBtn = document.createElement("button");
        deleteBtn.type = "button";
        deleteBtn.className = "mini-btn danger";
        deleteBtn.textContent = "Excluir";

        if (String(user.username || "").toLowerCase() === currentUsername) {
          deleteBtn.disabled = true;
          deleteBtn.title = "Voce nao pode excluir o proprio usuario.";
        } else {
          deleteBtn.addEventListener("click", function () {
            var confirmed = window.confirm("Excluir usuario " + user.username + "?");
            if (!confirmed) {
              return;
            }
            apiRequest("DELETE", "/api/users/" + encodeURIComponent(user.username), null, function (err, res) {
              if (err) {
                appendLog("Erro ao excluir usuario: falha de rede.");
                return;
              }
              if (!res.ok) {
                appendLog("Erro ao excluir usuario: " + ((res.data && res.data.error) || ("HTTP " + res.status)));
                return;
              }
              appendLog("Usuario excluido: " + user.username);
              loadUsers();
            });
          });
        }
        actions.appendChild(deleteBtn);

        tdActions.appendChild(actions);
        tr.appendChild(tdActions);

        usersBody.appendChild(tr);
      });
    }

    function loadUsers() {
      if (!isAdmin || !usersBody) {
        return;
      }

      apiRequest("GET", "/api/users", null, function (err, res) {
        if (err) {
          appendLog("Erro ao carregar usuarios.");
          return;
        }
        if (!res.ok) {
          appendLog("Erro ao listar usuarios: " + ((res.data && res.data.error) || ("HTTP " + res.status)));
          return;
        }
        renderUsers(res.data.users || []);
      });
    }

    function startPolling(jobId) {
      stopPolling();
      pollingTimer = setInterval(function () {
        apiRequest("GET", "/api/status/" + encodeURIComponent(jobId), null, function (err, res) {
          if (err) {
            stopPolling();
            setBusy(false);
            appendLog("Erro no polling: " + err.message);
            return;
          }

          var data = res.data || {};
          if (!res.ok) {
            stopPolling();
            setBusy(false);
            appendLog("Erro no polling: " + (data.error || ("HTTP " + res.status)));
            return;
          }

          updateProgress(data);
          renderLogs(data.logs || []);

          if (data.status === "done") {
            stopPolling();
            setBusy(false);
            renderPreview((data.result && data.result.success_rows) || []);
            updateSummary((data.result && data.result.summary) || {});
            loadLotes();
          } else if (data.status === "failed") {
            stopPolling();
            setBusy(false);
            appendLog("Falha geral: " + (data.error || "sem detalhes"));
          }
        });
      }, 1200);
    }

    processBtn.addEventListener("click", function () {
      if (!fileInput.files || !fileInput.files.length) {
        appendLog("Selecione ao menos um PDF.");
        return;
      }

      resetUI();
      setBusy(true);

      var formData = new FormData();
      var i;
      for (i = 0; i < fileInput.files.length; i += 1) {
        formData.append("files", fileInput.files[i]);
      }

      apiRequest("POST", "/api/process", formData, function (err, res) {
        if (err) {
          appendLog("Erro: sem conexao com o backend.");
          appendLog("Abra exatamente: http://127.0.0.1:5000");
          setBusy(false);
          return;
        }

        var data = res.data || {};
        if (!res.ok) {
          appendLog("Erro: " + (data.error || ("HTTP " + res.status)));
          setBusy(false);
          return;
        }

        appendLog("Job iniciado: " + data.job_id);
        startPolling(data.job_id);
      });
    });

    if (isAdmin && userCreateForm) {
      userCreateForm.addEventListener("submit", function (event) {
        event.preventDefault();

        var username = byId("newUsername").value.trim();
        var password = byId("newPassword").value.trim();
        var flows = getCheckedValues("input[name='permFlow']");

        apiRequest("POST", "/api/users", JSON.stringify({
          username: username,
          password: password,
          flows: flows,
        }), function (err, res) {
          if (err) {
            appendLog("Erro ao criar usuario: falha de rede.");
            return;
          }
          if (!res.ok) {
            appendLog("Erro ao criar usuario: " + ((res.data && res.data.error) || ("HTTP " + res.status)));
            return;
          }

          appendLog("Usuario criado com sucesso: " + username);
          userCreateForm.reset();
          var defaultCheck = document.querySelector("input[name='permFlow'][value='despesas']");
          if (defaultCheck) {
            defaultCheck.checked = true;
          }
          loadUsers();
        });
      });
    }

    if (isAdmin && userEditForm) {
      userEditForm.addEventListener("submit", function (event) {
        event.preventDefault();
        if (!editUsername) {
          return;
        }

        var username = editUsername.value;
        var existing = findUserByUsername(username);
        if (!existing) {
          appendLog("Usuario nao encontrado para edicao.");
          return;
        }

        var payload = {};
        var flows = getCheckedValues("input[name='editPermFlow']");
        if (!existing.is_admin) {
          payload.flows = flows;
        }
        if (editPassword && editPassword.value.trim()) {
          payload.password = editPassword.value.trim();
        }

        apiRequest("PUT", "/api/users/" + encodeURIComponent(username), JSON.stringify(payload), function (err, res) {
          if (err) {
            appendLog("Erro ao editar usuario: falha de rede.");
            return;
          }
          if (!res.ok) {
            appendLog("Erro ao editar usuario: " + ((res.data && res.data.error) || ("HTTP " + res.status)));
            return;
          }

          appendLog("Usuario atualizado: " + username);
          hideUserEditForm();
          loadUsers();
        });
      });
    }

    if (cancelEditUserBtn) {
      cancelEditUserBtn.addEventListener("click", function () {
        hideUserEditForm();
      });
    }

    if (changePasswordForm) {
      changePasswordForm.addEventListener("submit", function (event) {
        event.preventDefault();
        setChangePasswordMessage("", false);

        var currentPass = currentPasswordField ? currentPasswordField.value.trim() : "";
        var newPass = newOwnPasswordField ? newOwnPasswordField.value.trim() : "";
        var confirmPass = confirmOwnPasswordField ? confirmOwnPasswordField.value.trim() : "";

        if (!currentPass || !newPass || !confirmPass) {
          setChangePasswordMessage("Preencha todos os campos de senha.", true);
          return;
        }
        if (newPass !== confirmPass) {
          setChangePasswordMessage("A confirmacao da nova senha nao confere.", true);
          return;
        }

        apiRequest("POST", "/api/change-password", JSON.stringify({
          current_password: currentPass,
          new_password: newPass,
        }), function (err, res) {
          if (err) {
            setChangePasswordMessage("Falha de rede ao trocar senha.", true);
            return;
          }
          if (!res.ok) {
            setChangePasswordMessage((res.data && res.data.error) || ("HTTP " + res.status), true);
            return;
          }
          if (changePasswordForm) {
            changePasswordForm.reset();
          }
          setChangePasswordMessage("Senha alterada com sucesso.", false);
        });
      });
    }

    refreshLotesBtn.addEventListener("click", loadLotes);
    if (clearLotesBtn) {
      clearLotesBtn.addEventListener("click", function () {
        var confirmed = window.confirm("Excluir todo o historico de lotes de teste e os arquivos gerados?");
        if (!confirmed) {
          return;
        }
        apiRequest("POST", "/api/lotes/clear", JSON.stringify({}), function (err, res) {
          if (err) {
            appendLog("Erro ao excluir historico: falha de rede.");
            return;
          }
          if (!res.ok) {
            appendLog("Erro ao excluir historico: " + ((res.data && res.data.error) || ("HTTP " + res.status)));
            return;
          }
          appendLog(
            "Historico limpo. Lotes removidos: " +
            String((res.data && res.data.removed_lotes) || 0) +
            " | Arquivos removidos: " +
            String((res.data && res.data.removed_files) || 0)
          );
          loadLotes();
        });
      });
    }

    apiRequest("GET", "/api/health", null, function (err, res) {
      if (err || !res.ok) {
        appendLog("Backend nao respondeu.");
        appendLog("Inicie o servidor e abra por http://127.0.0.1:5000.");
      } else {
        appendLog("Backend online. Pronto para processar.");
      }
    });

    loadLotes();
    loadUsers();
    appendLog("Frontend carregado. Pronto para processar.");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
