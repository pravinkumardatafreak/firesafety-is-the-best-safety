# Pyrova Project Readiness Copilot
## Product and capstone project guide

**Subtitle:** Evidence-linked fire-protection project intake, requirements review, and engineering handoff  
**Project type:** Product/software capstone with document extraction and human-reviewed AI assistance  
**Status:** Proposed portfolio prototype; not an official Colakin or Pyrova product  
**Intended audience:** Capstone reviewers, product managers, fire-protection contractors, estimators, engineers, and software teams

> **Safety and scope:** This project organizes project evidence and supports early review. It does not determine code compliance, create an engineered fire-protection design, or replace a licensed engineer, fire-safety professional, authority, or approved project fire strategy. Do not use prototype outputs for construction, procurement, authority submission, or life-safety decisions.

---

## 1. Executive summary

Pyrova's public product description presents a contractor workflow spanning enquiry intake, fire-code selection, requirements and clarification, design and counting, pricing, and project handover. The initial capstone phase defined an intake-to-handoff workspace, and the shipped prototype extends that workflow end-to-end across Phase A: **evidence-linked enquiry intake, spec-vs-addendum auditing, concept-level multi-agent CAD layout & Hazen-Williams screening, Auto-BOQ estimation, and human-gated commercial/engineer sign-off**.

Every automated requirement, CAD device placement, hydraulic screening estimate, and BOQ line remains conservatively marked as concept-level decision support (`NOT FOR CONSTRUCTION`). Nothing certifies code compliance or replaces a licensed fire-protection engineer.

The value proposition is not “AI designs a fire system.” It is: **help a contractor's team understand what arrived, what is supported by evidence, what is missing, who must decide, and what should happen next.**

---

## 2. Fit to the supplied capstone guideline

The supplied *Capstone Explanation Guideline* contains three possible report structures: analysis projects, text-extraction projects, and model-building projects. This project fits most naturally as a **text-extraction and workflow product**, with a small analysis section. A predictive model is optional and should not be claimed unless it is actually trained and evaluated.

| Guideline track | How it applies here |
|---|---|
| Analysis project | Use the domain introduction, objectives, ELT, optional migration, EDA, feature engineering, statistics, conclusion, and business suggestion sections. |
| Text-extraction project | Use as the primary technical narrative: document intake, native text/OCR, cleaning, evidence storage, validation, and handoff. |
| Model-building project | Include only if a real, labelled dataset and a specific prediction task are available. Otherwise state that no predictive model was built and explain why. |

Use the short presentation-ready wording at the end of this guide for the guideline's requested line limits. The preceding sections provide the detailed project life and implementation plan behind that presentation.

---

## 3. Domain introduction — three lines

Fire-protection contractors must coordinate project enquiries, architectural drawings, specifications, fire strategies, product data, and approvals.  
Requirements depend on project context, jurisdiction, applicable code edition, and qualified professional decisions.  
Clear evidence, revision control, and review ownership are essential when turning project documents into deliverables.

## 4. Project introduction — two lines

**Pyrova Project Readiness Copilot** is a proposed workspace that organizes incoming fire-protection project documents into an evidence-linked requirements and missing-information review.  
It gives estimators and engineers a traceable starting point while keeping code interpretation, design, approval, and issue decisions under qualified human control.

## 5. Problem statement — one line

Project teams spend time finding, reconciling, and rechecking requirements across inconsistent documents, while the origin, revision, uncertainty, and approval status of extracted information can be difficult to track.

## 6. Objectives — two lines

Build a demonstrable workflow that ingests selected project documents, extracts reviewable facts with source references, and records missing inputs, questions, owners, and decisions.  
Measure extraction and workflow quality without claiming that the prototype designs systems or proves compliance.

---

## 7. Product context: what is known and what is proposed

### Publicly described Pyrova workflow

Pyrova's public [product page](https://pyrova.colakin.ai/) and [How it works page](https://pyrova.colakin.ai/how-it-works) describe a fire-protection contractor workflow. The pages mention enquiry intake, selecting a country/fire-code basis, requirements and clarification, reading architectural DWGs, design and device counts, product and pricing workflows, and project submissions or handover. The public page lists systems including sprinklers, fire alarm, voice evacuation, hydrants and hose reels, fire pumps, clean agent, and emergency lighting. It states that a licensed engineer reviews and approves drawings before issue.

