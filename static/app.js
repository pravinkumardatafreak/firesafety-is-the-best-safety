(() => {
  const state = {
    meta: null,
    projects: [],
    currentProjectId: null,
    workspace: null,
    reqFilter: "ALL",
    evidenceItems: [],
    selectedEvidenceId: null,
    activeDraftId: null,
    cadZoom: 1.0,
    cadPanX: 0,
    cadPanY: 0,
    guideVisible: true,
    hasExportedOrDownloaded: false,
  };

  const $ = (id) => document.getElementById(id);

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function toast(msg, isError = false) {
    const el = document.createElement("div");
    el.className = `toast${isError ? " error" : ""}`;
    el.textContent = msg;
    $("toastContainer").appendChild(el);
    setTimeout(() => el.remove(), 4200);
  }

  function headers(extra = {}) {
    return {
      "X-Tenant-Id": $("tenantSelect").value,
      "X-Actor-Name": $("actorNameInput").value.trim() || "Reviewer",
      "X-Actor-Role": $("actorRoleSelect").value || "Estimator",
      ...extra,
    };
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      ...opts,
      headers: headers(opts.headers || {}),
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const j = await res.json();
        detail = j.detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) return res.json();
    return res;
  }

  function statusBadgeClass(status) {
    const s = (status || "").toUpperCase();
    if (["VERIFIED", "SUCCEEDED", "ANSWERED", "CLOSED_NO_CHANGE", "APPROVED_SUPPLIED"].includes(s)) return "badge-ok";
    if (["PROPOSED", "PARTIAL", "OPEN", "AWAITING_RESPONSE", "EDITED", "DRAFT_SUPPLIED", "CLOSED_SCOPE_CHANGED"].includes(s)) return "badge-info";
    if (["UNVERIFIED", "UNRESOLVED", "NOT_SUPPLIED", "CONFLICTING", "FAILED", "EXTRACTION_FAILED"].includes(s)) return "badge-danger";
    return "badge-muted";
  }

  async function init() {
    state.meta = await api("/api/meta");
    $("safetyBanner").textContent = state.meta.safety_disclaimer;

    const roleSel = $("actorRoleSelect");
    roleSel.innerHTML = "";
    state.meta.roles.forEach((r) => {
      const opt = document.createElement("option");
      opt.value = r;
      opt.textContent = r;
      if (r === "Estimator") opt.selected = true;
      roleSel.appendChild(opt);
    });

    const nccSel = $("cadNccClass");
    nccSel.innerHTML = "";
    Object.keys(state.meta.ncc_classes || {}).forEach((cls) => {
      const opt = document.createElement("option");
      opt.value = cls;
      opt.textContent = cls;
      if (cls.includes("9a")) opt.selected = true;
      nccSel.appendChild(opt);
    });

    const packSel = $("cadJurisdictionPack");
    packSel.innerHTML = "";
    Object.keys(state.meta.jurisdiction_packs || {}).forEach((jp) => {
      const opt = document.createElement("option");
      opt.value = jp;
      opt.textContent = jp;
      packSel.appendChild(opt);
    });

    bindEvents();
    renderGuide();
    await refreshProjects();
  }

  function bindEvents() {
    $("btnToggleGuide").addEventListener("click", () => {
      state.guideVisible = !state.guideVisible;
      $("liveGuideBar").classList.toggle("hidden", !state.guideVisible);
    });
    $("btnHideGuide").addEventListener("click", () => {
      state.guideVisible = false;
      $("liveGuideBar").classList.add("hidden");
    });

    $("btnQuickClinic").addEventListener("click", () =>
      launchQuickCadScenario({
        projectName: "Hospital Ground Floor — AU Fire Demo",
        samplePath: "source_xrefs/Ground_Floor_Architectural_Source.dxf",
        preset: "clinic",
      })
    );
    $("btnQuickMassive").addEventListener("click", () =>
      launchQuickCadScenario({
        projectName: "OAB-25A09 Massive Workshop — AU Fire Demo",
        samplePath: "source_xrefs/OAB-25A09_Fire_Existing_Architectural_Source.dxf",
        preset: "workshop",
      })
    );
    $("btnQuickUpload").addEventListener("click", async () => {
      $("modalNewProject").classList.remove("hidden");
    });

    const dz = $("uploadDropZone");
    const fi = $("uploadFileInput");
    dz.addEventListener("click", () => fi.click());
    fi.addEventListener("change", () => {
      $("dropZoneFileName").textContent = fi.files[0] ? `Selected: ${fi.files[0].name}` : "No file selected yet";
    });
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      if (e.dataTransfer.files && e.dataTransfer.files.length) {
        fi.files = e.dataTransfer.files;
        $("dropZoneFileName").textContent = `Dropped: ${e.dataTransfer.files[0].name}`;
      }
    });

    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => applyCadPreset(btn.dataset.preset));
    });

    const vp = $("cadSvgViewport");
    let isDragging = false;
    let dragStartX = 0;
    let dragStartY = 0;
    vp.addEventListener("mousedown", (e) => {
      if (e.button !== 0) return;
      isDragging = true;
      dragStartX = e.clientX - state.cadPanX;
      dragStartY = e.clientY - state.cadPanY;
      vp.classList.add("dragging");
    });
    window.addEventListener("mousemove", (e) => {
      if (!isDragging) return;
      state.cadPanX = e.clientX - dragStartX;
      state.cadPanY = e.clientY - dragStartY;
      applyCadTransform();
    });
    window.addEventListener("mouseup", () => {
      if (!isDragging) return;
      isDragging = false;
      vp.classList.remove("dragging");
    });
    vp.addEventListener(
      "wheel",
      (e) => {
        if (!$("cadDraftResultCard").classList.contains("hidden")) {
          e.preventDefault();
          const delta = e.deltaY < 0 ? 0.15 : -0.15;
          setCadZoom(state.cadZoom + delta);
        }
      },
      { passive: false }
    );

    $("tenantSelect").addEventListener("change", () => {
      state.currentProjectId = null;
      state.workspace = null;
      $("projectView").classList.add("hidden");
      $("emptyState").classList.remove("hidden");
      refreshProjects();
    });

    document.querySelectorAll("[data-close]").forEach((btn) => {
      btn.addEventListener("click", () => $(btn.dataset.close).classList.add("hidden"));
    });

    $("btnShowNewProject").addEventListener("click", () => $("modalNewProject").classList.remove("hidden"));
    $("newProjectForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const created = await api("/api/projects", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: $("npName").value,
            client_name: $("npClient").value || "Unconfirmed",
            enquiry_reference: $("npEnquiryRef").value,
            owner: $("npOwner").value,
            due_date: $("npDueDate").value || null,
          }),
        });
        $("modalNewProject").classList.add("hidden");
        $("newProjectForm").reset();
        $("npOwner").value = $("actorNameInput").value || "Alex Morgan";
        await refreshProjects();
        await selectProject(created.id);
        toast("Project intake created. Required context fields start as UNVERIFIED.");
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("btnLoadSamples").addEventListener("click", async () => {
      try {
        const created = await api("/api/projects", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: "Demo Intake — Fire Safety Deliverables Pack",
            client_name: "Unconfirmed (Sample Pack)",
            enquiry_reference: "DEMO-MVP-001",
            owner: $("actorNameInput").value || "Alex Morgan",
          }),
        });
        toast("Ingesting workspace sample DXF/TXT files...");
        const res = await api(`/api/projects/${created.id}/documents/load-samples`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            include_architectural_sources: $("chkIncludeArchSources").checked,
          }),
        });
        await refreshProjects();
        await selectProject(created.id);
        activateTab("overview");
        toast(`Loaded ${res.loaded.length} sample deliverable file(s) with evidence links.`);
      } catch (err) {
        toast(err.message, true);
      }
    });

    document.querySelectorAll("#workspaceTabs .tab").forEach((tabBtn) => {
      tabBtn.addEventListener("click", () => activateTab(tabBtn.dataset.tab));
    });

    $("contextForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.currentProjectId) return;
      try {
        await api(`/api/projects/${state.currentProjectId}/context`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            country_jurisdiction: $("ctxCountry").value,
            state_territory: $("ctxState").value,
            building_use_classification: $("ctxBuildingUse").value,
            applicable_code_edition: $("ctxCodeEdition").value,
            fire_strategy_status: $("ctxFireStrategy").value,
            mark_verified: $("ctxMarkVerified").checked,
            rationale: $("ctxRationale").value,
          }),
        });
        await selectProject(state.currentProjectId);
        toast("Project regulatory context updated and logged.");
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("uploadForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.currentProjectId) return;
      const file = $("uploadFileInput").files[0];
      if (!file) return;
      const fd = new FormData();
      fd.append("file", file);
      fd.append("revision_label", $("uploadRevLabel").value || "Rev A");
      if ($("uploadSupersedeDoc").value) {
        fd.append("document_id", $("uploadSupersedeDoc").value);
      }
      $("uploadFeedback").textContent = "Running ELT validation & extraction...";
      try {
        const res = await api(`/api/projects/${state.currentProjectId}/documents`, {
          method: "POST",
          body: fd,
        });
        $("uploadFeedback").textContent = `Extracted ${res.evidence_count} evidence item(s) (${res.extraction_status}). Proposed ${res.new_requirements_proposed} new requirement/gap item(s).`;
        $("uploadFileInput").value = "";
        await selectProject(state.currentProjectId);
        toast(`Uploaded ${file.name} (${res.revision_label})`);
      } catch (err) {
        $("uploadFeedback").textContent = `Rejected: ${err.message}`;
        toast(err.message, true);
      }
    });

    $("btnClosePreview").addEventListener("click", () => $("dxfPreviewCard").classList.add("hidden"));
    $("btnSearchEvidence").addEventListener("click", () => loadEvidence());
    $("evidenceSearchInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") loadEvidence();
    });

    $("btnShowAddReq").addEventListener("click", () => $("modalAddReq").classList.remove("hidden"));
    $("addReqForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.currentProjectId) return;
      try {
        await api(`/api/projects/${state.currentProjectId}/requirements`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            category: $("arCategory").value,
            title: $("arTitle").value,
            statement: $("arStatement").value,
            proposed_value: $("arValue").value,
            uncertainty_note: $("arUncertainty").value,
          }),
        });
        $("modalAddReq").classList.add("hidden");
        $("addReqForm").reset();
        await selectProject(state.currentProjectId);
        toast("Manual requirement added.");
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("decideReqForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.currentProjectId) return;
      const reqId = $("drReqId").value;
      const action = $("drAction").value;
      try {
        await api(`/api/projects/${state.currentProjectId}/requirements/${reqId}/decide`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            action,
            statement: $("drStatement").value,
            proposed_value: $("drValue").value,
            uncertainty_note: $("drUncertainty").value,
            rationale: $("drRationale").value,
          }),
        });
        $("modalDecideReq").classList.add("hidden");
        await selectProject(state.currentProjectId);
        toast(`Requirement ${action.toLowerCase()} recorded.`);
      } catch (err) {
        toast(err.message, true);
      }
    });

    $("btnShowNewClar").addEventListener("click", () => {
      $("clarModalTitle").textContent = "New Clarification Question";
      $("clrEditId").value = "";
      $("clrLinkedReqId").value = "";
      $("clrEvidenceIds").value = "[]";
      $("clrQuestion").value = "";
      $("clrOwner").value = "Fire Engineer / Client";
      $("clrDueDate").value = "";
      $("clrUpdateFields").classList.add("hidden");
      $("modalClarification").classList.remove("hidden");
    });

    $("clarForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!state.currentProjectId) return;
      const editId = $("clrEditId").value;
      try {
        if (!editId) {
          await api(`/api/projects/${state.currentProjectId}/clarifications`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              question: $("clrQuestion").value,
              owner: $("clrOwner").value,
              due_date: $("clrDueDate").value || null,
              linked_requirement_id: $("clrLinkedReqId").value || null,
              evidence_ids: JSON.parse($("clrEvidenceIds").value || "[]"),
            }),
          });
          toast("Clarification question logged.");
        } else {
          await api(`/api/projects/${state.currentProjectId}/clarifications/${editId}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              status: $("clrStatus").value,
              owner: $("clrOwner").value,
              due_date: $("clrDueDate").value || null,
              response_text: $("clrResponse").value,
              decision_summary: $("clrDecisionSummary").value,
            }),
          });
          toast("Clarification decision updated.");
        }
        $("modalClarification").classList.add("hidden");
        await selectProject(state.currentProjectId);
      } catch (err) {
        toast(err.message, true);
      }
    });

    ["Json", "Csv", "Pdf"].forEach((fmt) => {
      $(`btnExport${fmt}`).addEventListener("click", () => exportPack(fmt.toLowerCase()));
    });

    $("cadJurisdictionPack").addEventListener("change", async () => {
      const jp = $("cadJurisdictionPack").value;
      const packInfo = (state.meta.jurisdiction_packs || {})[jp];
      if (packInfo && $("cadHazardClass").value === "LH") {
        $("cadSprinklerSpacing").value = packInfo.lh_design_spacing_m;
      }
      $("cadStudioFeedback").textContent = `Switched code pack to ${jp}.`;
      if (state.currentProjectId && !$("cadDraftResultCard").classList.contains("hidden")) {
        await runCadAgents({ preventDefault: () => {} });
      }
    });

    $("cadNccClass").addEventListener("change", () => {
      const info = (state.meta.ncc_classes || {})[$("cadNccClass").value];
      if (!info) return;
      $("cadHazardClass").value = info.hazard_class;
      $("cadMaxTravel").value = info.max_travel_to_exit_m;
      const sp = (state.meta.hazard_spacings || {})[info.hazard_class];
      if (sp) $("cadSprinklerSpacing").value = sp;
    });

    $("cadHazardClass").addEventListener("change", () => {
      const sp = (state.meta.hazard_spacings || {})[$("cadHazardClass").value];
      if (sp) $("cadSprinklerSpacing").value = sp;
    });

    $("cadDraftForm").addEventListener("submit", runCadAgents);
    $("btnZoomIn").addEventListener("click", () => setCadZoom(state.cadZoom + 0.25));
    $("btnZoomOut").addEventListener("click", () => setCadZoom(Math.max(0.5, state.cadZoom - 0.25)));
    $("btnZoomReset").addEventListener("click", () => {
      state.cadPanX = 0;
      state.cadPanY = 0;
      setCadZoom(1.0);
    });
    $("btnDownloadGeneratedDxf").addEventListener("click", downloadActiveDraftDxf);
    $("btnSignoffDraft").addEventListener("click", () => {
      if (!state.activeDraftId) return;
      $("esName").value = $("actorNameInput").value || "Dr. Sarah Chen, CPEng";
      $("modalEngineerSignoff").classList.remove("hidden");
    });
    $("engineerSignoffForm").addEventListener("submit", submitEngineerSignoff);
    $("btnRecalcBoq").addEventListener("click", loadEstimatorBoq);
    $("btnCommercialApprove").addEventListener("click", approveCommercialQuote);
    $("aiReviewForm").addEventListener("submit", (e) => {
      e.preventDefault();
      runAiStudioReview();
    });
  }

  function activateTab(tabName) {
    document.querySelectorAll("#workspaceTabs .tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === tabName));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tabName}`));
    if (tabName === "evidence") loadEvidence();
    if (tabName === "commercial") loadEstimatorBoq();
  }

  async function refreshProjects() {
    const data = await api("/api/projects");
    state.projects = data.projects || [];
    const container = $("projectList");
    container.innerHTML = "";
    if (state.projects.length === 0) {
      container.innerHTML = '<div class="muted small" style="padding:8px;">No projects in this tenant yet.</div>';
      return;
    }
    state.projects.forEach((p) => {
      const div = document.createElement("div");
      div.className = `project-item${p.id === state.currentProjectId ? " active" : ""}`;
      div.innerHTML = `
        <div class="project-item-head">
          <div class="project-item-title">${esc(p.name)}</div>
          <button type="button" class="project-del-btn" title="Delete project" data-del-proj="${esc(p.id)}">&times;</button>
        </div>
        <div class="project-item-meta">
          <span>Stage ${p.stage_number || 1}/11 &bull; ${esc(p.workflow_state)}</span>
          <span>${p.stats.documents} docs | ${p.stats.requirements} reqs</span>
        </div>
      `;
      div.addEventListener("click", (e) => {
        if (e.target.closest("[data-del-proj]")) return;
        selectProject(p.id);
      });
      div.querySelector("[data-del-proj]").addEventListener("click", async (e) => {
        e.stopPropagation();
        await deleteProjectById(p.id);
      });
      container.appendChild(div);
    });
  }

  async function selectProject(projectId) {
    const switching = state.currentProjectId !== projectId;
    state.currentProjectId = projectId;
    if (switching) {
      state.activeDraftId = null;
      $("cadDraftResultCard").classList.add("hidden");
      $("cadLiveProgress").classList.add("hidden");
      $("cadSvgCanvas").innerHTML = "";
      $("cadStudioFeedback").textContent = "Select a CAD source (including massive 164 MB architectural DXFs) and click Run Agents.";
    }
    state.workspace = await api(`/api/projects/${projectId}`);
    $("emptyState").classList.add("hidden");
    $("projectView").classList.remove("hidden");
    renderWorkspace();
    await refreshProjects();
  }

  function renderWorkspace() {
    const ws = state.workspace;
    const p = ws.project;
    $("projTitle").textContent = p.name;
    $("projWorkflowBadge").textContent = p.workflow_state;
    $("projWorkflowBadge").className = "badge badge-info";

    $("projContextBadge").textContent = p.context_verified ? "CONTEXT VERIFIED" : "CONTEXT UNVERIFIED";
    $("projContextBadge").className = `badge ${p.context_verified ? "badge-ok" : "badge-danger"}`;
    $("projMetaLine").textContent = `Client: ${p.client_name} | Owner: ${p.owner} | Enquiry: ${p.enquiry_reference || "-"} | Due: ${p.due_date || "Not set"}`;

    // Context form
    $("ctxCountry").value = p.country_jurisdiction;
    $("ctxState").value = p.state_territory;
    $("ctxBuildingUse").value = p.building_use_classification;
    $("ctxCodeEdition").value = p.applicable_code_edition;
    $("ctxFireStrategy").value = p.fire_strategy_status;
    $("ctxMarkVerified").checked = true;
    $("ctxStatusPill").textContent = p.context_verified ? `Verified by ${p.context_verified_by}` : "UNVERIFIED — Human confirmation needed";
    $("ctxStatusPill").className = `badge ${p.context_verified ? "badge-ok" : "badge-danger"}`;

    // KPIs
    const totalReqs = ws.requirements.length;
    const verifiedReqs = ws.requirements.filter((r) => ["VERIFIED", "EDITED"].includes(r.status)).length;
    const unresolvedReqs = ws.requirements.filter((r) => ["PROPOSED", "UNRESOLVED", "CONFLICTING"].includes(r.status)).length;
    const openClars = ws.clarifications.filter((c) => ["OPEN", "AWAITING_RESPONSE"].includes(c.status)).length;

    $("kpiGrid").innerHTML = `
      <div class="kpi-card"><div class="kpi-label">Documents</div><div class="kpi-val">${ws.documents.length}</div></div>
      <div class="kpi-card"><div class="kpi-label">Extracted Evidence</div><div class="kpi-val">${ws.evidence_total}</div></div>
      <div class="kpi-card"><div class="kpi-label">Verified Reqs</div><div class="kpi-val">${verifiedReqs} / ${totalReqs}</div></div>
      <div class="kpi-card"><div class="kpi-label">Unresolved / Proposed</div><div class="kpi-val">${unresolvedReqs}</div></div>
      <div class="kpi-card"><div class="kpi-label">Open Clarifications</div><div class="kpi-val">${openClars}</div></div>
    `;

    renderDocuments(ws.documents);
    renderStages(p);
    renderRequirements(ws.requirements);
    renderClarifications(ws.clarifications);
    renderAudit(ws.audit_events);
    renderCadStudioOptions(ws.documents, ws.generated_drawings || []);
    renderGuide();
  }

  function renderDocuments(docs) {
    const tbody = $("docTableBody");
    const docSel = $("uploadSupersedeDoc");
    const revFilter = $("evidenceRevisionFilter");

    docSel.innerHTML = '<option value="">New logical document</option>';
    revFilter.innerHTML = '<option value="">All revisions</option>';
    tbody.innerHTML = "";

    if (docs.length === 0) {
      tbody.innerHTML = '<tr><td colspan="7" class="muted">No documents uploaded yet. Upload a DXF/PDF/TXT or use "Load Sample Workspace Pack".</td></tr>';
      return;
    }

    docs.forEach((d) => {
      const opt = document.createElement("option");
      opt.value = d.id;
      opt.textContent = `New revision of: ${d.logical_name}`;
      docSel.appendChild(opt);

      d.revisions.forEach((r) => {
        const ropt = document.createElement("option");
        ropt.value = r.id;
        ropt.textContent = `${r.original_filename} (${r.revision_label}${r.is_current ? "" : " - SUPERSEDED"})`;
        revFilter.appendChild(ropt);

        const run = r.extraction_run;
        const tr = document.createElement("tr");
        const ocrNote = run && run.needs_ocr_pages && run.needs_ocr_pages.length
          ? `<div class="small" style="color:#b91c1c;">OCR needed: pages ${esc(run.needs_ocr_pages.join(", "))}</div>`
          : "";
        const errNote = run && run.errors && run.errors.length
          ? `<div class="small" style="color:#b91c1c;">${esc(run.errors.join("; "))}</div>`
          : "";

        tr.innerHTML = `
          <td><strong>${esc(r.original_filename)}</strong><div class="muted small">${(r.file_size_bytes / 1024).toFixed(1)} KB | ${esc(r.uploader)}</div></td>
          <td><span class="badge badge-muted">${esc(d.document_type)}</span></td>
          <td><span class="badge ${r.is_current ? "badge-ok" : "badge-warn"}">${esc(r.revision_label)} ${r.is_current ? "CURRENT" : "SUPERSEDED"}</span></td>
          <td><span class="badge ${statusBadgeClass(run ? run.status : r.review_status)}">${esc(run ? run.status : r.review_status)}</span>${ocrNote}${errNote}</td>
          <td>${run ? `${run.evidence_count} items (${run.latency_ms} ms)` : "-"}</td>
          <td><code>${esc(r.sha256_checksum.slice(0, 14))}</code></td>
          <td>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              ${r.has_preview_svg ? `<button class="btn btn-outline btn-sm" data-preview-rev="${esc(r.id)}" data-preview-name="${esc(r.original_filename)}">SVG Preview</button>` : ""}
              <button class="btn btn-outline btn-sm" data-filter-rev="${esc(r.id)}">Evidence</button>
              <button class="btn btn-outline btn-sm" data-download-rev="${esc(r.id)}" data-download-name="${esc(r.original_filename)}">Original</button>
            </div>
          </td>
        `;
        tbody.appendChild(tr);
      });
    });

    tbody.querySelectorAll("[data-preview-rev]").forEach((btn) => {
      btn.addEventListener("click", () => openDxfPreview(btn.dataset.previewRev, btn.dataset.previewName));
    });
    tbody.querySelectorAll("[data-filter-rev]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("evidenceRevisionFilter").value = btn.dataset.filterRev;
        activateTab("evidence");
      });
    });
    tbody.querySelectorAll("[data-download-rev]").forEach((btn) => {
      btn.addEventListener("click", () => downloadOriginal(btn.dataset.downloadRev, btn.dataset.downloadName));
    });
  }

  function sanitizeSvgMarkup(rawSvg) {
    const doc = new DOMParser().parseFromString(String(rawSvg || ""), "image/svg+xml");
    doc.querySelectorAll("script, foreignObject").forEach((n) => n.remove());
    doc.querySelectorAll("*").forEach((el) => {
      Array.from(el.attributes).forEach((attr) => {
        if (/^on/i.test(attr.name) || (attr.name === "href" && /^\s*javascript:/i.test(attr.value))) {
          el.removeAttribute(attr.name);
        }
      });
    });
    return doc.documentElement ? doc.documentElement.outerHTML : "";
  }

  async function openDxfPreview(revId, filename) {
    try {
      const res = await api(`/api/projects/${state.currentProjectId}/revisions/${revId}/preview`);
      const svgText = await res.text();
      $("dxfPreviewTitle").textContent = `CAD Preview: ${filename}`;
      $("dxfPreviewContainer").innerHTML = sanitizeSvgMarkup(svgText);
      $("dxfPreviewCard").classList.remove("hidden");
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function downloadOriginal(revId, filename) {
    try {
      const res = await api(`/api/projects/${state.currentProjectId}/revisions/${revId}/original`);
      const blob = await res.blob();
      triggerBlobDownload(blob, filename);
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function loadEvidence(focusId = null) {
    if (!state.currentProjectId) return;
    const params = new URLSearchParams();
    if ($("evidenceSearchInput").value.trim()) params.set("q", $("evidenceSearchInput").value.trim());
    if ($("evidenceRevisionFilter").value) params.set("revision_id", $("evidenceRevisionFilter").value);
    if ($("evidenceTypeFilter").value) params.set("source_type", $("evidenceTypeFilter").value);
    const data = await api(`/api/projects/${state.currentProjectId}/evidence?${params.toString()}`);
    state.evidenceItems = data.items || [];
    if (focusId) state.selectedEvidenceId = focusId;
    renderEvidenceList();
  }

  function renderEvidenceList() {
    const list = $("evidenceList");
    list.innerHTML = "";
    if (state.evidenceItems.length === 0) {
      list.innerHTML = '<div class="muted small" style="padding:12px;">No matching evidence items found.</div>';
      return;
    }
    state.evidenceItems.forEach((ev) => {
      const row = document.createElement("div");
      row.className = `ev-row${ev.id === state.selectedEvidenceId ? " active" : ""}`;
      row.innerHTML = `
        <div style="display:flex;justify-content:space-between;gap:6px;">
          <strong class="small">${esc(ev.filename)} (${esc(ev.revision_label)})</strong>
          <span class="badge badge-muted">${esc(ev.source_type)}</span>
        </div>
        <div class="muted small">${esc(ev.page_or_entity_ref)}</div>
        <div class="small" style="margin-top:3px;">${esc(ev.normalized_text.slice(0, 110))}</div>
      `;
      row.addEventListener("click", () => {
        state.selectedEvidenceId = ev.id;
        renderEvidenceList();
        renderEvidenceDetail(ev);
      });
      list.appendChild(row);
      if (ev.id === state.selectedEvidenceId) {
        renderEvidenceDetail(ev);
      }
    });
  }

  function renderEvidenceDetail(ev) {
    $("evidenceDetail").innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <strong>${esc(ev.filename)} (${esc(ev.revision_label)})</strong>
        <span class="badge ${ev.is_current ? "badge-ok" : "badge-warn"}">${ev.is_current ? "CURRENT REV" : "SUPERSEDED REV"}</span>
      </div>
      <div class="small muted" style="margin-bottom:8px;">
        <div><strong>Evidence ID:</strong> <code>${esc(ev.id)}</code></div>
        <div><strong>Source Type:</strong> ${esc(ev.source_type)} | <strong>Confidence:</strong> ${(ev.confidence * 100).toFixed(0)}%</div>
        <div><strong>Location Ref:</strong> ${esc(ev.page_or_entity_ref)}</div>
        ${ev.cad_layer ? `<div><strong>CAD Layer:</strong> ${esc(ev.cad_layer)} | <strong>Coords:</strong> ${esc(ev.cad_location || "-")}</div>` : ""}
        ${ev.flags && ev.flags.length ? `<div><strong>Flags:</strong> <span class="badge badge-danger">${esc(ev.flags.join(", "))}</span></div>` : ""}
      </div>
      <div class="small" style="font-weight:700;margin-bottom:4px;">Normalized Extracted Text (Untrusted Source Data):</div>
      <div class="pre-box">${esc(ev.normalized_text)}</div>
      <div class="small" style="font-weight:700;margin:8px 0 4px;">Raw Source Excerpt:</div>
      <div class="pre-box">${esc(ev.raw_text)}</div>
    `;
  }

  function renderRequirements(reqs) {
    const reviewed = reqs.filter((r) => ["VERIFIED", "EDITED", "REJECTED"].includes(r.status)).length;
    const covPct = reqs.length ? Math.round((reviewed / reqs.length) * 100) : 0;
    const conflicts = reqs.filter((r) => r.status === "CONFLICTING").length;
    $("clauseCoverageBadge").textContent = `${covPct}% Reviewed (${reviewed}/${reqs.length}) | ${conflicts} Conflict(s)`;

    const statuses = ["ALL", "PROPOSED", "UNRESOLVED", "VERIFIED", "EDITED", "CONFLICTING", "REJECTED"];
    const pills = $("reqFilterPills");
    pills.innerHTML = "";
    statuses.forEach((st) => {
      const count = st === "ALL" ? reqs.length : reqs.filter((r) => r.status === st).length;
      const btn = document.createElement("button");
      btn.className = `pill${state.reqFilter === st ? " active" : ""}`;
      btn.textContent = `${st} (${count})`;
      btn.addEventListener("click", () => {
        state.reqFilter = st;
        renderRequirements(reqs);
      });
      pills.appendChild(btn);
    });

    const list = $("requirementsList");
    list.innerHTML = "";
    const filtered = state.reqFilter === "ALL" ? reqs : reqs.filter((r) => r.status === state.reqFilter);
    if (filtered.length === 0) {
      list.innerHTML = '<div class="muted small">No requirements in this filter.</div>';
      return;
    }

    filtered.forEach((req) => {
      const card = document.createElement("div");
      card.className = "req-card";
      const citesHtml = req.citations.length
        ? req.citations
            .map(
              (c) =>
                `<button class="cite-pill" data-open-ev="${esc(c.id)}" title="${esc(c.excerpt)}">${esc(c.filename)} (${esc(c.revision_label)}) @ ${esc(c.page_or_entity_ref)}</button>`
            )
            .join("")
        : '<span class="badge badge-warn">No linked source evidence (gap / unverified item)</span>';

      card.innerHTML = `
        <div class="req-top">
          <div>
            <span class="badge badge-muted">${esc(req.category)}</span>
            <span class="badge ${statusBadgeClass(req.status)}">${esc(req.status)}</span>
            <span class="badge badge-muted">${esc(req.origin)}</span>
            <div class="req-title" style="margin-top:4px;">${esc(req.title)}</div>
          </div>
          <div class="muted small">${req.reviewer ? `Reviewed by ${esc(req.reviewer)} (${esc(req.reviewer_role)})` : "Pending human review"}</div>
        </div>
        <div class="req-body">${esc(req.statement)}</div>
        ${req.proposed_value ? `<div class="small"><strong>Basis / Value:</strong> ${esc(req.proposed_value)}</div>` : ""}
        ${req.uncertainty_note ? `<div class="req-uncertainty"><strong>Uncertainty:</strong> ${esc(req.uncertainty_note)}</div>` : ""}
        ${req.decision_rationale ? `<div class="small muted"><strong>Decision Rationale:</strong> ${esc(req.decision_rationale)}</div>` : ""}
        <div class="cite-row">${citesHtml}</div>
        <div class="req-actions">
          <button class="btn btn-ok btn-sm" data-req-act="VERIFY" data-req-id="${esc(req.id)}">Accept / Verify</button>
          <button class="btn btn-outline btn-sm" data-req-act="EDIT" data-req-id="${esc(req.id)}">Edit &amp; Verify</button>
          <button class="btn btn-outline btn-sm" data-req-act="MARK_CONFLICTING" data-req-id="${esc(req.id)}">Flag Conflict</button>
          <button class="btn btn-danger btn-sm" data-req-act="REJECT" data-req-id="${esc(req.id)}">Reject</button>
          <button class="btn btn-accent btn-sm" data-req-clar="${esc(req.id)}">Raise Clarification</button>
        </div>
      `;
      list.appendChild(card);
    });

    list.querySelectorAll("[data-open-ev]").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("evidenceSearchInput").value = "";
        $("evidenceRevisionFilter").value = "";
        $("evidenceTypeFilter").value = "";
        activateTab("evidence");
        loadEvidence(btn.dataset.openEv);
      });
    });

    list.querySelectorAll("[data-req-act]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const req = reqs.find((r) => r.id === btn.dataset.reqId);
        if (!req) return;
        $("drReqId").value = req.id;
        $("drAction").value = btn.dataset.reqAct;
        $("decideReqModalTitle").textContent = `${btn.dataset.reqAct}: ${req.title}`;
        $("drStatement").value = req.statement;
        $("drValue").value = req.proposed_value || "";
        $("drUncertainty").value = req.uncertainty_note || "";
        $("drRationale").value = "";
        $("modalDecideReq").classList.remove("hidden");
      });
    });

    list.querySelectorAll("[data-req-clar]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const req = reqs.find((r) => r.id === btn.dataset.reqClar);
        if (!req) return;
        $("clarModalTitle").textContent = "Raise Clarification from Requirement";
        $("clrEditId").value = "";
        $("clrLinkedReqId").value = req.id;
        $("clrEvidenceIds").value = JSON.stringify(req.evidence_ids || []);
        $("clrQuestion").value = `Clarify requirement "${req.title}": ${req.statement}`;
        $("clrOwner").value = "Fire Engineer / Client";
        $("clrDueDate").value = "";
        $("clrUpdateFields").classList.add("hidden");
        $("modalClarification").classList.remove("hidden");
      });
    });
  }

  function renderClarifications(clars) {
    const list = $("clarificationsList");
    list.innerHTML = "";
    if (clars.length === 0) {
      list.innerHTML = '<div class="muted small">No clarification questions logged yet.</div>';
      return;
    }
    clars.forEach((c) => {
      const card = document.createElement("div");
      card.className = "req-card";
      card.innerHTML = `
        <div class="req-top">
          <div>
            <span class="badge ${statusBadgeClass(c.status)}">${esc(c.status)}</span>
            <span class="badge badge-muted">${esc(c.category)}</span>
            <div class="req-title" style="margin-top:4px;">${esc(c.question)}</div>
          </div>
          <div class="muted small">Owner: <strong>${esc(c.owner)}</strong> | Due: ${esc(c.due_date || "Not set")}</div>
        </div>
        ${c.response_text ? `<div class="req-body"><strong>Response:</strong> ${esc(c.response_text)}</div>` : ""}
        ${c.decision_summary ? `<div class="small"><strong>Decision:</strong> ${esc(c.decision_summary)} (${esc(c.decided_by || "-")})</div>` : ""}
        <div class="req-actions">
          <button class="btn btn-outline btn-sm" data-edit-clar="${esc(c.id)}">Update Status / Decision</button>
        </div>
      `;
      list.appendChild(card);
    });

    list.querySelectorAll("[data-edit-clar]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const c = clars.find((x) => x.id === btn.dataset.editClar);
        if (!c) return;
        $("clarModalTitle").textContent = "Update Clarification & Decision";
        $("clrEditId").value = c.id;
        $("clrQuestion").value = c.question;
        $("clrOwner").value = c.owner;
        $("clrDueDate").value = c.due_date || "";
        $("clrStatus").value = c.status;
        $("clrResponse").value = c.response_text || "";
        $("clrDecisionSummary").value = c.decision_summary || "";
        $("clrUpdateFields").classList.remove("hidden");
        $("modalClarification").classList.remove("hidden");
      });
    });
  }

  function renderAudit(events) {
    const tbody = $("auditTableBody");
    tbody.innerHTML = "";
    if (!events.length) {
      tbody.innerHTML = '<tr><td colspan="6" class="muted">No audit events recorded.</td></tr>';
      return;
    }
    events.forEach((a) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td class="small">${esc(a.created_at.replace("T", " ").slice(0, 19))}Z</td>
        <td class="small">${esc(a.actor)} (${esc(a.actor_role)})</td>
        <td><span class="badge ${a.action.includes("DENIED") || a.action.includes("REJECTED") ? "badge-danger" : "badge-muted"}">${esc(a.action)}</span></td>
        <td class="small">${esc(a.object_type)}:${esc(a.object_id)}</td>
        <td class="small"><code>${esc(JSON.stringify(a.detail))}</code></td>
        <td class="small"><code>${esc(a.trace_id)}</code></td>
      `;
      tbody.appendChild(tr);
    });
  }

  async function exportPack(fmt) {
    if (!state.currentProjectId) return;
    try {
      const res = await fetch(`/api/projects/${state.currentProjectId}/export/${fmt}`, {
        headers: headers(),
      });
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const blob = await res.blob();
      const ext = fmt === "pdf" ? "pdf" : fmt === "csv" ? "csv" : "json";
      triggerBlobDownload(blob, `${state.currentProjectId}_handoff_pack.${ext}`);
      state.hasExportedOrDownloaded = true;
      await selectProject(state.currentProjectId);
      toast(`Controlled Handoff ${fmt.toUpperCase()} exported and logged.`);
    } catch (err) {
      toast(err.message, true);
    }
  }

  function triggerBlobDownload(blob, filename) {
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  function renderCadStudioOptions(docs, drafts) {
    const sel = $("cadSourceSelect");
    const prevVal = sel.value;
    sel.innerHTML = "";

    const projGroup = document.createElement("optgroup");
    projGroup.label = "Uploaded Project DXF Revisions";
    let projDxfCount = 0;
    docs.forEach((d) => {
      d.revisions.forEach((r) => {
        if (r.extension === ".dxf") {
          const opt = document.createElement("option");
          opt.value = `rev:${r.id}`;
          opt.textContent = `${r.original_filename} (${r.revision_label}${r.is_current ? " - CURRENT" : ""})`;
          projGroup.appendChild(opt);
          projDxfCount++;
        }
      });
    });
    if (projDxfCount > 0) sel.appendChild(projGroup);

    const sampleGroup = document.createElement("optgroup");
    sampleGroup.label = "Workspace Architectural CAD Plans (deliverables/)";
    (state.meta.sample_files || [])
      .filter((f) => f.name.toLowerCase().endsWith(".dxf"))
      .forEach((f) => {
        const opt = document.createElement("option");
        opt.value = `sample:${f.relative_path}`;
        const mb = (f.size_bytes / (1024 * 1024)).toFixed(1);
        opt.textContent = `${f.relative_path} (${mb} MB)`;
        if (f.name.includes("Ground_Floor_Architectural_Source")) opt.selected = true;
        sampleGroup.appendChild(opt);
      });
    sel.appendChild(sampleGroup);
    if (prevVal) {
      const match = Array.from(sel.options).find((o) => o.value === prevVal);
      if (match) sel.value = prevVal;
    }

    const hist = $("cadHistoryList");
    hist.innerHTML = "";
    if (!drafts.length) {
      hist.innerHTML = '<div class="muted small">No Australian fire-safety drawings drafted in this project yet.</div>';
    } else {
      drafts.forEach((dr) => {
        const card = document.createElement("div");
        card.className = "req-card";
        const devTotal = dr.summary?.total_devices ?? 0;
        const fp = dr.summary?.footprint_m ? `${dr.summary.footprint_m.width}m × ${dr.summary.footprint_m.height}m` : "-";
        card.innerHTML = `
          <div class="req-top">
            <div>
              <span class="badge badge-info">${esc(dr.ncc_class)}</span>
              <span class="badge badge-muted">${esc(dr.hazard_class)}</span>
              <div class="req-title" style="margin-top:4px;">${esc(dr.source_filename)} &rarr; ${devTotal} placed devices (${fp})</div>
            </div>
            <div class="muted small">Drafted by ${esc(dr.created_by)} | ${esc(dr.created_at.slice(0, 19).replace("T", " "))}Z</div>
          </div>
          <div class="req-actions">
            <button class="btn btn-outline btn-sm" data-open-draft="${esc(dr.id)}">Open Interactive Drawing</button>
            <button class="btn btn-primary btn-sm" data-dl-draft="${esc(dr.id)}" data-dl-name="${esc(dr.source_filename)}">Download .DXF</button>
          </div>
        `;
        hist.appendChild(card);
      });

      hist.querySelectorAll("[data-open-draft]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const dr = drafts.find((x) => x.id === btn.dataset.openDraft);
          if (dr) showCadDraftResult(dr);
        });
      });
      hist.querySelectorAll("[data-dl-draft]").forEach((btn) => {
        btn.addEventListener("click", () => {
          state.activeDraftId = btn.dataset.dlDraft;
          downloadActiveDraftDxf();
        });
      });
    }
  }

  async function runCadAgents(e) {
    e.preventDefault();
    if (!state.currentProjectId) return;
    const src = $("cadSourceSelect").value;
    if (!src) return;

    const payload = {
      revision_id: src.startsWith("rev:") ? src.slice(4) : null,
      workspace_sample_path: src.startsWith("sample:") ? src.slice(7) : null,
      jurisdiction_pack: $("cadJurisdictionPack").value,
      ncc_class: $("cadNccClass").value,
      hazard_class: $("cadHazardClass").value,
      unit_mode: $("cadUnitMode").value,
      sprinkler_spacing_m: parseFloat($("cadSprinklerSpacing").value),
      detector_spacing_m: parseFloat($("cadDetectorSpacing").value),
      hydrant_radius_m: parseFloat($("cadHydrantRadius").value),
      hose_reel_radius_m: parseFloat($("cadHoseRadius").value),
      emergency_light_spacing_m: parseFloat($("cadEmLightSpacing").value),
      max_travel_distance_m: parseFloat($("cadMaxTravel").value),
      include_sprinklers: $("chkIncSprinklers").checked,
      include_detection: $("chkIncDetection").checked,
      include_voice_evac: $("chkIncVoiceEvac").checked,
      include_clean_agent: $("chkIncCleanAgent").checked,
      include_hydrants: $("chkIncHydrants").checked,
      include_hose_reels: $("chkIncHoseReels").checked,
      include_egress: $("chkIncEgress").checked,
    };

    const btn = $("btnRunCadAgents");
    btn.disabled = true;
    $("cadStudioFeedback").textContent = "Running 5 Australian fire-safety drafting agents (clustering geometry, checking NCC/AS rules, placing systems, drafting DXF)...";
    const pipeTimer = startLivePipelineAnimation();
    try {
      const dr = await api(`/api/projects/${state.currentProjectId}/cad-draft`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      stopLivePipelineAnimation(pipeTimer, true);
      $("cadStudioFeedback").textContent = `Draft complete: ${dr.summary.total_devices} fire-safety devices drafted across AU layers.`;
      await selectProject(state.currentProjectId);
      await showCadDraftResult(dr);
      toast("Australian fire-safety CAD drawing generated!");
    } catch (err) {
      stopLivePipelineAnimation(pipeTimer, false);
      $("cadStudioFeedback").textContent = `Error: ${err.message}`;
      toast(err.message, true);
    } finally {
      btn.disabled = false;
    }
  }

  async function showCadDraftResult(dr) {
    state.activeDraftId = dr.id;
    $("cadDraftResultCard").classList.remove("hidden");
    const s = dr.summary || {};
    const params = dr.parameters || {};

    // Keep form dropdowns synced with the currently displayed draft result
    if (params.jurisdiction_pack && Array.from($("cadJurisdictionPack").options).some((o) => o.value === params.jurisdiction_pack)) {
      $("cadJurisdictionPack").value = params.jurisdiction_pack;
    }
    if (dr.ncc_class && Array.from($("cadNccClass").options).some((o) => o.value === dr.ncc_class)) {
      $("cadNccClass").value = dr.ncc_class;
    }
    if (dr.hazard_class) $("cadHazardClass").value = dr.hazard_class;
    if (params.sprinkler_spacing_m) $("cadSprinklerSpacing").value = params.sprinkler_spacing_m;
    if (params.max_travel_distance_m) $("cadMaxTravel").value = params.max_travel_distance_m;
    if (params.workspace_sample_path) {
      const sv = `sample:${params.workspace_sample_path}`;
      if (Array.from($("cadSourceSelect").options).some((o) => o.value === sv)) $("cadSourceSelect").value = sv;
    } else if (params.revision_id) {
      const rv = `rev:${params.revision_id}`;
      if (Array.from($("cadSourceSelect").options).some((o) => o.value === rv)) $("cadSourceSelect").value = rv;
    }

    $("cadResultTitle").textContent = `Fire-Safety CAD Draft: ${dr.source_filename}`;
    $("cadResultMeta").textContent =
      `${s.jurisdiction_pack || "NCC / AS (Australia)"} | ${dr.ncc_class} | Hazard: ${dr.hazard_class} | Footprint: ${s.footprint_m?.width ?? "-"}m × ${s.footprint_m?.height ?? "-"}m | Units: ${s.unit_name || "-"} | Blocks: ${s.blocks_expanded ?? 0} | Doors: ${s.door_openings_detected ?? 0}`;

    // Engineering Verification Checks Card (Grid Audit, Hydraulic Pressure, MEP Clash, Title Stamp)
    const hyd = s.hydraulics || {};
    const stamp = s.title_block_stamp || {};
    const clashLogs = s.mep_clash_logs || [];
    $("cadEngChecksBox").innerHTML = `
      <div class="eng-check-card">
        <strong>Grid Spacing Audit</strong>
        <div class="small muted">${esc(s.grid_spacing_audit || "Standard design grid applied.")}</div>
      </div>
      <div class="eng-check-card">
        <strong>Hydraulic Worst-Case Check</strong>
        <div><span class="badge ${hyd.status === "PASS" ? "badge-ok" : "badge-warn"}">${esc(hyd.status || "CHECK")}</span> <span class="small">${esc(hyd.summary || "-")}</span></div>
      </div>
      <div class="eng-check-card">
        <strong>MEP Clash Avoidance</strong>
        <div class="small muted">${clashLogs.length ? esc(clashLogs.slice(0, 2).join("; ")) : "No mechanical duct clashes detected (0 offsets required)."}</div>
      </div>
      <div class="eng-check-card">
        <strong>Title Block &amp; Governance Gate</strong>
        <div class="small">DRAWN: <code>${esc(stamp.drawn || "Pyrova Agent")}</code> | CHECKED: <span class="badge ${dr.engineer_signed_by ? "badge-ok" : "badge-danger"}">${esc(dr.engineer_signed_by || stamp.checked || "Awaiting engineer")}</span></div>
      </div>
    `;

    // Agent traces
    const traceGrid = $("cadAgentTraceGrid");
    traceGrid.innerHTML = "";
    (dr.agent_trace || []).forEach((t) => {
      const div = document.createElement("div");
      div.className = "agent-step";
      div.innerHTML = `
        <div class="agent-step-head"><span>${esc(t.agent)}</span><span>${t.duration_ms} ms</span></div>
        <div>${esc(t.summary)}</div>
      `;
      traceGrid.appendChild(div);
    });

    // Fetch SVG
    const svgRes = await api(`/api/projects/${state.currentProjectId}/cad-drafts/${dr.id}/svg`);
    const svgText = await svgRes.text();
    $("cadSvgCanvas").innerHTML = sanitizeSvgMarkup(svgText);
    $("cadDeviceInspector").innerHTML = '<span>Tip: <strong>Scroll</strong> to zoom, <strong>drag</strong> to pan, and <strong>hover or click</strong> any fire-safety symbol to inspect its standard &amp; coordinates.</span>';
    state.cadPanX = 0;
    state.cadPanY = 0;
    setCadZoom(1.0);
    bindSvgDeviceInspector();

    // Pyrova standard CAD layer toggles
    const layers = [
      { id: "A-WALL", label: "A-WALL (Base)", color: "#94a3b8" },
      { id: "A-ANNO", label: "A-ANNO (Rooms)", color: "#cbd5e1" },
      { id: "FP-SPRK", label: "FP-SPRK (Sprinklers)", color: "#38bdf8" },
      { id: "FP-PIPE", label: "FP-PIPE (Mains)", color: "#0284c7" },
      { id: "FP-SIZE", label: "FP-SIZE (Ø25–Ø100)", color: "#7dd3fc" },
      { id: "FA-SMOKE", label: "FA-SMOKE (Detectors)", color: "#facc15" },
      { id: "FA-MCP", label: "FA-MCP (Call Pts)", color: "#f43f5e" },
      { id: "FA-ALARM-LOOP", label: "FA-ALARM-LOOP", color: "#eab308" },
      { id: "VE-SPKR", label: "VE-SPKR (Voice)", color: "#c084fc" },
      { id: "FH-HYD", label: "FH-HYD (Hydrants)", color: "#dc2626" },
      { id: "FH-REEL", label: "FH-REEL (Hose Reels)", color: "#f97316" },
      { id: "CA-AGENT", label: "CA-AGENT (Clean Agent)", color: "#2dd4bf" },
      { id: "EL-EXIT", label: "EL-EXIT (Egress)", color: "#22c55e" },
      { id: "COVERAGE-RINGS", label: "Coverage Rings", color: "#f87171" },
      { id: "NCC-TRAVEL-ALERT", label: "Travel Paths", color: "#fb7185" },
    ];
    const toggles = $("cadLayerToggles");
    toggles.innerHTML = "";
    layers.forEach((ly) => {
      const lbl = document.createElement("label");
      const chk = document.createElement("input");
      chk.type = "checkbox";
      chk.checked = true;
      chk.addEventListener("change", () => {
        const g = $("cadSvgCanvas").querySelector(`g[data-layer="${ly.id}"]`);
        if (g) g.style.display = chk.checked ? "" : "none";
      });
      const dot = document.createElement("span");
      dot.style.cssText = `display:inline-block;width:9px;height:9px;border-radius:50%;background:${ly.color};`;
      lbl.appendChild(chk);
      lbl.appendChild(dot);
      lbl.appendChild(document.createTextNode(ly.label));
      toggles.appendChild(lbl);
    });

    // BOM table
    const bomBody = $("cadBomBody");
    bomBody.innerHTML = "";
    Object.entries(s.device_counts || {}).forEach(([k, v]) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `<td>${esc(k)}</td><td><strong>${esc(v)}</strong></td>`;
      bomBody.appendChild(tr);
    });

    // Alerts & Rules
    const alertsBox = $("cadAlertsBox");
    alertsBox.innerHTML = "";
    const eg = s.egress_check_stats || {};
    if (eg.direct_fallback > 0 || s.travel_alerts_truncated || eg.fabricated_exits) {
      const info = document.createElement("div");
      info.className = "small muted";
      info.textContent = `Egress screening: ${eg.wall_routed || 0} wall-routed, ${eg.direct_fallback || 0} direct-fallback` +
        (s.travel_alerts_truncated ? ` | Showing top 25 of ${eg.total_alerts} alerts` : "") +
        (eg.fabricated_exits ? " | Corner exits synthesized (no exit labels found)" : "");
      alertsBox.appendChild(info);
    }
    const alerts = s.travel_alerts || [];
    if (alerts.length === 0) {
      alertsBox.innerHTML += '<div class="badge badge-ok">No rooms exceeded nominal NCC travel threshold.</div>';
    } else {
      alerts.slice(0, 8).forEach((a) => {
        const div = document.createElement("div");
        div.className = "req-uncertainty";
        div.textContent = `NCC Travel Review (${a.path_mode || "ROUTED"}): "${a.room}" is ${a.distance_m}m to exit (limit ${a.limit_m}m).`;
        alertsBox.appendChild(div);
      });
    }
    (s.rules_applied || []).forEach((r) => {
      const p = document.createElement("div");
      p.className = "small muted";
      p.textContent = `• ${r}`;
      alertsBox.appendChild(p);
    });
  }

  function setCadZoom(z) {
    state.cadZoom = Math.min(5.0, Math.max(0.5, z));
    applyCadTransform();
    $("btnZoomReset").textContent = `${Math.round(state.cadZoom * 100)}%`;
  }

  function applyCadTransform() {
    $("cadSvgCanvas").style.transform = `translate(${state.cadPanX}px, ${state.cadPanY}px) scale(${state.cadZoom})`;
  }

  function bindSvgDeviceInspector() {
    const inspector = $("cadDeviceInspector");
    const devs = $("cadSvgCanvas").querySelectorAll(".cad-dev");
    let pinnedEl = null;
    const renderInfo = (el, pinned) => {
      const lbl = el.dataset.label || "";
      const typ = el.dataset.type || "";
      const std = el.dataset.std || "";
      const lyr = el.dataset.layerName || "";
      const coords = el.dataset.coords || "";
      inspector.innerHTML = `
        <span><strong>${esc(lbl)}</strong> (${esc(typ)}) &bull; Standard: <span class="badge badge-info">${esc(std)}</span> &bull; Layer: <code>${esc(lyr)}</code> &bull; Coords: <code>${esc(coords)}</code></span>
        <span class="muted small">${pinned ? "Selected symbol" : "Hovering symbol"}</span>
      `;
    };
    devs.forEach((el) => {
      el.addEventListener("mouseenter", () => {
        if (!pinnedEl) renderInfo(el, false);
      });
      el.addEventListener("click", (e) => {
        e.stopPropagation();
        pinnedEl = el;
        renderInfo(el, true);
      });
    });
    $("cadSvgCanvas").addEventListener("click", () => {
      pinnedEl = null;
    });
  }

  function startLivePipelineAnimation() {
    const steps = [
      "1. GeometryClusterAgent",
      "2. AustralianCodeAgent",
      "3. SuppressionDetectionAgent",
      "4. HydrantEgressAgent",
      "5. CadDrafterQAAgent",
    ];
    const bar = $("cadLiveProgress");
    bar.classList.remove("hidden");
    let idx = 0;
    const draw = () => {
      bar.innerHTML = steps
        .map((s, i) => {
          const cls = i < idx ? "done" : i === idx ? "running" : "";
          const badge = i < idx ? "Done" : i === idx ? "Running..." : "Queued";
          return `<div class="live-pipe-item ${cls}"><strong>${esc(s)}</strong><div>${badge}</div></div>`;
        })
        .join("");
    };
    draw();
    return setInterval(() => {
      if (idx < steps.length - 1) {
        idx++;
        draw();
      }
    }, 550);
  }

  function stopLivePipelineAnimation(timer, success) {
    clearInterval(timer);
    if (!success) {
      $("cadLiveProgress").classList.add("hidden");
      return;
    }
    const items = $("cadLiveProgress").querySelectorAll(".live-pipe-item");
    items.forEach((el) => {
      el.classList.remove("running");
      el.classList.add("done");
      el.lastElementChild.textContent = "Complete";
    });
  }

  function applyCadPreset(preset) {
    const map = {
      clinic: { ncc: "Class 9a (Healthcare / Clinic)", hazard: "LH", sp: 3.6, det: 7.5, travel: 30 },
      workshop: { ncc: "Class 8 (Industrial / Workshop)", hazard: "OH2", sp: 3.0, det: 7.5, travel: 40 },
      office: { ncc: "Class 5 (Office)", hazard: "LH", sp: 3.6, det: 7.5, travel: 40 },
      warehouse: { ncc: "Class 7a/7b (Carpark / Warehouse)", hazard: "OH3", sp: 2.8, det: 7.5, travel: 40 },
    };
    const cfg = map[preset];
    if (!cfg) return;
    $("cadNccClass").value = cfg.ncc;
    $("cadHazardClass").value = cfg.hazard;
    $("cadSprinklerSpacing").value = cfg.sp;
    $("cadDetectorSpacing").value = cfg.det;
    $("cadMaxTravel").value = cfg.travel;
    toast(`Applied preset: ${cfg.ncc} (${cfg.hazard})`);
  }

  async function deleteProjectById(projectId) {
    try {
      await api(`/api/projects/${projectId}`, { method: "DELETE" });
      if (state.currentProjectId === projectId) {
        state.currentProjectId = null;
        state.workspace = null;
        $("projectView").classList.add("hidden");
        $("emptyState").classList.remove("hidden");
      }
      await refreshProjects();
      renderGuide();
      toast("Project removed.");
    } catch (err) {
      toast(err.message, true);
    }
  }

  function renderStages(p) {
    const bar = $("elevenStageBar");
    const stages = state.meta.stages || [];
    bar.innerHTML = "";
    stages.forEach((st) => {
      const btn = document.createElement("button");
      btn.type = "button";
      const cls = st.num < p.stage_number ? "done" : st.num === p.stage_number ? "current" : "";
      btn.className = `stage-pill ${cls}`;
      btn.innerHTML = `<span class="stage-phase">${esc(st.phase)}</span>${st.num}. ${esc(st.name)}`;
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/projects/${p.id}/stage`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ stage_number: st.num }),
          });
          await selectProject(p.id);
          toast(`Moved project to Stage ${st.num}: ${st.name}`);
        } catch (err) {
          toast(err.message, true);
        }
      });
      bar.appendChild(btn);
    });
  }

  async function submitEngineerSignoff(e) {
    e.preventDefault();
    if (!state.currentProjectId || !state.activeDraftId) return;
    try {
      await api(`/api/projects/${state.currentProjectId}/cad-drafts/${state.activeDraftId}/signoff`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          engineer_name: $("esName").value,
          license_or_pin: $("esPin").value,
          rationale: $("esNotes").value,
        }),
      });
      $("modalEngineerSignoff").classList.add("hidden");
      await selectProject(state.currentProjectId);
      const dr = (state.workspace.generated_drawings || []).find((x) => x.id === state.activeDraftId);
      if (dr) await showCadDraftResult(dr);
      toast("Prototype Engineer Sign-Off recorded and drawing stamped (NOT FOR CONSTRUCTION).");
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function loadEstimatorBoq() {
    if (!state.currentProjectId) return;
    const mPct = parseFloat($("boqMarginPct").value || "22");
    const mFloor = parseFloat($("boqMarginFloor").value || "18");
    const valLim = parseFloat($("boqValueLimit").value || "150000");
    const q = new URLSearchParams({
      margin_pct: String(mPct),
      margin_floor_pct: String(mFloor),
      value_limit: String(valLim),
    });
    if (state.activeDraftId) q.set("draft_id", state.activeDraftId);

    const data = await api(`/api/projects/${state.currentProjectId}/estimator-boq?${q.toString()}`);
    const tbody = $("boqTableBody");
    const kpi = $("boqKpiGrid");
    const guardList = $("commercialGuardrailsList");
    tbody.innerHTML = "";
    guardList.innerHTML = "";

    if (!data.has_draft) {
      $("boqMatchBadge").textContent = "Run CAD Studio first to extract take-offs";
      kpi.innerHTML = "";
      tbody.innerHTML = '<tr><td colspan="8" class="muted">No CAD drawing drafted yet. Run Tab 6 first.</td></tr>';
      return;
    }

    const sm = data.summary;
    $("boqMatchBadge").textContent = `Catalogue Match: ${sm.auto_match_pct}% (Target >= 85%)`;
    $("boqMatchBadge").className = `badge ${sm.auto_match_pct >= 85 ? "badge-ok" : "badge-warn"}`;

    kpi.innerHTML = `
      <div class="kpi-card"><div class="kpi-label">BOQ Line Items</div><div class="kpi-val">${sm.line_count}</div></div>
      <div class="kpi-card"><div class="kpi-label">Catalogue Match</div><div class="kpi-val">${sm.auto_match_pct}%</div></div>
      <div class="kpi-card"><div class="kpi-label">Total Cost</div><div class="kpi-val">$${Number(sm.total_cost).toLocaleString()}</div></div>
      <div class="kpi-card"><div class="kpi-label">Total Bid Sell</div><div class="kpi-val">$${Number(sm.total_bid).toLocaleString()}</div></div>
      <div class="kpi-card"><div class="kpi-label">Gross Margin</div><div class="kpi-val">${sm.margin_pct}%</div></div>
    `;

    data.items.forEach((it) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td><code>${esc(it.sku)}</code></td>
        <td><strong>${esc(it.item)}</strong><div class="muted small">${esc(it.description)}</div></td>
        <td>${esc(it.qty)}</td>
        <td>${esc(it.unit)}</td>
        <td><span class="badge ${it.match_status === "Matched" ? "badge-ok" : "badge-warn"}">${esc(it.match_status)} (${it.match_score}%)</span></td>
        <td>$${Number(it.unit_cost).toFixed(2)}</td>
        <td>$${Number(it.line_cost).toLocaleString()}</td>
        <td><strong>$${Number(it.line_sell).toLocaleString()}</strong></td>
      `;
      tbody.appendChild(tr);
    });

    if (!data.engineer_signed_by) {
      guardList.innerHTML += '<div class="req-uncertainty"><strong>Engineer Gate Blocked:</strong> Named Engineer 2-Factor Sign-Off is required in Tab 6 before quote issuance.</div>';
    } else {
      guardList.innerHTML += `<div class="badge badge-ok">Engineer Gate Passed: ${esc(data.engineer_signed_by)}</div>`;
    }

    (data.guardrails || []).forEach((g) => {
      const div = document.createElement("div");
      div.className = "req-uncertainty";
      div.textContent = `[${g.severity}] ${g.message}`;
      guardList.appendChild(div);
    });

    const gateBadge = $("commercialGateBadge");
    if (data.commercial_approved_by) {
      gateBadge.textContent = `APPROVED by ${data.commercial_approved_by}`;
      gateBadge.className = "badge badge-ok";
    } else if (sm.requires_commercial_signoff || !data.engineer_signed_by) {
      gateBadge.textContent = "COMMERCIAL & ENGINEER SIGN-OFF REQUIRED";
      gateBadge.className = "badge badge-danger";
    } else {
      gateBadge.textContent = "READY FOR APPROVAL";
      gateBadge.className = "badge badge-info";
    }
  }

  async function approveCommercialQuote() {
    if (!state.currentProjectId) return;
    try {
      await api(`/api/projects/${state.currentProjectId}/commercial-approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          margin_pct: parseFloat($("boqMarginPct").value || "22"),
          margin_floor_pct: parseFloat($("boqMarginFloor").value || "18"),
          value_limit: parseFloat($("boqValueLimit").value || "150000"),
          rationale: "Commercial Manager reviewed BOQ & margin floor.",
        }),
      });
      await selectProject(state.currentProjectId);
      await loadEstimatorBoq();
      toast("Commercial Manager quote approval recorded!");
    } catch (err) {
      toast(err.message, true);
    }
  }

  async function runAiStudioReview() {
    if (!state.currentProjectId) return;
    const key = $("geminiKeyInput").value.trim();
    const box = $("aiReviewResult");
    box.classList.remove("hidden");
    box.textContent = "Calling Google AI Studio review...";
    try {
      const res = await api(`/api/projects/${state.currentProjectId}/ai-review`, {
        method: "POST",
        headers: key ? { "X-Gemini-Api-Key": key } : {},
      });
      box.textContent = `[${res.model || "Google AI Studio"}] ${res.commentary}`;
    } catch (err) {
      box.textContent = `Error: ${err.message}`;
    }
  }

  async function launchQuickCadScenario({ projectName, samplePath, preset }) {
    try {
      toast("Creating project & preparing Australian CAD studio...");
      const created = await api("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: projectName,
          client_name: "Interactive Demo",
          enquiry_reference: "AU-CAD-DEMO",
          owner: $("actorNameInput").value || "Alex Morgan",
        }),
      });
      await refreshProjects();
      await selectProject(created.id);
      activateTab("cadstudio");
      applyCadPreset(preset);
      const targetVal = `sample:${samplePath}`;
      const sel = $("cadSourceSelect");
      if (Array.from(sel.options).some((o) => o.value === targetVal)) {
        sel.value = targetVal;
      }
      await runCadAgents({ preventDefault: () => {} });
    } catch (err) {
      toast(err.message, true);
    }
  }

  function renderGuide() {
    const ws = state.workspace;
    const hasProject = Boolean(ws);
    const hasDocs = hasProject && ws.documents.length > 0;
    const hasVerifiedCtx = hasProject && ws.project.context_verified;
    const hasDraft = hasProject && (ws.generated_drawings || []).length > 0;

    const steps = [
      {
        num: 1,
        title: "Start Project or Demo",
        desc: "Create an intake or launch a live DXF scenario.",
        done: hasProject,
        btnText: hasProject ? "Open Overview" : "Run Clinic Demo",
        action: () => {
          if (!hasProject) {
            launchQuickCadScenario({
              projectName: "Hospital Ground Floor — AU Fire Demo",
              samplePath: "source_xrefs/Ground_Floor_Architectural_Source.dxf",
              preset: "clinic",
            });
          } else {
            activateTab("overview");
          }
        },
      },
      {
        num: 2,
        title: "Upload / Inspect Files",
        desc: "Drag-drop DXF/PDFs or load deliverables.",
        done: hasDocs,
        btnText: "Go to Documents",
        action: async () => {
          if (!hasProject) {
            await $("btnLoadSamples").click();
          } else {
            activateTab("documents");
          }
        },
      },
      {
        num: 3,
        title: "Confirm AU Context",
        desc: "Verify jurisdiction, NCC class & fire strategy.",
        done: hasVerifiedCtx,
        btnText: "Verify Context",
        action: () => {
          if (!hasProject) {
            toast("Create or launch a project first (Step 1).");
            return;
          }
          activateTab("overview");
          $("ctxCountry").value = "Australia";
          $("ctxState").value = "NSW";
          $("ctxBuildingUse").value = "Class 9a Healthcare Clinic";
          $("ctxCodeEdition").value = "NCC 2022 / AS 2118.1 / AS 1670.1";
          $("ctxFireStrategy").value = "DRAFT_SUPPLIED";
          $("ctxRationale").value = "Pre-filled via Interactive Walkthrough";
          toast("Context fields pre-filled! Click 'Save & Record Decision' to confirm.");
        },
      },
      {
        num: 4,
        title: "Draft AU Fire CAD",
        desc: "Run the 5 agents on massive CAD plans.",
        done: hasDraft,
        btnText: hasDraft ? "View CAD Studio" : "Open & Run Agents",
        action: () => {
          if (!hasProject) {
            launchQuickCadScenario({
              projectName: "Hospital Ground Floor — AU Fire Demo",
              samplePath: "source_xrefs/Ground_Floor_Architectural_Source.dxf",
              preset: "clinic",
            });
            return;
          }
          activateTab("cadstudio");
        },
      },
      {
        num: 5,
        title: "Inspect & Export",
        desc: "Pan/zoom CAD, toggle layers, download DXF/PDF.",
        done: state.hasExportedOrDownloaded,
        btnText: hasDraft ? "Download .DXF" : "Export Handoff PDF",
        action: () => {
          if (!hasProject) {
            toast("Run a demo first so there is a drawing/pack to export.");
            return;
          }
          if (hasDraft) {
            state.activeDraftId = ws.generated_drawings[0].id;
            downloadActiveDraftDxf();
          } else {
            exportPack("pdf");
          }
        },
      },
    ];

    const activeIdx = steps.findIndex((s) => !s.done);
    const grid = $("guideStepsGrid");
    grid.innerHTML = "";
    steps.forEach((st, i) => {
      const isCurrent = i === (activeIdx === -1 ? steps.length - 1 : activeIdx);
      const card = document.createElement("div");
      card.className = `guide-step${st.done ? " done" : ""}${isCurrent && !st.done ? " active" : ""}`;
      card.innerHTML = `
        <div>
          <div class="guide-step-top">
            <span>Step ${st.num}: ${esc(st.title)}</span>
            <span class="badge ${st.done ? "badge-ok" : isCurrent ? "badge-info" : "badge-muted"}">${st.done ? "DONE" : isCurrent ? "NEXT" : "PENDING"}</span>
          </div>
          <div class="muted small" style="margin-top:3px;">${esc(st.desc)}</div>
        </div>
      `;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `btn btn-sm ${isCurrent && !st.done ? "btn-primary" : "btn-outline"}`;
      btn.textContent = st.btnText;
      btn.addEventListener("click", st.action);
      card.appendChild(btn);
      grid.appendChild(card);
    });
  }

  async function downloadActiveDraftDxf() {
    if (!state.currentProjectId || !state.activeDraftId) return;
    try {
      const res = await fetch(
        `/api/projects/${state.currentProjectId}/cad-drafts/${state.activeDraftId}/dxf`,
        { headers: headers() }
      );
      if (!res.ok) throw new Error(`DXF download failed (${res.status})`);
      const blob = await res.blob();
      triggerBlobDownload(blob, `${state.activeDraftId}_AU_FIRE_SAFETY_DRAFT.dxf`);
      state.hasExportedOrDownloaded = true;
      renderGuide();
      toast("AutoCAD .DXF fire-safety drawing downloaded.");
    } catch (err) {
      toast(err.message, true);
    }
  }

  init().catch((err) => toast(`Initialization error: ${err.message}`, true));
})();
