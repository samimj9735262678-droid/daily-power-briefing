(function () {
  let currentReport = null;
  let currentFilter = "all";
  let searchQuery = "";

  const contentEl = document.getElementById("report-content");
  const metaEl = document.getElementById("brief-meta");
  const statusPill = document.getElementById("run-status");
  const archiveList = document.getElementById("archive-list");
  const sourceList = document.getElementById("source-list");
  const quotaBox = document.getElementById("ai-quota-box");
  const searchInput = document.getElementById("search-input");

  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getUnifiedSections(r) {
    const s = r.sections || {};
    // Backward compatibility with legacy reports that split power_sector + energy_sector
    const pe = s.power_energy
      ? s.power_energy
      : [].concat(s.power_sector || [], s.energy_sector || []);
    return {
      power_energy: pe,
      business_economy: s.business_economy || [],
      international_relations: s.international_relations || [],
    };
  }

  function matchesQuery(article) {
    if (!searchQuery) return true;
    const blob = [
      article.title,
      article.source_name,
      article.background_context,
      (article.key_figures || []).join(" "),
      (article.summary_bullets || []).join(" "),
      article.why_it_matters,
      article.erldc_implications,
      (article.relevant_mechanisms || []).join(" "),
    ]
      .join(" ")
      .toLowerCase();
    return blob.includes(searchQuery);
  }

  function renderArticle(a) {
    const confirmed = String(a.fact_status || "").includes("Confirmed");
    const bullets = (a.summary_bullets || []).map((b) => `<li>${esc(b)}</li>`).join("");
    const mechs = (a.relevant_mechanisms || [])
      .map((m) => `<span class="badge mech">${esc(m)}</span>`)
      .join(" ");
    const figures = (a.key_figures || [])
      .map((f) => `<span class="badge fig">${esc(f)}</span>`)
      .join(" ");
    return `
      <article class="card">
        <div class="article-meta">
          ${a.is_regulatory_order ? '<span class="badge reg">REGULATORY ORDER</span>' : ""}
          <span class="badge ${confirmed ? "confirmed" : ""}">${esc(a.fact_status || "Reported")}</span>
          <span>${esc(a.source_name)} · ${esc(a.reliability)} · ${esc(a.published_at)}</span>
        </div>
        <h4><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></h4>
        ${a.background_context ? `<p class="context-p"><strong>Context:</strong> ${esc(a.background_context)}</p>` : ""}
        ${figures ? `<div class="figures-row"><strong>Key Figures:</strong> ${figures}</div>` : ""}
        <ul>${bullets}</ul>
        <p style="margin:6px 0;font-size:13.5px;"><strong>Why it matters:</strong> ${esc(a.why_it_matters)}</p>
        ${a.erldc_implications ? `<div class="erldc-box"><strong>ERLDC / GRID-INDIA:</strong> ${esc(a.erldc_implications)}</div>` : ""}
        <div style="margin:8px 0;">${mechs}</div>
        <a class="source-link" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">Read original source →</a>
      </article>`;
  }

  function renderReport() {
    if (!currentReport) return;
    const r = currentReport;
    const c = r.counts || {};
    const unified = getUnifiedSections(r);
    const peCount = c.power_energy != null ? c.power_energy : unified.power_energy.length;
    const bizCount = c.business_economy != null ? c.business_economy : unified.business_economy.length;
    const irCount = c.international_relations != null ? c.international_relations : unified.international_relations.length;
    const pagesText = r.estimated_pages ? `~${r.estimated_pages}/${r.max_printable_pages || 10} pages` : "";

    metaEl.innerHTML = `
      <span><strong>Date:</strong> ${esc(r.date)}</span>
      <span><strong>Reading Time:</strong> ~${esc(r.reading_time_minutes)} min ${pagesText ? `(${esc(pagesText)})` : ""}</span>
      <span><strong>Stories:</strong> ${esc(c.total_curated)}</span>
      <span><strong>Reg Orders:</strong> ${esc(c.regulatory_orders)}</span>
      <span><strong>Duplicates Removed:</strong> ${esc(c.duplicates_removed)}</span>
      <span><a href="reports/${esc(r.date)}.html" target="_blank" rel="noopener" style="color:#1d4ed8;font-weight:600;">Printable 10-Page HTML →</a></span>`;

    let html = "";

    if (currentFilter === "all" || currentFilter === "executive") {
      const exec = (r.executive_brief || []).filter(matchesQuery);
      html += `<h2 class="section-heading">A. Executive Brief (${exec.length})</h2>`;
      if (!exec.length) {
        html += `<div class="card muted">No executive items match the current filter.</div>`;
      } else {
        html += `<div class="card"><ol style="margin:0;padding-left:20px;">${exec
          .map(
            (a) =>
              `<li style="margin-bottom:8px;"><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;font-weight:600;text-decoration:none;">${esc(a.title)}</a> <span class="muted" style="font-size:12px;">(${esc(a.source_name)})</span><div style="font-size:13px;color:#334155;">${esc(a.why_it_matters)}</div></li>`
          )
          .join("")}</ol></div>`;
      }
    }

    const sectionSpecs = [
      ["power_energy", "B. Power & Energy Sector (70% Priority)", "power"],
      ["business_economy", "C. Business & Economy (18% Priority)", "biz"],
      ["international_relations", "D. International Relations (12% Priority)", "ir"],
    ];

    for (const [key, title, cls] of sectionSpecs) {
      if (currentFilter !== "all" && currentFilter !== key) continue;
      const items = (unified[key] || []).filter(matchesQuery);
      html += `<h2 class="section-heading ${cls}">${esc(title)} (${items.length})</h2>`;
      html += items.length ? items.map(renderArticle).join("") : `<div class="card muted">No matching items in this section.</div>`;
    }

    if (currentFilter === "all" || currentFilter === "regulatory") {
      const regs = (r.regulatory_orders || []).filter(matchesQuery);
      html += `<h2 class="section-heading reg">CERC / CEA / MoP / MNRE Orders &amp; Consultations (${regs.length})</h2>`;
      html += regs.length ? regs.map(renderArticle).join("") : `<div class="card muted">No matching regulatory orders today.</div>`;
    }

    if (currentFilter === "all" || currentFilter === "watch") {
      const watches = (r.what_to_watch || []).filter((w) => {
        if (!searchQuery) return true;
        return `${w.title} ${w.source} ${w.reason}`.toLowerCase().includes(searchQuery);
      });
      html += `<h2 class="section-heading energy">E. What to Watch (${watches.length})</h2>`;
      html += `<div class="card"><ul style="margin:0;padding-left:18px;">${
        watches.length
          ? watches
              .map(
                (w) =>
                  `<li style="margin-bottom:7px;"><a href="${esc(w.url)}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;font-weight:600;text-decoration:none;">${esc(w.title)}</a> <span class="muted" style="font-size:12px;">— ${esc(w.source)}</span><div style="font-size:12.5px;color:#475569;">${esc(w.reason)}</div></li>`
              )
              .join("")
          : '<li class="muted">No matching upcoming milestones detected.</li>'
      }</ul></div>`;
    }

    contentEl.innerHTML = html;

    const shareBar = document.getElementById("share-bar");
    if (shareBar) {
      const total = Math.max(peCount + bizCount + irCount, 1);
      const segments = [
        ["Power & Energy", peCount, "#0f766e"],
        ["Business", bizCount, "#1d4ed8"],
        ["IR", irCount, "#6d28d9"],
      ];
      shareBar.innerHTML = `
        <div class="share-track">${segments
          .map(
            ([label, count, color]) =>
              count > 0
                ? `<span class="share-seg" style="width:${((count / total) * 100).toFixed(1)}%;background:${color};" title="${esc(label)}: ${esc(count)} stories (${Math.round((count / total) * 100)}%)"></span>`
                : ""
          )
          .join("")}</div>
        <div class="share-legend">${segments
          .map(
            ([label, count, color]) =>
              `<span><i style="background:${color};"></i>${esc(label)} ${esc(count)} (${Math.round((count / total) * 100)}%)</span>`
          )
          .join("")}</div>`;
    }

    const ai = r.ai_meta || {};
    quotaBox.innerHTML = `
      <div><strong>AI Mode:</strong> ${esc(ai.mode === "gemini_free_tier" ? "Gemini Free Tier (" + ai.model + ")" : "Enhanced Extractive Fallback")}</div>
      <div><strong>Daily API Reqs:</strong> ${esc(ai.daily_requests_total || 0)} / ${esc(ai.daily_requests_limit || 20)} (₹0 cap)</div>
      ${ai.excerpts_enriched ? `<div><strong>Public Excerpts Enriched:</strong> ${esc(ai.excerpts_enriched)}</div>` : ""}
      ${ai.articles_cached ? `<div><strong>Cache Hits:</strong> ${esc(ai.articles_cached)}</div>` : ""}
      <div class="muted" style="margin-top:4px;">${esc(ai.notice || "")}</div>`;

    const statuses = r.source_statuses || [];
    sourceList.innerHTML = statuses
      .map(
        (s) =>
          `<li><span>${esc(s.source_name)}${s.used_fallback ? ' <small class="muted">(fallback)</small>' : ""}</span><span class="status-dot ${esc(s.status)}">${esc(s.status.toUpperCase())} (${esc(s.kept_entries)})</span></li>`
      )
      .join("");
  }

  async function loadStatus() {
    const emailBox = document.getElementById("email-status-box");
    if (!emailBox) return;
    try {
      const res = await fetch("status.json?t=" + Date.now());
      if (!res.ok) throw new Error("No status");
      const st = await res.json();
      const em = st.email_result || {};
      const label = em.sent ? "Delivered" : em.skipped ? "Skipped" : "Pending / Failed";
      const note = em.reason || (em.message_id ? "Message ID: " + em.message_id : "");
      emailBox.innerHTML = `<div><strong>Gmail Delivery:</strong> ${esc(label)}</div><div class="muted" style="margin-top:3px;">${esc(note)}</div>`;
    } catch {
      emailBox.innerHTML = `<div><strong>Gmail Delivery:</strong> Unavailable</div>`;
    }
  }

  async function loadReport(path) {
    try {
      const res = await fetch(path + "?t=" + Date.now());
      if (!res.ok) throw new Error("Report not found");
      currentReport = await res.json();
      statusPill.textContent = "Last run: " + currentReport.generated_at_ist;
      renderReport();
    } catch (err) {
      contentEl.innerHTML = `<div class="card empty">No briefing published yet. Tap "Run Now (Mobile)" above to generate your first report.</div>`;
      statusPill.textContent = "Awaiting first run";
    }
  }

  async function loadArchive() {
    try {
      const res = await fetch("reports/index.json?t=" + Date.now());
      if (!res.ok) throw new Error("No archive");
      const data = await res.json();
      const reports = data.reports || [];
      if (!reports.length) {
        archiveList.innerHTML = `<li class="muted">No archived reports yet.</li>`;
        return;
      }
      archiveList.innerHTML = reports
        .slice(0, 30)
        .map(
          (r) =>
            `<li><button data-path="${esc(r.json_path)}">${esc(r.date)}</button><span class="muted">${esc(r.total_curated)} items · ${esc(r.estimated_pages ? r.estimated_pages + "p" : r.reading_time_minutes + "m")}</span></li>`
        )
        .join("");
      archiveList.querySelectorAll("button").forEach((btn) => {
        btn.addEventListener("click", () => loadReport(btn.dataset.path));
      });
    } catch {
      archiveList.innerHTML = `<li class="muted">Archive unavailable.</li>`;
    }
  }

  document.querySelectorAll(".chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      document.querySelectorAll(".chip").forEach((c) => c.classList.remove("active"));
      chip.classList.add("active");
      currentFilter = chip.dataset.filter;
      renderReport();
    });
  });

  searchInput.addEventListener("input", (e) => {
    searchQuery = e.target.value.trim().toLowerCase();
    renderReport();
  });

  loadStatus();
  loadArchive();
  loadReport("reports/latest.json");
})();