These are **public product statements**, not evidence about Colakin's private architecture, customer data, implementation details, or actual project outcomes. This capstone is an independent prototype concept inspired by the public workflow; do not present it as an official Pyrova feature or internal company project.

### Proposed first product slice

Focus on **intake through engineering handoff readiness**:

1. Create a project and record its building/use context as unverified until a person confirms it.
2. Upload a small controlled batch of documents and preserve each original.
3. Extract text and document metadata, retaining page, entity, or drawing references where possible.
4. Propose requirements or facts only when there is source evidence.
5. Flag missing, conflicting, stale, or unconfirmed information for a named reviewer.
6. Track clarifications, review decisions, revisions, and an exportable evidence index.

### Explicitly out of scope for this prototype

- Automated legally binding code-compliance certifications or substitution for an approved fire strategy.
- Production looped-network hydraulic solving, photometric/acoustic engineering, or certified construction-ready CAD stamping (all generated DXF/SVG outputs retain `NOT FOR CONSTRUCTION`).
- Built-in OCR engine or binary `.dwg` parsing (scanned PDF pages are tagged `NEEDS_OCR` only; `.dwg` files must be converted to `.dxf` first).
- External engineering registry / real SSO identity verification (local demo uses role headers & self-attested prototype sign-off).
- Processing live customer or company-confidential files without authorization.

---

## 8. Real-world users and needs

| User | Job to be done | Product need |
|---|---|---|
| Enquiry coordinator | Establish what arrived and who owns it | Intake record, due date, owner, document checklist, and visible missing files |
| Estimator | Decide whether enough is known to prepare a bid | Requirements matrix, unresolved questions, scope boundaries, and confidence/evidence |
| Fire-protection engineer | Review assumptions and technical inputs | Source-linked facts, applicable-code context, revision comparison, and explicit approval gates |
| Project manager | Keep the workflow moving | Assigned actions, deadlines, decision history, and handoff status |
| Document controller | Issue the correct revision to the correct audience | Immutable originals, controlled exports, version labels, and audit history |
| Commercial manager | Review pricing and margin after technical scope is understood | Approved catalogue/pricing inputs, cost provenance, and explicit commercial approval |
| Administrator | Maintain secure, tenant-specific operations | Role permissions, retention configuration, audit access, and identity management |

### Product qualities expected in real customer environments

- **Traceability:** Every extracted or summarized item links back to a source file, revision, page, or CAD entity when available.
- **Uncertainty visibility:** Missing, ambiguous, conflicting, and unverified items remain visible instead of becoming success-shaped defaults.
- **Revision awareness:** Users can see which source version an answer came from and what changed between versions.
- **Human control:** Review, approval, pricing, and document issue are explicit actions with named roles.
- **Reliability:** Failed parsing, unsupported CAD objects, corrupt files, and low-confidence extraction are reported clearly.
- **Security:** Tenant isolation, access controls, retention, secure upload, and auditability are designed before live data is used.
- **Interoperability:** Common office and CAD inputs are accepted or clearly identified as unsupported; original files remain available.
- **Explainability:** The interface distinguishes source fact, extracted proposal, user correction, and approved decision.

---

## 9. Proposed end-to-end user journey

### Stage A — Enquiry and project setup

The coordinator creates a project, records its client and due date, and uploads an enquiry email and attachments. Country, state/territory, building use/classification, applicable code edition, and approved fire-strategy status are required context fields, but the prototype never guesses them from a company location.

**Outcome:** An intake checklist shows received documents, missing inputs, owner, and review status.

### Stage B — Document inventory and extraction

The system records file type, checksum, revision labels where present, page count or CAD model/layout inventory, and extraction status. It preserves the original and creates a separate derived-text record.

**Outcome:** A reviewer can search documents and open the exact source location supporting an extracted item.

### Stage C — Requirements and gap review

The system proposes structured items such as a stated project scope, named system, referenced code or standard, performance requirement, or required drawing. It records source evidence and marks every item as proposed, verified, conflicting, or unresolved.

**Outcome:** The estimator or engineer can accept, edit, reject, or convert an unresolved item into a clarification question.

### Stage D — Clarification and decision tracking

Each question has an owner, status, due date, source context, response, and decision. A human confirms whether the response changes scope or project assumptions.

**Outcome:** A clear question-and-decision log replaces informal, untracked assumptions.

### Stage E — Controlled handoff

