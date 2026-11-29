(function() {
  "use strict";

  function escHtml(str) {
    if (!str) return "";
    return String(str).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#039;");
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
    const base = (typeof API !== "undefined") ? API : "http://localhost:8000/api";
    const token = sessionStorage.getItem("nexus-token") || localStorage.getItem("token") || "";
    const headers = Object.assign({ "Content-Type": "application/json" }, (opts && opts.headers) || {});
    if (token) headers["Authorization"] = `Bearer ${token}`;
    const res = await fetch(base + path, Object.assign({}, opts, { headers }));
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

  function renderUpdatesModule(container, projectId) {
    if (!container || container.dataset.updatesLoaded === "true") return;

    const card = document.createElement("section");
    card.className = "card section-card updates-module-card";
    card.style.marginTop = "16px";

    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <div>
          <h2 style="margin:0;">Execution Updates &amp; History</h2>
          <p class="section-intro" style="margin:4px 0 0;">Report progress, completion claims, or blockers. Live plans only change after PM approval.</p>
        </div>
        <span class="badge blue">Project Execution</span>
      </div>
      <div id="updates-banner" class="callout" style="display:none; margin-bottom:14px;"></div>

      <div style="background:var(--bg); padding:16px; border-radius:8px; border:1px solid var(--line); margin-bottom:20px;">
        <h3 style="font-size:14px; margin:0 0 12px;">Submit Execution Update</h3>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(190px, 1fr)); gap:12px; margin-bottom:12px;">
          <div>
            <label style="display:block; font-size:12px; font-weight:600; margin-bottom:4px;">Linked Task</label>
            <select id="update-task-select" style="width:100%;">
              <option value="">-- Loading tasks... --</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:600; margin-bottom:4px;">Update Type</label>
            <select id="update-type-select" style="width:100%;">
              <option value="progress">Progress update</option>
              <option value="blocker_note">Blocker</option>
              <option value="completion_claim">Completion claim</option>
              <option value="general">General note</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:600; margin-bottom:4px;">Severity Hint</label>
            <select id="update-severity-select" style="width:100%;">
              <option value="normal">Normal</option>
              <option value="high">High / Critical</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:600; margin-bottom:4px;">Progress % (Optional)</label>
            <input type="number" id="update-progress-pct" min="0" max="100" placeholder="e.g. 75" style="width:100%;">
          </div>
        </div>
        <div style="margin-bottom:12px;">
          <label style="display:block; font-size:12px; font-weight:600; margin-bottom:4px;">Update Text</label>
          <textarea id="update-text-input" rows="3" placeholder="Describe progress, blocker details, or completion evidence..." style="width:100%;"></textarea>
        </div>
        <button id="btn-submit-update" class="btn btn-primary btn-small">Submit Update</button>
      </div>

      <div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <h3 style="font-size:15px; margin:0;">Updates &amp; History Feed</h3>
          <button id="btn-refresh-updates" class="btn btn-secondary btn-small">Refresh Feed</button>
        </div>
        <div id="updates-feed-list" class="project-list">
          <div class="subtle" style="text-align:center; padding:12px;">Loading updates...</div>
        </div>
      </div>
    `;

    container.appendChild(card);
    container.dataset.updatesLoaded = "true";

    const bannerEl = card.querySelector("#updates-banner");
    const taskSelect = card.querySelector("#update-task-select");
    const typeSelect = card.querySelector("#update-type-select");
    const severitySelect = card.querySelector("#update-severity-select");
    const progressPctInput = card.querySelector("#update-progress-pct");
    const textInput = card.querySelector("#update-text-input");
    const submitBtn = card.querySelector("#btn-submit-update");
    const refreshBtn = card.querySelector("#btn-refresh-updates");
    const feedList = card.querySelector("#updates-feed-list");

    function showBanner(text, ok) {
      bannerEl.style.display = "block";
      bannerEl.className = ok ? "callout" : "callout warning";
      bannerEl.textContent = text;
    }

    async function loadTasks() {
      try {
        const localTasks = (typeof state !== "undefined" && Array.isArray(state.tasks) && state.tasks.length) ? state.tasks : null;
        const tasks = localTasks || await apiCall(`/projects/${projectId}/tasks`);
        const list = Array.isArray(tasks) ? tasks : (tasks.tasks || []);
        if (!list.length) {
          taskSelect.innerHTML = '<option value="">-- No tasks in plan yet --</option>';
          return;
        }
        taskSelect.innerHTML = '<option value="">-- General / No specific task --</option>' +
          list.map(t => `<option value="${t.id}">#${t.id}: ${escHtml(t.title)} (${escHtml(t.status || "todo")})</option>`).join("");
      } catch (e) {
        taskSelect.innerHTML = '<option value="">-- No tasks in plan yet --</option>';
      }
    }

    async function loadFeed() {
      try {
        const res = await apiCall(`/projects/${projectId}/events`);
        const updates = Array.isArray(res) ? res : (res.updates || []);
        if (!updates.length) {
          feedList.innerHTML = '<div class="empty"><p>No updates recorded yet.</p></div>';
          return;
        }
        feedList.innerHTML = updates.map(u => {
          const textContent = escHtml(u.raw_text || u.text || u.body || u.message || "");
          const rawType = u.event_type || u.type || "general";
          const isBlocker = rawType === "blocker_note" || rawType === "blocker";
          const typeBadgeClass = isBlocker ? "badge red" : rawType === "completion_claim" ? "badge green" : "badge blue";
          const statusVal = (u.status || "").toLowerCase();
          const statusBadge = statusVal
            ? `<span class="badge ${statusVal === "blocked" ? "red" : ""}">${escHtml(statusVal)}</span>`
            : "";
          const taskTag = u.target_task_id ? `<span class="badge">Task #${escHtml(u.target_task_id)}</span>` : "";
          const pmComment = u.pm_comment || u.comment || u.feedback || u.response || u.decision_feedback || "";
          const pmCommentHtml = pmComment
            ? `<div class="callout" style="margin-top:8px; padding:8px 10px; font-size:12px;"><b>PM Feedback:</b> ${escHtml(pmComment)}</div>`
            : "";

          return `
            <div class="project-row" style="display:block;">
              <div style="display:flex; justify-content:space-between; align-items:center; gap:8px; margin-bottom:6px;">
                <div style="display:flex; gap:6px; align-items:center; flex-wrap:wrap;">
                  <span class="${typeBadgeClass}">${escHtml(rawType)}</span>
                  ${statusBadge}
                  ${taskTag}
                </div>
                <span class="subtle" style="font-size:11px;">${escHtml(u.created_at || u.timestamp || "")}</span>
              </div>
              <div style="font-size:13px; white-space:pre-wrap;">${textContent}</div>
              ${pmCommentHtml}
            </div>
          `;
        }).join("");
      } catch (e) {
        feedList.innerHTML = `<div class="callout warning">Failed to load updates: ${escHtml(e.message)}</div>`;
      }
    }

    loadTasks();
    loadFeed();

    refreshBtn.addEventListener("click", () => loadFeed());

    submitBtn.addEventListener("click", async () => {
      const text = textInput.value.trim();
      if (!text) return showBanner("Update text cannot be empty.", false);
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
        showBanner("Update submitted successfully.", true);
        await loadFeed();
      } catch (e) {
        showBanner("Failed to submit update: " + e.message, false);
      } finally {
        submitBtn.disabled = false;
      }
    });
  }

  window.renderUpdatesModule = renderUpdatesModule;
})();
