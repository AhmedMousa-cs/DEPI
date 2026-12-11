(function() {
  'use strict';

  function getProjectId() {
    if (typeof projectContext !== 'undefined' && projectContext && projectContext.id) return projectContext.id;
    if (typeof state !== 'undefined' && state && state.project && state.project.id) return state.project.id;
    const match = location.hash.match(/projects\/(\d+)/) || location.pathname.match(/projects\/(\d+)/);
    return match ? Number(match[1]) : null;
  }

  function tr(s) {
    return typeof t === "function" ? t(s) : s;
  }

  function escHtml(str) {
    if (!str) return "";
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  async function apiCall(path, opts) {
    if (typeof apiFetch === "function") {
      const res = await apiFetch(path, opts);
      if (!res.ok) {
        let errText = `HTTP ${res.status}`;
        try {
          const errJson = await res.json();
          if (errJson.detail) errText += `: ` + (typeof errJson.detail === 'string' ? errJson.detail : JSON.stringify(errJson.detail));
        } catch(_) {}
        throw new Error(errText);
      }
      return res.json();
    }
    const base = (typeof API !== "undefined") ? API : "http://localhost:8000";
    const token = sessionStorage.getItem("nexus-token") || localStorage.getItem("token") || "";
    const headers = Object.assign({ "Content-Type": "application/json" }, (opts && opts.headers) || {});
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(base + path, Object.assign({}, opts, { headers }));
    if (!res.ok) {
      let errText = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        if (errJson.detail) errText += `: ` + (typeof errJson.detail === 'string' ? errJson.detail : JSON.stringify(errJson.detail));
      } catch(_) {}
      throw new Error(errText);
    }
    return res.json();
  }

  // Options and rebuild history are read-only and deterministic. Cache them briefly so a
  // theme/language re-render does not repeat the same requests in a loop.
  const memo = { projectId: null, options: null, optionsAt: 0, past: null, pastAt: 0, diff: null, diffAt: 0 };
  const MEMO_MS = 30000;

  let currentOptions = [];
  let selectedOptionKey = null;

  function renderDecisionsModule(container, projectId) {
    if (!container || container.dataset.decisionsLoaded === "true") return;
    container.dataset.decisionsLoaded = "true";

    const card = document.createElement("section");
    card.className = "card section-card dec-module";

    card.innerHTML = `
      <div class="dec-head">
        <div>
          <h2>${escHtml(tr("Structured options"))}</h2>
          <p class="dec-sub">${escHtml(tr("Computed from the approved plan, the tasks, the team and the milestones. Reading never changes the plan."))}</p>
        </div>
        <span class="badge blue">${escHtml(tr("PM only"))}</span>
      </div>
      <div class="dec-banner" id="dec-banner" hidden></div>
      <div class="dec-cta">
        <button class="btn btn-primary btn-small" id="dec-analyze">${escHtml(tr("Recompute options"))}</button>
        <span class="dec-hint">${escHtml(tr("Same numbers as the schedule — no model, no guessing."))}</span>
      </div>
      <div class="dec-block" id="dec-options-block" hidden>
        <h3>${escHtml(tr("Options"))}</h3>
        <p class="dec-sub">${escHtml(tr("Pick one to record it. An unavailable option does not fit the current plan."))}</p>
        <div class="dec-grid" id="dec-grid"></div>
      </div>
      <div class="dec-form" id="dec-form" hidden>
        <h3>${escHtml(tr("Record decision"))}</h3>
        <div class="dec-fields">
          <label class="dec-field"><span>${escHtml(tr("Decision title"))}</span><input id="dec-title" maxlength="200"></label>
          <label class="dec-field"><span>${escHtml(tr("Why this option (rationale)"))}</span><textarea id="dec-rationale" rows="2"></textarea></label>
        </div>
        <div class="dec-form-foot">
          <button class="btn btn-primary btn-small" id="dec-save">${escHtml(tr("Record & apply rebuild"))}</button>
          <span class="dec-hint">${escHtml(tr("Applying stages a draft in Plan review. The published plan stays untouched."))}</span>
        </div>
        <div class="dec-banner" id="dec-form-banner" hidden></div>
      </div>
      <div class="dec-block">
        <h3>${escHtml(tr("Past decisions"))}</h3>
        <p class="dec-sub">${escHtml(tr("Every recorded decision keeps its rationale, its chosen option and its outcome."))}</p>
        <div class="dec-list" id="dec-past"></div>
      </div>
      <div class="dec-block dec-block-last">
        <div class="dec-block-head">
          <div>
            <h3>${escHtml(tr("Latest rebuild result"))}</h3>
            <p class="dec-sub">${escHtml(tr("What the last rebuild changed, and where the draft went."))}</p>
          </div>
          <button class="btn btn-quiet btn-small" id="dec-refresh-diff">${escHtml(tr("Refresh"))}</button>
        </div>
        <div class="dec-diff" id="dec-diff"></div>
      </div>
    `;

    container.appendChild(card);

    const bannerEl = card.querySelector("#dec-banner");
    const formBannerEl = card.querySelector("#dec-form-banner");
    const analyzeBtn = card.querySelector("#dec-analyze");
    const optionsBlock = card.querySelector("#dec-options-block");
    const grid = card.querySelector("#dec-grid");
    const formEl = card.querySelector("#dec-form");
    const titleInput = card.querySelector("#dec-title");
    const rationaleInput = card.querySelector("#dec-rationale");
    const saveBtn = card.querySelector("#dec-save");
    const pastEl = card.querySelector("#dec-past");
    const diffEl = card.querySelector("#dec-diff");
    const refreshDiffBtn = card.querySelector("#dec-refresh-diff");
    const sameProject = memo.projectId === projectId;

    function showBanner(el, text, kind) {
      el.hidden = false;
      el.className = "dec-banner " + (kind || "ok");
      el.textContent = text;
      if (kind === "ok") {
        setTimeout(() => { if (el.textContent === text) el.hidden = true; }, 9000);
      }
    }

    function fmtDate(value) {
      if (!value) return "";
      if (typeof fmtDateTime === "function") {
        try { return fmtDateTime(value); } catch (_) {}
      }
      return String(value);
    }

    function emptyRow(text) {
      return `<div class="dec-empty">${escHtml(text)}</div>`;
    }

    function renderOptions(options) {
      currentOptions = options;
      selectedOptionKey = null;
      formEl.hidden = true;
      optionsBlock.hidden = false;
      grid.innerHTML = options.map(opt => {
        const feasible = opt.feasible !== false;
        const affected = Array.isArray(opt.affected_task_ids) ? opt.affected_task_ids.length : 0;
        return `
          <button type="button" class="dec-option${feasible ? "" : " is-blocked"}" data-key="${escHtml(opt.key)}" data-feasible="${feasible ? "true" : "false"}">
            <span class="dec-option-top">
              <strong>${escHtml(opt.title)}</strong>
              <span class="dec-tag ${feasible ? "ok" : "off"}">${escHtml(feasible ? tr("Available") : tr("Not available"))}</span>
            </span>
            <span class="dec-option-impact">${escHtml(opt.impact_summary)}</span>
            <span class="dec-option-meta">${escHtml(tr("Trigger"))}: ${escHtml(opt.recommended_trigger_type)}${affected ? ` · ${affected} ${escHtml(tr("task(s)"))}` : ""}</span>
          </button>
        `;
      }).join("");

      grid.querySelectorAll(".dec-option").forEach(el => {
        el.addEventListener("click", () => {
          if (el.dataset.feasible === "false") {
            showBanner(bannerEl, tr("This option does not fit the current plan."), "warn");
            return;
          }
          grid.querySelectorAll(".dec-option").forEach(c => c.classList.remove("is-selected"));
          el.classList.add("is-selected");
          selectedOptionKey = el.dataset.key;
          const chosen = currentOptions.find(o => o.key === selectedOptionKey);
          if (chosen) {
            titleInput.value = chosen.title;
            rationaleInput.value = chosen.impact_summary;
          }
          formEl.hidden = false;
          formBannerEl.hidden = true;
          formEl.scrollIntoView({ block: "nearest", behavior: "smooth" });
        });
      });
    }

    async function loadOptions(force) {
      analyzeBtn.disabled = true;
      analyzeBtn.textContent = tr("Analyzing…");
      try {
        if (!force && sameProject && memo.options && Date.now() - memo.optionsAt < MEMO_MS) {
          renderOptions(memo.options);
          return;
        }
        const resp = await apiCall(`/projects/${projectId}/decisions/options`, {
          method: "POST",
          body: JSON.stringify({ context_type: "general" })
        });
        const options = Array.isArray(resp.options) ? resp.options : [];
        memo.options = options;
        memo.optionsAt = Date.now();
        memo.projectId = projectId;
        if (!options.length) {
          optionsBlock.hidden = true;
          showBanner(bannerEl, tr("No options could be computed for this project."), "warn");
          return;
        }
        renderOptions(options);
      } catch (e) {
        showBanner(bannerEl, tr("Options could not be computed") + ": " + e.message, "error");
      } finally {
        analyzeBtn.disabled = false;
        analyzeBtn.textContent = tr("Recompute options");
      }
    }

    function renderPast(decisions) {
      if (!decisions.length) {
        pastEl.innerHTML = emptyRow(tr("No decisions recorded yet."));
        return;
      }
      pastEl.innerHTML = decisions.map(d => `
        <div class="dec-past-row">
          <div class="dec-past-main">
            <div class="dec-past-title">${escHtml(d.title || `Decision #${d.id}`)} <span class="dec-tag neutral">${escHtml(d.status || "recorded")}</span></div>
            <div class="dec-past-option">${escHtml(tr("Chosen"))}: <code>${escHtml(d.chosen_option_key || "—")}</code></div>
            <div class="dec-past-why">${escHtml(d.rationale || d.reason || "—")}</div>
          </div>
          <div class="dec-past-date">${escHtml(fmtDate(d.decided_at))}</div>
        </div>
      `).join("");
    }

    async function loadPast(force) {
      try {
        if (!force && sameProject && memo.past && Date.now() - memo.pastAt < MEMO_MS) {
          renderPast(memo.past);
          return;
        }
        const res = await apiCall(`/projects/${projectId}/decisions`);
        const decisions = Array.isArray(res) ? res : (res.decisions || []);
        memo.past = decisions;
        memo.pastAt = Date.now();
        memo.projectId = projectId;
        renderPast(decisions);
      } catch (e) {
        pastEl.innerHTML = emptyRow(tr("Past decisions are unavailable right now."));
      }
    }

    function renderDiff(diff) {
      if (!diff || !diff.run_id) {
        diffEl.innerHTML = emptyRow(tr("No rebuild has run yet."));
        return;
      }
      const changes = diff.diff_summary && diff.diff_summary.summary ? diff.diff_summary.summary.changes : null;
      const before = diff.before_snapshot && diff.before_snapshot.schedule ? diff.before_snapshot.schedule.project_end : null;
      const after = diff.after_snapshot && diff.after_snapshot.schedule ? diff.after_snapshot.schedule.project_end : null;
      const milestones = (diff.impacted_milestones || []).filter(m => m.due_date);
      diffEl.innerHTML = `
        <div class="dec-diff-row">
          <span>${escHtml(tr("Run"))} #${diff.run_id}</span>
          <span>${escHtml(tr("Trigger"))}: ${escHtml(diff.trigger_type)}</span>
          <span class="dec-tag neutral">${escHtml(diff.status)}</span>
          ${changes !== null ? `<span>${changes} ${escHtml(tr("changes"))}</span>` : ""}
        </div>
        <div class="dec-diff-row">
          <span>${escHtml(tr("Preserved"))}: ${diff.preserved_task_count}</span>
          <span>${escHtml(tr("Regenerated"))}: ${diff.regenerated_task_count}</span>
          ${before || after ? `<span>${escHtml(tr("End date"))}: ${escHtml(before || "—")} → ${escHtml(after || "—")}</span>` : ""}
        </div>
        ${milestones.length ? `<div class="dec-diff-milestones">${milestones.map(m => `<span class="dec-tag neutral">${escHtml(m.title)} · ${escHtml(m.due_date)}</span>`).join("")}</div>` : ""}
      `;
    }

    async function loadDiff(force) {
      try {
        if (!force && sameProject && memo.diff !== null && Date.now() - memo.diffAt < MEMO_MS) {
          renderDiff(memo.diff);
          return;
        }
        let diff = null;
        // Ask for the run list first: a project with no rebuilds should not produce a
        // 404 in the console on every visit.
        const runs = await apiCall(`/projects/${projectId}/rebuild-runs`);
        if (Array.isArray(runs) && runs.length) {
          diff = await apiCall(`/projects/${projectId}/rebuild/latest-diff`);
        }
        memo.diff = diff || false;
        memo.diffAt = Date.now();
        memo.projectId = projectId;
        renderDiff(diff);
      } catch (e) {
        diffEl.innerHTML = emptyRow(tr("Rebuild history is unavailable right now."));
      }
    }

    analyzeBtn.addEventListener("click", () => loadOptions(true));
    refreshDiffBtn.addEventListener("click", () => loadDiff(true));

    saveBtn.addEventListener("click", async () => {
      if (!selectedOptionKey) {
        showBanner(formBannerEl, tr("Select an option first."), "warn");
        return;
      }
      saveBtn.disabled = true;
      const original = saveBtn.textContent;
      saveBtn.textContent = tr("Applying…");
      try {
        const chosen = currentOptions.find(o => o.key === selectedOptionKey);
        const created = await apiCall(`/projects/${projectId}/decisions`, {
          method: "POST",
          body: JSON.stringify({
            title: titleInput.value.trim() || chosen.title,
            rationale: rationaleInput.value.trim() || chosen.impact_summary,
            chosen_option_key: selectedOptionKey,
            options: currentOptions,
            constraints: chosen ? chosen.constraints : null
          })
        });
        try {
          const run = await apiCall(`/projects/${projectId}/decisions/${created.id}/apply`, {
            method: "POST",
            body: JSON.stringify({ input_revision: "decision-" + Date.now() })
          });
          const draft = run && run.summary_json ? run.summary_json.draft_version : null;
          const text = draft
            ? `${tr("Decision recorded.")} ${tr("Draft")} v${draft} ${tr("is waiting in Plan review.")}`
            : `${tr("Decision recorded and rebuild applied.")}`;
          showBanner(bannerEl, text, "ok");
          if (draft) {
            bannerEl.insertAdjacentHTML("beforeend",
              ` <button class="btn btn-secondary btn-small" data-action="tab" data-tab="planreview">${escHtml(tr("Open Plan review"))}</button>`);
          }
        } catch (applyErr) {
          showBanner(bannerEl, tr("Decision recorded, but the rebuild did not start") + ": " + applyErr.message, "warn");
        }
        formEl.hidden = true;
        selectedOptionKey = null;
        grid.querySelectorAll(".dec-option").forEach(c => c.classList.remove("is-selected"));
        await loadPast(true);
        await loadDiff(true);
        if (typeof reloadProject === "function" && typeof projectContext !== "undefined") {
          try { await reloadProject(projectContext); } catch (_) {}
        }
      } catch (e) {
        showBanner(formBannerEl, tr("The decision was not recorded") + ": " + e.message, "error");
      } finally {
        saveBtn.disabled = false;
        saveBtn.textContent = original;
      }
    });

    // Options first (they are the point of the tab), then the read-only history.
    loadOptions(false);
    loadPast(false);
    loadDiff(false);
  }

  function checkAndMount() {
    const projectId = getProjectId();
    if (!projectId) return;

    const decisionsRoot = document.getElementById("decisions-tab-root");
    if (decisionsRoot && decisionsRoot.dataset.decisionsMounted !== "true") {
      decisionsRoot.dataset.decisionsMounted = "true";
      renderDecisionsModule(decisionsRoot, projectId);
    }
  }

  if (document.body) {
    new MutationObserver(checkAndMount).observe(document.body, { childList: true, subtree: true });
  }
  setInterval(checkAndMount, 800);
})();