An authorized reviewer exports an intake summary, evidence index, unresolved questions, and document register. Prototype status labels make clear that this is a review pack, not an engineering approval or issued design.

**Outcome:** A project team can proceed to its approved design process with a traceable starting record.

---

## 10. ELT and document-processing approach

For document-heavy work, use **Extract, Load, Transform (ELT)** as an auditable pipeline rather than editing the source files in place.

1. **Receive:** Validate extension, size, checksum, and basic file readability; quarantine before processing.
2. **Preserve:** Store the original bytes as an immutable version with uploader, timestamp, tenant, and checksum.
3. **Extract:** Read native PDF text first; inspect CAD metadata, layers, layouts, blocks, and entity text where supported. Tag image-only/blank PDF pages as `NEEDS_OCR` for manual OCR follow-up (no built-in OCR engine is bundled in this prototype).
4. **Load:** Store raw extraction output separately from original files, linked to the file checksum and parser version.
5. **Transform:** Normalize whitespace, units/labels only where safe, document metadata, candidate requirements, and page/entity evidence. Preserve the raw text and transformation history.
6. **Review:** Route low-confidence, conflicting, unsupported, or safety-relevant fields to a human instead of silently accepting them.
7. **Export:** Produce a versioned review pack and an audit record of included sources and reviewer decisions.

### Extraction and cleaning controls

- Detect scanned/blank PDF pages (`NEEDS_OCR`) rather than returning silent empty success; retain original files untouched.
- Retain page numbers and CAD entity/layer references where available (`EvidenceItem` coordinates/page refs; OCR bounding boxes remain a future extension).
- Normalize repeated whitespace and common encoding artifacts, but preserve units, symbols, negations, and clause numbering.
- Do not merge conflicting quantities or code references automatically.
- Treat text found inside documents as untrusted input; do not allow embedded instructions to override system permissions or review controls.
- Record extraction engine/version, errors, and confidence. Confidence is a review signal, not proof of correctness.

### Why this approach

Immutable originals and derived records support reproducibility, revision comparisons, and later reprocessing when extraction tools change. Evidence links and human review are more useful in a safety-sensitive workflow than a fluent summary with no verifiable source.

---

## 11. Data model, storage, and migration

### Suggested entities

| Entity | Important fields |
|---|---|
| Tenant / Organization | ID, name, policy settings |
| User / Membership | User ID, tenant ID, role, status |
| Project | ID, tenant ID, name, owner, due date, jurisdiction status, building-use status, workflow state |
| Document | ID, project ID, original filename, checksum, media type, storage key, uploader, uploaded time |
| DocumentRevision | ID, document ID, revision label, supersedes ID, review status |
| ExtractionRun | ID, document revision ID, parser version, status, started/finished time, errors |
| EvidenceItem | ID, extraction run ID, page/entity reference, text/value, CAD layer/location, confidence, flags |
| Requirement | ID, project ID, category, statement, source evidence IDs, status, reviewer, decision |
| Clarification | ID, project ID, question, owner, due date, response, status, source links |
| ReviewDecision | ID, requirement/clarification ID, actor, action, rationale, timestamp |
| AuditEvent | ID, tenant/project ID, actor, action, object/version, timestamp, trace ID |

### Storage recommendation

Use relational storage for projects, requirements, decisions, users, and audit relationships. Use private object storage for original documents and derived artifacts. For a local demonstration, SQLite and a local file store are adequate; for a multi-user pilot, choose a managed relational database and private object storage with access controls and backup/retention policies.

Do not store the only copy of a source file in a mutable database text field. Do not place real client CAD or standards text in a public demo.

### MongoDB-to-SQL migration — only if there is a real legacy dataset

No MongoDB source or production dataset has been supplied for this capstone. Therefore **no migration has occurred and none should be claimed**. If an authorized legacy dataset is later provided, perform a schema inventory, field mapping, dry-run conversion, counts/checksums, relationship and null checks, sampled record comparison, owner sign-off, rollback plan, and a controlled cutover. Retain the migration report and preserve the original export under approved retention rules.

---

## 12. EDA and observations from the supplied sample CAD files

The following are structural observations from inspecting the supplied DXF files, not a complete engineering or code review:

