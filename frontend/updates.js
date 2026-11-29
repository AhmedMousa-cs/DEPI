(function() {
  'use strict';

  function getProjectId() {
    if (typeof projectContext !== 'undefined' && projectContext?.id) return projectContext.id;
    if (typeof state !== 'undefined' && state?.project?.id) return state.project.id;
    if (typeof state !== 'undefined' && state?.projectId) return state.projectId;
    const match = location.hash.match(/projects\/(\d+)/) || location.pathname.match(/projects\/(\d+)/);
    return match ? Number(match[1]) : null;
  }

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

function userIsPM() {
    if (typeof isPM === 'function') { try { return isPM(); } catch(_) {} }
    try {
      const user = JSON.parse(localStorage.getItem('user') || sessionStorage.getItem('nexus-user') || '{}');
      if (user.role === 'pm' || user.is_pm === true) return true;
    } catch(_) {}
    return true;
  }

  function renderUpdatesModule(container, projectId) {
    if (!container || container.dataset.updatesLoaded === "true") return;

    const card = document.createElement("div");
    card.className = "card section-card updates-module-card";
    card.style.cssText = "margin-top:16px; background:#18181b; color:#e4e4e7; border:1px solid #27272a; border-radius:8px; padding:20px;";

    card.innerHTML = `
      <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:12px;">
        <h2 style="margin:0; font-size:18px; color:#f4f4f5;">Execution Updates &amp; History</h2>
        <span style="font-size:12px; background:#27272a; color:#a1a1aa; padding:2px 8px; border-radius:4px;">Project Execution</span>
      </div>
      <div id="updates-banner" style="display:none; padding:10px 14px; border-radius:6px; margin-bottom:14px; font-size:13px;"></div>
      
      <div style="background:#222225; padding:16px; border-radius:6px; border:1px solid #3f3f46; margin-bottom:20px;">
        <h3 style="font-size:14px; color:#f4f4f5; margin-top:0; margin-bottom:12px;">Submit Execution Update</h3>
        <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:12px; margin-bottom:12px;">
          <div>
            <label style="display:block; font-size:12px; font-weight:500; margin-bottom:4px; color:#d4d4d8;">Linked Task</label>
            <select id="update-task-select" style="width:100%; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:8px; border-radius:6px; font-size:13px;">
              <option value="">-- Loading Tasks... --</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:500; margin-bottom:4px; color:#d4d4d8;">Update Type</label>
            <select id="update-type-select" style="width:100%; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:8px; border-radius:6px; font-size:13px;">
              <option value="progress">progress</option>
              <option value="blocker">blocker</option>
              <option value="completion_claim">completion_claim</option>
              <option value="note">note</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:500; margin-bottom:4px; color:#d4d4d8;">Severity Hint</label>
            <select id="update-severity-select" style="width:100%; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:8px; border-radius:6px; font-size:13px;">
              <option value="normal">normal</option>
              <option value="critical">critical</option>
            </select>
          </div>
          <div>
            <label style="display:block; font-size:12px; font-weight:500; margin-bottom:4px; color:#d4d4d8;">Progress % (Optional)</label>
            <input type="number" id="update-progress-pct" min="0" max="100" placeholder="e.g. 75" style="width:100%; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:7px 10px; border-radius:6px; font-size:13px;">
          </div>
        </div>
        <div style="margin-bottom:12px;">
          <label style="display:block; font-size:12px; font-weight:500; margin-bottom:4px; color:#d4d4d8;">Update Text</label>
          <textarea id="update-text-input" rows="3" placeholder="Describe progress, blocker, or note..." style="width:100%; background:#27272a; border:1px solid #3f3f46; color:#f4f4f5; padding:8px 12px; border-radius:6px; font-size:13px;"></textarea>
        </div>
        <button id="btn-submit-update" class="btn btn-primary" style="background:#2563eb; color:#fff; border:none; padding:8px 16px; border-radius:6px; cursor:pointer; font-weight:500;">Submit Update</button>
      </div>

      <div>
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:10px;">
          <h3 style="font-size:14px; color:#f4f4f5; margin:0;">Updates &amp; History Feed</h3>
          <button id="btn-refresh-updates" class="btn btn-sm" style="background:#27272a; color:#a1a1aa; border:1px solid #3f3f46; padding:4px 10px; border-radius:4px; font-size:11px; cursor:pointer;">Refresh Feed</button>
        </div>
        <div id="updates-feed-list" style="max-height:400px; overflow-y:auto; border:1px solid #27272a; border-radius:6px; padding:10px; background:#121214;">
          <div style="color:#71717a; font-size:12px; text-align:center; padding:12px;">Loading updates...</div>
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
      bannerEl.style.background = ok ? "#065f46" : "#991b1b";
      bannerEl.style.color = "#fff";
      bannerEl.textContent = text;
    }

    async function loadTasks() {
      try {
        const tasks = await apiCall(`/api/projects/${projectId}/tasks`);
        const list = Array.isArray(tasks) ? tasks : (tasks.tasks || []);
        if (!list.length) {
          taskSelect.innerHTML = '<option value="">-- No tasks in plan yet --</option>';
          return;
        }
        taskSelect.innerHTML = '<option value="">-- Select Task --</option>' + list.map(t => `<option value="${t.id}">#${t.id}: ${escHtml(t.title)}</option>`).join("");
      } catch (e) {
        taskSelect.innerHTML = '<option value="">-- No tasks in plan yet --</option>';
      }
    }

    async function loadFeed() {
      try {
        const res = await apiCall(`/projects/${projectId}/events`);
        const updates = Array.isArray(res) ? res : (res.updates || []);
        if (!updates.length) {
          feedList.innerHTML = '<div style="color:#71717a; font-size:12px; text-align:center; padding:12px;">No updates recorded yet.</div>';
          return;
        }
        feedList.innerHTML = updates.map(u => `
          <div style="background:#1e1e22; border:1px solid #27272a; border-radius:4px; padding:10px; margin-bottom:8px; font-size:12px;">
            <div style="display:flex; justify-content:space-between; margin-bottom:4px;">
              <div>
                <strong style="color:#f4f4f5; text-transform:uppercase; font-size:11px; background:#27272a; padding:2px 6px; border-radius:3px; margin-right:6px;">${escHtml(u.update_type)}</strong>
                ${u.task_id ? `<span style="color:#38bdf8; font-weight:500;">Task #${u.task_id}</span>` : ''}
              </div>
              <span style="color:#a1a1aa; font-size:11px;">${escHtml(u.created_at || '')}</span>
            </div>
            <p style="color:#d4d4d8; margin:4px 0; white-space:pre-wrap;">${escHtml(u.update_text)}</p>
            ${u.progress_pct !== null && u.progress_pct !== undefined ? `<div style="color:#34d399; font-size:11px; margin-top:4px;">Progress: ${u.progress_pct}%</div>` : ''}
          </div>
        `).join("");
      } catch (e) {
        feedList.innerHTML = `<div style="color:#f87171; font-size:12px; text-align:center; padding:12px;">Failed to load updates: ${escHtml(e.message)}</div>`;
      }
    }

    loadTasks();
    loadFeed();

    if (refreshBtn) {
      refreshBtn.addEventListener("click", () => {
        loadFeed();
      });
    }

    if (submitBtn) {
      submitBtn.addEventListener("click", async () => {
        const text = textInput.value.trim();
        if (!text) return showBanner("Update text cannot be empty.", false);
        submitBtn.disabled = true;
        try {
          const payload = {
            raw_text: text
          };
          const eventType = typeSelect.value;
          if (eventType) payload.event_type = eventType;
          const taskId = taskSelect.value;
          if (taskId) payload.target_task_id = Number(taskId);

          await apiCall(`/projects/${projectId}/events`, {
            method: "POST",
            body: JSON.stringify(payload)
          });

          textInput.value = "";
          if (progressPctInput) progressPctInput.value = "";
          showBanner("Update submitted successfully.", true);
          loadFeed();
        } catch (e) {
          showBanner("Failed to submit update: " + e.message, false);
        } finally {
          submitBtn.disabled = false;
        }
      });
    }
  }

  window.renderUpdatesModule = renderUpdatesModule;

  document.addEventListener("DOMContentLoaded", () => {
    const container = document.getElementById("updates-container") || document.getElementById("app");
    const pid = getProjectId();
    if (container && pid) {
      renderUpdatesModule(container, pid);
    }
  });
})();
