(function () {
  const STARS_KEY = "dpb_marked_important_v1";
  const WA_PHONE_KEY = "dpb_whatsapp_phone_v1";
  const CLOUD_ANALYZE_URL =
    "https://github.com/samimj9735262678-droid/daily-power-briefing/actions/workflows/analyze-important.yml";

  let currentReport = null;
  let currentFilter = "all";
  let searchQuery = "";
  let cloudAnalyses = [];
  let cachedWaMessage = "";

  const contentEl = document.getElementById("report-content");
  const metaEl = document.getElementById("brief-meta");
  const statusPill = document.getElementById("run-status");
  const archiveList = document.getElementById("archive-list");
  const sourceList = document.getElementById("source-list");
  const quotaBox = document.getElementById("ai-quota-box");
  const searchInput = document.getElementById("search-input");
  const starCountEl = document.getElementById("star-count");
  const waPhoneInput = document.getElementById("wa-phone-input");
  const waSendBtn = document.getElementById("wa-send-btn");
  const waCopyBtn = document.getElementById("wa-copy-btn");
  const waFeedback = document.getElementById("wa-feedback");

  function esc(str) {
    return String(str || "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function loadStars() {
    try {
      const raw = localStorage.getItem(STARS_KEY);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  function saveStars(stars) {
    try {
      localStorage.setItem(STARS_KEY, JSON.stringify(stars));
    } catch {
      // Ignore storage quota errors
    }
    updateStarCount(stars);
  }

  function updateStarCount(stars) {
    if (!starCountEl) return;
    const count = Object.keys(stars || loadStars()).length + cloudAnalyses.length;
    starCountEl.textContent = String(count);
  }

  function getUnifiedSections(r) {
    const s = r.sections || {};
    const pe = s.power_energy
      ? s.power_energy
      : [].concat(s.power_sector || [], s.energy_sector || []);
    return {
      power_energy: pe,
      business_economy: s.business_economy || [],
      international_relations: s.international_relations || [],
    };
  }

  function allCurrentArticles() {
    if (!currentReport) return [];
    const u = getUnifiedSections(currentReport);
    return [].concat(u.power_energy, u.business_economy, u.international_relations);
  }

  function buildInstantAnalysis(art) {
    const text = `${art.title || ""} ${art.background_context || ""} ${(art.summary_bullets || []).join(" ")}`.toLowerCase();
    const entities = [];
    const known = ["cerc", "cea", "mop", "mnre", "ntpc", "powergrid", "bess", "fdre", "almm", "iex", "dam", "rtm", "hvdc", "discom", "gail", "lng", "opec", "rbi", "sebi", "india", "china", "germany", "ukraine", "russia"];
    for (const k of known) {
      if (new RegExp(`\\b${k}\\b`, "i").test(text)) entities.push(k.toUpperCase());
    }
    let categoryLabel = "Sector / Market Development";
    let checklist = [
      "Verify headline figures against the original publisher link or official filing.",
      "Identify affected companies, states, or infrastructure corridors.",
      "Watch for follow-up announcements over the next 7 days.",
    ];
    if (/tender|bid|auction|awarded|tariff/.test(text)) {
      categoryLabel = "Tender / Auction / Market Transaction";
      checklist = [
        "Verify awarded tariff, capacity (MW/MWh), and contract tenure.",
        "Check commissioning deadline and viability gap funding (VGF) rules.",
        "Review technical specs (efficiency, peak-hour delivery, grid-forming requirements).",
      ];
    } else if (/regulation|order|approved|draft|deviation|policy|guideline/.test(text)) {
      categoryLabel = "Policy / Regulatory Development";
      checklist = [
        "Check effective date and which projects/entities are covered.",
        "Look for transition exemptions or grandfathering provisions.",
        "Note any comment deadline or public hearing schedule.",
      ];
    } else if (/oil|lng|gas|hormuz|sanction|opec|strike|bridge|war/.test(text)) {
      categoryLabel = "Energy Security / Geopolitical Event";
      checklist = [
        "Monitor crude oil, spot LNG, and shipping insurance trends over 3–7 days.",
        "Track Indian import exposure (refiners, gas-based generation, CGD).",
        "Check official advisories on supply-route disruptions.",
      ];
    }

    const titleTokens = (art.title || "")
      .toLowerCase()
      .split(/\W+/)
      .filter((t) => t.length >= 4 && !["with", "from", "that", "this", "over", "into", "india", "power", "energy"].includes(t));
    const related = allCurrentArticles()
      .filter((o) => o.url !== art.url)
      .filter((o) => {
        const ob = `${o.title} ${o.background_context || ""}`.toLowerCase();
        return titleTokens.filter((t) => ob.includes(t)).length >= 2;
      })
      .slice(0, 4);

    return { categoryLabel, entities: entities.slice(0, 8), checklist, related };
  }

  function matchesQuery(article) {
    if (!searchQuery) return true;
    const blob = [
      article.title,
      article.source_name,
      article.background_context,
      (article.key_figures || []).join(" "),
      (article.summary_bullets || []).join(" "),
      (article.relevant_mechanisms || []).join(" "),
    ]
      .join(" ")
      .toLowerCase();
    return blob.includes(searchQuery);
  }

  function renderArticle(a) {
    const stars = loadStars();
    const isStarred = Boolean(stars[a.url]);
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
          ${a.is_regulatory_order ? '<span class="badge reg">POLICY / ORDER</span>' : ""}
          <span class="badge ${confirmed ? "confirmed" : ""}">${esc(a.fact_status || "Reported")}</span>
          <span>${esc(a.source_name)} · ${esc(a.reliability)} · ${esc(a.published_at)}</span>
        </div>
        <h4><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></h4>
        ${a.background_context ? `<p class="context-p"><strong>Context:</strong> ${esc(a.background_context)}</p>` : ""}
        ${figures ? `<div class="figures-row"><strong>Key Figures:</strong> ${figures}</div>` : ""}
        <ul>${bullets}</ul>
        <div style="margin:8px 0;">${mechs}</div>
        <div class="card-actions">
          <a class="source-link" href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">Read original source →</a>
          <button type="button" class="star-btn ${isStarred ? "starred" : ""}" data-url="${esc(a.url)}">
            ${isStarred ? "★ Important (View Analysis)" : "☆ Mark Important & Analyze"}
          </button>
        </div>
      </article>`;
  }

  function renderImportantView() {
    const stars = loadStars();
    const starList = Object.values(stars);
    let html = `<h2 class="section-heading">★ Marked Important &amp; Deep Analysis</h2>`;
    html += `<div class="card muted" style="font-size:13px;">
      Mark any story with <strong>☆ Mark Important &amp; Analyze</strong> to get an instant structured breakdown (figures, entities, verification checklist &amp; related stories).
      For a permanent cloud-saved deep report (including cross-archive history &amp; optional Gemini Free-Tier analysis), tap <strong>Run Cloud Deep Analysis</strong> on any card below.
    </div>`;

    if (starList.length) {
      html += `<h3 class="sub-heading">Your Marked Stories on This Device (${starList.length})</h3>`;
      html += starList
        .map((a) => {
          const an = buildInstantAnalysis(a);
          const figs = (a.key_figures || []).map((f) => `<span class="badge fig">${esc(f)}</span>`).join(" ");
          const ents = an.entities.map((e) => `<span class="badge mech">${esc(e)}</span>`).join(" ");
          const checks = an.checklist.map((c) => `<li>${esc(c)}</li>`).join("");
          const relHtml = an.related.length
            ? `<ul>${an.related.map((r) => `<li><a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title)}</a></li>`).join("")}</ul>`
            : `<p class="muted" style="margin:4px 0;font-size:12.5px;">No other closely matching headline in today's briefing.</p>`;
          return `
            <article class="card analysis-card">
              <div class="article-meta">
                <span class="badge confirmed">INSTANT ANALYSIS</span>
                <span class="badge">${esc(an.categoryLabel)}</span>
                <span>${esc(a.source_name || "")} · ${esc(a.published_at || "")}</span>
              </div>
              <h4><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></h4>
              ${a.background_context ? `<p class="context-p"><strong>Summary:</strong> ${esc(a.background_context)}</p>` : ""}
              ${figs ? `<div class="figures-row"><strong>Key Figures:</strong> ${figs}</div>` : ""}
              ${ents ? `<div style="margin:6px 0;"><strong>Key Entities:</strong> ${ents}</div>` : ""}
              <div class="analysis-box"><strong>What to Verify / Next Steps:</strong><ul>${checks}</ul></div>
              <div style="margin-top:8px;font-size:13px;"><strong>Related Stories Today:</strong>${relHtml}</div>
              <div class="card-actions">
                <button type="button" class="cloud-analyze-btn" data-url="${esc(a.url)}">▶ Run Cloud Deep Analysis (copies details)</button>
                <button type="button" class="unstar-btn" data-url="${esc(a.url)}">Remove ★</button>
              </div>
            </article>`;
        })
        .join("");
    }

    if (cloudAnalyses.length) {
      html += `<h3 class="sub-heading">Saved Cloud Deep Analyses (${cloudAnalyses.length})</h3>`;
      html += cloudAnalyses
        .map(
          (ca) => `
          <article class="card analysis-card">
            <div class="article-meta">
              <span class="badge confirmed">CLOUD REPORT</span>
              <span class="badge">${esc(ca.story_type || "Deep Analysis")}</span>
              <span>${esc(ca.analyzed_at_ist || "")} · ${esc(ca.analysis_mode || "")}</span>
            </div>
            <h4><a href="${esc(ca.url)}" target="_blank" rel="noopener noreferrer">${esc(ca.title)}</a></h4>
            <p class="context-p">${esc(ca.executive_summary || "")}</p>
            <div class="analysis-box"><strong>Detailed Findings:</strong><ul>${(ca.detailed_findings || []).map((f) => `<li>${esc(f)}</li>`).join("")}</ul></div>
            ${(ca.verification_checklist || []).length ? `<div style="margin-top:8px;font-size:13px;"><strong>Verification Checklist:</strong><ul>${ca.verification_checklist.map((c) => `<li>${esc(c)}</li>`).join("")}</ul></div>` : ""}
            ${(ca.open_questions || []).length ? `<div style="margin-top:8px;font-size:13px;"><strong>Open Questions:</strong><ul>${ca.open_questions.map((q) => `<li>${esc(q)}</li>`).join("")}</ul></div>` : ""}
          </article>`
        )
        .join("");
    }

    if (!starList.length && !cloudAnalyses.length) {
      html += `<div class="card empty">No stories marked important yet. Tap <strong>☆ Mark Important &amp; Analyze</strong> on any briefing card!</div>`;
    }
    return html;
  }

  function bindCardButtons() {
    contentEl.querySelectorAll(".star-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const url = btn.dataset.url;
        const stars = loadStars();
        if (stars[url]) {
          // Jump straight to analysis tab
          currentFilter = "important";
          document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.filter === "important"));
          renderReport();
          return;
        }
        const found = allCurrentArticles().find((x) => x.url === url);
        if (found) {
          stars[url] = { ...found, marked_at: new Date().toISOString() };
          saveStars(stars);
          renderReport();
        }
      });
    });

    contentEl.querySelectorAll(".unstar-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const stars = loadStars();
        delete stars[btn.dataset.url];
        saveStars(stars);
        renderReport();
      });
    });

    contentEl.querySelectorAll(".cloud-analyze-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const stars = loadStars();
        const a = stars[btn.dataset.url];
        if (!a) return;
        const snippet = (a.background_context || (a.summary_bullets || []).join(" ")).slice(0, 900);
        const copyText = `article_title: ${a.title}\narticle_url: ${a.url}\narticle_source: ${a.source_name || ""}\npublished_at: ${a.published_at || ""}\narticle_snippet: ${snippet}`;
        try {
          await navigator.clipboard.writeText(copyText);
          btn.textContent = "Copied! Opening GitHub Workflow…";
        } catch {
          btn.textContent = "Opening GitHub Workflow…";
        }
        window.open(CLOUD_ANALYZE_URL, "_blank", "noopener,noreferrer");
      });
    });
  }

  function renderReport() {
    updateStarCount();
    if (!currentReport && currentFilter !== "important") return;

    if (currentFilter === "important") {
      contentEl.innerHTML = renderImportantView();
      bindCardButtons();
      return;
    }

    const r = currentReport;
    const c = r.counts || {};
    const unified = getUnifiedSections(r);
    const peCount = c.power_energy != null ? c.power_energy : unified.power_energy.length;
    const bizCount = c.business_economy != null ? c.business_economy : unified.business_economy.length;
    const irCount = c.international_relations != null ? c.international_relations : unified.international_relations.length;
    const targetP = r.target_pages || 10;
    const maxP = r.max_printable_pages || 12;
    const pagesText = r.estimated_pages ? `~${r.estimated_pages} pages (target ${targetP}, max ${maxP})` : "";

    metaEl.innerHTML = `
      <span><strong>Date:</strong> ${esc(r.date)} (D / D-1 Only)</span>
      <span><strong>Reading Time:</strong> ~${esc(r.reading_time_minutes)} min ${pagesText ? `· ${esc(pagesText)}` : ""}</span>
      <span><strong>Stories:</strong> ${esc(c.total_curated)}</span>
      <span><strong>Duplicates Removed:</strong> ${esc(c.duplicates_removed)}</span>
      <span><a href="reports/${esc(r.date)}.html" target="_blank" rel="noopener" style="color:#1d4ed8;font-weight:600;">Printable Edition (10–12p) →</a></span>`;

    let html = "";

    if (currentFilter === "all" || currentFilter === "executive") {
      const exec = (r.executive_brief || []).filter(matchesQuery);
      html += `<h2 class="section-heading">A. Top Headlines — D / D-1 (${exec.length})</h2>`;
      if (!exec.length) {
        html += `<div class="card muted">No headlines match the current filter.</div>`;
      } else {
        html += `<div class="card"><ol style="margin:0;padding-left:20px;">${exec
          .map(
            (a) =>
              `<li style="margin-bottom:8px;"><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;font-weight:600;text-decoration:none;">${esc(a.title)}</a> <span class="muted" style="font-size:12px;">(${esc(a.source_name)} · ${esc(a.published_at || "")})</span></li>`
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
      html += items.length ? items.map(renderArticle).join("") : `<div class="card muted">No matching items in D / D-1 window.</div>`;
    }

    if (currentFilter === "all" || currentFilter === "regulatory") {
      const regs = (r.regulatory_orders || []).filter(matchesQuery);
      html += `<h2 class="section-heading reg">Key Policy &amp; Regulatory News (${regs.length})</h2>`;
      html += regs.length ? regs.map(renderArticle).join("") : `<div class="card muted">No matching policy/regulatory items in D / D-1 window.</div>`;
    }

    if (currentFilter === "all" || currentFilter === "watch") {
      const watches = (r.what_to_watch || []).filter((w) => {
        if (!searchQuery) return true;
        return `${w.title} ${w.source} ${w.reason}`.toLowerCase().includes(searchQuery);
      });
      html += `<h2 class="section-heading energy">E. Upcoming Milestones &amp; Deadlines (${watches.length})</h2>`;
      html += `<div class="card"><ul style="margin:0;padding-left:18px;">${
        watches.length
          ? watches
              .map(
                (w) =>
                  `<li style="margin-bottom:7px;"><a href="${esc(w.url)}" target="_blank" rel="noopener noreferrer" style="color:#0f172a;font-weight:600;text-decoration:none;">${esc(w.title)}</a> <span class="muted" style="font-size:12px;">— ${esc(w.source)}</span><div style="font-size:12.5px;color:#475569;">${esc(w.reason)}</div></li>`
              )
              .join("")
          : '<li class="muted">No explicit upcoming milestones detected.</li>'
      }</ul></div>`;
    }

    contentEl.innerHTML = html;
    bindCardButtons();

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
      <div><strong>Summary Mode:</strong> ${esc(ai.mode === "gemini_free_tier" ? "Gemini Free Tier (" + ai.model + ")" : "Open-Source Extractive (₹0)")}</div>
      <div><strong>Window:</strong> D / D-1 Only (IST)</div>
      <div><strong>Length:</strong> ~${esc(r.total_words || 0)} words (${esc(pagesText || "≤12p")})</div>
      ${ai.daily_requests_total ? `<div><strong>Daily API Reqs:</strong> ${esc(ai.daily_requests_total)} / ${esc(ai.daily_requests_limit || 20)}</div>` : ""}
      <div class="muted" style="margin-top:4px;">${esc(ai.notice || "")}</div>`;

    const statuses = r.source_statuses || [];
    sourceList.innerHTML = statuses
      .map(
        (s) =>
          `<li><span>${esc(s.source_name)}${s.dropped_old ? ` <small class="muted">(-${esc(s.dropped_old)} old)</small>` : ""}</span><span class="status-dot ${esc(s.status)}">${esc(s.status.toUpperCase())} (${esc(s.kept_entries)})</span></li>`
      )
      .join("");
  }

  function normalizePhone(raw) {
    const d = String(raw || "").replace(/\D+/g, "");
    if (d.length === 10) return "91" + d;
    if (d.length === 12 && d.startsWith("91")) return d;
    return d.length >= 11 ? d : "";
  }

  function buildLocalWaText() {
    if (cachedWaMessage) return cachedWaMessage;
    if (!currentReport) return "";
    const c = currentReport.counts || {};
    const lines = [
      `*Daily Power & Energy Briefing — ${currentReport.date}*`,
      `D / D-1 Only | ${c.total_curated || 0} stories (~${currentReport.estimated_pages || 1} pages)`,
      "",
      "*Top Headlines:*",
    ];
    (currentReport.executive_brief || []).slice(0, 8).forEach((a, i) => {
      lines.push(`${i + 1}. ${a.title}`);
      if (a.url) lines.push(`   ${a.url}`);
    });
    lines.push("", `*Full Report:* ${window.location.href.split("#")[0]}`);
    return lines.join("\n");
  }

  async function loadWhatsAppText() {
    try {
      const res = await fetch("reports/whatsapp-latest.txt?t=" + Date.now());
      if (res.ok) cachedWaMessage = await res.text();
    } catch {
      cachedWaMessage = "";
    }
  }

  async function loadCloudAnalyses() {
    try {
      const res = await fetch("analyses/index.json?t=" + Date.now());
      if (!res.ok) return;
      const idx = await res.json();
      const entries = idx.analyses || [];
      const loaded = await Promise.all(
        entries.slice(0, 15).map(async (e) => {
          try {
            const r = await fetch(e.path + "?t=" + Date.now());
            return r.ok ? await r.json() : null;
          } catch {
            return null;
          }
        })
      );
      cloudAnalyses = loaded.filter(Boolean);
      updateStarCount();
    } catch {
      cloudAnalyses = [];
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
        btn.addEventListener("click", () => {
          currentFilter = "all";
          document.querySelectorAll(".chip").forEach((c) => c.classList.toggle("active", c.dataset.filter === "all"));
          loadReport(btn.dataset.path);
        });
      });
    } catch {
      archiveList.innerHTML = `<li class="muted">Archive unavailable.</li>`;
    }
  }

  // Restore saved WhatsApp number locally (never leaves user's device)
  if (waPhoneInput) {
    try {
      waPhoneInput.value = localStorage.getItem(WA_PHONE_KEY) || "";
    } catch {}
    waPhoneInput.addEventListener("input", () => {
      try {
        localStorage.setItem(WA_PHONE_KEY, waPhoneInput.value.trim());
      } catch {}
    });
  }

  if (waSendBtn) {
    waSendBtn.addEventListener("click", () => {
      const phone = normalizePhone(waPhoneInput ? waPhoneInput.value : "");
      if (!phone) {
        if (waFeedback) waFeedback.textContent = "Enter your 10-digit WhatsApp number above first.";
        return;
      }
      const msg = buildLocalWaText();
      if (!msg) {
        if (waFeedback) waFeedback.textContent = "Briefing is still loading…";
        return;
      }
      const ok = window.confirm("Open WhatsApp to send today's briefing summary to your own number? (Nothing is sent until you tap Send in WhatsApp.)");
      if (!ok) return;
      const url = `https://wa.me/${phone}?text=${encodeURIComponent(msg)}`;
      window.open(url, "_blank", "noopener,noreferrer");
      if (waFeedback) waFeedback.textContent = "Opened WhatsApp draft — review and tap Send.";
    });
  }

  if (waCopyBtn) {
    waCopyBtn.addEventListener("click", async () => {
      const msg = buildLocalWaText();
      if (!msg) return;
      try {
        await navigator.clipboard.writeText(msg);
        if (waFeedback) waFeedback.textContent = "WhatsApp briefing text copied!";
      } catch {
        if (waFeedback) waFeedback.textContent = "Could not access clipboard on this browser.";
      }
    });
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

  loadWhatsAppText();
  loadCloudAnalyses();
  loadArchive();
  loadReport("reports/latest.json");
})();