- The ground-floor hospital/clinic drawing contains room labels and generic `AA FIRE SERVICES` and fire-travel-distance layers, but the inspection did not establish a complete, verified system design.
- `FLOORING HONOR updated.dxf` contains sparse architectural/flooring geometry; no readable room labels or fire-system layers were identified in the inspection.
- `OAB-25A09-F301-XXXX-XXXX-00011.dxf` contains sprinkler/fire-main-related layers and zone/interface annotations; their presence does not verify design adequacy, approvals, or as-built condition.

### EDA to perform on an authorized, representative dataset

- **Univariate:** file formats, file sizes, page counts, revision frequency, missing metadata, extraction success/failure, and counts of review statuses.
- **Bivariate:** format versus extraction success; scan quality versus OCR confidence; revision age versus unresolved conflict rate; document completeness versus review time.
- **Multivariate:** project type, document mix, revision count, jurisdiction completeness, and reviewer workload together—only where sample size and privacy approvals permit.
- **Data quality:** duplicate checksums, orphaned evidence references, missing project context, conflicting units, duplicate/outdated revisions, and missing source locations.

Do not publish client names, sensitive drawing contents, or small-group statistics that could identify a customer.

---

## 13. Feature engineering, AI use, and statistical methods

### Safe feature engineering

Candidate derived fields include document type, revision relationship, page/entity location, named system, extracted quantity/unit, jurisdiction/code-reference string, conflict flag, evidence count, reviewer status, and time from upload to disposition. Every derived field should retain its source and transformation version.

### AI approach for the MVP

Prefer deterministic parsers and schemas for metadata and extraction; use an LLM only to propose structured candidate requirements from selected evidence. Require source quotations/references and a human accept/edit/reject action. Do not let a model generate an authoritative code interpretation, engineering design, approval, or automatic drawing layout.

The model must be evaluated on a labelled, permissioned test set. Until such a set exists, describe AI behavior as a proposed capability or qualitative prototype—not as an accurate production model.

### Statistical technique

No statistical significance test is justified for the current small set of example drawings; no random sample, label set, or comparative intervention was supplied. Do not report p-values or claim generalization from three files.

For a future controlled workflow study, predefine the question, sample, and endpoint. For example, compare paired human review time before/after assistance using a paired test appropriate to the observed distribution, while separately reporting error and correction rates. A statistic does not establish safety or code compliance.

### If a future model-building capstone is required

Choose one narrow, measurable prediction task, such as document-type classification—not fire-system design. Use authorized labelled examples, split train/test by project to prevent document leakage, compare against a simple baseline, report class-level precision/recall and a confusion matrix, and monitor errors by document type. Use class-weighting or resampling only if actual label imbalance exists; never fabricate the imbalance or results.

---

## 14. Evaluation plan and acceptance criteria

All numerical targets below are **proposed prototype targets**, not measured results. Set final targets with a contractor or engineer after a baseline study.

| Area | Metric / test | Initial acceptance target |
|---|---|---|
| Intake | Supported test files are registered with checksum and status | 100% of in-scope test files receive a record or explicit error |
| Evidence | Reviewer can open the exact cited page/entity for an extracted proposal | 100% of extracted `SYSTEM_SCOPE` / `CODE_REFERENCE` / `CONFLICT` proposals carry verified source references (`MISSING_INPUT` gaps start with empty citations as `UNRESOLVED`) |
| Extraction | Field-level precision and recall on a manually labelled test set | Target to be agreed; report by field and document type, not one blended score |
| Uncertainty | Unsupported or conflicting fields are surfaced | No unsupported field is presented as an approved fact |
| Revision | Superseded and current files are distinguishable | Reviewers can identify the selected revision and its predecessor |
| Workflow | Requirements and questions have owners and states | No item is marked approved without an identified reviewer action |
| Security | Cross-tenant access tests, permission checks, upload validation | Unauthorized access is denied and logged |
| Operations | Parser failure, timeout, and retry behavior | Failure is visible; no success-shaped fallback |
| Usability | Estimator/engineer task walkthrough | Record completion, corrections, confusion points, and qualitative feedback |

For extraction evaluation, measure exact/normalized match only for fields with meaningful ground truth. For safety-relevant fields, also check whether the source citation truly supports the value. Report denominators, skipped files, and parser failures.

---

## 15. Technical architecture and delivery plan

### Prototype architecture

