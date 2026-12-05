(() => {
  const STAGES = [
    [1, "Phase A", "Enquiry In"], [2, "Phase A", "Fire Code Lock"], [3, "Phase A", "Spec & RFI Audit"],
    [4, "Phase A", "Design & Take-off"], [5, "Phase A", "BOQ & Pricing"], [6, "Phase A", "Approval & Quote"],
    [7, "Phase B", "Detailed Design"], [8, "Phase B", "Authority Submit"], [9, "Phase B", "IFC / Shop Dwgs"],
    [10, "Phase B", "Submittals"], [11, "Phase B", "As-Built Handover"],
  ];

  let demos = [];
  let idx = 0;
  let stage = 4;
  let engSigned = null;
  let commSigned = false;
  let zoom = 1.0, panX = 0, panY = 0;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");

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
    sel.addEventListener("change", () => { idx = parseInt(sel.value, 10); engSigned = null; commSigned = false; render(); });
    document.querySelectorAll("#demoTabs .tab").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("#demoTabs .tab").forEach((x) => x.classList.toggle("active", x === b));
        document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${b.dataset.tab}`));
      });
    });
    ["mPct", "mFloor", "vLim"].forEach((id) => $(id).addEventListener("input", renderBoq));
    $("btnZoomIn").addEventListener("click", () => setZoom(zoom + 0.25));
    $("btnZoomOut").addEventListener("click", () => setZoom(Math.max(0.5, zoom - 0.25)));
    $("btnZoomReset").addEventListener("click", () => { panX = 0; panY = 0; setZoom(1.0); });
    $("btnSignoff").addEventListener("click", () => {
      const name = prompt("Named Licensed Engineer for 2FA Stamp:", "Dr. Sarah Chen, CPEng");
      if (!name) return;
      engSigned = name;
      stage = Math.max(stage, 5);
      render();
    });
    $("btnCommApprove").addEventListener("click", () => {
      if (!engSigned) { alert("Named Engineer 2FA Sign-Off is required before Commercial Quote Approval."); return; }
      commSigned = true;
      stage = Math.max(stage, 6);
      render();
    });
    $("btnRunGemini").addEventListener("click", runGemini);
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

  function renderStages() {
    const bar = $("stageRibbon");
    bar.innerHTML = "";
    STAGES.forEach(([num, ph, nm]) => {
      const btn = document.createElement("button");
      btn.className = `stage-pill ${num < stage ? "done" : num === stage ? "current" : ""}`;
      btn.innerHTML = `<span class="stage-phase">${ph}</span>${num}. ${nm}`;
      btn.addEventListener("click", () => {
        if (num >= 6 && !engSigned) { alert("Governance Gate: Complete Named Engineer Sign-Off first."); return; }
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
    $("demoTitle").textContent = d.title;
    $("demoMeta").textContent = `${$("packSelect").value} | Footprint: ${s.footprint_m.width}m × ${s.footprint_m.height}m | Blocks: ${s.blocks_expanded} | Doors: ${s.door_openings_detected}`;

    const hyd = s.hydraulics || {};
    $("engChecksBox").innerHTML = `
      <div class="eng-check-card"><strong>Grid Spacing Audit</strong><div class="small muted">${esc(s.grid_spacing_audit)}</div></div>
      <div class="eng-check-card"><strong>Hydraulic Worst-Case</strong><div><span class="badge ${hyd.status === "PASS" ? "badge-ok" : "badge-warn"}">${esc(hyd.status)}</span> <span class="small">${esc(hyd.summary)}</span></div></div>
      <div class="eng-check-card"><strong>Title Block Stamp</strong><div class="small">DRAWN: <code>Pyrova Agent</code> | CHECKED: <span class="badge ${engSigned ? "badge-ok" : "badge-danger"}">${esc(engSigned || "Awaiting engineer")}</span></div></div>
    `;

    $("traceGrid").innerHTML = d.agent_trace.map((t) => `<div class="agent-step"><div class="agent-step-head"><span>${esc(t.agent)}</span><span>${t.duration_ms} ms</span></div><div>${esc(t.summary)}</div></div>`).join("");
    $("svgCanvas").innerHTML = d.svg;
    panX = 0; panY = 0; setZoom(1.0);

    let pinned = null;
    $("svgCanvas").querySelectorAll(".cad-dev").forEach((el) => {
      const show = (p) => {
        $("devInspector").innerHTML = `<span><strong>${esc(el.dataset.label)}</strong> (${esc(el.dataset.type)}) &bull; <span class="badge badge-info">${esc(el.dataset.std)}</span> &bull; <code>${esc(el.dataset.layerName)}</code> &bull; <code>${esc(el.dataset.coords)}</code></span><span class="small muted">${p ? "Selected symbol" : "Hovering"}</span>`;
      };
      el.addEventListener("mouseenter", () => { if (!pinned) show(false); });
      el.addEventListener("click", (e) => { e.stopPropagation(); pinned = el; show(true); });
    });

    const layers = ["A-WALL", "A-ANNO", "FP-SPRK", "FP-PIPE", "FP-SIZE", "FA-SMOKE", "FA-MCP", "FA-ALARM-LOOP", "VE-SPKR", "FH-REEL", "CA-AGENT", "EL-EXIT", "COVERAGE-RINGS", "NCC-TRAVEL-ALERT"];
    $("layerToggles").innerHTML = "";
    layers.forEach((lid) => {
      const lbl = document.createElement("label");
      const chk = document.createElement("input"); chk.type = "checkbox"; chk.checked = true;
      chk.addEventListener("change", () => { const g = $("svgCanvas").querySelector(`g[data-layer="${lid}"]`); if (g) g.style.display = chk.checked ? "" : "none"; });
      lbl.appendChild(chk); lbl.appendChild(document.createTextNode(lid));
      $("layerToggles").appendChild(lbl);
    });

    $("bomBody").innerHTML = Object.entries(s.device_counts).map(([k, v]) => `<tr><td>${esc(k)}</td><td><strong>${esc(v)}</strong></td></tr>`).join("");
    $("alertsBox").innerHTML = (s.travel_alerts || []).slice(0, 8).map((a) => `<div class="req-uncertainty">(${esc(a.path_mode)}) "${esc(a.room)}": ${a.distance_m}m &gt; ${a.limit_m}m</div>`).join("") || '<div class="badge badge-ok">No travel distance alerts.</div>';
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
    if (!key) { out.textContent = "Paste a Google AI Studio GEMINI_API_KEY above to run live Gemini review from your browser."; return; }
    out.textContent = "Calling Google AI Studio (gemini-2.5-flash)...";
    const d = demos[idx];
    try {
      const r = await fetch(`https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${encodeURIComponent(key)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contents: [{ parts: [{ text: `Review this fire-protection concept summary conservatively (do not certify compliance). Give 4 concise engineering & bid checkpoints:\n${JSON.stringify(d.summary)}` }] }],
        }),
      });
      const j = await r.json();
      out.textContent = j.candidates?.[0]?.content?.parts?.[0]?.text || JSON.stringify(j);
    } catch (e) {
      out.textContent = `Gemini request failed: ${e.message}`;
    }
  }

  init();
})();
