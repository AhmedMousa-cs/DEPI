(function() {
  'use strict';

  function getProjectId() {
    if (typeof projectContext !== 'undefined' && projectContext && projectContext.id) return projectContext.id;
    if (typeof state !== 'undefined' && state && state.project && state.project.id) return state.project.id;
    const match = location.hash.match(/projects\/(\d+)/) || location.pathname.match(/projects\/(\d+)/);
    return match ? Number(match[1]) : null;
  }

  let currentOptions = [];
  let selectedOptionKey = null;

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

  function renderDecisionsModule(container, projectId) {
    if (!container || container.dataset.decisionsLoaded === "true") return;

    const card = document.createElement("div");
    card.className = "card section-card decisions-module-card";
    card.style.cssText = "margin-top:16px; background:var(--surface); color:var(--ink); border:1px solid var(--bg); border-radius:8px; padding:20px;";

    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <h2 style="margin:0; font-size:18px; color:var(--ink);">Decision Memory &amp; Structured Options</h2>
        <span style="font-size:12px; background:var(--bg); color:var(--ink-soft); padding:2px 8px; border-radius:4px;">PM Decision Engine</span>
      </div>
      <div id="decisions-banner" style="display:none; padding:10px 14px; border-radius:6px; margin-bottom:14px; font-size:13px;"></div>
      <div style="margin-bottom:16px;">
        <label style="display:block; font-size:13px; font-weight:500; margin-bottom:6px; color:var(--ink);">Scenario / Blocker Summary</label>
        <div style="display:flex; gap:8px;">
          <input type="text" id="decision-summary-input" placeholder="e.g., Backend task delayed by 3 days" style="flex:1; background:var(--bg); border:1px solid var(--line); color:var(--ink); padding:8px 12px; border-radius:6px; font-size:13px;">
          <button id="btn-generate-options" class="btn btn-primary" style="background:#2563eb; color:#fff; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:500;">Generate Options</button>
        </div>
      </div>
      <div id="decision-options-container" style="margin-bottom:16px; display:none;">
        <h3 style="font-size:14px; color:var(--ink); margin-bottom:8px;">Select Trade-off Option</h3>
        <div id="options-grid" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px;"></div>
      </div>
      <div id="decision-form-container" style="display:none; background:var(--surface); padding:16px; border-radius:6px; border:1px solid var(--line); margin-bottom:16px;">
        <h3 style="font-size:14px; color:var(--ink); margin-top:0; margin-bottom:10px;">Record Decision &amp; Apply Rebuild</h3>
        <input type="text" id="decision-title-input" placeholder="Decision Title" style="width:100%; margin-bottom:8px; background:var(--bg); border:1px solid var(--line); color:var(--ink); padding:6px 10px; border-radius:4px; font-size:13px;">
        <textarea id="decision-rationale-input" rows="2" placeholder="PM Rationale..." style="width:100%; margin-bottom:10px; background:var(--bg); border:1px solid var(--line); color:var(--ink); padding:6px 10px; border-radius:4px; font-size:13px;"></textarea>
        <button id="btn-save-apply" class="btn btn-primary" style="background:#16a34a; color:#fff; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:500;">Save &amp; Apply Rebuild</button>
      </div>
      <div style="margin-bottom:16px;">
        <h3 style="font-size:14px; color:var(--ink); margin-bottom:8px;">Decision Memory (Past Decisions)</h3>
        <div id="decision-memory-list" style="max-height:200px; overflow-y:auto; border:1px solid var(--bg); border-radius:6px; padding:8px; background:var(--surface);"></div>
      </div>
      <div style="border-top:1px solid var(--bg); padding-top:16px;">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:8px;">
          <h3 style="font-size:14px; color:var(--ink); margin:0;">Latest Rebuild Diff &amp; Impact Summary</h3>
          <button id="btn-refresh-diff" class="btn btn-sm" style="background:var(--bg); color:var(--ink-soft); border:1px solid var(--line); padding:4px 10px; border-radius:4px; font-size:11px; cursor:pointer;">Refresh Diff</button>
        </div>
        <div id="rebuild-diff-container" style="background:var(--surface); border:1px solid var(--bg); border-radius:6px; padding:12px; font-size:12px; color:var(--ink);">
          <div style="color:var(--ink-soft); text-align:center; padding:8px;">No rebuild run or diff loaded yet.</div>
        </div>
      </div>
    `;

    container.appendChild(card);
    container.dataset.decisionsLoaded = "true";

    const bannerEl = card.querySelector("#decisions-banner");
    const summaryInput = card.querySelector("#decision-summary-input");
    const genBtn = card.querySelector("#btn-generate-options");
    const optionsContainer = card.querySelector("#decision-options-container");
    const optionsGrid = card.querySelector("#options-grid");
    const formContainer = card.querySelector("#decision-form-container");
    const titleInput = card.querySelector("#decision-title-input");
    const rationaleInput = card.querySelector("#decision-rationale-input");
    const saveApplyBtn = card.querySelector("#btn-save-apply");
    const memoryList = card.querySelector("#decision-memory-list");
    const refreshDiffBtn = card.querySelector("#btn-refresh-diff");
    const diffContainer = card.querySelector("#rebuild-diff-container");

    function showBanner(text, ok) {
      bannerEl.style.display = "block";
      bannerEl.style.background = ok ? "#065f46" : "#991b1b";
      bannerEl.style.color = "#fff";
      bannerEl.textContent = text;
    }

    async function refreshMemory() {
      try {
        const res = await apiCall(`/projects/${projectId}/decisions`);
        const decisions = Array.isArray(res) ? res : (res.decisions || []);
        if (!decisions.length) {
          memoryList.innerHTML = `<div style="color:var(--ink-soft); font-size:12px; text-align:center; padding:12px;">No recorded decisions yet.</div>`;
          return;
        }
        memoryList.innerHTML = decisions.map(d => `
          <div style="background:var(--surface); border:1px solid var(--bg); border-radius:4px; padding:8px; margin-bottom:6px; font-size:12px;">
            <div style="display:flex; justify-content:space-between;">
              <strong style="color:var(--ink);">${escHtml(d.title || "Decision #" + d.id)}</strong>
              <span style="color:var(--ink-soft); font-size:11px;">${escHtml(d.status || "recorded")}</span>
            </div>
            <div style="color:#38bdf8;">Option: <code>${escHtml(d.chosen_option_key || "—")}</code></div>
            <div style="color:var(--ink);">${escHtml(d.rationale || d.reason || "—")}</div>
          </div>
        `).join("");
      } catch (e) {
        memoryList.innerHTML = `<div style="color:#f87171; font-size:12px; text-align:center; padding:12px;">Decision memory unavailable: ${escHtml(e.message)}</div>`;
      }
    }

    refreshMemory();
    
    async function refreshRebuildDiff() {
      try {
        const diff = await apiCall(`/projects/${projectId}/rebuild/latest-diff`);
        if (!diff || !diff.run_id) {
          diffContainer.innerHTML = `<div style="color:var(--ink-soft); text-align:center; padding:8px;">No rebuild run found.</div>`;
          return;
        }
        const diffSummaryStr = JSON.stringify(diff.diff_summary || {}, null, 2);
        const milestonesHtml = (diff.impacted_milestones || []).map(m => `
          <div style="background:var(--surface); border:1px solid var(--bg); padding:4px 8px; border-radius:4px; margin-bottom:4px; display:flex; justify-content:space-between;">
            <span style="color:var(--ink);">${escHtml(m.title)}</span>
            <span style="color:#38bdf8;">Due: ${escHtml(m.due_date || "—")}</span>
          </div>
        `).join("") || `<div style="color:var(--ink-soft);">No impacted milestones.</div>`;

        diffContainer.innerHTML = `
          <div style="display:flex; gap:16px; margin-bottom:10px; flex-wrap:wrap;">
            <div><strong style="color:var(--ink);">Run ID:</strong> #${diff.run_id}</div>
            <div><strong style="color:var(--ink);">Trigger:</strong> ${escHtml(diff.trigger_type)}</div>
            <div><strong style="color:var(--ink);">Status:</strong> <span style="color:${(diff.status === 'success' || diff.status === 'completed') ? '#34d399' : '#f87171'};">${escHtml(diff.status)}</span></div>
            <div><strong style="color:var(--ink);">Preserved / Regenerated:</strong> <span style="color:#38bdf8;">${diff.preserved_task_count} / ${diff.regenerated_task_count}</span></div>
          </div>
          <div style="margin-bottom:10px;">
            <strong style="color:var(--ink); display:block; margin-bottom:4px;">Diff Summary:</strong>
            <pre style="background:var(--surface); padding:8px; border-radius:4px; border:1px solid var(--bg); color:var(--ink-soft); margin:0; font-family:monospace; font-size:11px; overflow-x:auto; max-height:120px;">${escHtml(diffSummaryStr)}</pre>
          </div>
          <div>
            <strong style="color:var(--ink); display:block; margin-bottom:4px;">Impacted Milestones:</strong>
            <div style="max-height:100px; overflow-y:auto;">${milestonesHtml}</div>
          </div>
        `;
      } catch (e) {
        if (e.message && e.message.includes("HTTP 404")) {
          diffContainer.innerHTML = `<div style="color:var(--ink-soft); text-align:center; padding:8px;">No rebuild runs recorded yet.</div>`;
        } else {
          diffContainer.innerHTML = `<div style="color:#f87171; font-size:12px; text-align:center; padding:8px;">Latest rebuild diff unavailable: ${escHtml(e.message)}</div>`;
        }
      }
    }

    refreshRebuildDiff();

    if (refreshDiffBtn) {
      refreshDiffBtn.addEventListener("click", () => {
        refreshRebuildDiff();
      });
    }

    genBtn.addEventListener("click", async () => {
      const summary = summaryInput.value.trim();
      if (!summary) return showBanner("Enter a scenario or blocker summary first.", false);
      genBtn.disabled = true;
      try {
        const resp = await apiCall(`/projects/${projectId}/decisions/options`, {
          method: "POST",
          body: JSON.stringify({ context_type: "general", summary })
        });
        currentOptions = resp.options || [];
        optionsContainer.style.display = "block";
        optionsGrid.innerHTML = currentOptions.map(opt => {
          const feasible = opt.feasible !== false;
          const affected = Array.isArray(opt.affected_task_ids) ? opt.affected_task_ids.length : 0;
          return `
          <div class="option-card" data-key="${escHtml(opt.key)}" data-feasible="${feasible ? "true" : "false"}" style="background:var(--surface); border:1px solid var(--line); border-radius:6px; padding:10px; cursor:pointer; ${feasible ? "" : "opacity:.6;"}">
            <strong style="color:var(--ink); font-size:13px; display:block; margin-bottom:4px;">${escHtml(opt.title)}</strong>
            <p style="color:var(--ink-soft); font-size:12px; margin:0 0 6px 0;">${escHtml(opt.impact_summary)}</p>
            <span style="font-size:11px; color:#38bdf8;">Trigger: ${escHtml(opt.recommended_trigger_type)}${affected ? ` &middot; ${affected} task(s)` : ""}</span>
            ${feasible ? "" : `<span style="display:inline-block; margin-left:8px; font-size:11px; color:#f87171; font-weight:600;">Not available</span>`}
          </div>
        `;
        }).join("");

        optionsGrid.querySelectorAll(".option-card").forEach(el => {
          el.addEventListener("click", () => {
            if (el.dataset.feasible === "false") {
              showBanner("This option isn't feasible with the current project data.", false);
              return;
            }
            optionsGrid.querySelectorAll(".option-card").forEach(c => c.style.borderColor = "var(--line)");
            el.style.borderColor = "#3b82f6";
            selectedOptionKey = el.dataset.key;
            const chosen = currentOptions.find(o => o.key === selectedOptionKey);
            if (chosen) {
              titleInput.value = `Decision: ${chosen.title}`;
              rationaleInput.value = `Selected ${chosen.key} for: ${summary}`;
            }
            formContainer.style.display = "block";
          });
        });
        showBanner("Generated structured trade-off options.", true);
      } catch (e) {
        showBanner("Failed to generate options: " + e.message, false);
      } finally {
        genBtn.disabled = false;
      }
    });

    saveApplyBtn.addEventListener("click", async () => {
      if (!selectedOptionKey) return showBanner("Select an option first.", false);
      saveApplyBtn.disabled = true;
      try {
        const chosen = currentOptions.find(o => o.key === selectedOptionKey);
        const created = await apiCall(`/projects/${projectId}/decisions`, {
          method: "POST",
          body: JSON.stringify({
            title: titleInput.value.trim() || `Decision (${selectedOptionKey})`,
            rationale: rationaleInput.value.trim() || "Applied via PM Decision Engine",
            chosen_option_key: selectedOptionKey,
            options: currentOptions,
            constraints: chosen ? chosen.constraints : null
          })
        });
        await apiCall(`/projects/${projectId}/decisions/${created.id}/apply`, {
          method: "POST",
          body: JSON.stringify({ input_revision: "decision-" + Date.now() })
        });
        showBanner("Decision recorded and selective rebuild applied!", true);
        formContainer.style.display = "none";
        optionsContainer.style.display = "none";
        summaryInput.value = "";
        selectedOptionKey = null;
        await refreshMemory();
        await refreshRebuildDiff();
        if (typeof reloadProject === "function" && typeof projectContext !== "undefined") {
          try { await reloadProject(projectContext); } catch (_) {}
        }
      } catch (e) {
        showBanner("Failed to apply decision: " + e.message, false);
      } finally {
        saveApplyBtn.disabled = false;
      }
    });
  }

  function checkAndMount() {
    const projectId = getProjectId();
    if (!projectId) return;

    const decisionsRoot = document.getElementById("decisions-tab-root");
    if (decisionsRoot && decisionsRoot.dataset.decisionsMounted !== "true") {
      decisionsRoot.dataset.decisionsMounted = "true";
      renderDecisionsModule(decisionsRoot, projectId);
    }

    document.querySelectorAll(".card.section-card").forEach(card => {
      const text = card.textContent || "";
      if ((text.includes("PM Rebuild") || text.includes("Rebuild & Milestones")) && !card.dataset.decisionsMounted) {
        card.dataset.decisionsMounted = "true";
        const wrapper = document.createElement("div");
        card.insertAdjacentElement("afterend", wrapper);
        renderDecisionsModule(wrapper, projectId);
      }
    });
  }

  if (document.body) {
    new MutationObserver(checkAndMount).observe(document.body, { childList: true, subtree: true });
  }
  setInterval(checkAndMount, 800);
})();