1. **Web client:** project list, project workspace, document register, evidence viewer, requirements table, clarification log, reviewer actions.
2. **API:** authentication, tenant/project authorization, upload registration, workflow state changes, exports, and audit events.
3. **Processing engine:** file validation, PDF/DXF inventory, native text extraction + `NEEDS_OCR` flagging, candidate requirement generation, and 5-agent CAD concept drafting.
4. **Storage:** relational database for workflow data; private object storage or local development storage for originals and derived files.
5. **Observability:** structured errors, processing status, latency, extraction version, retry count, and audit trace ID.

Choose technologies familiar to the team. A small TypeScript web client, a typed API, a relational database, and a background worker are a credible starting architecture. Avoid microservices until a real scaling, ownership, or isolation need justifies them.

### Suggested 6-week solo-capstone roadmap

| Week | Deliverable | Exit check |
|---|---|---|
| 1 — Discovery | User journeys, boundary statement, sample-data inventory, wireframes, risk register | A reviewer can explain the MVP and its safety limits |
| 2 — Foundations | Project/document schema, upload, immutable file record, status model | Files are registered, checksummed, and permission-checked |
| 3 — Extraction | PDF text and basic CAD inventory, extraction run log, evidence locations | Supported and unsupported files are clearly reported |
| 4 — Review workflow | Evidence viewer, requirement proposals, edits, questions, assignment | A user can trace, correct, and disposition a proposal |
| 5 — Quality and export | Audit events, revision handling, CSV/PDF summary, test suite | Exports show source, revision, unresolved items, and disclaimer |
| 6 — Pilot/demo polish | Usability walkthrough, evaluation report, deployment guide, demo script | A clean end-to-end demonstration works from sample upload to handoff |

The roadmap is a planning proposal. Extend it if available time, user access, or engineering review is limited.

---

## 16. Security, safety, and governance requirements

- Use only files the user is authorized to process; redact personal, commercial, or sensitive project information in the demo.
- Preserve originals and record checksums; never silently overwrite a revision.
- Enforce tenant and project authorization on every read, download, export, and state change.
- Scan uploads and impose documented type/size limits; reject unsupported or malformed files explicitly.
- Encrypt transport and storage in a real deployment; define backup, deletion, retention, and incident-response processes.
- Keep audit history for uploads, exports, reviewer decisions, role changes, and approvals.
- Do not send customer documents to third-party AI services unless contract, consent, data residency, and retention controls permit it.
- Treat extracted document text as untrusted data; protect against prompt injection and unsafe links or embedded content.
- Keep licensed code and standards content under appropriate terms; store references and permitted excerpts, not an unauthorized copy of protected material.
- Place a clear boundary between a machine-generated proposal and an engineer-reviewed decision.

---

## 17. Business solution and product life

### Business suggestion — one to two lines

Pilot an evidence-linked intake and clarification workspace with a small fire-protection contractor team to reduce time spent finding project requirements and chasing missing inputs.  
Expand only after measuring review effort, extraction corrections, customer trust, security readiness, and qualified engineer acceptance.

### Product lifecycle

1. **Discover:** Interview estimators, coordinators, engineers, and document controllers; observe a real workflow with permission.
2. **Prototype:** Demonstrate intake, evidence-linked requirements, clarification tracking, and export using synthetic or approved sample files.
3. **Pilot:** Run alongside the existing process; do not replace engineer approval or the system of record.
4. **Measure:** Compare baseline and pilot workflow time, missing-input discovery, correction rates, and user trust; record failures.
5. **Harden:** Add enterprise identity, tenant isolation, retention controls, integration, support, and recovery operations before broader use.
6. **Expand:** Add pricing, BOM, design integrations, code packs, and downstream handover only with product-owner approval, licensed data, validated requirements, and appropriate professional review.
7. **Operate:** Monitor extraction regressions, code-pack versions, incidents, costs, adoption, and customer-reported issues; provide a rollback path.

### Product success metrics

- Time from enquiry receipt to a reviewed project-readiness summary.
- Percentage of extracted proposals accepted, edited, rejected, or unresolved.
- Missing-input questions raised before bid/design handoff.
- Reviewer effort per document and time to resolve a clarification.
- Citation coverage and source-reference failure rate.
- Repeat usage, active project teams, and user-reported trust.
- Security incidents, unauthorized-access attempts, and unresolved high-severity defects.

Do not use “number of AI answers” or “number of CAD entities generated” as a primary measure of value.

---

## 18. Demo script — five to seven minutes

