(() => {
  "use strict";

  const SENSITIVE_COLUMNS = new Set(["email", "cpf", "telefone", "password_hash", "token"]);
  const SVG_NS = "http://www.w3.org/2000/svg";
  const HISTORY_KEY = "nl2sql_agent_history_v1";

  const state = {
    lastResult: null,
    chartType: "bar",
    xColIndex: 0,
    yColIndex: 1,
    history: [],
    schemaLoaded: false,
  };

  const els = {
    healthBadge: document.getElementById("health-badge"),
    healthText: document.getElementById("health-text"),
    form: document.getElementById("ask-form"),
    questionInput: document.getElementById("question-input"),
    submitBtn: document.getElementById("submit-btn"),
    btnLabel: document.querySelector("#submit-btn .btn-label"),
    spinner: document.querySelector("#submit-btn .spinner"),
    alertBanner: document.getElementById("alert-banner"),
    alertTitle: document.getElementById("alert-title"),
    alertStatus: document.getElementById("alert-status"),
    alertMessage: document.getElementById("alert-message"),
    emptyState: document.getElementById("empty-state"),
    resultsContainer: document.getElementById("results-container"),
    summaryText: document.getElementById("summary-text"),
    truncatedBadge: document.getElementById("truncated-badge"),
    tablesUsedRow: document.getElementById("tables-used-row"),
    kpiRows: document.getElementById("kpi-rows"),
    kpiAttempts: document.getElementById("kpi-attempts"),
    kpiLatency: document.getElementById("kpi-latency"),
    chartCard: document.getElementById("chart-card"),
    chartTitle: document.getElementById("chart-title"),
    chartXSelect: document.getElementById("chart-x-select"),
    chartYSelect: document.getElementById("chart-y-select"),
    chartTypeBar: document.getElementById("chart-type-bar"),
    chartTypeHbar: document.getElementById("chart-type-hbar"),
    chartContainer: document.getElementById("chart-container"),
    chartTooltip: document.getElementById("chart-tooltip"),
    tableFilter: document.getElementById("table-filter"),
    exportCsvBtn: document.getElementById("export-csv-btn"),
    thead: document.getElementById("result-thead"),
    tbody: document.getElementById("result-tbody"),
    sqlCode: document.getElementById("sql-code"),
    copySqlBtn: document.getElementById("copy-sql-btn"),
    historyCard: document.getElementById("history-card"),
    historyList: document.getElementById("history-list"),
    clearHistoryBtn: document.getElementById("clear-history-btn"),
    schemaToggleBtn: document.getElementById("schema-toggle-btn"),
    schemaCloseBtn: document.getElementById("schema-close-btn"),
    schemaDrawer: document.getElementById("schema-drawer"),
    drawerBackdrop: document.getElementById("drawer-backdrop"),
    schemaContent: document.getElementById("schema-content"),
  };

  function formatNumber(val) {
    if (typeof val !== "number" || !Number.isFinite(val)) {
      return String(val ?? "");
    }
    return new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 2 }).format(val);
  }

  function toNumeric(val) {
    if (typeof val === "number") return Number.isFinite(val) ? val : null;
    if (typeof val === "string" && val.trim() !== "") {
      const n = Number(val);
      return Number.isFinite(n) ? n : null;
    }
    return null;
  }

  function setLoading(loading) {
    els.submitBtn.disabled = loading;
    els.btnLabel.textContent = loading ? "Consultando..." : "Consultar";
    els.spinner.classList.toggle("hidden", !loading);
  }

  function hideAlert() {
    els.alertBanner.classList.add("hidden");
  }

  function showAlert(title, message, statusCode) {
    els.alertTitle.textContent = title;
    els.alertMessage.textContent = message;
    els.alertStatus.textContent = statusCode ? `HTTP ${statusCode}` : "";
    els.alertBanner.classList.remove("hidden");
  }

  async function checkHealth() {
    try {
      const res = await fetch("/health");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (data.database_exists) {
        els.healthBadge.className = "status-pill status-ok";
        els.healthText.textContent = `Online · ${data.dialect}`;
      } else {
        els.healthBadge.className = "status-pill status-error";
        els.healthText.textContent = "Banco não encontrado";
      }
    } catch {
      els.healthBadge.className = "status-pill status-error";
      els.healthText.textContent = "API indisponível";
    }
  }

  function detectColumnTypes(columns, rows) {
    const numericIndices = [];
    const labelIndices = [];
    columns.forEach((_, idx) => {
      if (rows.length === 0) {
        labelIndices.push(idx);
        return;
      }
      const nonNull = rows.map((r) => r[idx]).filter((v) => v !== null && v !== undefined);
      const isNumeric = nonNull.length > 0 && nonNull.every((v) => toNumeric(v) !== null);
      if (isNumeric) {
        numericIndices.push(idx);
      } else {
        labelIndices.push(idx);
      }
    });
    return { numericIndices, labelIndices };
  }

  function renderTable(columns, rows, filterText = "") {
    els.thead.innerHTML = "";
    els.tbody.innerHTML = "";

    const headerRow = document.createElement("tr");
    const { numericIndices } = detectColumnTypes(columns, rows);
    const numericSet = new Set(numericIndices);

    columns.forEach((col, idx) => {
      const th = document.createElement("th");
      th.textContent = col;
      if (numericSet.has(idx)) th.classList.add("num-cell");
      headerRow.appendChild(th);
    });
    els.thead.appendChild(headerRow);

    const normalizedFilter = filterText.trim().toLowerCase();
    const filtered = normalizedFilter
      ? rows.filter((row) =>
          row.some((cell) => String(cell ?? "").toLowerCase().includes(normalizedFilter))
        )
      : rows;

    if (filtered.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = Math.max(columns.length, 1);
      td.className = "muted";
      td.textContent = "Nenhuma linha encontrada.";
      tr.appendChild(td);
      els.tbody.appendChild(tr);
      return;
    }

    filtered.forEach((row) => {
      const tr = document.createElement("tr");
      row.forEach((cell, idx) => {
        const td = document.createElement("td");
        if (numericSet.has(idx)) {
          td.classList.add("num-cell");
          td.textContent = cell === null || cell === undefined ? "—" : formatNumber(toNumeric(cell));
        } else {
          td.textContent = cell === null || cell === undefined ? "—" : String(cell);
        }
        tr.appendChild(td);
      });
      els.tbody.appendChild(tr);
    });
  }

  function createSvgEl(tag, attrs = {}) {
    const el = document.createElementNS(SVG_NS, tag);
    Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
    return el;
  }

  function truncateLabel(text, maxLen = 16) {
    const s = String(text ?? "");
    return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
  }

  function attachTooltip(target, label, value) {
    target.style.cursor = "pointer";
    target.addEventListener("mouseenter", (evt) => {
      els.chartTooltip.textContent = `${label}: ${formatNumber(value)}`;
      els.chartTooltip.classList.remove("hidden");
      positionTooltip(evt);
    });
    target.addEventListener("mousemove", positionTooltip);
    target.addEventListener("mouseleave", () => {
      els.chartTooltip.classList.add("hidden");
    });
  }

  function positionTooltip(evt) {
    els.chartTooltip.style.left = `${evt.clientX + 12}px`;
    els.chartTooltip.style.top = `${evt.clientY - 28}px`;
  }

  function renderChart(result) {
    const { columns, rows } = result;
    const { numericIndices, labelIndices } = detectColumnTypes(columns, rows);

    if (rows.length === 0 || numericIndices.length === 0) {
      els.chartCard.classList.add("hidden");
      return;
    }

    els.chartCard.classList.remove("hidden");

    // Populate selectors
    els.chartXSelect.innerHTML = "";
    columns.forEach((col, idx) => {
      const opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = col;
      els.chartXSelect.appendChild(opt);
    });

    els.chartYSelect.innerHTML = "";
    numericIndices.forEach((idx) => {
      const opt = document.createElement("option");
      opt.value = String(idx);
      opt.textContent = columns[idx];
      els.chartYSelect.appendChild(opt);
    });

    if (!columns[state.xColIndex]) {
      state.xColIndex = labelIndices[0] ?? 0;
    }
    if (!numericIndices.includes(state.yColIndex)) {
      state.yColIndex = numericIndices[0];
    }

    els.chartXSelect.value = String(state.xColIndex);
    els.chartYSelect.value = String(state.yColIndex);
    const totalPoints = rows.length;
    const shownPoints = Math.min(totalPoints, 20);
    const suffix = totalPoints > 20 ? ` (exibindo ${shownPoints} de ${totalPoints})` : "";
    els.chartTitle.textContent = `${columns[state.yColIndex]} por ${columns[state.xColIndex]}${suffix}`;

    const points = rows.slice(0, 20).map((row) => ({
      label: String(row[state.xColIndex] ?? "—"),
      value: toNumeric(row[state.yColIndex]) ?? 0,
    }));
    const maxValue = Math.max(...points.map((p) => p.value), 1);

    els.chartContainer.innerHTML = "";
    if (state.chartType === "bar") {
      els.chartContainer.appendChild(buildVerticalBarSvg(points, maxValue));
    } else {
      els.chartContainer.appendChild(buildHorizontalBarSvg(points, maxValue));
    }
  }

  function buildVerticalBarSvg(points, maxValue) {
    const angledLabels = points.length > 5;
    const width = Math.max(680, points.length * 78 + 96);
    const height = angledLabels ? 320 : 280;
    const margin = { top: 24, right: 24, bottom: angledLabels ? 86 : 56, left: 74 };
    const plotW = width - margin.left - margin.right;
    const plotH = height - margin.top - margin.bottom;

    const svg = createSvgEl("svg", {
      viewBox: `0 0 ${width} ${height}`,
      class: "chart-svg",
    });
    if (points.length > 8) {
      svg.style.minWidth = `${width}px`;
    }

    const defs = createSvgEl("defs");
    const grad = createSvgEl("linearGradient", { id: "barGrad", x1: "0", y1: "0", x2: "0", y2: "1" });
    grad.appendChild(createSvgEl("stop", { offset: "0%", "stop-color": "#38bdf8" }));
    grad.appendChild(createSvgEl("stop", { offset: "100%", "stop-color": "#0284c7" }));
    defs.appendChild(grad);
    svg.appendChild(defs);

    // Horizontal gridlines
    for (let i = 0; i <= 4; i++) {
      const y = margin.top + (plotH / 4) * i;
      const tickVal = maxValue * (1 - i / 4);
      svg.appendChild(
        createSvgEl("line", {
          x1: margin.left,
          x2: width - margin.right,
          y1: y,
          y2: y,
          stroke: "#25324a",
          "stroke-dasharray": i === 4 ? "none" : "4 4",
        })
      );
      const label = createSvgEl("text", {
        x: margin.left - 8,
        y: y + 4,
        fill: "#93a4be",
        "font-size": 11,
        "text-anchor": "end",
      });
      label.textContent = formatNumber(Math.round(tickVal * 100) / 100);
      svg.appendChild(label);
    }

    const step = plotW / points.length;
    const barW = Math.min(48, step * 0.62);

    points.forEach((pt, idx) => {
      const barH = Math.max(2, (Math.max(pt.value, 0) / maxValue) * plotH);
      const x = margin.left + idx * step + (step - barW) / 2;
      const y = margin.top + plotH - barH;

      const rect = createSvgEl("rect", {
        x,
        y,
        width: barW,
        height: barH,
        rx: 6,
        fill: "url(#barGrad)",
      });
      attachTooltip(rect, pt.label, pt.value);
      svg.appendChild(rect);

      const labelX = x + barW / 2;
      const labelY = margin.top + plotH + (angledLabels ? 16 : 20);
      const xTextAttrs = angledLabels
        ? {
            x: labelX,
            y: labelY,
            fill: "#cfe0f5",
            "font-size": 11,
            "text-anchor": "end",
            transform: `rotate(-28 ${labelX} ${labelY})`,
          }
        : {
            x: labelX,
            y: labelY,
            fill: "#cfe0f5",
            "font-size": 11,
            "text-anchor": "middle",
          };
      const xText = createSvgEl("text", xTextAttrs);
      xText.textContent = truncateLabel(pt.label, angledLabels ? 16 : 14);
      svg.appendChild(xText);
    });

    return svg;
  }

  function buildHorizontalBarSvg(points, maxValue) {
    const width = 760;
    const rowH = 34;
    const margin = { top: 14, right: 80, bottom: 18, left: 165 };
    const height = margin.top + margin.bottom + points.length * rowH;
    const plotW = width - margin.left - margin.right;

    const svg = createSvgEl("svg", {
      viewBox: `0 0 ${width} ${height}`,
      class: "chart-svg",
    });

    points.forEach((pt, idx) => {
      const y = margin.top + idx * rowH;
      const barW = Math.max(4, (Math.max(pt.value, 0) / maxValue) * plotW);

      const lbl = createSvgEl("text", {
        x: margin.left - 10,
        y: y + 18,
        fill: "#cfe0f5",
        "font-size": 12,
        "text-anchor": "end",
      });
      lbl.textContent = truncateLabel(pt.label, 22);
      svg.appendChild(lbl);

      const bgRect = createSvgEl("rect", {
        x: margin.left,
        y: y + 5,
        width: plotW,
        height: 18,
        rx: 6,
        fill: "#172133",
      });
      svg.appendChild(bgRect);

      const rect = createSvgEl("rect", {
        x: margin.left,
        y: y + 5,
        width: barW,
        height: 18,
        rx: 6,
        fill: "#38bdf8",
      });
      attachTooltip(rect, pt.label, pt.value);
      svg.appendChild(rect);

      const valText = createSvgEl("text", {
        x: margin.left + barW + 8,
        y: y + 18,
        fill: "#93a4be",
        "font-size": 11,
      });
      valText.textContent = formatNumber(pt.value);
      svg.appendChild(valText);
    });

    return svg;
  }

  function renderResult(data) {
    state.lastResult = data;
    const { numericIndices, labelIndices } = detectColumnTypes(data.columns, data.rows);
    state.xColIndex = labelIndices[0] ?? 0;
    state.yColIndex = numericIndices[0] ?? 0;

    els.emptyState.classList.add("hidden");
    els.resultsContainer.classList.remove("hidden");

    els.summaryText.textContent = data.explanation;
    els.truncatedBadge.classList.toggle("hidden", !data.truncated);

    els.tablesUsedRow.innerHTML = "";
    (data.tables_used || []).forEach((tbl) => {
      const span = document.createElement("span");
      span.className = "badge badge-table";
      span.textContent = tbl;
      els.tablesUsedRow.appendChild(span);
    });

    els.kpiRows.textContent = formatNumber(data.row_count);
    els.kpiAttempts.textContent =
      data.attempts > 1 ? `${data.attempts} (self-corrected)` : String(data.attempts);
    els.kpiLatency.textContent = `${formatNumber(data.latency_ms)} ms`;

    els.sqlCode.textContent = data.sql;
    els.tableFilter.value = "";

    renderChart(data);
    renderTable(data.columns, data.rows);
  }

  function addToHistory(data) {
    const entry = {
      question: data.question,
      row_count: data.row_count,
      latency_ms: data.latency_ms,
      result: data,
    };
    state.history = [entry, ...state.history.filter((h) => h.question !== data.question)].slice(0, 6);
    try {
      localStorage.setItem(HISTORY_KEY, JSON.stringify(state.history));
    } catch {
      // ignore storage errors
    }
    renderHistory();
  }

  function loadHistory() {
    try {
      const raw = localStorage.getItem(HISTORY_KEY);
      if (raw) state.history = JSON.parse(raw);
    } catch {
      state.history = [];
    }
    renderHistory();
  }

  function renderHistory() {
    els.historyList.innerHTML = "";
    if (!state.history.length) {
      els.historyCard.classList.add("hidden");
      return;
    }
    els.historyCard.classList.remove("hidden");
    state.history.forEach((entry) => {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "history-item";

      const q = document.createElement("span");
      q.textContent = entry.question;

      const meta = document.createElement("span");
      meta.className = "history-meta";
      meta.textContent = `${entry.row_count} linhas · ${formatNumber(entry.latency_ms)} ms`;

      btn.appendChild(q);
      btn.appendChild(meta);
      btn.addEventListener("click", () => {
        els.questionInput.value = entry.question;
        hideAlert();
        renderResult(entry.result);
      });
      li.appendChild(btn);
      els.historyList.appendChild(li);
    });
  }

  async function submitQuestion(question) {
    const trimmed = question.trim();
    if (trimmed.length < 3) {
      showAlert("Pergunta muito curta", "Digite pelo menos 3 caracteres.", 422);
      return;
    }

    hideAlert();
    setLoading(true);
    try {
      const res = await fetch("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: trimmed }),
      });

      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        const detail =
          typeof body.detail === "string"
            ? body.detail
            : "Não foi possível processar a solicitação.";
        const titleMap = {
          400: "Consulta bloqueada ou inválida",
          422: "Pergunta não respondível ou inválida",
          502: "Erro no provedor de IA",
          503: "Serviço não configurado",
        };
        showAlert(titleMap[res.status] || "Erro na consulta", detail, res.status);
        return;
      }

      renderResult(body);
      addToHistory(body);
    } catch {
      showAlert("Erro de conexão", "Não foi possível conectar à API local.", null);
    } finally {
      setLoading(false);
    }
  }

  async function openSchemaDrawer() {
    els.schemaDrawer.classList.remove("hidden");
    els.drawerBackdrop.classList.remove("hidden");
    if (state.schemaLoaded) return;

    els.schemaContent.innerHTML = '<p class="muted">Carregando schema...</p>';
    try {
      const res = await fetch("/schema");
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      renderSchema(data.schema || "");
      state.schemaLoaded = true;
    } catch {
      els.schemaContent.innerHTML =
        '<p class="muted">Não foi possível carregar o schema. Verifique se o banco foi inicializado.</p>';
    }
  }

  function closeSchemaDrawer() {
    els.schemaDrawer.classList.add("hidden");
    els.drawerBackdrop.classList.add("hidden");
  }

  function renderSchema(schemaText) {
    els.schemaContent.innerHTML = "";
    const lines = schemaText.split("\n").filter((l) => l.trim().startsWith("Table "));
    if (lines.length === 0) {
      els.schemaContent.innerHTML = '<p class="muted">Nenhuma tabela encontrada.</p>';
      return;
    }

    lines.forEach((line) => {
      const match = line.match(/^Table\s+([^:]+):\s*(.+)$/);
      if (!match) return;
      const [, tableName, colsRaw] = match;

      const card = document.createElement("div");
      card.className = "schema-table-card";

      const title = document.createElement("h3");
      title.textContent = tableName.trim();
      card.appendChild(title);

      const list = document.createElement("ul");
      list.className = "schema-col-list";

      colsRaw.split(/,\s*(?=[a-zA-Z_])/).forEach((colEntry) => {
        const colMatch = colEntry.trim().match(/^([^\s(]+)\s*\((.+)\)$/);
        const name = colMatch ? colMatch[1] : colEntry.trim();
        const type = colMatch ? colMatch[2] : "";

        const li = document.createElement("li");
        li.className = "schema-col-item";

        const nameSpan = document.createElement("span");
        nameSpan.className = "schema-col-name";
        nameSpan.textContent = name;

        const right = document.createElement("span");
        if (SENSITIVE_COLUMNS.has(name.toLowerCase())) {
          const badge = document.createElement("span");
          badge.className = "badge badge-sensitive";
          badge.textContent = "🔒 bloqueada";
          right.appendChild(badge);
        } else {
          const typeSpan = document.createElement("span");
          typeSpan.className = "schema-col-type";
          typeSpan.textContent = type;
          right.appendChild(typeSpan);
        }

        li.appendChild(nameSpan);
        li.appendChild(right);
        list.appendChild(li);
      });

      card.appendChild(list);
      els.schemaContent.appendChild(card);
    });
  }

  function exportCsv() {
    if (!state.lastResult) return;
    const { columns, rows } = state.lastResult;
    const escapeCell = (v) => {
      const s = v === null || v === undefined ? "" : String(v);
      return `"${s.replaceAll('"', '""')}"`;
    };
    const csv = [columns.map(escapeCell).join(","), ...rows.map((r) => r.map(escapeCell).join(","))].join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "nl2sql_resultado.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  // Event listeners
  els.form.addEventListener("submit", (evt) => {
    evt.preventDefault();
    submitQuestion(els.questionInput.value);
  });

  els.questionInput.addEventListener("keydown", (evt) => {
    if ((evt.ctrlKey || evt.metaKey) && evt.key === "Enter") {
      evt.preventDefault();
      submitQuestion(els.questionInput.value);
    }
  });

  document.querySelectorAll(".chip[data-question]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const q = chip.getAttribute("data-question") || "";
      els.questionInput.value = q;
      submitQuestion(q);
    });
  });

  els.chartXSelect.addEventListener("change", () => {
    state.xColIndex = Number(els.chartXSelect.value);
    if (state.lastResult) renderChart(state.lastResult);
  });

  els.chartYSelect.addEventListener("change", () => {
    state.yColIndex = Number(els.chartYSelect.value);
    if (state.lastResult) renderChart(state.lastResult);
  });

  els.chartTypeBar.addEventListener("click", () => {
    state.chartType = "bar";
    els.chartTypeBar.classList.add("active");
    els.chartTypeHbar.classList.remove("active");
    if (state.lastResult) renderChart(state.lastResult);
  });

  els.chartTypeHbar.addEventListener("click", () => {
    state.chartType = "hbar";
    els.chartTypeHbar.classList.add("active");
    els.chartTypeBar.classList.remove("active");
    if (state.lastResult) renderChart(state.lastResult);
  });

  els.tableFilter.addEventListener("input", () => {
    if (state.lastResult) {
      renderTable(state.lastResult.columns, state.lastResult.rows, els.tableFilter.value);
    }
  });

  els.exportCsvBtn.addEventListener("click", exportCsv);

  els.copySqlBtn.addEventListener("click", async () => {
    if (!state.lastResult) return;
    try {
      await navigator.clipboard.writeText(state.lastResult.sql);
      els.copySqlBtn.textContent = "Copiado!";
      setTimeout(() => {
        els.copySqlBtn.textContent = "Copiar SQL";
      }, 1500);
    } catch {
      els.copySqlBtn.textContent = "Falha ao copiar";
    }
  });

  els.clearHistoryBtn.addEventListener("click", () => {
    state.history = [];
    localStorage.removeItem(HISTORY_KEY);
    renderHistory();
  });

  els.schemaToggleBtn.addEventListener("click", openSchemaDrawer);
  els.schemaCloseBtn.addEventListener("click", closeSchemaDrawer);
  els.drawerBackdrop.addEventListener("click", closeSchemaDrawer);

  // Init
  checkHealth();
  loadHistory();
})();
