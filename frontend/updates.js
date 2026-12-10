(function() {
  "use strict";

  function escHtml(str) {
    if (!str) return "";
    return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;");
  }

  // The module is mounted after render(), so translateDom() never sees it. Translate here.
  function tr(s) {
    return typeof t === "function" ? t(s) : s;
  }

  function when(value) {
    if (!value) return "";
    if (typeof fmtDateTime === "function") return fmtDateTime(value);
    return String(value);
  }

  async function apiCall(path, opts) {
    if (typeof apiFetch === "function") {
      const res = await apiFetch(path, opts);
      if (!res.ok) {
        let errText = `HTTP ${res.status}`;
        try {
          const errJson = await res.json();
          if (errJson.detail) errText += ": " + (typeof errJson.detail === "string" ? errJson.detail : JSON.stringify(errJson.detail));
        } catch (_) {}
        throw new Error(errText);
      }
      return res.json();
    }
    const base = (typeof API !== "undefined") ? API : "http://localhost:8000";
    const token = sessionStorage.getItem("nexus-token") || localStorage.getItem("token") || "";
    const headers = Object.assign({ "Content-Type": "application/json" }, (opts && opts.headers) || {});
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(base + path, Object.assign({}, opts, { headers }));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    return res.json();
  }

  const TYPE = {
    progress: ["Progress", "blue", "progress"],
    blocker_note: ["Blocker", "red", "blocker"],
    blocker: ["Blocker", "red", "blocker"],
    completion_claim: ["Completion claim", "green", "completion"],
    general: ["General note", "", "general"],
  };

  const CATEGORY = {
    blocker: "Blocker",
    delay: "Delay",
    scope_addition: "Scope addition",
    risk: "Risk",
  };

  function typeInfo(raw) {
    return TYPE[String(raw || "general").toLowerCase()] || [raw, "", "general"];
  }

  function chip(value, label, cls) {
    return `<div class="pf-chip ${cls || ""}"><b>${escHtml(String(value))}</b><small>${escHtml(label)}</small></div>`;
  }

  function field(label, control, full) {
    return `<div class="field${full ? " full" : ""}"><label>${escHtml(label)}</label>${control}</div>`;
  }

  function renderUpdatesModule(container, projectId) {
    if (!container || container.dataset.updatesLoaded === "true") return;

    const section = document.createElement("div");
    section.className = "upd-page";
    section.innerHTML = `
      <div class="page-head">
        <div>
          <div class="eyebrow">${escHtml(tr("Project execution"))}</div>
          <h1>${escHtml(tr("Updates"))}</h1>
          <p>${escHtml(tr("Report progress, blockers and completion claims from the field. The live plan changes only after the PM approves a change draft."))}</p>
        </div>
        <div class="upd-head-actions">
          <button id="btn-toggle-composer" class="btn btn-primary btn-small">＋ ${escHtml(tr("Log an update"))}</button>
          <button id="btn-refresh-updates" class="btn btn-secondary btn-small">↻ ${escHtml(tr("Refresh"))}</button>
        </div>
      </div>
      <div id="updates-banner" class="callout" hidden></div>
      <div class="pf-chips" id="updates-chips"></div>

      <section id="upd-composer-card" class="card section-card upd-composer" hidden>
        <div class="upd-card-head">
          <div>
            <h2>${escHtml(tr("Log an update"))}</h2>
            <p class="section-intro">${escHtml(tr("Saved as an execution event. Nothing in the plan moves until a change draft is approved."))}</p>
          </div>
          <div class="upd-card-tools">
            <span class="badge blue">${escHtml(tr("Record only"))}</span>
            <button id="btn-close-composer" class="close-x" type="button" title="${escHtml(tr("Close"))}" aria-label="${escHtml(tr("Close"))}">×</button>
          </div>
        </div>
        <div class="form-grid">
          ${field(tr("Linked task"), `<select id="update-task-select"><option value="">${escHtml(tr("Loading tasks…"))}</option></select>`)}
          ${field(tr("Update type"), `<select id="update-type-select">
            <option value="progress">${escHtml(tr("Progress update"))}</option>
            <option value="blocker_note">${escHtml(tr("Blocker"))}</option>
            <option value="completion_claim">${escHtml(tr("Completion claim"))}</option>
            <option value="general">${escHtml(tr("General note"))}</option>
          </select>`)}
          ${field(tr("Severity"), `<select id="update-severity-select">
            <option value="normal">${escHtml(tr("Normal"))}</option>
            <option value="high">${escHtml(tr("High / critical"))}</option>
          </select>`)}
          ${field(tr("Progress % (optional)"), `<input type="number" id="update-progress-pct" min="0" max="100" placeholder="0–100">`)}
          ${field(tr("Update text"), `<textarea id="update-text-input" rows="3" placeholder="${escHtml(tr("What moved, what is stuck, or why a task is done…"))}"></textarea>`, true)}
        </div>
        <div class="upd-composer-foot">
          <span class="subtle">${escHtml(tr("Logged under your name with the current time."))}</span>
          <button id="btn-submit-update" class="btn btn-primary">${escHtml(tr("Submit update"))}</button>
        </div>
      </section>

      <section class="card section-card">
        <div class="upd-card-head">
          <div>
            <h2>${escHtml(tr("History"))} <span id="updates-history-count" class="badge">0</span></h2>
            <p class="section-intro">${escHtml(tr("Every update on this project, newest first."))}</p>
          </div>
        </div>
        <div id="updates-feed-list" class="upd-feed">
          <p class="subtle">${escHtml(tr("Loading updates…"))}</p>
        </div>
      </section>
    `;

    container.appendChild(section);
    container.dataset.updatesLoaded = "true";

    const bannerEl = section.querySelector("#updates-banner");
    const chipsEl = section.querySelector("#updates-chips");
    const taskSelect = section.querySelector("#update-task-select");
    const typeSelect = section.querySelector("#update-type-select");
    const severitySelect = section.querySelector("#update-severity-select");
    const progressPctInput = section.querySelector("#update-progress-pct");
    const textInput = section.querySelector("#update-text-input");
    const submitBtn = section.querySelector("#btn-submit-update");
    const refreshBtn = section.querySelector("#btn-refresh-updates");
    const feedList = section.querySelector("#updates-feed-list");
    const composerCard = section.querySelector("#upd-composer-card");
    const toggleComposerBtn = section.querySelector("#btn-toggle-composer");
    const closeComposerBtn = section.querySelector("#btn-close-composer");
    let composerAutoOpened = false;

    function openComposer() {
      composerCard.hidden = false;
      textInput.focus();
      composerCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }

    function closeComposer() {
      composerCard.hidden = true;
    }

    function showBanner(text, ok) {
      bannerEl.hidden = false;
      bannerEl.className = ok ? "callout" : "callout warning";
      bannerEl.textContent = text;
    }

    function clearBanner() {
      bannerEl.hidden = true;
      bannerEl.textContent = "";
    }

    async function loadTasks() {
      try {
        const localTasks = (typeof state !== "undefined" && Array.isArray(state.tasks) && state.tasks.length) ? state.tasks : null;
        const tasks = localTasks || await apiCall(`/projects/${projectId}/tasks`);
        const list = Array.isArray(tasks) ? tasks : (tasks.tasks || []);
        if (!list.length) {
          taskSelect.innerHTML = `<option value="">${escHtml(tr("No tasks in the plan yet"))}</option>`;
          return;
        }
        taskSelect.innerHTML = `<option value="">${escHtml(tr("General / no specific task"))}</option>` +
          list.map(t => `<option value="${t.id}">#${t.id} · ${escHtml(t.title)} (${escHtml(t.status || "todo")})</option>`).join("");
      } catch (e) {
        taskSelect.innerHTML = `<option value="">${escHtml(tr("No tasks in the plan yet"))}</option>`;
      }
    }

    function convertForm(u) {
      return `<div id="convert-form-${u.id}" class="upd-convert" hidden>
        <div class="form-grid">
          ${field(tr("New end date"), `<input type="date" id="convert-end-${u.id}">`)}
          ${field(tr("Estimate (hours)"), `<input type="number" min="0.5" max="500" step="0.5" id="convert-est-${u.id}" placeholder="e.g. 12">`)}
          ${field(tr("Reason"), `<input type="text" id="convert-reason-${u.id}" placeholder="${escHtml(tr("Why this change?"))}">`, true)}
        </div>
        <div class="upd-convert-foot">
          <button class="btn btn-primary btn-small" data-action="submit-convert" data-event-id="${u.id}" data-task-id="${u.target_task_id}">${escHtml(tr("Create change draft"))}</button>
        </div>
      </div>`;
    }

    function updateCard(u) {
      const rawType = u.event_type || u.type || "general";
      const [typeLabel, typeColor, typeClass] = typeInfo(rawType);
      const severity = String(u.severity || "low").toLowerCase();
      const severe = severity === "high" || severity === "critical";
      const category = String(u.category || "").toLowerCase();
      const showCategory = !!CATEGORY[category] && !["general", "progress"].includes(category);
      const confidence = Number(u.confidence || 0);
      const statusVal = String(u.status || "").toLowerCase();
      const textContent = u.raw_text || u.text || u.body || u.message || "";
      const summary = u.summary || "";
      const suggested = u.suggested_action || "";
      const pmComment = u.pm_comment || u.comment || u.feedback || u.response || u.decision_feedback || "";
      const meta = [when(u.created_at || u.timestamp), confidence > 0 ? `${Math.round(confidence * 100)}% ${tr("confidence")}` : ""]
        .filter(Boolean).map(escHtml).join(" · ");

      const canConvert = typeof isPM === "function" && isPM() && u.target_task_id;
      const convertHtml = canConvert
        ? `<div class="item-actions">
             <button class="btn btn-secondary btn-small" data-action="convert-event" data-event-id="${u.id}">${escHtml(tr("Convert to change"))} ↗</button>
           </div>${convertForm(u)}`
        : "";

      return `<article class="upd-item ${typeClass}">
        <div class="upd-item-top">
          <div class="upd-tags">
            <span class="badge ${typeColor}">${escHtml(tr(typeLabel))}</span>
            ${severe ? `<span class="badge red">${escHtml(tr("High severity"))}</span>` : ""}
            ${showCategory ? `<span class="badge">${escHtml(tr(CATEGORY[category]))}</span>` : ""}
            ${statusVal ? `<span class="badge ${statusVal === "blocked" ? "red" : ""}">${escHtml(statusVal)}</span>` : ""}
            ${u.target_task_id ? `<span class="badge">#${escHtml(u.target_task_id)}</span>` : ""}
          </div>
          <span class="subtle">${meta}</span>
        </div>
        ${summary ? `<h3 class="upd-item-title">${escHtml(summary)}</h3>` : ""}
        <p class="upd-item-text">${escHtml(textContent)}</p>
        ${suggested ? `<div class="upd-hint"><b>${escHtml(tr("Suggested next step"))}:</b> ${escHtml(suggested)}</div>` : ""}
        ${pmComment ? `<div class="upd-hint pm"><b>${escHtml(tr("PM feedback"))}:</b> ${escHtml(pmComment)}</div>` : ""}
        ${convertHtml}
      </article>`;
    }

    async function loadFeed() {
      try {
        const res = await apiCall(`/projects/${projectId}/events`);
        const updates = Array.isArray(res) ? res : (res.updates || []);
        const blockers = updates.filter(u => ["blocker", "blocker_note"].includes(String(u.event_type || u.type || "").toLowerCase())).length;
        const claims = updates.filter(u => String(u.event_type || u.type || "").toLowerCase() === "completion_claim").length;
        const high = updates.filter(u => ["high", "critical"].includes(String(u.severity || "").toLowerCase())).length;
        const historyCount = section.querySelector("#updates-history-count");
        if (historyCount) historyCount.textContent = String(updates.length);
        chipsEl.innerHTML = chip(updates.length, tr("Updates"), "")
          + chip(blockers, tr("Blockers"), blockers ? "bad" : "ok")
          + chip(claims, tr("Completion claims"), "")
          + chip(high, tr("High severity"), high ? "warn" : "ok");

        if (!updates.length) {
          if (!composerAutoOpened) { composerAutoOpened = true; composerCard.hidden = false; }
          feedList.innerHTML = `<div class="empty">
            <div class="empty-icon">✎</div>
            <h3>${escHtml(tr("No updates yet"))}</h3>
            <p>${escHtml(tr("Log the first progress note or blocker above. The PM can turn it into a formal change draft."))}</p>
          </div>`;
          return;
        }
        feedList.innerHTML = updates.map(updateCard).join("");
      } catch (e) {
        chipsEl.innerHTML = "";
        feedList.innerHTML = `<div class="callout warning">${escHtml(tr("Failed to load updates"))}: ${escHtml(e.message)}</div>`;
      }
    }

    loadTasks();
    loadFeed();

    refreshBtn.addEventListener("click", () => { clearBanner(); loadFeed(); });
    toggleComposerBtn.addEventListener("click", () => {
      if (composerCard.hidden) openComposer();
      else textInput.focus();
    });
    closeComposerBtn.addEventListener("click", closeComposer);

    feedList.addEventListener("click", async (event) => {
      const btn = event.target.closest("button[data-action]");
      if (!btn) return;
      const eventId = btn.getAttribute("data-event-id");
      if (!eventId) return;

      if (btn.getAttribute("data-action") === "convert-event") {
        const form = section.querySelector(`#convert-form-${eventId}`);
        if (form) form.hidden = !form.hidden;
        return;
      }

      if (btn.getAttribute("data-action") === "submit-convert") {
        const endInput = section.querySelector(`#convert-end-${eventId}`);
        const estInput = section.querySelector(`#convert-est-${eventId}`);
        const reasonInput = section.querySelector(`#convert-reason-${eventId}`);
        const payload = { task_id: Number(btn.getAttribute("data-task-id")) };
        if (endInput && endInput.value) payload.end = endInput.value;
        if (estInput && estInput.value) payload.estimate_hours = Number(estInput.value);
        if (reasonInput && reasonInput.value.trim()) payload.reason = reasonInput.value.trim();
        if (!payload.end && !payload.estimate_hours) {
          showBanner(tr("Set a new end date or an estimate before creating the change draft."), false);
          return;
        }
        btn.disabled = true;
        try {
          await apiCall(`/projects/${projectId}/events/${eventId}/convert-to-change`, {
            method: "POST",
            body: JSON.stringify(payload)
          });
          showBanner(tr("Change draft created. Review it in Plan review before it affects the live plan."), true);
          await loadFeed();
        } catch (e) {
          showBanner(tr("Failed to convert update") + ": " + e.message, false);
        } finally {
          btn.disabled = false;
        }
      }
    });

    submitBtn.addEventListener("click", async () => {
      const text = textInput.value.trim();
      if (!text) return showBanner(tr("Write what happened before submitting."), false);
      submitBtn.disabled = true;
      try {
        const payload = {
          raw_text: text,
          event_type: typeSelect.value || "progress"
        };
        if (taskSelect.value) payload.target_task_id = Number(taskSelect.value);
        const tags = [];
        if (severitySelect.value && severitySelect.value !== "normal") tags.push("[Severity: " + severitySelect.value + "]");
        if (progressPctInput.value !== "") tags.push("[Progress: " + progressPctInput.value + "%]");
        if (tags.length) payload.raw_text = tags.join(" ") + " " + payload.raw_text;

        await apiCall(`/projects/${projectId}/events`, {
          method: "POST",
          body: JSON.stringify(payload)
        });

        textInput.value = "";
        progressPctInput.value = "";
        closeComposer();
        showBanner(tr("Update submitted. It is now part of the project history."), true);
        await loadFeed();
      } catch (e) {
        showBanner(tr("Failed to submit update") + ": " + e.message, false);
      } finally {
        submitBtn.disabled = false;
      }
    });
  }

  window.renderUpdatesModule = renderUpdatesModule;
})();