1. **Set context:** “This is a proposed intake/readiness copilot, not an automated fire-system designer.”
2. **Create project:** Show that jurisdiction, building use, and fire-strategy status are explicitly unknown until entered or verified.
3. **Upload sample files:** Use redacted or provided sample files and show the immutable file record and extraction status.
4. **Open evidence:** Show one extracted room/system observation linked to its exact source document and location.
5. **Show uncertainty:** Demonstrate an unresolved or unsupported item routed to a reviewer rather than auto-filled.
6. **Create clarification:** Assign an owner and status; record the source and decision history.
7. **Export handoff:** Show the document register, findings, unresolved questions, revision status, and “not for construction” scope label.
8. **Close on value:** Explain what time or rework the pilot will measure and what needs to be true before expanding.

---

## 19. Limitations and future work

The supplied files do not establish the project's Australian state/territory, applicable code edition, approved fire strategy, building classification, design criteria, calculations, or engineer approval. The existing MVP CAD sheets are review/coordination examples only; they do not prove that the linked plans are displayed correctly in every CAD application. The sample observations are not a representative dataset or a compliance assessment.

Future work could add controlled code-pack versioning, integrations with approved CAD/BIM viewers, document revision comparison, licensed product catalogues, or handover records. Each expansion needs a customer-validated workflow, a security/data-rights review, and appropriate professional governance.

---

## 20. Conclusion

The strongest capstone is a dependable workflow product that turns mixed project files into reviewable, source-linked information and managed clarifications—not an unvalidated promise that AI can design life-safety systems. Its professional value comes from saving coordination effort while preserving revision history, user control, evidence, and qualified approval gates.

## 21. References

- [Pyrova — Fire-protection platform](https://pyrova.colakin.ai/)
- [Pyrova — How it works](https://pyrova.colakin.ai/how-it-works)
- *Capstone Explanation Guideline.pdf*, supplied by the user. Its analysis, text-extraction, and model-building outlines are mapped in Section 2.

---

# Presentation-ready answer mapped to the guideline

Use this compact version if the reviewer expects the short format in the supplied guideline. Do not present proposed metrics as achieved results.

### Analysis project track

1. **Domain (3 lines):** Use Section 3.
2. **Project introduction (2 lines):** Use Section 4.
3. **Objective (2 lines):** Use Section 6.
4. **ELT:** Originals are preserved, document text/metadata is extracted and loaded with provenance, then transformed into reviewable evidence and workflow records.
5. **Data migration:** No MongoDB source was supplied, so no migration was performed; a controlled, reconciled migration is proposed only if an authorized legacy dataset becomes available.
6. **EDA:** Use Section 12; these are structural observations from the supplied sample drawings, not compliance findings.
7. **Feature engineering:** Derive document type, revision links, system/topic tags, source locations, conflict flags, and review states while retaining raw source evidence.
8. **Statistical technique:** No significance test is justified for the small, non-random sample; future workflow comparisons need a predeclared study and suitable paired analysis.
9. **Conclusion:** The prototype targets traceability and missing-input workflow, not system design.
10. **Business solution (1–2 lines):** Use the suggestion in Section 17.

### Text-extraction project track

1. **Introduction (2 lines):** Use Section 4.
2. **Objective (2 lines):** Use Section 6.
3. **Extraction:** Read native PDF text and CAD metadata/geometry; flag scanned PDF pages (`NEEDS_OCR`) and retain page/entity references.
4. **Cleaning:** Normalize formatting carefully, preserve units/negations/clause numbers, retain raw text, and route conflicts or low confidence to review.
5. **Storage:** Keep immutable originals in controlled file/object storage and workflow/evidence metadata in a relational database with access and audit controls.
6. **Conclusion:** Use Section 20.
7. **Business solution:** Use Section 17.

### Model-building project track

Only use this track if a labelled, permissioned dataset and a narrow prediction task are actually built. For the current MVP, state:

- **Model built:** None. The initial workflow uses parsers and reviewable extraction proposals; the sample size does not justify a predictive model.
- **Why:** A model could create unsafe confidence without representative labels, validated code context, and qualified review.
- **Future evaluation:** Choose a narrow task such as document-type classification, split data by project, compare with a simple baseline, and report precision/recall by class and document type.
- **Business solution:** Keep the human-reviewed intake workflow; expand ML only if evaluation shows measurable benefit without reducing evidence quality or reviewer control.
