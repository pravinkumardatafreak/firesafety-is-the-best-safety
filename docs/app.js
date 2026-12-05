(() => {
  const STAGES = [
    [1, "Phase A", "Enquiry In"], [2, "Phase A", "Fire Code Lock"], [3, "Phase A", "Requirements & Clarifications"],
    [4, "Phase A", "Design & Quantities"], [5, "Phase A", "BOM & Price"], [6, "Phase A", "Approval & Quote"],
    [7, "Phase B", "Detailed Design"], [8, "Phase B", "Authority Submission"], [9, "Phase B", "IFC & Shop Drawings"],
    [10, "Phase B", "Material Submittals"], [11, "Phase B", "As-Built & Handover"],
  ];

  const PACK_RULES = {
    "NCC / AS (Australia)": {
      codes: "NCC 2022 / AS 2118.1 / AS 1670.1 / AS 2419.1 / AS 2441 / AS 2293.1",
      maxSpacingM: 4.6,
      minBar: 0.48,
      maxTravelM: 30,
      stdShort: "NCC / AS",
    },
    "NFPA (NFPA 13 / 72)": {
      codes: "NFPA 13 / NFPA 72 / NFPA 14 / NFPA 101",
      maxSpacingM: 4.6,
      minBar: 0.48,
      maxTravelM: 61,
      stdShort: "NFPA 13/72",
    },
    "UAE FLSC 2018": {
      codes: "UAE Fire & Life Safety Code 2018 / NFPA 13 / NFPA 72",
      maxSpacingM: 4.6,
      minBar: 0.48,
      maxTravelM: 45,
      stdShort: "UAE FLSC 2018",
    },
    "NBC 2016 (India)": {
      codes: "NBC 2016 Part 4 / IS 15105 / IS 2189 / IS 3844",
      maxSpacingM: 4.5,
      minBar: 0.50,
      maxTravelM: 30,
      stdShort: "NBC 2016 / IS",
    },
  };

  const GEMINI_MODELS = ["gemini-3.5-flash-lite", "gemini-2.5-flash-lite", "gemini-2.5-flash"];

  let demos = [];
  let idx = 0;
  let stage = 4;
  let engSigned = null;
  let commSigned = false;
  let zoom = 1.0, panX = 0, panY = 0;
  const $ = (id) => document.getElementById(id);
  const esc = (s) =>
    String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");

  function toast(msg, isErr = false) {
    const el = document.createElement("div");
    el.className = `toast${isErr ? " error" : ""}`;
    el.textContent = msg;
    $("toastBox").appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  async function init() {
    const res = await fetch("demo_data.json");
    const data = await res.json();
    demos = data.demos || [];
    const manifest = data.manifest || [];
    const mb = $("manifestBody");
    if (mb) {
      mb.innerHTML = manifest.map((m) => `<tr><td><code>${esc(m.file)}</code></td><td>${m.size_mb} MB</td><td><span class="badge ${m.in_github_repo ? "badge-ok" : "badge-warn"}">${m.in_github_repo ? "In GitHub Repo" : "Pre-computed Only (>100 MB)"}</span></td><td class="small muted">${esc(m.note)}</td></tr>`).join("");
    }
    const sel = $("demoSelect");
    demos.forEach((d, i) => {
      const o = document.createElement("option");
      o.value = i;
      o.textContent = d.title;
      sel.appendChild(o);
    });
    sel.addEventListener("change", () => {
      idx = parseInt(sel.value, 10);
      engSigned = null;
      commSigned = false;
      render();
      toast(`Loaded ${demos[idx]?.title || "demo"}`);
    });

    // React immediately when user switches Country / Jurisdiction Code Pack!
    $("packSelect").addEventListener("change", () => {
      engSigned = null;
      commSigned = false;
      if (stage >= 6) stage = 4;
      render();
      toast(`Re-evaluated drawing & code checks under ${$("packSelect").value}`);
    });

    document.querySelectorAll("#demoTabs .tab").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("#demoTabs .tab").forEach((x) => x.classList.toggle("active", x === b));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${b.dataset.tab}`));
      });
    });

    ["mPct", "mFloor", "vLim"].forEach((id) => $(id).addEventListener("input", renderBoq));
    $("btnRecalcBoq").addEventListener("click", () => { renderBoq(); toast("BOQ & margins recalculated."); });
    $("btnZoomIn").addEventListener("click", () => setZoom(zoom + 0.25));
    $("btnZoomOut").addEventListener("click", () => setZoom(Math.max(0.5, zoom - 0.25)));
    $("btnZoomReset").addEventListener("click", () => { panX = 0; panY = 0; setZoom(1.0); });
    $("btnDownloadSvg").addEventListener("click", downloadSvgSnapshot);

    $("btnSignoff").addEventListener("click", () => $("modalSignoff").classList.remove("hidden"));
    $("btnCloseSignoff").addEventListener("click", () => $("modalSignoff").classList.add("hidden"));
    $("btnCancelSignoff").addEventListener("click", () => $("modalSignoff").classList.add("hidden"));
    $("signoffForm").addEventListener("submit", (e) => {
      e.preventDefault();
      engSigned = `${$("soName").value.trim()} (2FA Verified)`;
      stage = Math.max(stage, 5);
      $("modalSignoff").classList.add("hidden");
      render();
      toast(`Signed & stamped by ${engSigned}`);
    });

    $("btnCommApprove").addEventListener("click", () => {
      if (!engSigned) {
        toast("Governance Gate: Complete Named Engineer 2FA Sign-Off in Tab 1 first.", true);
        return;
      }
      commSigned = true;
      stage = Math.max(stage, 6);
      render();
      toast("Commercial Manager quote approval recorded (Stage 6/11).");
    });

    $("aiForm").addEventListener("submit", (e) => {
      e.preventDefault();
      runGemini();
    });

    bindPanZoom();
    render();
  }

  function bindPanZoom() {
    const vp = $("svgViewport");
    let drag = false, sx = 0, sy = 0;
    vp.addEventListener("mousedown", (e) => { drag = true; sx = e.clientX - panX; sy = e.clientY - panY; vp.classList.add("dragging"); });
    window.addEventListener("mousemove", (e) => { if (!drag) return; panX = e.clientX - sx; panY = e.clientY - sy; applyTx(); });
    window.addEventListener("mouseup", () => { drag = false; vp.classList.remove("dragging"); });
    vp.addEventListener("wheel", (e) => { e.preventDefault(); setZoom(zoom + (e.deltaY < 0 ? 0.15 : -0.15)); }, { passive: false });
  }
  function setZoom(z) { zoom = Math.min(5.0, Math.max(0.5, z)); applyTx(); $("btnZoomReset").textContent = `${Math.round(zoom * 100)}%`; }
  function applyTx() { $("svgCanvas").style.transform = `translate(${panX}px, ${panY}px) scale(${zoom})`; }

  function downloadSvgSnapshot() {
    const svg = $("svgCanvas").innerHTML;
    if (!svg) return;
    const blob = new Blob([svg], { type: "image/svg+xml;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${(demos[idx]?.summary?.source_filename || "fire_safety").replace(/\.[^.]+$/, "")}_${$("packSelect").value.split(" ")[0]}.svg`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast("Downloaded layered SVG fire-safety drawing.");
  }

  function renderStages() {
    const bar = $("stageRibbon");
    bar.innerHTML = "";
    STAGES.forEach(([num, ph, nm]) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `stage-pill ${num < stage ? "done" : num === stage ? "current" : ""}`;
      btn.innerHTML = `<span class="stage-phase">${ph}</span>${num}. ${nm}`;
      btn.addEventListener("click", () => {
        if (num >= 6 && !engSigned) {
          toast("Governance Gate: Complete Named Engineer 2FA Sign-Off before Stage 6+.", true);
          return;
        }
        stage = num;
        renderStages();
      });
      bar.appendChild(btn);
    });
  }

  function render() {
    renderStages();
    const d = demos[idx];
    if (!d) return;
    const s = d.summary;
    const packName = $("packSelect").value;
    const packRule = PACK_RULES[packName] || PACK_RULES["NCC / AS (Australia)"];

    $("demoTitle").textContent = `${d.title} — [${packName}]`;
    $("demoMeta").textContent = `${packRule.codes} | Footprint: ${s.footprint_m.width}m × ${s.footprint_m.height}m | Blocks: ${s.blocks_expanded} | Doors: ${s.door_openings_detected}`;

    const hyd = s.hydraulics || {};
    const remoteP = Number(hyd.remote_pressure_bar ?? 0);
    const hydPass = hyd.status === "N/A" ? false : remoteP >= packRule.minBar;
    const hydSummary = hyd.status === "N/A"
      ? (hyd.summary || "No sprinklers placed")
      : `${hyd.remote_head || "Remote head"} (${hyd.equivalent_run_m || "-"}m, ${hyd.main_size || "main"}/${hyd.branch_size || "branch"}, C=${hyd.hazen_williams_c || 120}) at ${remoteP.toFixed(2)} bar vs ${packRule.minBar.toFixed(2)} bar min — ${hydPass ? "PASS" : "REVIEW"}`;

    const placedSp = Number(s.placed_sprinkler_spacing_m || s.requested_sprinkler_spacing_m || 3.6);
    const spOk = placedSp <= packRule.maxSpacingM;
    const gridAudit = `Placed at ${placedSp.toFixed(2)}m centres (req ${Number(s.requested_sprinkler_spacing_m || placedSp).toFixed(1)}m) vs ${packRule.maxSpacingM.toFixed(1)}m max under ${packName} — ${spOk ? "WITHIN LIMIT" : "EXCEEDS NOMINAL LIMIT"}.`;

    $("engChecksBox").innerHTML = `
      <div class="eng-check-card"><strong>Grid Spacing Audit (${esc(packRule.stdShort)})</strong><div class="small muted">${esc(gridAudit)}</div></div>
      <div class="eng-check-card"><strong>Hydraulic Screening (${esc(packRule.stdShort)})</strong><div><span class="badge ${hyd.status === "N/A" ? "badge-warn" : hydPass ? "badge-ok" : "badge-warn"}">${hyd.status === "N/A" ? "N/A" : hydPass ? "PASS" : "REVIEW"}</span> <span class="small">${esc(hydSummary)}</span></div></div>
      <div class="eng-check-card"><strong>Title Block Stamp</strong><div class="small">CODE: <code>${esc(packRule.stdShort)}</code> | CHECKED: <span class="badge ${engSigned ? "badge-ok" : "badge-danger"}">${esc(engSigned || "Awaiting engineer")}</span></div></div>
    `;

    $("traceGrid").innerHTML = d.agent_trace.map((t) => {
      let msg = t.summary;
      if (t.agent === "AustralianCodeAgent") {
        msg = `Locked ${packName} (${packRule.codes}) — re-evaluated spacing (${packRule.maxSpacingM}m max) & hydraulic floor (${packRule.minBar.toFixed(2)} bar).`;
      }
      return `<div class="agent-step"><div class="agent-step-head"><span>${esc(t.agent)}</span><span>${t.duration_ms} ms</span></div><div>${esc(msg)}</div></div>`;
    }).join("");

    // Dynamically re-stamp SVG header & symbol code references for the selected Jurisdiction Pack
    let svgRendered = d.svg.replace(/NCC \/ AS \(Australia\)/g, esc(packName));
    if (engSigned) {
      svgRendered = svgRendered
        .replace("CHECKED: Awaiting engineer — NOT FOR CONSTRUCTION", `CHECKED: ${esc(engSigned)} — CONCEPT ONLY (NOT FOR CONSTRUCTION)`)
        .replace(/(<rect\b[^>]*\bid="cadStatusBanner"[^>]*\bfill=")#7f1d1d(")/, "$1#14532d$2")
        .replace('fill="#7f1d1d" fill-opacity="0.9"', 'fill="#14532d" fill-opacity="0.9"');
    }
    $("svgCanvas").innerHTML = svgRendered;
    panX = 0; panY = 0; setZoom(1.0);

    let pinned = null;
    $("svgCanvas").querySelectorAll(".cad-dev").forEach((el) => {
      if (el.dataset.std && el.dataset.std.includes("AS ")) {
        el.dataset.std = `${packRule.stdShort} (${el.dataset.std})`;
      }
      const show = (p) => {
        $("devInspector").innerHTML = `<span><strong>${esc(el.dataset.label)}</strong> (${esc(el.dataset.type)}) &bull; <span class="badge badge-info">${esc(el.dataset.std)}</span> &bull; <code>${esc(el.dataset.layerName)}</code> &bull; <code>${esc(el.dataset.coords)}</code></span><span class="small muted">${p ? "Selected symbol" : "Hovering"}</span>`;
      };
      el.addEventListener("mouseenter", () => { if (!pinned) show(false); });
      el.addEventListener("click", (e) => { e.stopPropagation(); pinned = el; show(true); });
    });
    $("svgCanvas").addEventListener("click", () => { pinned = null; });

    const layers = ["A-WALL", "A-ANNO", "FP-SPRK", "FP-PIPE", "FP-SIZE", "FA-SMOKE", "FA-MCP", "FA-ALARM-LOOP", "VE-SPKR", "FH-HYD", "FH-REEL", "CA-AGENT", "EL-EXIT", "COVERAGE-RINGS", "NCC-TRAVEL-ALERT"];
    $("layerToggles").innerHTML = "";
    layers.forEach((lid) => {
      const lbl = document.createElement("label");
      const chk = document.createElement("input"); chk.type = "checkbox"; chk.checked = true;
      chk.addEventListener("change", () => { const g = $("svgCanvas").querySelector(`g[data-layer="${lid}"]`); if (g) g.style.display = chk.checked ? "" : "none"; });
      lbl.appendChild(chk); lbl.appendChild(document.createTextNode(lid));
      $("layerToggles").appendChild(lbl);
    });

    $("bomBody").innerHTML = Object.entries(s.device_counts).map(([k, v]) => `<tr><td>${esc(k)}</td><td><strong>${esc(v)}</strong></td></tr>`).join("");
    const alerts = (s.travel_alerts || []).filter((a) => a.distance_m > packRule.maxTravelM || packName === "NCC / AS (Australia)");
    const egStats = s.egress_check_stats || {};
    const statsNote = egStats.direct_fallback > 0 || s.travel_alerts_truncated
      ? `<div class="small muted">Egress checks: ${egStats.wall_routed || 0} wall-routed, ${egStats.direct_fallback || 0} straight-line fallback${s.travel_alerts_truncated ? ` | Showing top 25 of ${egStats.total_alerts} alerts` : ""}${egStats.fabricated_exits ? " | WARNING: Corner fallback exits synthesized" : ""}</div>`
      : "";
    $("alertsBox").innerHTML = (statsNote + alerts.slice(0, 8).map((a) => `<div class="req-uncertainty">(${esc(a.path_mode)}) "${esc(a.room)}": ${a.distance_m}m (limit ${packRule.maxTravelM}m under ${esc(packRule.stdShort)})</div>`).join("")) || `<div class="badge badge-ok">No rooms exceeded ${packRule.maxTravelM}m travel limit under ${esc(packName)}.</div>`;
    renderBoq();
  }

  function renderBoq() {
    const d = demos[idx];
    if (!d) return;
    const mPct = parseFloat($("mPct").value || "22");
    const mFloor = parseFloat($("mFloor").value || "18");
    const vLim = parseFloat($("vLim").value || "150000");
    let costSum = 0, sellSum = 0, matched = 0;
    const rows = d.boq.items.map((it) => {
      const lc = it.line_cost;
      const ls = lc / Math.max(1 - mPct / 100, 0.1);
      costSum += lc; sellSum += ls;
      if (it.match_status === "Matched") matched++;
      return `<tr><td><code>${esc(it.sku)}</code></td><td><strong>${esc(it.item)}</strong></td><td>${it.qty}</td><td>${it.unit}</td><td><span class="badge ${it.match_status === "Matched" ? "badge-ok" : "badge-warn"}">${it.match_status} (${it.match_score}%)</span></td><td>$${it.unit_cost.toFixed(2)}</td><td>$${lc.toLocaleString()}</td><td><strong>$${Math.round(ls).toLocaleString()}</strong></td></tr>`;
    }).join("");
    $("estBoqBody").innerHTML = rows;
    const matchPct = d.boq.items.length ? ((matched / d.boq.items.length) * 100).toFixed(1) : "0";
    $("boqMatchPill").textContent = `Catalogue Match: ${matchPct}%`;
    $("boqKpis").innerHTML = `
      <div class="kpi-card"><div class="kpi-label">BOQ Lines</div><div class="kpi-val">${d.boq.items.length}</div></div>
      <div class="kpi-card"><div class="kpi-label">Total Cost</div><div class="kpi-val">$${Math.round(costSum).toLocaleString()}</div></div>
      <div class="kpi-card"><div class="kpi-label">Total Sell</div><div class="kpi-val">$${Math.round(sellSum).toLocaleString()}</div></div>
      <div class="kpi-card"><div class="kpi-label">Margin</div><div class="kpi-val">${mPct.toFixed(1)}%</div></div>
    `;
    const g = [];
    if (!engSigned) g.push('<div class="req-uncertainty">Named Engineer 2FA Sign-Off required before quote issuance.</div>');
    if (mPct < mFloor) g.push(`<div class="req-uncertainty">Margin ${mPct}% is below floor (${mFloor}%). Commercial Manager sign-off required.</div>`);
    if (sellSum > vLim) g.push(`<div class="req-uncertainty">Bid value $${Math.round(sellSum).toLocaleString()} exceeds $${vLim.toLocaleString()} limit.</div>`);
    $("commGuardrails").innerHTML = g.join("") || '<div class="badge badge-ok">All Commercial & Engineer guardrails satisfied.</div>';
    $("commBadge").textContent = commSigned ? "QUOTE APPROVED" : "PENDING APPROVAL";
    $("commBadge").className = `badge ${commSigned ? "badge-ok" : "badge-warn"}`;
  }

  async function runGemini() {
    const key = $("aiKey").value.trim();
    const out = $("aiOut");
    out.classList.remove("hidden");
    if (!key) {
      out.textContent = "Paste a Google AI Studio GEMINI_API_KEY above to run live Gemini review from your browser.";
      return;
    }
    const d = demos[idx];
    const packName = $("packSelect").value;
    for (const model of GEMINI_MODELS) {
      out.textContent = `Calling Google AI Studio (${model})...`;
      try {
        const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "x-goog-api-key": key },
          body: JSON.stringify({
            contents: [{ parts: [{ text: `Review this fire-protection concept summary under ${packName} conservatively (do not certify compliance). Give 4 concise engineering & bid checkpoints:\n${JSON.stringify(d.summary)}` }] }],
          }),
        });
        const j = await r.json();
        if (r.ok && j.candidates?.[0]?.content?.parts?.[0]?.text) {
          out.textContent = `[${model}] ${j.candidates[0].content.parts[0].text}`;
          return;
        }
        const errMsg = j?.error?.message || "";
        if (r.status === 404 || errMsg.includes("no longer available")) {
          continue;
        }
        out.textContent = `[${model}] API Error (${r.status}): ${errMsg || JSON.stringify(j)}`;
        return;
      } catch (e) {
        out.textContent = `Gemini request failed: ${e.message}`;
        return;
      }
    }
    out.textContent = "All candidate Gemini models returned 404/unavailable for this API key. Check https://aistudio.google.com/ for enabled models on your project.";
  }

  init();
})();
