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
    if (typeof api === "function") return api(path, opts);
    const token = localStorage.getItem("token") || localStorage.getItem("nexus_token") || "";
    const headers = Object.assign({ "Content-Type": "application/json" }, (opts && opts.headers) || {});
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  function renderDecisionsModule(container, projectId) {
    if (!container || container.dataset.decisionsLoaded === "true") return;

    const card = document.createElement("div");
    card.className = "card section-card decisions-module-card";
    card.style.cssText = "margin-top:16px; background:#18181b; color:#e4e4e7; border:1px solid #27272a; border-radius:8px; padding:20px;";

    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <h2 style="margin:0; font-size:18px; color:#f4f4f5;">Decision Memory &amp; Structured Options</h2>
        <span style="font-size:12px; background:#27272a; color:#a1a1aa; padding:2px 8px; border-radius:4px;">PM Decision Engine</span>
      </div>
      <div id="decisions-banner" style="display:none; padding:10px 14px; border-radius:6px; margin-bottom:14px; font-size:13px;"></div>
      <div style="margin-bottom:16px;">
        <label style="display:block; font-size:13px; font-weight:500; margin-bottom:6px; color:#d4d4d8;">Scenario / Blocker Summary</label>
        <div style="display:flex; gap:8px;">
          <input type="text" id="decision-summary-input" placeholder="e.g., Backend task delayed by 3 days" style="flex:1; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:8px 12px; border-radius:6px; font-size:13px;">
          <button id="btn-generate-options" class="btn btn-primary" style="background:#2563eb; color:#fff; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:500;">Generate Options</button>
        </div>
      </div>
      <div id="decision-options-container" style="margin-bottom:16px; display:none;">
        <h3 style="font-size:14px; color:#f4f4f5; margin-bottom:8px;">Select Trade-off Option</h3>
        <div id="options-grid" style="display:grid; grid-template-columns:repeat(auto-fit, minmax(220px, 1fr)); gap:10px;"></div>
      </div>
      <div id="decision-form-container" style="display:none; background:#222225; padding:16px; border-radius:6px; border:1px solid #3f3f46; margin-bottom:16px;">
        <h3 style="font-size:14px; color:#f4f4f5; margin-top:0; margin-bottom:10px;">Record Decision &amp; Apply Rebuild</h3>
        <input type="text" id="decision-title-input" placeholder="Decision Title" style="width:100%; margin-bottom:8px; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:6px 10px; border-radius:4px; font-size:13px;">
        <textarea id="decision-rationale-input" rows="2" placeholder="PM Rationale..." style="width:100%; margin-bottom:10px; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:6px 10px; border-radius:4px; font-size:13px;"></textarea>
        <button id="btn-save-apply" class="btn btn-primary" style="background:#16a34a; color:#fff; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:500;">Save &amp; Apply Rebuild</button>
      </div>
      <div>
        <h3 style="font-size:14px; color:#f4f4f5; margin-bottom:8px;">Decision Memory (Past Decisions)</h3>
        <div id="decision-memory-list" style="max-height:200px; overflow-y:auto; border:1px solid #27272a; border-radius:6px; padding:8px; background:#121214;"></div>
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
          memoryList.innerHTML = `<div style="color:#71717a; font-size:12px; text-align:center; padding:12px;">No recorded decisions yet.</div>`;
          return;
        }
        memoryList.innerHTML = decisions.map(d => `
          <div style="background:#1e1e22; border:1px solid #27272a; border-radius:4px; padding:8px; margin-bottom:6px; font-size:12px;">
            <div style="display:flex; justify-content:space-between;">
              <strong style="color:#f4f4f5;">${escHtml(d.title || "Decision #" + d.id)}</strong>
              <span style="color:#a1a1aa; font-size:11px;">${escHtml(d.status || "recorded")}</span>
            </div>
            <div style="color:#38bdf8;">Option: <code>${escHtml(d.chosen_option_key || "—")}</code></div>
            <div style="color:#d4d4d8;">${escHtml(d.rationale || d.reason || "—")}</div>
          </div>
        `).join("");
      } catch (e) {
        memoryList.innerHTML = `<div style="color:#71717a; font-size:12px; text-align:center; padding:12px;">Decision memory unavailable.</div>`;
      }
    }

    refreshMemory();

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
        optionsGrid.innerHTML = currentOptions.map(opt => `
          <div class="option-card" data-key="${escHtml(opt.key)}" style="background:#222225; border:1px solid #3f3f46; border-radius:6px; padding:10px; cursor:pointer;">
            <strong style="color:#f4f4f5; font-size:13px; display:block; margin-bottom:4px;">${escHtml(opt.title)}</strong>
            <p style="color:#a1a1aa; font-size:12px; margin:0 0 6px 0;">${escHtml(opt.impact_summary)}</p>
            <span style="font-size:11px; color:#38bdf8;">Trigger: ${escHtml(opt.recommended_trigger_type)}</span>
          </div>
        `).join("");

        optionsGrid.querySelectorAll(".option-card").forEach(el => {
          el.addEventListener("click", () => {
            optionsGrid.querySelectorAll(".option-card").forEach(c => c.style.borderColor = "#3f3f46");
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
