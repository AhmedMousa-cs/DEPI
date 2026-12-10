"use strict";
/* NEXUS front-end (M2): talks to the FastAPI backend. PostgreSQL is the source of truth;
   nothing business-related is stored in the browser. */

const MAX_UPLOAD = 5 * 1024 * 1024;
const STATUS = { setup: "Setup", planning: "Planning", scope_review: "Scope review", plan_review: "Plan review", active: "Active", closed: "Closed" };
const KIND = { brief: "Brief", transcript: "Transcript", note: "Note", file: "File" };

const projectState = () => ({
  project: null, team: [], leaders: [], tab: "overview", modal: null, notice: null,
  reqs: [], scope: null, gaps: null, reqFilter: "all", job: null, chain: null,
  stories: [], tasks: [], coverage: null, planReqs: [], planFilter: "all", planJob: null,
  schedule: null, scheduleJob: null, changes: [], events: [],
  planVersions: [], planVersionSel: null, planVersionDetail: null, planGate: null,
  planReviewJob: null, planHealth: null, planRulesOnly: false,
  orchestrator: null, orchestratorError: null, kg: null,
});
const state = { ...projectState(), me: null, projects: [], page: "portfolio", navOpen: false, pf: null, theme: localStorage.getItem("nx-theme") || "light", lang: localStorage.getItem("nx-lang") || "en", notifications: [], unreadNotificationsCount: 0, notificationsOpen: false };
let projectContext = null;
let tabRequest = 0;
const app = document.getElementById("app");
const isPM = () => state.me && state.me.role === "PM";
const isCurrentProject = context => context !== null && context === projectContext;
const isActiveJob = job => job && ["queued", "running"].includes(job.status);

/* ---------- helpers ---------- */
function esc(v) { return String(v == null ? "" : v).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function fmtDate(v) { return v ? new Date(v + "T12:00:00").toLocaleDateString(state.lang === "ar" ? "ar" : undefined, { month: "short", day: "numeric", year: "numeric" }) : t("Not set"); }
function fmtDateTime(v) { return v ? new Date(v).toLocaleString(state.lang === "ar" ? "ar" : undefined, { dateStyle: "short", timeStyle: "short" }) : ""; }
function kv(k, v) { return `<div class="keyval"><small>${esc(k)}</small><b>${esc(v)}</b></div>`; }
function kvHtml(k, html) { return `<div class="keyval"><small>${esc(k)}</small><b>${html}</b></div>`; }
function field(label, inner, full) { return `<div class="field${full ? " full" : ""}"><label>${label}</label>${inner}</div>`; }
function statusBadge(s) { return `<span class="badge ${s === "active" ? "green" : s === "closed" ? "" : "blue"}">${esc(STATUS[s] || s)}</span>`; }

/* ---------- M8 preferences: theme + language (i18n by DOM translation) ---------- */
function applyPrefs() {
  document.documentElement.lang = state.lang === "ar" ? "ar" : "en";
  document.documentElement.dir = state.lang === "ar" ? "rtl" : "ltr";
  document.documentElement.dataset.theme = state.theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = state.theme === "dark" ? "#0d1420" : "#f4f7fb";
}

/* Exact-match dictionary: rendered text node content -> Arabic. */
const AR = {
  "Project intelligence": "ذكاء المشاريع",
  "Workspace": "مساحة العمل",
  "Projects": "المشاريع",
  "Portfolio": "لوحة القيادة",
  "New project": "مشروع جديد",
  "＋ New project": "＋ مشروع جديد",
  "＋ Create project": "＋ إنشاء مشروع",
  "↻ Refresh": "↻ تحديث",
  "Human approval stays in control": "قرار الإنسان يبقى هو المتحكم",
  "Agents prepare drafts. The PM approves.": "الـ agents يجهزوا المسودات، والمدير يعتمد.",
  "Sign out": "تسجيل الخروج",
  "M7 · Command center": "M7 · لوحة القيادة",
  "My projects": "مشاريعي",
  "Projects, resources and risks in one screen — plus an assistant that reads the live snapshot.": "المشاريع والموارد والمخاطر في شاشة واحدة — ومساعد ذكي يقرأ اللقطة الحية.",
  "Everything shown here is loaded from the database.": "كل ما يظهر هنا محمّل من قاعدة البيانات.",
  "Total projects": "إجمالي المشاريع",
  "On track": "على المسار",
  "At risk": "تحتاج انتباه",
  "Critical": "حرجة",
  "Needs attention": "تحتاج انتباه",
  "On track": "على المسار",
  "Portfolio health": "صحة المحفظة",
  "Progress by project": "التقدم لكل مشروع",
  "Open workspace →": "فتح مساحة العمل",
  "Open →": "فتح",
  "Loading the portfolio…": "جارٍ تحميل المحفظة…",
  "No projects yet": "لا توجد مشاريع بعد",
  "No projects assigned to you": "لا توجد مشاريع مرتبطة بك",
  "Create the first project with a brief and an optional kickoff transcript.": "أنشئ أول مشروع ببريف ومحضر اجتماع اختياري.",
  "A Project Manager must link you as a Team Leader on a project.": "يجب أن يربطك مدير المشروع كقائد فريق على مشروع.",
  "Create first project": "أنشئ أول مشروع",
  "Resources": "الموارد",
  "Risks": "المخاطر",
  "✦ Assistant": "✦ المساعد الذكي",
  "People on projects": "أفراد على المشاريع",
  "Over-allocated": "تحميل زائد",
  "Healthy": "سليم",
  "Overall utilization": "إجمالي الاستغلال",
  "Capacity / week": "السعة أسبوعيًا",
  "Utilization by person": "الاستغلال لكل فرد",
  "No team members yet": "لا يوجد أفراد بعد",
  "Import a team inside a project to see capacity here.": "استورد فريقًا داخل مشروع لتشاهد السعة هنا.",
  "Loading resources…": "جارٍ تحميل الموارد…",
  "High severity": "خطورة عالية",
  "Medium severity": "خطورة متوسطة",
  "Low severity": "خطورة منخفضة",
  "Open risks": "مخاطر مفتوحة",
  "Risks by type": "المخاطر حسب النوع",
  "No risks detected": "لا مخاطر مكتشفة",
  "Everything is on track — keep it that way.": "كل شيء على المسار — حافظ على كده.",
  "Loading the risk register…": "جارٍ تحميل سجل المخاطر…",
  "schedule": "جدولة",
  "pipeline": "مسار العمل",
  "scope": "نطاق",
  "resource": "موارد",
  "NEXUS Assistant": "مساعد NEXUS",
  "Advisory only · answers from the live snapshot · you record every decision": "استشارة فقط · إجابات من اللقطة الحية · أنت تسجّل كل قرار",
  "Describe a problem, or ask for options…": "اوصف مشكلة، أو اطلب مقارنة حلول…",
  "Send": "إرسال",
  "I read your live portfolio — projects, people, resources and risks. Describe the problem, or ask me to compare options:": "أقرأ محفظتك الحية — مشاريع وأفراد وموارد ومخاطر. اوصف المشكلة، أو اطلب مني مقارنة حلول:",
  "What needs my attention most today?": "إيه أهم حاجة تحتاج انتباهي النهاردة؟",
  "Who is overloaded right now, and why?": "مين محمّل فوق طاقته دلوقتي وليه؟",
  "Give me options for the biggest schedule risk": "اعرض عليّ حلول لأكبر خطر في الجدول",
  "Should I move work between people? Compare the trade-offs": "أنقل شغل بين الناس؟ قارن المقابل",
  "Trade-off": "المقابل",
  "Discuss this option": "ناقش الخيار ده",
  "Recommended": "موصى به",
  "Assumes": "بيفترض",
  "Changes my mind if": "هغيّر رأيي لو",
  "I could not answer just now: ": "مقدرتش أجاوب دلوقتي: ",
  "I could not reach the server. Check that the API is running, then try again.": "مقدرتش أوصل للسيرفر. اتأكد إن الـ API شغال وجرّب تاني.",
  "Try again": "جرّب تاني",
  "Record a decision": "سجّل القرار",
  "Note ready in the Decision center. Open the matching recommendation — you still record the decision.": "الملاحظة جاهزة في مركز القرارات. افتح التوصية المطابقة — وأنت اللي بتسجل القرار.",
  "Assistant note is ready": "ملاحظة المساعد جاهزة",
  "It is prefilled on the matching recommendation below. You still choose the disposition.": "متعبّية تلقائيًا في التوصية المطابقة تحت. وأنت اللي بتختار القرار.",
  "Clear note": "امسح الملاحظة",
  "Copy": "نسخ",
  "Copied to the clipboard.": "تم النسخ.",
  "Copy failed — select the text manually.": "النسخ فشل — حدد النص يدويًا.",
  "Export": "تصدير",
  "New chat": "محادثة جديدة",
  "The AI assistant is available to the Project Manager.": "المساعد الذكي متاح لمدير المشروع.",
  "Plan review": "مراجعة الخطة",
  "Refresh": "تحديث",
  "Run Agent 3 again": "تشغيل Agent 3 مرة أخرى",
  "How it works": "إزاي الصفحة بتشتغل",
  "1. Run Agent 3: it schedules the approved tasks and saves a draft version. 2. Agent 4 reviews that draft automatically and stores its risks. 3. Open the gate, then approve or reject the plan.": "١. شغّل Agent 3: يجدول المهام المعتمدة ويحفظ نسخة مسودة. ٢. Agent 4 يراجع المسودة تلقائيًا ويحفظ مخاطرها. ٣. افتح البوابة ثم اعتمد الخطة أو ارفضها.",
  "Agent 3 builds the schedule from the approved tasks and saves a new draft version. Task dates are written only when you approve the plan.": "Agent 3 يبني الجدول من المهام المعتمدة ويحفظ نسخة مسودة جديدة. تواريخ المهام تُكتب فقط عند اعتماد الخطة.",
  "Agent 3 needs an approved work plan first. Current status:": "Agent 3 محتاج خطة عمل معتمدة الأول. الحالة الحالية:",
  "Run Agent 3 first - there is no draft to review.": "شغّل Agent 3 الأول — مفيش مسودة تراجعها.",
  "Only a draft can be reviewed. This version is": "المسودة بس هي اللي تتراجع. النسخة دي",
  "Ask Agent 4 to review the current draft again; it replaces the stored review.": "اطلب من Agent 4 يراجع المسودة الحالية تاني؛ المراجعة القديمة بتتستبدل.",
  "Review with Agent 4": "مراجعة بواسطة Agent 4",
  "Working...": "جارٍ العمل...",
  "No plan versions yet": "لا توجد نُسخ خطة بعد",
  "Approve the work plan tasks, then run Agent 3 — each run persists a draft version that Agent 4 reviews.": "اعتمد مهام خطة العمل ثم شغّل Agent 3 — كل تشغيل يحفظ نسخة مسودة يراجعها Agent 4.",
  "Version": "النسخة",
  "Gate closed": "البوابة مغلقة",
  "Waiting for your decision": "في انتظار قرارك",
  "Gate completed": "البوابة مكتملة",
  "Approve plan": "اعتماد الخطة",
  "Reject plan": "رفض الخطة",
  "Open approval gate": "فتح بوابة الاعتماد",
  "Agent 4 review": "مراجعة Agent 4",
  "Verdict": "الحكم",
  "Recommendation": "التوصية (استشارية)",
  "Confidence": "درجة الثقة",
  "Findings": "الملاحظات",
  "Open questions for the PM": "أسئلة مفتوحة للمدير",
  "Not stated": "غير مذكورة",
  "Automatic checks": "الفحوصات التلقائية",
  "Automatic checks only": "الفحص التلقائي فقط",
  "More": "المزيد",
  "More actions": "إجراءات إضافية",
  "Agent 4 is reviewing this draft now…": "Agent 4 بيراجع المسودة دلوقتي…",
  "Reload the version details to continue.": "أعد تحميل تفاصيل النسخة للمتابعة.",
  "Agent 4 has not reviewed this draft yet. Run the review before opening the gate.": "Agent 4 لسه ما راجعش المسودة. شغّل المراجعة قبل فتح البوابة.",
  "The gate is open: approve to write the dates, or reject to archive the draft.": "البوابة مفتوحة: اعتمد لكتابة التواريخ، أو ارفض لأرشفة المسودة.",
  "Reviewed. Open the approval gate when you are ready to decide.": "تمت المراجعة. افتح بوابة الاعتماد لما تكون جاهز للقرار.",
  "Review with Agent 4 again": "مراجعة تانية بـ Agent 4",
  "Re-run Agent 3": "إعادة تشغيل Agent 3",
  "Run automatic checks": "تشغيل الفحص التلقائي",
  "Runs only the deterministic checks (no LLM): instant, free, and always available when the model is rate-limited.": "يشغّل الفحوصات التلقائية فقط بدون LLM: فوري ومجاني ومتاح دائمًا حتى لو كان الموديل مشغولًا.",
  "Review saved from automatic checks.": "تم حفظ مراجعة من الفحوصات التلقائية.",
  "Plan health": "صحة الخطة",
  "Plan health is not available for this version.": "صحة الخطة غير متاحة لهذه النسخة.",
  "Computed by code from this exact snapshot — no LLM, no cost.": "محسوبة بالكود من هذه النسخة نفسها — بدون LLM وبدون تكلفة.",
  "Delivery signal": "إشارة التسليم",
  "On track": "على المسار",
  "At risk": "معرّضة للخطر",
  "Late": "متأخرة",
  "Days late": "أيام تأخير",
  "Days early": "أيام تبكير",
  "Critical tasks": "المهام الحرجة",
  "Zero-float tasks": "مهام بلا مرونة",
  "Overloaded members": "أعضاء محمّلون فوق الطاقة",
  "Total estimate": "إجمالي التقدير",
  "Attention points": "نقاط انتباه",
  "No attention points: the deterministic checks found nothing to flag.": "لا نقاط انتباه: الفحوصات التلقائية لم تجد ما يستحق التنبيه.",
  "Evidence cap": "سقف الأدلة",
  "The review's confidence cannot exceed this level with the data available.": "درجة ثقة المراجعة لا يمكن أن تتجاوز هذا المستوى بالبيانات المتاحة.",
  "Limitations": "حدود المراجعة",
  "no scheduled tasks were found": "لا توجد مهام مجدولة",
  "the project has no target end date": "المشروع بلا تاريخ نهاية مستهدف",
  "no team capacity data was available": "لا توجد بيانات عن طاقة الفريق",
  "tasks have no assignee": "مهام بلا مسؤول",
  "task(s) have no assignee": "مهمة/مهام بلا مسؤول",
  "recommendation forced to 'revise' because the verdict is blocked": "تم إجبار التوصية على \"إعادة مراجعة\" لأن الحكم هو \"متوقفة\"",
  "Agent 4 reads a deterministic brief, records evidence-backed risks and recommends a verdict. The automatic checks and the saved risks can raise that verdict, never lower it — and the recommendation is advice: you decide.": "يقرأ Agent 4 ملخصاً محسوباً تلقائياً، ويسجل مخاطر مدعومة بأدلة، ويوصي بحكم. الفحوصات التلقائية والمخاطر المحفوظة قد ترفع الحكم ولا تخفضه أبداً — والتوصية استشارية: القرار لك.",
  "approve": "اعتماد",
  "Approve": "اعتماد",
  "Approve with changes": "اعتماد مع تعديلات",
  "Revise first": "مراجعة قبل الاعتماد",
  "approve_with_changes": "اعتماد مع تعديلات",
  "revise": "إعادة مراجعة",
  "low": "منخفضة",
  "medium": "متوسطة",
  "high": "عالية",
  "Likelihood": "الاحتمالية",
  "Mitigation": "التخفيف",
  "Rule": "قاعدة",
  "ready": "جاهزة",
  "needs_attention": "تحتاج انتباه",
  "blocked": "متوقفة",
  "Tasks without an assignee": "مهام بلا مسؤول",
  "Plan finishes after the project deadline": "الخطة تنتهي بعد الموعد النهائي للمشروع",
  "Almost no schedule slack": "لا توجد مرونة تُذكر في الجدول",
  "Tasks assigned to people outside the project team": "مهام مسندة لأشخاص خارج فريق المشروع",
  "Agent 4": "Agent 4",
  "Planned tasks": "المهام المخططة",
  "Resource conflicts": "تعارضات الموارد",
  "Duration": "المدة",
  "Tasks": "المهام",
  "Task": "مهمة",
  "Project": "المشروع",
  "Risk": "خطر",
  "Conflict": "تعارض",
  "Unassigned": "غير مُسند",
  "Float": "المرونة",
  "working days": "أيام عمل",
  "tasks": "مهام",
  "Critical path": "المسار الحرج",
  "Changes": "التغييرات",
  "Tasks changed": "مهام تغيّرت",
  "Tasks added": "مهام أُضيفت",
  "Tasks removed": "مهام أُزيلت",
  "Risks added": "مخاطر أُضيفت",
  "End-date shift": "إزاحة تاريخ النهاية",
  "Added": "أُضيف",
  "Removed": "أُزيل",
  "Changed": "تغيّر",
  "This is the first version — there is nothing to compare against.": "دي أول نسخة — مفيش حاجة نقارن بيها.",
  "Showing the first 60 changes.": "بيتم عرض أول 60 تغيير.",
  "Deterministic diff of the two snapshots.": "مقارنة حتمية بين اللقطتين.",
  "Everything that would change if this draft replaced the currently approved version.": "كل اللي هيتغير لو المسودة دي حلت محل النسخة المعتمدة حاليًا.",
  "Changes vs the previous version": "التغييرات مقابل النسخة السابقة",
  "Changes vs the approved plan": "التغييرات مقابل الخطة المعتمدة",
  "Approval warnings": "تحذيرات الاعتماد",
  "Warnings to acknowledge": "تحذيرات لازم تأكّدها",
  "I acknowledge these warnings": "أقرّ بأني اطلعت على التحذيرات دي",
  "The approval warnings changed. Read the current warnings and submit again.": "تغيّرت تحذيرات الاعتماد. راجع التحذيرات الحالية وأعد إرسال القرار.",
  "No warnings: the conflicts, verdict and critical risks do not block this approval.": "لا توجد تحذيرات: التعارضات والحكم والمخاطر الحرجة لا تمنع الاعتماد.",
  "Shown before approval; the PM must acknowledge them explicitly.": "تظهر قبل الاعتماد؛ ومدير المشروع لازم يقرّ بيها صراحة.",
  "No risks stored for this version.": "مفيش مخاطر محفوظة للنسخة دي.",
  "Stored per plan version. Approving promotes the draft risks to open; rejecting archives them.": "مخزنة لكل نسخة خطة. الاعتماد يرفع المخاطر من مسودة إلى مفتوحة، والرفض يؤرشفها.",
  "Agent 4 has not reviewed this draft yet. Run the review before opening the gate.": "Agent 4 لسه ما راجعش المسودة دي. شغّل المراجعة قبل فتح البوابة.",
  "One versioned snapshot of the whole plan. Agent 4 stores risks and findings; the PM approves or rejects the plan as a unit through the gate.": "لقطة واحدة برقم نسخة للخطة كلها. Agent 4 يحفظ المخاطر والملاحظات، ومدير المشروع يعتمد أو يرفض الخطة كوحدة واحدة من خلال البوابة.",
  "LangGraph review over the snapshot: rules may raise a concern but can never lower the agent's verdict.": "مراجعة LangGraph على اللقطة: القواعد تقدر ترفع قلق لكن ما تقدرش تقلل من حكم الوكيل.",
  "The approval gate is open — the project is in Plan review.": "بوابة الاعتماد مفتوحة — المشروع في مرحلة مراجعة الخطة.",
  "Opening the gate moves the project to Plan review and waits for your decision.": "فتح البوابة ينقل المشروع لمراجعة الخطة وينتظر قرارك.",
  "The gate is open. Approval applies the planned dates and activates the project. Rejection archives the draft risks.": "بوابة الاعتماد مفتوحة. الاعتماد يطبّق التواريخ المخططة وينقل المشروع إلى نشط. الرفض يؤرشف مخاطر المسودة.",
  "This plan is approved. Its snapshot dates are live on the tasks.": "الخطة دي معتمدة. تواريخها الحالية مطبقة على المهام.",
  "This version was rejected. Nothing was written to the tasks.": "النسخة دي اترفضت. لم يُكتب أي شيء على المهام.",
  "Plan rejected. Nothing was written to the tasks.": "تم رفض الخطة. لم يُكتب أي شيء على المهام.",
  "The draft is rejected and its risks are archived. Nothing is written to the tasks.": "يتم رفض المسودة وأرشفة مخاطرها. لا يُكتب أي شيء على المهام.",
  "Approving applies the dates from this plan version and moves the project to active.": "الاعتماد يطبّق تواريخ هذه النسخة من الخطة وينقل المشروع إلى نشط.",
  "task date(s) written.": "تاريخ مهمة تم كتابته.",
  "Built by": "أُنشئت بواسطة",
  "based on v": "مبنية على النسخة ",
  "Agent job": "مهمة الوكيل",
  "Ready": "جاهز",
  "Blocked": "متوقف",
  "Reason *": "السبب *",
  "Comment": "تعليق",
  "Overview": "نظرة عامة",
  "Scope review": "مراجعة النطاق",
  "Work plan": "خطة العمل",
  "Schedule": "الجدولة",
  "Updates (next)": "التحديثات (قريبًا)",
  "Decisions (next)": "القرارات (قريبًا)",
  "Planned for the next phase": "مخطط للمرحلة القادمة",
  "Team": "الفريق",
  "Sources": "المصادر",
  "Project snapshot": "ملخص المشروع",
  "Project brief": "بريف المشروع",
  "Saved in PostgreSQL; survives a browser refresh.": "محفوظ في PostgreSQL؛ يصمد أمام تحديث المتصفح.",
  "Status": "الحالة",
  "Start": "البداية",
  "Target end": "النهاية المستهدفة",
  "Team Leader": "قائد الفريق",
  "Not assigned": "غير معيّن",
  "Not set": "غير محدد",
  "Gantt — delivery tracking": "مخطط جانت — تتبع التنفيذ",
  "Approved, dated tasks only. Todo = 0%, Done = 100%; the PM records execution — agents never do.": "المهام المعتمدة والمحددة التاريخ فقط. لم تبدأ = 0%، مكتملة = 100%؛ المدير يسجل التنفيذ — الـ agents لا يفعلون.",
  "Overall progress (hours-weighted)": "التقدم الكلي (بالساعات)",
  "Tasks done": "مهام مكتملة",
  "In progress": "قيد التنفيذ",
  "Overdue": "متأخرة",
  "To do": "لم تبدأ",
  "Done": "مكتملة",
  "Todo": "لم تبدأ",
  "▶ Start": "ابدأ",
  "Progress %": "نسبة التقدم %",
  "Set in-progress percent": "تسجيل نسبة التقدم",
  "Task done — 100% recorded.": "تمت المهمة — سُجل 100%.",
  "Task reset to to-do (0%).": "أُعيدت المهمة لـ «لم تبدأ» (0%).",
  "Task started — record progress with the % button as work advances.": "بدأت المهمة — سجل التقدم بزرار % مع تقدم العمل.",
  "Summary": "الملخص",
  "Project start": "بداية المشروع",
  "Project end": "نهاية المشروع",
  "Total duration": "المدة الكلية",
  "Tasks scheduled": "مهام مجدولة",
  "Conflicts": "التعارضات",
  "Critical path": "المسار الحرج",
  "Resource conflicts": "تعارضات الموارد",
  "Team capacity": "سعة الفريق",
  "How durations were estimated": "كيف حُسبت المدد",
  "Run Agent 3": "تشغيل Agent 3",
  "Scheduling...": "جارٍ الجدولة…",
  "Review plan": "مراجعة الخطة",
  "No schedule preview": "لا توجد معاينة للجدولة",
  "Run Agent 3 after approving the work plan tasks to generate a preview.": "شغّل الوكيل 3 بعد اعتماد مهام خطة العمل لإنشاء معاينة.",
  "Run Agent 3? It generates a schedule preview and a draft for Plan review.": "هل تريد تشغيل الوكيل 3؟ سينشئ معاينة للجدولة ومسودة لمراجعة الخطة.",
  "Agent 3 schedule preview": "معاينة الجدولة من الوكيل 3",
  "Preview generated": "وقت إنشاء المعاينة",
  "Reject": "رفض",
  "Overloaded": "محمّل فوق طاقته",
  "No members": "لا أعضاء",
  "Add team members to see capacity.": "أضف أعضاء الفريق لرؤية السعة.",
  "Track delivery and preview the schedule calculated by Agent 3. Use Plan review to approve proposed dates.": "تابع التنفيذ وعاين الجدولة التي حسبها الوكيل 3. اعتمد التواريخ المقترحة من شاشة مراجعة الخطة.",
  "Approve all draft requirements and the scope, run coverage analysis, then generate and approve all draft stories and tasks? Agent 3 will build a draft plan for review. The final plan approval stays in Plan review.": "هل تريد اعتماد كل مسودات المتطلبات والنطاق، وتحليل التغطية، ثم إنشاء واعتماد كل مسودات القصص والمهام؟ سيبني الوكيل 3 مسودة للمراجعة. يتم الاعتماد النهائي من شاشة مراجعة الخطة.",
  "Agent 3 built the draft. Open Plan review to check the findings and decide on the plan.": "أنشأ الوكيل 3 المسودة. افتح مراجعة الخطة للاطلاع على النتائج واتخاذ القرار.",
  "Open Scope review to extract and approve requirements. Build the work plan with Agent 2, then review and approve the schedule in Plan review.": "افتح مراجعة النطاق لاستخراج المتطلبات واعتمادها. جهّز خطة العمل مع الوكيل 2، ثم راجع الجدولة واعتمدها من شاشة مراجعة الخطة.",
  "Draft stories and tasks approved. Run Agent 3 to build the plan for review.": "تم اعتماد مسودات القصص والمهام. شغّل الوكيل 3 لإعداد الخطة للمراجعة.",
  "The decision was saved. Refresh to load the latest project data.": "تم حفظ القرار. حدّث الصفحة لتحميل أحدث بيانات المشروع.",
  "Approved": "معتمدة",
  "Rejected": "مرفوضة",
  "Draft": "مسودة",
  "days": "أيام",
  "h estimate": "ساعة تقدير",
  "No availability in this window": "لا توافر في هذه النافذة",
  "No resource conflicts: nobody is overallocated and every task fits its assignee availability.": "لا تعارضات موارد: لا أحد محمّل فوق طاقته وكل مهمة تناسب توافر المسؤول عنها.",
  "One representative chain with zero float. Any delay here moves the project end.": "سلسلة تمثيلية بدون أي مرونة. أي تأخير هنا يأخّر نهاية المشروع.",
  "No critical chain stored.": "لا سلسلة حرجة محفوظة.",
  "The preview uses the critical path method with a Friday–Saturday weekend.": "تستخدم المعاينة طريقة المسار الحرج مع عطلة يومي الجمعة والسبت.",
  "Why this schedule": "لماذا هذه الجدولة",
  "No explanation stored.": "لا شرح محفوظ.",
  "No goal added": "لا يوجد هدف",
  "No brief": "لا يوجد بريف",
  "Brief and transcripts. Only extracted text is stored (.txt, .md, .docx, .pdf up to 5 MB).": "بريف ومحاضر. يُحفظ النص المستخرج فقط (.txt, .md, .docx, .pdf حتى 5 ميجابايت).",
  "Add source": "إضافة مصدر",
  "View text": "عرض النص",
  "Members and weekly capacity. A linked Team Leader can see this project.": "الأعضاء والسعة الأسبوعية. قائد الفريق المرتبط يرى هذا المشروع.",
  "Always available": "متاح دائمًا",
  "No role title": "بدون مسمى وظيفي",
  "Edit": "تعديل",
  "Delete": "حذف",
  "Edit project": "تعديل المشروع",
  "Save changes": "حفظ التعديلات",
  "Cancel": "إلغاء",
  "Project name *": "اسم المشروع *",
  "Goal": "الهدف",
  "Start date": "تاريخ البداية",
  "Target end date": "تاريخ النهاية المستهدف",
  "Project brief *": "بريف المشروع *",
  "Create a project": "إنشاء مشروع",
  "Start with a brief. A kickoff transcript is optional.": "ابدأ ببريف. محضر الانطلاق اختياري.",
  "Save": "حفظ",
  "Add member": "إضافة عضو",
  "Name *": "الاسم *",
  "Role title": "المسمى الوظيفي",
  "Import CSV": "استيراد CSV",
  "Set Team Leader": "تعيين قائد الفريق",
  "Remove leader": "إزالة القائد",
  "Assign": "تعيين",
  "Import": "استيراد",
  "Team Leader login": "دخول قائد الفريق",
  "Team member": "عضو الفريق",
  "The linked user gets read access to this project.": "المستخدم المرتبط يحصل على صلاحية قراءة لهذا المشروع.",
  "Add a source": "إضافة مصدر",
  "Paste text or upload one file.": "الصق نصًا أو ارفع ملفًا واحدًا.",
  "Type": "النوع",
  "Title (optional)": "العنوان (اختياري)",
  "Pasted text": "نص ملصوق",
  "Transcript": "محضر",
  "Note": "ملاحظة",
  "Other file": "ملف آخر",
  "Brief": "بريف",
  "File": "ملف",
  "Confirm": "تأكيد",
  "OK": "حسنًا",
  "Export PDF": "تصدير PDF",
  "Building the PDF report…": "جارٍ إنشاء تقرير PDF…",
  "PDF report downloaded.": "تم تنزيل تقرير PDF.",
  "No PDF was received. Try exporting again.": "لم يتم استلام تقرير PDF. حاول التصدير مرة أخرى.",
  "PDF export failed:": "فشل تصدير PDF:",
  "Progress saved:": "تم حفظ التقدم:",
  "Changes": "التغييرات",
  "Change…": "تغيير…",
  "Propose a change": "اقتراح تغيير",
  "Propose edits to this approved task and review their impact. Accepting the proposal creates a draft plan for approval.": "اقترح تعديلات على هذه المهمة المعتمدة وراجع أثرها. قبول المقترح ينشئ مسودة خطة للاعتماد.",
  "Estimate (h)": "التقدير (ساعة)",
  "Assignee": "المسؤول",
  "Why this change *": "سبب التغيير *",
  "Propose with impact analysis": "اقتراح مع تحليل الأثر",
  "Proposed changes": "تغييرات مقترحة",
  "Awaiting plan approval": "بانتظار اعتماد الخطة",
  "High impact": "أثر عالٍ",
  "Medium impact": "أثر متوسط",
  "Low impact": "أثر منخفض",
  "Applied": "مطبَّق",
  "No change requests": "لا طلبات تغيير",
  "Propose a task change from the Work plan to see its impact.": "اقترح تغييرًا لمهمة من خطة العمل للاطلاع على أثره.",
  "Accept a proposal to create a draft plan. Approve the draft in Plan review to publish the changes.": "اقبل المقترح لإنشاء مسودة خطة. اعتمد المسودة من شاشة مراجعة الخطة لنشر التغييرات.",
  "Accept proposal": "قبول المقترح",
  "Reject proposal": "رفض المقترح",
  "Accept this proposal and create a draft plan for review?": "هل تريد قبول هذا المقترح وإنشاء مسودة خطة للمراجعة؟",
  "Reject this change proposal?": "هل تريد رفض مقترح التغيير هذا؟",
  "Proposed": "مقترح",
  "Proposal rejected": "رُفض المقترح",
  "Change request": "طلب تغيير",
  "Decided": "تاريخ القرار",
  "Change request submitted. Review the impact before accepting the proposal.": "تم تقديم طلب التغيير. راجع الأثر قبل قبول المقترح.",
  "Proposal accepted. Review the draft plan to publish the change. The current plan stays live in the meantime.": "تم قبول المقترح. راجع مسودة الخطة لنشر التغيير. تظل الخطة الحالية سارية في هذه الأثناء.",
  "The proposal is accepted. The current plan stays live while this version awaits approval.": "تم قبول المقترح. تظل الخطة الحالية سارية بينما تنتظر هذه النسخة الاعتماد.",
  "Published": "منشور",
  "Draft plan rejected": "رُفضت مسودة الخطة",
  "Draft plan superseded": "استُبدلت مسودة الخطة",
  "Source change request": "طلب التغيير المرتبط",
  "Review the proposed task edits and their schedule impact. Approve the plan to publish both.": "راجع تعديلات المهمة المقترحة وأثرها على الجدولة. اعتمد الخطة لنشرهما.",
  "Choose whether to publish this change.": "قرّر ما إذا كنت تريد نشر هذا التغيير.",
  "Approval publishes the proposed task edits and the dates from this version. Rejection closes the draft and archives its risks.": "الاعتماد ينشر تعديلات المهمة المقترحة وتواريخ هذه النسخة. الرفض يغلق المسودة ويؤرشف مخاطرها.",
  "Approving publishes the proposed task edits and the schedule from this version.": "الاعتماد ينشر تعديلات المهمة المقترحة والجدولة من هذه النسخة.",
  "Rejecting closes the change draft and archives its risks. Delivery continues on the current plan.": "الرفض يغلق مسودة التغيير ويؤرشف مخاطرها. يستمر التنفيذ وفق الخطة الحالية.",
  "This version is published. The task changes and schedule are live.": "تم نشر هذه النسخة. تُطبَّق تغييرات المهمة والجدولة في الخطة الحالية.",
  "The change draft was rejected. Delivery continues on the current plan.": "رُفضت مسودة التغيير. يستمر التنفيذ وفق الخطة الحالية.",
  "A newer version replaced this plan.": "حلّت نسخة أحدث محل هذه الخطة.",
  "Change published. The task edits and schedule are live.": "تم نشر التغيير. تُطبَّق تعديلات المهمة والجدولة في الخطة الحالية.",
  "Title": "العنوان",
  "Change approved and applied.": "تم اعتماد التغيير وتطبيقه.",
  "Change request rejected.": "تم رفض طلب التغيير.",
  "Decision center": "مركز القرارات",
  "PM decision center": "مركز قرارات مدير المشروع",
  "Portfolio recommendations": "توصيات المحفظة",
  "Open recommendations": "توصيات مفتوحة",
  "High severity": "خطورة عالية",
  "Medium severity": "خطورة متوسطة",
  "Low severity": "خطورة منخفضة",
  "Severity": "الخطورة",
  "All severities": "كل درجات الخطورة",
  "All projects": "كل المشاريع",
  "Clear filters": "مسح الفلاتر",
  "No recommendations": "لا توجد توصيات",
  "There are no current supervisor alerts. The portfolio is clear.": "لا توجد تنبيهات حالية من المشرف. المحفظة واضحة.",
  "No recommendations match these filters": "لا توجد توصيات تطابق هذه الفلاتر",
  "Change the severity or project filter to see the other recommendations.": "غيّر فلتر الخطورة أو المشروع لرؤية باقي التوصيات.",
  "Each card is a deterministic alert. Read the evidence, add a note, then record one disposition. Nothing is applied automatically.": "كل بطاقة تنبيه محسوب. اقرأ الأدلة، أضف ملاحظة، ثم سجّل قرارًا واحدًا. لا يُطبّق أي شيء تلقائيًا.",
  "Evidence": "الأدلة",
  "Facts stored with this alert": "حقائق محفوظة مع هذا التنبيه",
  "Recommended next step": "الخطوة التالية المقترحة",
  "Raw evidence (JSON)": "الأدلة الخام (JSON)",
  "PM note": "ملاحظة مدير المشروع",
  "Stored with the decision": "تُحفظ مع القرار",
  "Add context, constraints or the reason for your decision…": "أضف سياقًا أو قيودًا أو سبب قرارك…",
  "Accept the recommendation and record it as the PM decision.": "اقبل التوصية وسجّلها كقرار مدير المشروع.",
  "Record that this recommendation should not be actioned.": "سجّل أن هذه التوصية لا يجب تنفيذها.",
  "Accept the direction, but note the changes the team must make.": "اقبل الاتجاه، لكن سجّل التغييرات المطلوبة من الفريق.",
  "Ask the owner for the missing facts before deciding.": "اطلب من المسؤول الحقائق الناقصة قبل القرار.",
  "Acknowledge it now and revisit it later.": "اعترف بها الآن وراجعها لاحقًا.",
  "Optional: propose a task change after approval": "اختياري: اقترح تغيير مهمة بعد الاعتماد",
  "Task ID": "رقم المهمة",
  "New title (optional)": "عنوان جديد (اختياري)",
  "Why should this task change?": "لماذا يجب تغيير هذه المهمة؟",
  "Only used when you choose": "يُستخدم فقط عند اختيار",
  "The change still goes through Plan Review.": "التغيير يمر عبر مراجعة الخطة.",
  "Decision log": "سجل القرارات",
  "Recent PM dispositions and the outcome each one links to. This is a read-only record.": "أحدث قرارات مدير المشروع والنتيجة المرتبطة بكل منها. هذا سجل للقراءة فقط.",
  "No decisions recorded yet": "لا توجد قرارات مسجلة بعد",
  "Dispositions you record above will appear here with their linked change and plan outcome.": "القرارات التي تسجلها بالأعلى تظهر هنا مع التغيير والخطة المرتبطة بها.",
  "Loading the decision log…": "جارٍ تحميل سجل القرارات…",
  "Open record ↗": "فتح السجل ↗",
  "Open project →": "فتح المشروع →",
  "Open schedule": "فتح الجدول",
  "Open plan review": "فتح مراجعة الخطة",
  "Open updates": "فتح التحديثات",
  "Open team": "فتح الفريق",
  "Info requested": "طُلب معلومات",
  "Modified": "معدّل",
  "Deferred": "مؤجل",
  "Change published to the plan": "تم نشر التغيير في الخطة",
  "Change accepted": "تم قبول التغيير",
  "Change draft awaiting review": "مسودة تغيير تنتظر المراجعة",
  "Change accepted - plan review pending": "تم قبول التغيير - مراجعة الخطة معلقة",
  "Change rejected": "تم رفض التغيير",
  "Recorded - no plan change": "مسجل - بدون تغيير في الخطة",
  "Deferred for later review": "مؤجل لمراجعة لاحقة",
  "Waiting for more information": "بانتظار مزيد من المعلومات",
  "Modification noted for the team": "تم تسجيل التعديل للفريق",
  "Rejected - no plan change": "مرفوض - بدون تغيير في الخطة",
  "Data as of": "البيانات حتى",
  "No structured evidence was stored with this alert.": "لم تُحفظ أدلة منظمة مع هذا التنبيه.",
  "Project delayed": "مشروع متأخر",
  "Open high risk": "خطر عالي مفتوح",
  "Stale blocker": "عائق قديم",
  "Person overloaded": "شخص محمّل زيادة",
  "Milestone unready": "مرحلة غير جاهزة",
  "Projects affected": "مشاريع متأثرة",
  "Reason": "السبب",
  "Impact": "الأثر",
  "Modify": "تعديل",
  "Request info": "طلب معلومات",
  "Defer": "تأجيل",
  "High": "عالية",
  "Medium": "متوسطة",
  "Low": "منخفضة",
  "recent": "حديث",
  "Risk severity": "خطورة الخطر",
  "Planned end date": "تاريخ النهاية المخطط",
  "Days overdue": "أيام التأخر",
  "Days open": "أيام مفتوحة",
  "Days left": "الأيام المتبقية",
  "Due date": "تاريخ الاستحقاق",
  "Milestone": "المرحلة",
  "Person": "الشخص",
  "Weekly capacity": "السعة الأسبوعية",
  "Cross-project hours": "ساعات عبر المشاريع",
  "Utilization": "الاستخدام",
  "Blocked task": "مهمة معطلة",
  "Blocker": "العائق",
  "Unready tasks": "مهام غير جاهزة",
  "Allocated on this project": "المخصص في هذا المشروع",
  "Leave blank to keep the current title": "اتركه فارغًا للاحتفاظ بالعنوان الحالي",
  "Defaults to your PM note or the recommendation reason": "يستخدم ملاحظتك أو سبب التوصية افتراضيًا",
  "Knowledge Graph": "الرسم المعرفي",
  "Deterministic edges from real foreign keys, plus candidate concepts extracted from notes. PM review decides what becomes verified.": "علاقات مؤكدة من مفاتيح البيانات الفعلية، ومفاهيم مرشحة مستخرجة من الملاحظات. مراجعة المدير هي التي تعتمد ما يصبح موثقًا.",
  "Rebuild graph": "إعادة بناء الرسم",
  "Nodes": "العقد",
  "Edges": "العلاقات",
  "Last rebuilt": "آخر بناء",
  "Never": "أبدًا",
  "Search nodes by label…": "ابحث عن عقدة بالاسم…",
  "Search": "بحث",
  "All node types": "كل أنواع العقد",
  "All relationships": "كل العلاقات",
  "Depth": "العمق",
  "Graph": "الرسم",
  "Click a node to inspect it. Dashed orange edges are candidate (unverified); solid edges are verified.": "اضغط على عقدة لفحصها. العلاقات البرتقالية المتقطعة مرشحة (غير معتمدة)، والعلاقات المتصلة معتمدة.",
  "Selected entity": "العنصر المحدد",
  "Select a node to inspect its relationships and evidence.": "اختر عقدة لفحص علاقاتها وأدلتها.",
  "Ask the graph": "اسأل الرسم",
  "Ask": "اسأل",
  "e.g. What depends on the login task?": "مثال: إيه اللي يعتمد على مهمة تسجيل الدخول؟",
  "Ask a question about connected tasks, risks, events or decisions. Answers are retrieved from PostgreSQL; no model invents a relationship.": "اسأل عن المهام أو المخاطر أو الأحداث أو القرارات المرتبطة. الإجابات مسترجعة من PostgreSQL؛ ولا موديل يخترع علاقة.",
  "Candidate edges": "علاقات مرشحة",
  "No unverified LLM edges are waiting for review.": "لا توجد علاقات مرشحة تنتظر المراجعة.",
  "No graph yet": "لا يوجد رسم بعد",
  "Run a rebuild to derive edges from this project's requirements, tasks, risks and events.": "شغّل إعادة البناء لاستخراج العلاقات من متطلبات المشروع ومهامه ومخاطره وأحداثه.",
  "Entity": "الكيان",
  "Canonical key": "المفتاح المرجعي",
  "Outgoing": "صادرة",
  "Incoming": "واردة",
  "None.": "لا يوجد.",
  "Neighbours": "العقد المجاورة",
  "High confidence — every edge is verified": "ثقة عالية — كل العلاقات معتمدة",
  "Medium — includes unverified candidate edges": "متوسطة — تشمل علاقات مرشحة غير معتمدة",
  "Low — no verified relationship found": "منخفضة — لم يُعثر على علاقة معتمدة",
  "truncated": "مختصر",
  "No relationship matched the question.": "لا توجد علاقة مطابقة للسؤال.",
  "No graph node matched that search.": "لا توجد عقدة مطابقة للبحث.",
  "Rebuild queued. The graph refreshes when the worker finishes.": "تم جدولة إعادة البناء. يتحدث الرسم بعد انتهاء الـ worker.",
  "Loading the knowledge graph…": "جارٍ تحميل الرسم المعرفي…",
  "Project nodes": "عقد المشروع",
  "click any node to inspect its neighborhood": "اضغط على أي عقدة لفحص جوارها",
  "No node of that type in this project.": "لا توجد عقدة من هذا النوع في هذا المشروع.",
  "Project execution": "تنفيذ المشروع",
  "Updates": "التحديثات",
  "Report progress, blockers and completion claims from the field. The live plan changes only after the PM approves a change draft.": "سجّل التقدم أو العوائق أو إدعاءات الإنجاز من أرض الواقع. الخطة الحالية لا تتغير إلا بعد اعتماد مدير المشروع لمسودة تغيير.",
  "Log an update": "سجّل تحديثًا",
  "Saved as an execution event. Nothing in the plan moves until a change draft is approved.": "يُحفظ كحدث تنفيذ. لا يتغير شيء في الخطة حتى تُعتمد مسودة التغيير.",
  "Record only": "تسجيل فقط",
  "Linked task": "المهمة المرتبطة",
  "Loading tasks…": "جارٍ تحميل المهام…",
  "Update type": "نوع التحديث",
  "Progress update": "تحديث تقدم",
  "Completion claim": "إدعاء إنجاز",
  "General note": "ملاحظة عامة",
  "Normal": "عادي",
  "High / critical": "عالٍ / حرج",
  "Progress % (optional)": "نسبة التقدم % (اختياري)",
  "Update text": "نص التحديث",
  "What moved, what is stuck, or why a task is done…": "ما الذي تحرك، أو ما المتعطل، أو لماذا انتهت المهمة…",
  "Logged under your name with the current time.": "يُسجَّل باسمك مع الوقت الحالي.",
  "Submit update": "إرسال التحديث",
  "History": "السجل",
  "Every update on this project, newest first.": "كل تحديثات المشروع، الأحدث أولًا.",
  "Loading updates…": "جارٍ تحميل التحديثات…",
  "No tasks in the plan yet": "لا توجد مهام في الخطة بعد",
  "General / no specific task": "عام / بدون مهمة محددة",
  "New end date": "تاريخ النهاية الجديد",
  "Estimate (hours)": "التقدير (ساعات)",
  "Why this change?": "لماذا هذا التغيير؟",
  "Create change draft": "إنشاء مسودة تغيير",
  "Convert to change": "تحويل إلى تغيير",
  "confidence": "ثقة",
  "Suggested next step": "الخطوة المقترحة",
  "PM feedback": "ملاحظات مدير المشروع",
  "No updates yet": "لا توجد تحديثات بعد",
  "Log the first progress note or blocker above. The PM can turn it into a formal change draft.": "سجّل أول ملاحظة تقدم أو عائق بالأعلى. يمكن لمدير المشروع تحويلها إلى مسودة تغيير رسمية.",
  "Failed to load updates": "فشل تحميل التحديثات",
  "Set a new end date or an estimate before creating the change draft.": "حدد تاريخ نهاية جديدًا أو تقديرًا قبل إنشاء مسودة التغيير.",
  "Change draft created. Review it in Plan review before it affects the live plan.": "تم إنشاء مسودة تغيير. راجعها في مراجعة الخطة قبل أن تؤثر على الخطة الحالية.",
  "Failed to convert update": "فشل تحويل التحديث",
  "Write what happened before submitting.": "اكتب ما حدث قبل الإرسال.",
  "Update submitted. It is now part of the project history.": "تم إرسال التحديث. أصبح جزءًا من سجل المشروع.",
  "Failed to submit update": "فشل إرسال التحديث",
  "Delay": "تأخير",
  "Scope addition": "إضافة نطاق",
  "Progress": "تقدم",
  "Blockers": "العوائق",
  "Completion claims": "إدعاءات الإنجاز",
  "Close": "إغلاق",
};

/* Regex rules for dynamic strings (numbers, dates) the exact map cannot cover. */
const AR_PATTERNS = [
  [/^(\d+) task\(s\) past their end date and not done$/, "$1 مهمة تجاوزت نهايتها ولم تكتمل"],
  [/^(\d+) draft\(s\) waiting for a PM decision$/, "$1 مسودة تنتظر قرار المدير"],
  [/^the plan ends (\S+) after the planned end (\S+)$/, "الخطة تنتهي $1 بعد النهاية المخططة $2"],
  [/^requirements are approved but no tasks are approved yet$/, "المتطلبات معتمدة لكن لا مهام معتمدة بعد"],
  [/^on track$/, "على المسار"],
  [/drafts have been waiting for a decision since (\S+) \((\d+) days\)$/, "مسودات تنتظر قرارًا منذ $1 ($2 يوم)"],
  [/^(\d+) standard areas were never mentioned: /, "$1 مناطق معيارية لم تُذكر: "],
  [/^(\d+) overdue$/, "$1 متأخرة"],
  [/^(\d+)\/(\d+) tasks done/, "مكتملة $1/$2 مهمة"],
  [/(\d+) draft req\(s\)/, "$1 متطلب كمسودة"],
  [/^(\d+) task\(s\)$/, "$1 مهمة"],
  [/\bnext deadline\b/, "الموعد التالي"],
  [/^Setup /, "تهيئة "],
  [/^Planning /, "تخطيط "],
  [/^Active /, "نشط "],
  [/\bon track\b/, "على المسار"],
  [/^window /, "نافذة "],
  [/^(\d+)% utilization/, "استغلال $1%"],
  [/^(\d+) h\/week of ([\d.]+) h capacity$/, "$1 ساعة/أسبوع من سعة $2 ساعة"],
  [/^(\d+) h\/week of ([\d.]+)h$/, "$1 ساعة/أسبوع من $2 س"],
  [/is at (\d+)% utilization \(([0-9.]+)h\/week of ([0-9.]+)h\)\./, "عند استغلال $1% ($2 ساعة/أسبوع من $3 ساعة)."],
  [/^(\S.+) is booked in overlapping windows in (\d+) projects\.$/, "$1 محجوز بنوافذ متداخلة في $2 مشاريع."],
  [/^Analyzed (\d+) requirement\(s\)/, "تم تحليل $1 متطلب"],
  [/^(\d+) area\(s\) matched by keywords only\./, "$1 مناطق بمطابقة كلمات فقط."],
  [/^Confidence (\d+)%/, "الثقة $1%"],
  [/^(\d+) task\(s\) have no assignee$/, "$1 مهمة بلا مسؤول"],
  [/^confidence lowered from (\w+) to (\w+): the plan data is incomplete$/, "تم تخفيض الثقة من $1 إلى $2: بيانات الخطة غير مكتملة"],
  [/^(\d+) of (\d+) tasks have no assignee$/, "$1 من $2 مهمة بلا مسؤول"],
  [/^schedule ends (\d+) calendar day\(s\) after the target end date (\S+)$/, "الجدول ينتهي بعد $1 يوم من التاريخ المستهدف $2"],
  [/^(\d+) task\(s\) start before a dependency ends or reference a missing task$/, "$1 مهمة تبدأ قبل انتهاء اعتماديتها أو تشير لمهمة غير موجودة"],
  [/^(\d+) task\(s\) have no hour estimate$/, "$1 مهمة بلا تقدير ساعات"],
  [/^(\d+) of (\d+) tasks are critical \((\d+)%\): no slack for slips$/, "$1 من $2 مهمة حرجة ($3%): لا مجال للتأخير"],
  [/^(\S+) has ([\d.]+) h against ([\d.]+) h available \((\d+)%\)$/, "$1 لديه $2 ساعة مقابل $3 ساعة متاحة ($4%)"],
  [/^Automatic checks found (\d+) issue\(s\); verdict: ready\.$/, "الفحوصات التلقائية وجدت $1 مشكلة؛ الحكم: جاهزة"],
  [/^Automatic checks found (\d+) issue\(s\); verdict: needs_attention\.$/, "الفحوصات التلقائية وجدت $1 مشكلة؛ الحكم: تحتاج انتباه"],
  [/^Automatic checks found (\d+) issue\(s\); verdict: blocked\.$/, "الفحوصات التلقائية وجدت $1 مشكلة؛ الحكم: متوقفة"],
  [/^Automatic checks found no issues\.$/, "الفحوصات التلقائية لم تجد أي مشاكل."],
  [/^the project has no target end date, so lateness cannot be measured$/, "المشروع بلا تاريخ نهاية مستهدف، لذلك لا يمكن قياس التأخير"],
  [/^Showing (\d+) of (\d+)$/, "عرض $1 من $2"],
  [/^Change #(\d+) ↗$/, "تغيير #$1 ↗"],
  [/^(\d+)d overdue$/, "$1 يوم متأخر"],
  [/^(\d+)d open$/, "$1 يوم مفتوح"],
  [/^(\d+)d left$/, "متبقي $1 يوم"],
  [/^change (draft|approved|rejected)$/, "التغيير $1"],
  [/^plan (draft|approved|rejected|superseded)$/, "الخطة $1"],
  [/^(.+) has an open high risk$/, "$1 لديها خطر عالي مفتوح"],
  [/^(.+) is past its planned end date$/, "$1 تجاوزت تاريخ نهايتها المخطط"],
  [/^(.+) is overallocated across projects$/, "$1 محمّل زيادة عبر المشاريع"],
  [/^(.+) has an open blocker for (\d+) days$/, "$1 لديها عائق مفتوح منذ $2 يوم"],
  [/^(.+) is near with unready tasks$/, "$1 قريبة مع مهام غير جاهزة"],
  [/^Candidate edge approved\.$/, "تم اعتماد العلاقة المرشحة."],
  [/^Candidate edge rejected\.$/, "تم رفض العلاقة المرشحة."],
];

function t(s) { return state.lang === "ar" ? (AR[s] || s) : s; }
const tr = t; // alias for contexts where a task param shadows `t`

function translateDom(root) {
  if (state.lang !== "ar" || !root) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
    acceptNode: n => n.nodeValue.trim() ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT,
  });
  const nodes = [];
  while (walker.nextNode()) nodes.push(walker.currentNode);
  for (const n of nodes) {
    const raw = n.nodeValue, s = raw.trim();
    if (AR[s] != null) { n.nodeValue = raw.replace(s, AR[s]); continue; }
    let out = s;
    for (const [re, to] of AR_PATTERNS) {
      if (re.test(out)) out = out.replace(re, to);
    }
    if (out !== s) n.nodeValue = raw.replace(s, out);
  }
  for (const el of root.querySelectorAll("[placeholder],[title],[data-text]")) {
    for (const a of ["placeholder", "title", "data-text"]) {
      const v = el.getAttribute(a);
      if (v && AR[v] != null) el.setAttribute(a, AR[v]);
    }
  }
}

/* ---------- M8 charts (pure SVG/CSS, no libraries) ---------- */
function pfDonut(parts) {
  const total = parts.reduce((n, p) => n + p.value, 0);
  const R = 42, C = 2 * Math.PI * R;
  let acc = 0;
  const segs = total ? parts.map(p => {
    const frac = p.value / total;
    const seg = `<circle r="${R}" cx="60" cy="60" fill="none" stroke="${p.color}" stroke-width="14" stroke-dasharray="${(frac * C).toFixed(2)} ${(C - frac * C).toFixed(2)}" stroke-dashoffset="${(-acc * C).toFixed(2)}" transform="rotate(-90 60 60)"/>`;
    acc += frac; return seg;
  }).join("") : `<circle r="${R}" cx="60" cy="60" fill="none" stroke="var(--line)" stroke-width="14"/>`;
  return `<svg viewBox="0 0 120 120" class="pf-donut" role="img">${segs}<text x="60" y="68" text-anchor="middle">${total || 0}</text></svg>`;
}

function pfLegend(parts) {
  return `<div class="pf-legend">${parts.map(p => `<span><i style="background:${p.color}"></i>${esc(p.label)}<b>${p.value}</b></span>`).join("")}</div>`;
}

function pfBars(rows) { // [{name, value, max, color, suffix}]
  const max = Math.max(...rows.map(r => r.max != null ? r.max : r.value), 1);
  return `<div class="pf-bars">${rows.map(r => `<div class="pf-bar-row"><span class="name" title="${esc(r.name)}">${esc(r.name)}</span><div class="pf-bar-track"><span style="width:${Math.round(100 * Math.min(r.value, max) / max)}%;${r.color ? "background:" + r.color : ""}"></span></div><small>${esc(r.suffix != null ? r.suffix : String(r.value))}</small></div>`).join("")}</div>`;
}
function errorMessage(data, status) {
  const d = data && data.detail;
  if (d && d.code === "use_rebuild") return "This project has already started. Use Rebuild.";
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map(e => ((e.loc || []).filter(x => x !== "body").join(".") + ": " + e.msg)).join("; ");
  if (d && d.message) return [d.message].concat((d.errors || []).map(e => "Line " + e.line + ": " + e.message)).join("\n");
  return "Request failed (" + status + ")";
}

async function api(path, options = {}) {
  const res = await apiFetch(path, options);   // from auth.js (handles 401)
  if (res.status === 204) return null;
  let data = null;
  try { data = await res.json(); } catch (_) { /* no body */ }
  if (!res.ok) {
    const error = new Error(errorMessage(data, res.status));
    error.code = data && data.detail && data.detail.code;
    throw error;
  }
  return data;
}
const post = (path, body) => api(path, { method: "POST", body: JSON.stringify(body) });
const patch = (path, body) => api(path, { method: "PATCH", body: JSON.stringify(body) });

function uploadSource(projectId, { kind, title, text, file }) {
  const fd = new FormData();
  fd.append("kind", kind);
  if (title) fd.append("title", title);
  if (text) fd.append("text", text);
  if (file) fd.append("file", file);
  return api(`/projects/${projectId}/sources`, { method: "POST", body: fd });
}

/* ---------- data loading ---------- */
async function reloadProjects() { state.projects = await api("/projects"); }
async function reloadProject(context = projectContext) {
  const { id } = context;
  const [project, team] = await Promise.all([api(`/projects/${id}`), api(`/projects/${id}/team`)]);
  if (isCurrentProject(context)) Object.assign(state, { project, team });
}
function resetProject(context = null) {
  if (projectContext) { Object.values(projectContext.polls).forEach(poll => clearTimeout(poll.timer)); clearInterval(projectContext.orchestratorTimer); }
  projectContext = context;
  tabRequest++;
  Object.assign(state, projectState(), { page: "portfolio", navOpen: false });
}

async function openProject(id, tab = "overview") {
  if (projectContext?.id === id && state.project) {
    state.navOpen = false;
    await loadProjectTab(tab, projectContext);
    return;
  }
  const context = { id, polls: {}, reviewRequest: 0 };
  resetProject(context);
  render();
  try {
    await reloadProject(context);
    if (!isCurrentProject(context)) return;
    state.page = "project";
    await loadProjectTab(tab, context);
    if (isPM()) { refreshOrchestrator(context); context.orchestratorTimer = setInterval(() => refreshOrchestrator(context), 3000); }
  } catch (e) {
    if (!isCurrentProject(context) || e.message === "unauthorized") return;
    resetProject();
    state.notice = { type: "error", text: e.message };
    render();
  }
}

/* ---------- views ---------- */
function sidebar() {
  const items = state.projects.map(p => `<button data-action="open-project" data-id="${p.id}" class="${state.page === "project" && state.project && state.project.id === p.id ? "active" : ""}"><span class="nav-icon">◉</span><span style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(p.name)}</span></button>`).join("");
  return `<aside class="sidebar${state.navOpen ? " open" : ""}"><div class="brand"><div class="brand-mark">N</div><div><strong>NEXUS</strong><small>Project intelligence</small></div></div><div class="nav-label">Workspace</div><nav class="nav"><button data-action="go-portfolio" class="${state.page === "portfolio" ? "active" : ""}"><span class="nav-icon">▦</span>Portfolio</button><div class="nav-label" style="margin:17px 0 3px">Projects</div>${items}${isPM() ? '<button data-action="modal" data-modal="create-project"><span class="nav-icon">＋</span>New project</button>' : ""}</nav><div class="sidebar-spacer"></div><div class="sidebar-note"><b>Human approval stays in control</b><br>Agents prepare drafts. The PM approves.</div></aside>`;
}

function topbar() {
  const crumb = state.page === "project" && state.project ? state.project.name || "Project" : "Portfolio";
  const items = (state.notifications || []).map(n => `<div class="project-row" data-action="read-notification" data-id="${n.id}" data-link-tab="${esc(n.link_tab || "")}" data-project-id="${n.project_id || ""}" style="cursor:pointer;padding:8px 10px;opacity:${n.is_read ? "0.65" : "1"}"><div style="flex:1;min-width:0"><div style="font-size:13px;font-weight:600;display:flex;justify-content:space-between;gap:6px"><span>${esc(n.title)}</span>${n.is_read ? "" : '<span class="badge blue">New</span>'}</div><div class="subtle" style="font-size:12px;margin-top:2px">${esc(n.body)}</div></div></div>`).join("");
  const dropdown = state.notificationsOpen ? `<div class="card" style="position:absolute;right:0;top:calc(100% + 8px);width:340px;max-height:380px;overflow-y:auto;z-index:200;box-shadow:0 12px 30px rgba(0,0,0,.18)"><div class="card-body" style="padding:10px"><div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px"><strong style="font-size:13px">Notifications</strong><span class="subtle" style="font-size:12px">${state.unreadNotificationsCount || 0} unread</span></div>${items ? `<div class="project-list">${items}</div>` : '<p class="subtle" style="margin:8px 0">No notifications yet.</p>'}</div></div>` : "";
  return `<header class="topbar"><div style="display:flex;gap:12px;align-items:center"><button class="btn btn-secondary btn-small mobile-menu" data-action="toggle-nav">☰</button><div class="crumb">NEXUS / <b>${esc(crumb)}</b></div></div><div class="top-actions" style="position:relative"><button class="btn btn-secondary btn-small" data-action="toggle-lang" title="Switch language">${state.lang === "ar" ? "EN" : "ع"}</button><button class="btn btn-secondary btn-small" data-action="toggle-theme" title="Toggle dark mode">${state.theme === "dark" ? "☀️" : "🌙"}</button><button class="btn btn-secondary btn-small" data-action="toggle-notifications" title="Notifications">🔔 <span class="badge">${state.unreadNotificationsCount || 0}</span></button>${dropdown}<span class="badge">${esc(state.me.role)}</span><span class="subtle">${esc(state.me.name)}</span><button class="btn btn-secondary btn-small" data-action="logout">${t("Sign out")}</button></div></header>`;
}

function noticeHtml(n) { return `<div class="callout ${n.type === "ok" ? "" : "warning"}" style="white-space:pre-wrap">${esc(n.text)}</div>`; }

/* ---------- M7 PM command center ---------- */
const PF_STORE = "nexus-pf-chat";
function pfStoredChat() {
  try {
    const raw = sessionStorage.getItem(PF_STORE);
    if (!raw) return null;
    const data = JSON.parse(raw);
    return data && Array.isArray(data.chat) ? data : null;
  } catch { return null; }
}
function pfPersist() {
  if (!state.pf) return;
  try {
    sessionStorage.setItem(PF_STORE, JSON.stringify({ chat: state.pf.chat.slice(-40), pendingNote: state.pf.pendingNote || null }));
  } catch { /* storage blocked: the conversation still works in memory */ }
}
function pfState() {
  if (!state.pf) {
    const saved = pfStoredChat();
    state.pf = { tab: "projects", overview: null, resources: null, risks: null, recommendations: null, recommendationsGeneratedAt: null, decisionHistory: null, chat: saved ? saved.chat : [], pendingNote: saved ? saved.pendingNote : null, busy: false, decisionSeverity: "all", decisionProject: "all" };
  }
  return state.pf;
}

/* Starters read the live snapshot so the first question is about this portfolio, not a sample. */
function pfStarters() {
  const pf = pfState();
  const summary = pf.overview?.summary || {};
  const projects = pf.overview?.projects || [];
  const red = Number(summary.red || 0);
  const overdue = projects.reduce((total, p) => total + Number(p.overdue_tasks || 0), 0);
  const ar = state.lang === "ar";
  const list = [];
  if (red > 0) list.push(ar ? `${red} ${red === 1 ? "مشروع حرج" : "مشاريع حرجة"} — قارن الخيارات المتاحة` : `${red} critical project${red === 1 ? "" : "s"} — compare the options`);
  if (overdue > 0) list.push(ar ? `${overdue} مهمة متأخرة — إيه أول خطوة؟` : `${overdue} overdue task${overdue === 1 ? "" : "s"} — what is the first step?`);
  list.push(ar ? "إيه اللي محتاج انتباهي أكتر النهاردة؟" : "What needs my attention most today?");
  if (list.length < 3) list.push(ar ? "مين محمّل زيادة دلوقتي، وليه؟" : "Who is overloaded right now, and why?");
  return list.slice(0, 4);
}

function pfOptionNote(opt) {
  const lines = [
    `Assistant advice: ${opt.title}`,
    opt.detail ? `Why: ${opt.detail}` : "",
    opt.tradeoff ? `Trade-off: ${opt.tradeoff}` : "",
    (opt.assumptions || []).length ? `Assumes: ${opt.assumptions.join("; ")}` : "",
    opt.changes_if ? `Changes my mind if: ${opt.changes_if}` : "",
    `Source: NEXUS assistant, ${new Date().toISOString().slice(0, 10)}`,
  ];
  return lines.filter(Boolean).join("\n").slice(0, 1500);
}
function pfMessageMarkdown(m) {
  const lines = [m.content];
  (m.options || []).forEach((o, i) => {
    lines.push("", `**${i + 1}. ${o.title}**${o.recommended ? " (recommended)" : ""}`, o.detail);
    if (o.tradeoff) lines.push(`- Trade-off: ${o.tradeoff}`);
    if ((o.assumptions || []).length) lines.push(`- Assumes: ${o.assumptions.join("; ")}`);
    if (o.changes_if) lines.push(`- Changes my mind if: ${o.changes_if}`);
    if ((o.evidence || []).length) lines.push(`- Evidence: ${o.evidence.map(e => e.project_id != null ? `${e.label} (project ${e.project_id} · ${e.tab})` : e.label).join("; ")}`);
  });
  return lines.join("\n");
}
function pfTranscript() {
  const pf = pfState();
  const lines = ["# NEXUS assistant transcript", "", `Exported ${new Date().toISOString()}`, ""];
  pf.chat.forEach(m => lines.push(m.role === "user" ? "## PM" : "## NEXUS Assistant", "", pfMessageMarkdown(m), ""));
  return lines.join("\n");
}

async function loadPf() {
  const pf = pfState();
  if (state.page !== "portfolio") return;
  try {
    if (pf.tab === "resources" && !pf.resources) pf.resources = await api("/portfolio/resources");
    else if (pf.tab === "risks" && !pf.risks) pf.risks = await api("/portfolio/risks");
    else if (pf.tab === "decisions") {
      if (!pf.recommendations) {
        const response = await api("/supervisor/recommendations");
        if (!response || !Array.isArray(response.recommendations)) throw new Error("Supervisor recommendations response was invalid.");
        pf.recommendations = response.recommendations;
        pf.recommendationsGeneratedAt = response.generated_at || null;
      }
      if (!pf.decisionHistory) {
        const history = await api("/supervisor/decisions?limit=25");
        if (!history || !Array.isArray(history.decisions)) throw new Error("Supervisor decision history response was invalid.");
        pf.decisionHistory = history;
      }
    }
    else if (!pf.overview) pf.overview = await api("/portfolio/overview");
  } catch (e) { if (e.message !== "unauthorized") { state.notice = { type: "error", text: e.message }; } }
  if (state.page === "portfolio") render();
}

function pfHealthPill(h) {
  const map = { green: ["ok", "On track"], yellow: ["warn", "At risk"], red: ["bad", "Critical"] };
  const [cls, label] = map[h] || ["", h];
  return `<span class="pf-pill ${cls}"><i></i>${esc(label)}</span>`;
}
function pfChip(value, label, cls) { return `<div class="pf-chip ${cls || ""}"><b>${esc(value)}</b><small>${esc(label)}</small></div>`; }
function pfLoading(label) { return `<div class="empty"><div class="empty-icon">…</div><h3>${esc(label)}</h3></div>`; }
function pfMonogram(name, cls) { return `<div class="pf-avatar ${cls || ""}">${esc((name || "?").trim()[0].toUpperCase())}</div>`; }
const PF_RISK_ICON = { schedule: "⏰", pipeline: "⏸", scope: "🔎", resource: "👥" };

function pfTabs() {
  const pf = pfState();
  const tabs = [["projects", t("Projects")], ["resources", t("Resources")], ["risks", t("Risks")]];
  if (isPM()) tabs.push(["decisions", t("Decision center")], ["assistant", t("✦ Assistant")]);
  return tabs.map(t2 => `<button class="${pf.tab === t2[0] ? "active" : ""}" data-action="pf-tab" data-tab="${t2[0]}">${esc(t2[1])}</button>`).join("");
}

function pfProjects() {
  const pf = pfState();
  if (!pf.overview) return pfLoading("Loading the portfolio…");
  const s = pf.overview.summary;
  const cards = pf.overview.projects.map(c => `<div class="pf-card"><div style="display:flex;gap:12px;align-items:flex-start;flex:1">${pfMonogram(c.name)}<div style="flex:1;min-width:0"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="project-title">${esc(c.name)}</span>${pfHealthPill(c.health)}</div><div class="project-sub">${esc(STATUS[c.status] || c.status)} · next deadline <b>${c.next_deadline ? fmtDate(c.next_deadline) : "not set"}</b>${c.overdue_tasks ? ` · <span style="color:var(--red);font-weight:600">${c.overdue_tasks} overdue</span>` : ""}</div><div class="pf-meter"><div class="pf-meter-track"><span style="width:${c.progress_pct}%"></span></div><small>${c.progress_pct}%</small></div><div class="row-meta"><span class="subtle"><b>Alerts:</b> ${esc(c.health_reasons.join(" · "))} · ${c.tasks.done}/${c.tasks.approved} tasks done · ${c.requirements.draft} draft req(s)</span></div></div></div><button class="btn btn-secondary btn-small" data-action="open-project" data-id="${c.project_id}">Open →</button></div>`).join("");
  const empty = `<div class="empty"><div class="empty-icon">◈</div><h3>${isPM() ? t("No projects yet") : t("No projects assigned to you")}</h3><p>${isPM() ? t("Create the first project with a brief and an optional kickoff transcript.") : t("A Project Manager must link you as a Team Leader on a project.")}</p>${isPM() ? `<button class="btn btn-primary" data-action="modal" data-modal="create-project">${t("Create first project")}</button>` : ""}</div>`;
  const charts = pf.overview.projects.length ? `<div class="pf-grid2"><div class="pf-chart-card"><h3>${t("Portfolio health")}</h3><div class="pf-donut-wrap">${pfDonut([{ value: s.green, color: "var(--green)" }, { value: s.yellow, color: "var(--orange)" }, { value: s.red, color: "var(--red)" }])}${pfLegend([{ label: t("On track"), value: s.green, color: "var(--green)" }, { label: t("Needs attention"), value: s.yellow, color: "var(--orange)" }, { label: t("Critical"), value: s.red, color: "var(--red)" }])}</div></div><div class="pf-chart-card"><h3>${t("Progress by project")}</h3>${pfBars(pf.overview.projects.map(c => ({ name: c.name, value: c.progress_pct, max: 100, color: c.health === "red" ? "var(--red)" : c.health === "yellow" ? "var(--orange)" : "var(--accent)", suffix: c.progress_pct + "%" })))}</div></div>` : "";
  return `<div class="pf-chips">${pfChip(s.total, t("Total projects"), "")}${pfChip(s.green, t("On track"), "ok")}${pfChip(s.yellow, t("Needs attention"), "warn")}${pfChip(s.red, t("Critical"), "bad")}</div>${charts}<section class="card"><div class="card-body">${pf.overview.projects.length ? `<div class="project-list">${cards}</div>` : empty}</div></section>`;
}

function pfResources() {
  const pf = pfState();
  if (!pf.resources) return pfLoading("Loading resources…");
  const s = pf.resources.summary;
  const rows = pf.resources.members.map(r => `<div class="pf-card"><div style="display:flex;gap:12px;align-items:flex-start;flex:1">${pfMonogram(r.name)}<div style="flex:1;min-width:0"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="project-title">${esc(r.name)}</span>${r.overallocated ? '<span class="pf-pill bad"><i></i>Over-allocated</span>' : `<span class="pf-pill ok"><i></i>Healthy</span>`}</div><div class="project-sub">${esc(r.role || "No role title")} · ${esc(r.project_name)} · ${r.assigned_tasks} task(s)</div><div class="pf-meter"><div class="pf-meter-track ${r.overallocated ? "bad" : ""}"><span style="width:${Math.min(r.utilization_pct, 100)}%;${r.overallocated ? "background:var(--red)" : r.utilization_pct > 85 ? "background:var(--orange)" : ""}"></span></div><small>${r.utilization_pct}% · ${r.hours_per_week}h/wk of ${r.capacity_hours_per_week}h</small></div><div class="row-meta"><span class="subtle">window ${r.window_start ? fmtDate(r.window_start) : "—"} → ${r.window_end ? fmtDate(r.window_end) : "—"}</span></div></div></div><button class="btn btn-secondary btn-small" data-action="open-project" data-id="${r.project_id}">Open →</button></div>`).join("");
  const conflicts = pf.resources.conflicts.length ? `<div class="pf-alert">${pf.resources.conflicts.map(c => `<div style="display:flex;gap:10px;align-items:flex-start"><span style="font-size:16px">⚠️</span><div><b>${esc(c.person)}</b> is double-booked: ${c.projects.map(esc).join(" + ")} — overlapping windows.<div class="row-meta"><span class="subtle">Rebalance the assignment or shift one project's window.</span></div></div></div>`).join("<hr style='border:none;border-top:1px solid var(--orange-tint);margin:8px 0'>")}</div>` : "";
  const chart = s.members ? `<div class="pf-grid2"><div class="pf-chart-card"><h3>${t("Utilization by person")}</h3>${pfBars([...pf.resources.members].sort((a, b) => b.utilization_pct - a.utilization_pct).map(r => ({ name: r.name, value: r.utilization_pct, max: Math.max(100, ...pf.resources.members.map(m => m.utilization_pct)), color: r.overallocated ? "var(--red)" : r.utilization_pct > 85 ? "var(--orange)" : "var(--accent)", suffix: r.utilization_pct + "%" })))}</div><div class="pf-chart-card"><h3>${t("Capacity / week")}</h3>${pfBars(pf.resources.members.slice(0, 8).map(r => ({ name: r.name, value: r.capacity_hours_per_week, max: Math.max(...pf.resources.members.map(m => m.capacity_hours_per_week)), color: "var(--blue)", suffix: r.capacity_hours_per_week + "h" })))}</div></div>` : "";
  return `<div class="pf-chips">${pfChip(s.members, t("People on projects"), "")}${pfChip(s.overallocated, t("Over-allocated"), s.overallocated ? "bad" : "ok")}${pfChip(s.utilization_pct + "%", t("Overall utilization"), "")}${pfChip(s.total_capacity_hours_per_week + "h", t("Capacity / week"), "")}</div>${chart}${conflicts}<section class="card"><div class="card-body">${s.members ? `<div class="project-list">${rows}</div>` : `<div class="empty"><div class="empty-icon">☺</div><h3>${t("No team members yet")}</h3><p>${t("Import a team inside a project to see capacity here.")}</p></div>`}</div></section>`;
}

function pfRisks() {
  const pf = pfState();
  if (!pf.risks) return pfLoading("Loading the risk register…");
  const s = pf.risks.summary;
  const groups = [["critical", "Critical", "high", "var(--red)"], ["high", "High severity", "high", "var(--orange)"], ["medium", "Medium severity", "medium", "var(--blue)"], ["low", "Low severity", "low", "var(--green)"]];
  const sections = groups.map(([sev, label, cls]) => {
    const rows = pf.risks.risks.filter(r => r.severity === sev);
    if (!rows.length) return "";
    return `<h2 style="margin:6px 0 10px">${esc(label)} <span class="pf-count ${cls}">${rows.length}</span></h2><div class="project-list">${rows.map(r => `<div class="pf-card risk-${cls}"><div style="display:flex;gap:12px;align-items:flex-start;flex:1"><div style="font-size:18px;line-height:1.4">${PF_RISK_ICON[r.type] || "⚠️"}</div><div style="flex:1;min-width:0"><div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="project-title">${esc(r.project_name)}</span><span class="badge ${cls === "high" ? "red" : cls === "medium" ? "blue" : "green"}">${esc(r.type)}</span></div><div class="project-sub">${esc(r.message)}</div><div class="row-meta"><span class="subtle">→ ${esc(r.suggestion)}</span></div></div></div>${r.project_id ? `<button class="btn btn-secondary btn-small" data-action="open-project" data-id="${r.project_id}">Open →</button>` : ""}</div>`).join("")}</div>`;
  }).join("");
  const severityStats = groups.map(([severity, label, , color]) => ({ label: t(label), value: s[severity] || 0, color }));
  const chart = pf.risks.risks.length ? `<div class="pf-grid2"><div class="pf-chart-card"><h3>${t("Risks by type")}</h3>${pfBars(["plan", "schedule", "pipeline", "scope", "resource"].map(type => {
    const value = pf.risks.risks.filter(r => r.type === type).length;
    return { name: t(type), value, color: type === "schedule" ? "var(--red)" : type === "resource" ? "var(--orange)" : "var(--blue)", suffix: String(value) };
  }).filter(bar => bar.value > 0))}</div><div class="pf-chart-card"><h3>${t("Open risks")}</h3><div class="pf-donut-wrap">${pfDonut(severityStats)}${pfLegend(severityStats)}</div></div></div>` : "";
  return `<div class="pf-chips">${pfChip(s.total, t("Open risks"), s.total ? "warn" : "ok")}${s.critical ? pfChip(s.critical, t("Critical"), "bad") : ""}${pfChip(s.high, t("High severity"), s.high ? "bad" : "ok")}${pfChip(s.medium, t("Medium severity"), "")}</div>${chart}${sections || `<div class="empty"><div class="empty-icon">🎉</div><h3>${t("No risks detected")}</h3><p>${t("Everything is on track — keep it that way.")}</p></div>`}`;
}

function pfRich(text) {
  return esc(text)
    .replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>")
    .replace(/(^|\n)[-*] /g, "$1• ");
}

function pfAssistant() {
  if (!isPM()) return `<div class="callout warning">${t("The AI assistant is available to the Project Manager.")}</div>`;
  const pf = pfState();
  const options = (m, i) => (m.options && m.options.length) ? `<div class="pf-options">${m.options.map((o, j) => {
    const evidence = (o.evidence || []).length ? `<div class="pf-evidence-row">${o.evidence.map(e => e.project_id != null ? `<button class="pf-evidence" data-action="pf-evidence" data-project="${e.project_id}" data-tab="${esc(e.tab)}">🔎 ${esc(e.label)}</button>` : `<span class="pf-evidence">${esc(e.label)}</span>`).join("")}</div>` : "";
    const assumptions = (o.assumptions || []).length ? `<div class="pf-option-assume"><b>${t("Assumes")}:</b> ${o.assumptions.map(esc).join(" · ")}</div>` : "";
    const changes = o.changes_if ? `<div class="pf-option-flip"><b>${t("Changes my mind if")}:</b> ${esc(o.changes_if)}</div>` : "";
    return `<div class="pf-option${o.recommended ? " recommended" : ""}"><div class="pf-option-head"><span class="pf-option-index">${j + 1}</span><b>${esc(o.title)}</b>${o.recommended ? `<span class="pf-option-badge">${t("Recommended")}</span>` : ""}</div><p dir="auto">${esc(o.detail)}</p>${assumptions}${o.tradeoff ? `<small dir="auto"><b>${t("Trade-off")}:</b> ${esc(o.tradeoff)}</small>` : ""}${changes}${evidence}<div class="pf-option-actions"><button class="btn btn-secondary btn-small" data-action="pf-option" data-msg="${i}" data-i="${j}">${t("Discuss this option")} →</button><button class="btn btn-primary btn-small" data-action="pf-record" data-msg="${i}" data-i="${j}">📌 ${t("Record a decision")}</button></div></div>`;
  }).join("")}</div>` : "";
  const bubbles = pf.chat.map((m, i) => `<div class="pf-msg ${m.role}">${m.role === "assistant" ? `<div class="pf-avatar bot">✦</div>` : ""}<div style="max-width:78%;display:flex;flex-direction:column;gap:6px;align-items:${m.role === "user" ? "flex-end" : "flex-start"}"><div class="pf-bubble" dir="auto">${m.role === "assistant" ? pfRich(m.content) : esc(m.content)}</div>${options(m, i)}${m.failed ? `<button class="btn btn-secondary btn-small" data-action="pf-retry" data-msg="${i}">↻ ${t("Try again")}</button>` : ""}${m.suggestions && m.suggestions.length ? `<div class="pf-suggest">${m.suggestions.map((sp, j) => `<button class="btn btn-secondary btn-small" data-action="pf-suggest" data-msg="${i}" data-i="${j}">→ ${esc(sp.title)}</button>`).join("")}</div>` : ""}${m.role === "assistant" && !m.failed ? `<div class="pf-msg-tools"><button class="btn btn-quiet btn-small" data-action="pf-copy" data-msg="${i}">⧉ ${t("Copy")}</button></div>` : ""}</div></div>`).join("");
  const starters = pfStarters();
  const hello = pf.chat.length ? "" : `<div class="pf-msg assistant"><div class="pf-avatar bot">✦</div><div style="max-width:78%;display:flex;flex-direction:column;gap:8px;align-items:flex-start"><div class="pf-bubble">${t("I read your live portfolio — projects, people, resources and risks. Describe the problem, or ask me to compare options:")}</div><div class="pf-suggest">${starters.map(q => `<button class="btn btn-secondary btn-small" data-action="pf-starter" data-text="${esc(q)}">${esc(q)}</button>`).join("")}</div></div></div>`;
  const typing = pf.busy ? `<div class="pf-msg assistant"><div class="pf-avatar bot">✦</div><div class="pf-bubble pf-typing"><span></span><span></span><span></span></div></div>` : "";
  const tools = `<div class="pf-panel-tools"><button class="btn btn-quiet btn-small" data-action="pf-export">⭳ ${t("Export")}</button><button class="btn btn-quiet btn-small" data-action="pf-new">＋ ${t("New chat")}</button></div>`;
  return `<div class="pf-panel"><div class="pf-panel-head">${pfMonogram("NEXUS Assistant", "bot")}<div><b>${t("NEXUS Assistant")}</b><small>${t("Advisory only · answers from the live snapshot · you record every decision")}</small></div>${tools}</div><div class="pf-chat-scroll">${hello}${bubbles}${typing}</div><div class="pf-input-row"><input id="pf-input" placeholder="${t("Describe a problem, or ask for options…")}" ${pf.busy ? "disabled" : ""} onkeydown="if(event.key==='Enter'){event.preventDefault();this.closest('.content').querySelector('[data-action=pf-send]').click();}"><button class="btn btn-primary" data-action="pf-send" ${pf.busy ? "disabled" : ""}>${t("Send")}</button></div></div>`;
}

async function pfSend(text) {
  const pf = pfState();
  if (!text || pf.busy) return;
  pf.chat.push({ role: "user", content: text });
  pf.busy = true; render();
  try {
    const history = pf.chat.filter(m => !m.failed).map(m => ({ role: m.role, content: m.content })).slice(-12);
    const res = await post("/portfolio/chat", { messages: history });
    pf.chat.push({ role: "assistant", content: res.reply, options: res.options || [], suggestions: res.suggestions || [] });
  } catch (e) {
    if (e.message === "unauthorized") throw e;
    const offline = /failed to fetch|networkerror|load failed/i.test(e.message);
    pf.chat.push({ role: "assistant", failed: true, options: [], suggestions: [],
      content: offline
        ? t("I could not reach the server. Check that the API is running, then try again.")
        : t("I could not answer just now: ") + e.message });
  }
  pf.busy = false; pfPersist(); render();
  const el = document.getElementById("pf-input"); if (el) el.focus();
  pfScrollChat();
}

const PF_DECISION_RULES = {
  project_delayed: {
    label: "Project delayed",
    icon: "⏰",
    evidence: ["end_date", "days_overdue"],
  },
  open_high_risk: {
    label: "Open high risk",
    icon: "⚠️",
    evidence: ["risk_title", "risk_severity", "risk_likelihood", "risk_mitigation"],
  },
  stale_blocker: {
    label: "Stale blocker",
    icon: "⏸",
    evidence: ["task_title", "blocker_summary", "age_days", "task_id"],
  },
  person_overloaded: {
    label: "Person overloaded",
    icon: "👥",
    evidence: ["member_name", "hours_per_week", "capacity_hours_per_week", "total_hours_per_week", "utilization_pct", "projects"],
  },
  milestone_unready: {
    label: "Milestone unready",
    icon: "◎",
    evidence: ["milestone_title", "due_date", "days_left", "unready_tasks"],
  },
};
const PF_DECISION_ORDER = { high: 0, medium: 1, low: 2 };
const PF_EVIDENCE_LABELS = {
  end_date: "Planned end date",
  days_overdue: "Days overdue",
  risk_title: "Risk",
  risk_severity: "Risk severity",
  risk_likelihood: "Likelihood",
  risk_mitigation: "Mitigation",
  task_title: "Blocked task",
  blocker_summary: "Blocker",
  age_days: "Days open",
  task_id: "Task ID",
  member_name: "Person",
  hours_per_week: "Allocated on this project",
  capacity_hours_per_week: "Weekly capacity",
  total_hours_per_week: "Cross-project hours",
  utilization_pct: "Utilization",
  projects: "Projects",
  milestone_title: "Milestone",
  due_date: "Due date",
  days_left: "Days left",
  unready_tasks: "Unready tasks",
};
const PF_EVIDENCE_SKIP = new Set(["rule", "project_id", "project_name", "severity", "subject",
  "suggested_action", "message", "evidence", "reason", "impact"]);
const PF_DISPOSITIONS = [
  { key: "approve", label: "Approve", tone: "primary", hint: "Accept the recommendation and record it as the PM decision." },
  { key: "reject", label: "Reject", tone: "danger", hint: "Record that this recommendation should not be actioned." },
  { key: "modify", label: "Modify", tone: "accent", hint: "Accept the direction, but note the changes the team must make." },
  { key: "request_info", label: "Request info", tone: "neutral", hint: "Ask the owner for the missing facts before deciding." },
  { key: "defer", label: "Defer", tone: "quiet", hint: "Acknowledge it now and revisit it later." },
];
const PF_DECISION_SOURCES = {
  project_delayed: { tab: "schedule", label: "Open schedule" },
  open_high_risk: { tab: "planreview", label: "Open plan review" },
  stale_blocker: { tab: "updates", label: "Open updates" },
  person_overloaded: { tab: "team", label: "Open team" },
  milestone_unready: { tab: "schedule", label: "Open schedule" },
};
const PF_OUTCOME_TONE = {
  published: "ok", change_accepted: "ok", change_in_review: "warn", plan_review_pending: "warn",
  change_rejected: "bad", plan_archived: "bad", rejected: "bad", deferred: "quiet",
  info_requested: "neutral", modify_noted: "accent", recorded: "neutral",
};

function pfDecisionAging(r) {
  const e = r.evidence || {};
  if (e.days_overdue != null) return { tone: "bad", label: `${e.days_overdue}d overdue` };
  if (e.age_days != null) return { tone: "warn", label: `${e.age_days}d open` };
  if (e.days_left != null) return { tone: "warn", label: `${e.days_left}d left` };
  return null;
}
function pfDecisionSource(r) {
  return PF_DECISION_SOURCES[r.rule] || { tab: "overview", label: "Open project" };
}
function pfDecisionSeverity(r) {
  const raw = String((r && (r.severity || (r.evidence && r.evidence.severity))) || "medium").toLowerCase();
  return ["high", "medium", "low"].includes(raw) ? raw : "medium";
}
function pfDecisionProject(r) {
  return r.project_name || (r.evidence && r.evidence.project_name) || `Project #${r.project_id}`;
}
function pfDecisionRule(r) {
  const known = PF_DECISION_RULES[r.rule];
  if (known) return known;
  return { label: String(r.rule || "Recommendation").replaceAll("_", " "), icon: "•", evidence: [] };
}
function pfDecisionValue(key, value) {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) {
    if (!value.length) return "—";
    return value.map(item => {
      if (item && typeof item === "object") {
        const label = item.title || item.name || (item.id ? `#${item.id}` : "");
        return item.status ? `${label} (${item.status})` : label;
      }
      return String(item);
    }).join(" · ");
  }
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (key.endsWith("_pct")) return `${value}%`;
  if (key.endsWith("_hours_per_week")) return `${value} h/week`;
  if (key === "days_left" || key.endsWith("_days")) return `${value} day${Number(value) === 1 ? "" : "s"}`;
  return String(value);
}
function pfDecisionEvidence(r) {
  const source = r.evidence && typeof r.evidence === "object" ? r.evidence : r;
  const preferred = pfDecisionRule(r).evidence || [];
  const keys = preferred.length ? preferred : Object.keys(source).filter(k => !PF_EVIDENCE_SKIP.has(k));
  const rows = keys
    .filter(k => source[k] !== undefined && source[k] !== null && source[k] !== "")
    .map(k => [k, PF_EVIDENCE_LABELS[k] || k.replaceAll("_", " ")]);
  if (!rows.length) return `<p class="subtle">No structured evidence was stored with this alert.</p>`;
  return `<div class="dc-evidence-grid">${rows.map(([key, label]) => `<div class="dc-evidence"><span>${esc(label)}</span><b>${esc(pfDecisionValue(key, source[key]))}</b></div>`).join("")}</div>`;
}
function pfDecisionCard(r, index) {
  const severity = pfDecisionSeverity(r);
  const rule = pfDecisionRule(r);
  const project = pfDecisionProject(r);
  const subject = r.subject || (r.evidence && r.evidence.subject) || rule.label;
  const next = r.suggested_action || (r.evidence && r.evidence.suggested_action) || "";
  const raw = r.evidence && typeof r.evidence === "object" ? r.evidence : r;
  const changeTask = raw.task_id || "";
  const aging = pfDecisionAging(r);
  const source = pfDecisionSource(r);
  const pendingState = pfState().pendingNote;
  const pendingIds = pendingState && Array.isArray(pendingState.project_ids) ? pendingState.project_ids : [];
  const pendingNote = pendingState && (!pendingIds.length || pendingIds.includes(r.project_id)) ? pendingState.text : "";
  return `<section class="dc-card sev-${severity}" data-index="${index}">
    <div class="dc-card-head">
      <span class="dc-severity ${severity}"><i></i>${severity}</span>
      <div class="dc-card-title">
        <div class="dc-kicker">${rule.icon} ${esc(t(rule.label))} <span>·</span> ${esc(project)}${aging ? ` <span class="dc-age ${aging.tone}">${esc(aging.label)}</span>` : ""}</div>
        <h3>${esc(subject)}</h3>
        <p>${esc(r.message || "")}</p>
      </div>
      <button class="btn btn-secondary btn-small" data-action="open-project" data-id="${r.project_id}">${t("Open project →")}</button>
    </div>
    <div class="dc-insights">
      <div class="dc-insight"><span>${t("Reason")}</span><p>${esc(r.reason || t("No reason recorded."))}</p></div>
      <div class="dc-insight"><span>${t("Impact")}</span><p>${esc(r.impact || t("No impact recorded."))}</p></div>
    </div>
    <div class="dc-evidence-block">
      <div class="dc-block-head"><h4>${t("Evidence")}</h4><div class="dc-block-links"><span class="subtle">${t("Facts stored with this alert")}</span><button type="button" class="btn btn-quiet btn-small" data-action="open-project-tab" data-id="${r.project_id}" data-tab="${source.tab}">${esc(t(source.label))} ↗</button></div></div>
      ${pfDecisionEvidence(r)}
    </div>
    ${next ? `<div class="dc-next"><span>${t("Recommended next step")}</span><p>${esc(next)}</p></div>` : ""}
    <details class="dc-raw"><summary>${t("Raw evidence (JSON)")}</summary><pre>${esc(JSON.stringify(raw, null, 2))}</pre></details>
    <div class="dc-decision">
      <label class="dc-note-label" for="dc-note-${index}">${t("PM note")} <span class="subtle">${t("Stored with the decision")}</span></label>
      <textarea id="dc-note-${index}" class="dc-note" data-role="decision-note" rows="2" placeholder="${esc(t("Add context, constraints or the reason for your decision…"))}">${esc(pendingNote)}</textarea>
      <div class="dc-actions">${PF_DISPOSITIONS.map(d => `<button type="button" class="dc-action ${d.tone}" data-action="supervisor-decision" data-index="${index}" data-decision="${d.key}"><b>${esc(t(d.label))}</b><small>${esc(t(d.hint))}</small></button>`).join("")}</div>
      <details class="dc-change">
        <summary>${t("Optional: propose a task change after approval")}</summary>
        <div class="dc-change-grid">
          <label>${t("Task ID")}<input type="number" min="1" inputmode="numeric" data-role="change-task" value="${changeTask ? esc(String(changeTask)) : ""}" placeholder="e.g. 42"></label>
          <label>${t("New title (optional)")}<input type="text" maxlength="200" data-role="change-title" placeholder="${esc(t("Leave blank to keep the current title"))}"></label>
          <label class="wide">${t("Why should this task change?")}<input type="text" maxlength="2000" data-role="change-reason" placeholder="${esc(t("Defaults to your PM note or the recommendation reason"))}"></label>
        </div>
        <p class="subtle">${t("Only used when you choose")} <b>${t("Approve")}</b>. ${t("The change still goes through Plan Review.")}</p>
      </details>
    </div>
  </section>`;
}
function pfDecisionFilters(all) {
  const pf = pfState();
  const severity = pf.decisionSeverity || "all";
  const project = pf.decisionProject || "all";
  const projects = [];
  const seen = new Set();
  all.forEach(r => {
    const id = String(r.project_id);
    if (!seen.has(id)) {
      seen.add(id);
      projects.push([id, pfDecisionProject(r)]);
    }
  });
  const severityOptions = [["all", t("All severities")], ["high", t("High")], ["medium", t("Medium")], ["low", t("Low")]];
  return `<div class="dc-filters">
    <label class="dc-filter"><span>${t("Severity")}</span><select data-action="pf-decision-filter" data-key="severity">${severityOptions.map(([value, label]) => `<option value="${value}"${value === severity ? " selected" : ""}>${esc(label)}</option>`).join("")}</select></label>
    <label class="dc-filter"><span>${t("Project")}</span><select data-action="pf-decision-filter" data-key="project"><option value="all"${project === "all" ? " selected" : ""}>${t("All projects")}</option>${projects.map(([id, name]) => `<option value="${esc(id)}"${id === project ? " selected" : ""}>${esc(name)}</option>`).join("")}</select></label>
    ${severity !== "all" || project !== "all" ? `<button type="button" class="btn btn-quiet btn-small" data-action="pf-decision-reset">${t("Clear filters")}</button>` : ""}
  </div>`;
}
function pfDecisionHistory() {
  const pf = pfState();
  const rows = pf.decisionHistory?.decisions;
  const head = `<div class="dc-history-head"><div><h3>${t("Decision log")}</h3><p class="subtle">${t("Recent PM dispositions and the outcome each one links to. This is a read-only record.")}</p></div>${rows ? `<span class="dc-count">${rows.length} ${t("recent")}</span>` : ""}</div>`;
  if (!rows) return `<section class="dc-history">${head}<p class="subtle">${t("Loading the decision log…")}</p></section>`;
  if (!rows.length) return `<section class="dc-history">${head}<div class="dc-history-empty"><b>${t("No decisions recorded yet")}</b><p class="subtle">${t("Dispositions you record above will appear here with their linked change and plan outcome.")}</p></div></section>`;
  return `<section class="dc-history">${head}<div class="dc-history-list">${rows.map(d => {
    const rule = PF_DECISION_RULES[d.rule] || { label: String(d.rule || "Recommendation").replaceAll("_", " ") };
    const tone = PF_OUTCOME_TONE[d.outcome_key] || "neutral";
    const links = [`<button class="btn btn-quiet btn-small" data-action="open-project-tab" data-id="${d.project_id}" data-tab="decisions">${t("Open record ↗")}</button>`];
    if (d.source_change_id) links.unshift(`<button class="btn btn-quiet btn-small" data-action="open-project-tab" data-id="${d.project_id}" data-tab="changes">Change #${d.source_change_id} ↗</button>`);
    return `<article class="dc-history-row">
      <div class="dc-history-main">
        <div class="dc-history-title"><span class="dc-history-rule">${esc(rule.label)}</span><b>${esc(d.subject || d.rule || "")}</b><span class="dc-history-project">${esc(d.project_name || "")}</span></div>
        <div class="dc-history-meta"><span>${esc(fmtDateTime(d.decided_at))}</span>${d.decided_by_name ? `<span>·</span><span>${esc(d.decided_by_name)}</span>` : ""}${d.change_status ? `<span>·</span><span>change ${esc(d.change_status)}</span>` : ""}${d.plan_version_status ? `<span>·</span><span>plan ${esc(d.plan_version_status)}</span>` : ""}</div>
        ${d.note ? `<p class="dc-history-note">“${esc(d.note)}”</p>` : ""}
      </div>
      <div class="dc-history-side">
        <span class="dc-disposition ${esc(d.disposition)}">${esc(d.disposition_label || d.disposition)}</span>
        <span class="dc-outcome ${tone}">${esc(d.outcome_label || d.outcome_key || "")}</span>
        <div class="dc-history-links">${links.join("")}</div>
      </div>
    </article>`;
  }).join("")}</div></section>`;
}
function pfDecisions() {
  const pf = pfState();
  if (!isPM()) return `<div class="callout warning">The decision center is available to the Project Manager.</div>`;
  if (!pf.recommendations) return pfLoading("Loading recommendations…");
  const all = pf.recommendations;
  const asOf = pf.recommendationsGeneratedAt ? `<span class="dc-freshness" title="Recommendations are recomputed from live data every time you load this tab.">${t("Data as of")} ${esc(fmtDateTime(pf.recommendationsGeneratedAt))}</span>` : "";
  if (!all.length) return `<div class="dc-head"><div><div class="eyebrow">${t("PM decision center")}</div><h2>${t("Portfolio recommendations")}</h2><p class="subtle">${t("Each card is a deterministic alert. Read the evidence, add a note, then record one disposition. Nothing is applied automatically.")}</p></div><div class="dc-head-side">${asOf}<span class="dc-count">0 open</span></div></div><div class="empty"><div class="empty-icon">✓</div><h3>${t("No recommendations")}</h3><p>${t("There are no current supervisor alerts. The portfolio is clear.")}</p></div>${pfDecisionHistory()}`;
  const severity = pf.decisionSeverity || "all";
  const project = pf.decisionProject || "all";
  const filtered = all.filter(r => (severity === "all" || pfDecisionSeverity(r) === severity)
    && (project === "all" || String(r.project_id) === project));
  const sorted = [...filtered].sort((a, b) => {
    const bySeverity = (PF_DECISION_ORDER[pfDecisionSeverity(a)] ?? 9) - (PF_DECISION_ORDER[pfDecisionSeverity(b)] ?? 9);
    if (bySeverity) return bySeverity;
    const byProject = pfDecisionProject(a).localeCompare(pfDecisionProject(b));
    return byProject || String(a.rule).localeCompare(String(b.rule));
  });
  const counts = all.reduce((acc, r) => {
    const level = pfDecisionSeverity(r);
    acc[level] = (acc[level] || 0) + 1;
    return acc;
  }, {});
  const projectCount = new Set(all.map(r => r.project_id)).size;
  const summary = `<div class="pf-chips">${pfChip(all.length, t("Open recommendations"), "")}${pfChip(counts.high || 0, t("High severity"), counts.high ? "bad" : "ok")}${pfChip(counts.medium || 0, t("Medium severity"), counts.medium ? "warn" : "")}${pfChip(counts.low || 0, t("Low severity"), counts.low ? "ok" : "")}${pfChip(projectCount, t("Projects affected"), "")}</div>`;
  const empty = `<div class="empty"><div class="empty-icon">⌕</div><h3>${t("No recommendations match these filters")}</h3><p>${t("Change the severity or project filter to see the other recommendations.")}</p></div>`;
  const pendingBanner = pf.pendingNote ? `<div class="dc-pending"><div><b>${t("Assistant note is ready")}</b><p class="subtle">${t("It is prefilled on the matching recommendation below. You still choose the disposition.")}</p><p class="dc-pending-text">${esc(pf.pendingNote.text).replaceAll("\n", "<br>")}</p></div><button type="button" class="btn btn-quiet btn-small" data-action="pf-clear-note">${t("Clear note")}</button></div>` : "";
  return `<div class="dc-head"><div><div class="eyebrow">${t("PM decision center")}</div><h2>${t("Portfolio recommendations")}</h2><p class="subtle">${t("Each card is a deterministic alert. Read the evidence, add a note, then record one disposition. Nothing is applied automatically.")}</p></div><div class="dc-head-side">${asOf}<span class="dc-count">Showing ${filtered.length} of ${all.length}</span></div></div>${summary}${pendingBanner}${pfDecisionFilters(all)}${filtered.length ? `<div class="dc-list">${sorted.map(r => pfDecisionCard(r, all.indexOf(r))).join("")}</div>` : empty}${pfDecisionHistory()}`;
}

function pfScrollChat() {
  const el = document.querySelector(".pf-chat-scroll");
  if (el) el.scrollTop = el.scrollHeight;
}

/* ---------- Knowledge graph explorer (Phase 6) ---------- */
function kgState() {
  if (!state.kg) {
    state.kg = {
      overview: null, nodes: [], candidates: [], focusId: null, detail: null,
      subgraph: null, depth: 2, typeFilter: "", relationFilter: "", answer: null, busy: false,
    };
  }
  return state.kg;
}

async function reloadKnowledgeGraph(context = projectContext) {
  if (!isCurrentProject(context)) return;
  const base = `/projects/${context.id}/knowledge-graph`;
  const [overview, page] = await Promise.all([api(`${base}/overview`), api(`${base}/nodes?limit=100`)]);
  const candidates = isPM() ? await api(`${base}/candidates`) : [];
  if (!isCurrentProject(context)) return;
  const kg = kgState();
  kg.overview = overview;
  kg.nodes = page.items || [];
  kg.candidates = candidates;
  if (!kg.nodes.some(node => node.id === kg.focusId)) kg.focusId = kg.nodes.length ? kg.nodes[0].id : null;
  kg.detail = null;
  kg.subgraph = null;
  if (kg.focusId != null) await kgLoadFocus(context, kg.focusId);
}

async function kgLoadFocus(context, nodeId) {
  const base = `/projects/${context.id}/knowledge-graph`;
  const kg = kgState();
  const [detail, subgraph] = await Promise.all([
    api(`${base}/nodes/${nodeId}`),
    api(`${base}/nodes/${nodeId}/subgraph?depth=${kg.depth}`),
  ]);
  if (!isCurrentProject(context)) return;
  kg.focusId = nodeId;
  kg.detail = detail;
  kg.subgraph = subgraph;
}

function kgNodeLabel(kg, id) {
  const nodes = [...(kg.subgraph?.nodes || []), ...(kg.detail?.neighbors || []), ...kg.nodes];
  return (nodes.find(node => node.id === id) || {}).label || `#${id}`;
}

function kgLayout(nodes, edges) {
  const W = 820, H = 460, cx = W / 2, cy = H / 2;
  const positions = nodes.map((node, index) => {
    const angle = (2 * Math.PI * index) / Math.max(1, nodes.length);
    const ring = Math.min(W, H) * 0.33;
    return { id: node.id, node, x: cx + Math.cos(angle) * ring, y: cy + Math.sin(angle) * ring,
             vx: 0, vy: 0 };
  });
  const byId = new Map(positions.map(pos => [pos.id, pos]));
  const links = edges.map(edge => ({ edge, a: byId.get(edge.source_node_id), b: byId.get(edge.target_node_id) }))
                     .filter(link => link.a && link.b);
  for (let step = 0; step < 140; step++) {
    const alpha = 1 - step / 140;
    for (let i = 0; i < positions.length; i++) {
      for (let j = i + 1; j < positions.length; j++) {
        const a = positions[i], b = positions[j];
        let dx = a.x - b.x, dy = a.y - b.y;
        const d2 = dx * dx + dy * dy || 1;
        const d = Math.sqrt(d2);
        const repulsion = 1400 / d2;
        const fx = (dx / d) * repulsion, fy = (dy / d) * repulsion;
        a.vx += fx; a.vy += fy; b.vx -= fx; b.vy -= fy;
      }
    }
    for (const link of links) {
      let dx = link.b.x - link.a.x, dy = link.b.y - link.a.y;
      const d = Math.sqrt(dx * dx + dy * dy) || 1;
      const spring = (d - 110) * 0.012;
      const fx = (dx / d) * spring, fy = (dy / d) * spring;
      link.a.vx += fx; link.a.vy += fy; link.b.vx -= fx; link.b.vy -= fy;
    }
    for (const pos of positions) {
      pos.vx += (cx - pos.x) * 0.002;
      pos.vy += (cy - pos.y) * 0.002;
      pos.x = Math.max(34, Math.min(W - 34, pos.x + Math.max(-16, Math.min(16, pos.vx * alpha))));
      pos.y = Math.max(34, Math.min(H - 34, pos.y + Math.max(-16, Math.min(16, pos.vy * alpha))));
      pos.vx *= 0.86;
      pos.vy *= 0.86;
    }
  }
  return { positions, byId, links };
}

function kgSvg(kg) {
  const allNodes = kg.subgraph?.nodes || [];
  if (!allNodes.length) {
    return `<div class="empty"><div class="empty-icon">◎</div><h3>${t("No graph yet")}</h3><p>${t("Run a rebuild to derive edges from this project's requirements, tasks, risks and events.")}</p></div>`;
  }
  const relation = kg.relationFilter || "";
  const edges = (kg.subgraph?.edges || []).filter(edge => !relation || edge.relation_type === relation);
  const { positions, byId, links } = kgLayout(allNodes, edges);
  const degree = new Map();
  for (const edge of edges) {
    degree.set(edge.source_node_id, (degree.get(edge.source_node_id) || 0) + 1);
    degree.set(edge.target_node_id, (degree.get(edge.target_node_id) || 0) + 1);
  }
  const lines = links.map(({ edge, a, b }) => {
    const cls = edge.verification_status === "candidate" ? "kg-edge candidate"
      : edge.verification_status === "rejected" ? "kg-edge rejected" : "kg-edge";
    return `<line class="${cls}" x1="${a.x.toFixed(1)}" y1="${a.y.toFixed(1)}" x2="${b.x.toFixed(1)}" y2="${b.y.toFixed(1)}" marker-end="url(#kg-arrow)"><title>${esc(edge.relation_type)} · ${esc(edge.verification_status)}</title></line>`;
  }).join("");
  const circles = positions.map(pos => {
    const node = pos.node;
    const radius = 7 + Math.min(9, (degree.get(node.id) || 0) * 1.6);
    const selected = node.id === kg.focusId ? " selected" : "";
    return `<g class="kg-node-group" data-action="kg-focus" data-id="${node.id}" tabindex="0" role="button"><circle class="kg-node type-${esc(node.node_type)}${selected}" cx="${pos.x.toFixed(1)}" cy="${pos.y.toFixed(1)}" r="${radius}"><title>${esc(node.label)}</title></circle><text class="kg-node-label" x="${pos.x.toFixed(1)}" y="${(pos.y + radius + 13).toFixed(1)}">${esc((node.label || "").slice(0, 26))}</text></g>`;
  }).join("");
  return `<svg class="kg-svg" viewBox="0 0 820 460" role="img" aria-label="Project knowledge graph"><defs><marker id="kg-arrow" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7 z" class="kg-arrow-head"/></marker></defs>${lines}${circles}</svg>`;
}

function kgDetailPanel(kg) {
  const detail = kg.detail;
  if (!detail) return `<p class="hint">${t("Select a node to inspect its relationships and evidence.")}</p>`;
  const node = detail.node;
  const meta = Object.entries(node.metadata || {}).filter(([, value]) => value !== null && value !== "");
  const edgeRow = (edge, direction) => {
    const other = direction === "out" ? kgNodeLabel(kg, edge.target_node_id) : kgNodeLabel(kg, edge.source_node_id);
    const arrow = direction === "out" ? "→" : "←";
    return `<div class="kg-edge-row"><span class="badge ${edge.verification_status === "verified" ? "green" : edge.verification_status === "candidate" ? "orange" : "red"}">${esc(edge.verification_status)}</span><b>${esc(edge.relation_type)}</b><span>${arrow} ${esc(other)}</span><div class="kg-edge-meta">${esc(edge.reason || "")}${edge.evidence_text ? " · " + esc(edge.evidence_text.slice(0, 160)) : ""} · confidence ${esc(edge.confidence)}</div></div>`;
  };
  const neighbours = detail.neighbors.map(item => `<button class="btn btn-secondary btn-small" data-action="kg-focus" data-id="${item.id}">${esc(item.label)}</button>`).join(" ");
  return `<div class="kg-detail-head"><span class="badge blue">${esc(node.node_type)}</span><b>${esc(node.label)}</b></div>
    <div class="keyvals">${kv(t("Entity"), node.entity_table ? `${node.entity_table}:${node.entity_id}` : "concept")}${kv(t("Canonical key"), node.canonical_key)}</div>
    ${meta.length ? `<div class="row-meta">${meta.map(([key, value]) => `<span class="badge">${esc(key)}: ${esc(value)}</span>`).join("")}</div>` : ""}
    <h3 style="margin-top:14px">${t("Outgoing")} (${detail.edges_out.length})</h3>
    ${detail.edges_out.map(edge => edgeRow(edge, "out")).join("") || `<p class="hint">${t("None.")}</p>`}
    <h3 style="margin-top:14px">${t("Incoming")} (${detail.edges_in.length})</h3>
    ${detail.edges_in.map(edge => edgeRow(edge, "in")).join("") || `<p class="hint">${t("None.")}</p>`}
    ${neighbours ? `<h3 style="margin-top:14px">${t("Neighbours")}</h3><div class="row-meta">${neighbours}</div>` : ""}`;
}

function kgAnswerPanel(kg) {
  if (kg.busy) return '<div class="pf-bubble pf-typing"><span></span><span></span><span></span></div>';
  const answer = kg.answer;
  if (!answer) return `<p class="hint">${t("Ask a question about connected tasks, risks, events or decisions. Answers are retrieved from PostgreSQL; no model invents a relationship.")}</p>`;
  if (answer.error) return `<div class="callout warning">${esc(answer.error)}</div>`;
  const conf = {
    high: ["ok", t("High confidence — every edge is verified")],
    medium: ["warn", t("Medium — includes unverified candidate edges")],
    low: ["bad", t("Low — no verified relationship found")],
  }[answer.confidence] || ["", answer.confidence];
  return `<div class="pf-msg assistant" style="max-width:100%"><div class="pf-bubble" style="max-width:100%"><div class="row-meta" style="margin-top:0"><span class="pf-pill ${conf[0]}"><i></i>${esc(conf[1])}</span>${answer.truncated ? `<span class="badge orange">${t("truncated")}</span>` : ""}</div>
    ${answer.reasoning_path.length ? `<ul dir="auto">${answer.reasoning_path.map(line => `<li>${esc(line)}</li>`).join("")}</ul>` : `<p class="hint">${t("No relationship matched the question.")}</p>`}
    ${answer.citations.length ? `<div class="row-meta">${answer.citations.slice(0, 10).map(citation => `<span class="badge">${esc(citation.citation)}</span>`).join("")}</div>` : ""}</div></div>`;
}

function kgCandidatePanel(kg) {
  if (!kg.candidates.length) return `<p class="hint">${t("No unverified LLM edges are waiting for review.")}</p>`;
  return `<div class="decision-list">${kg.candidates.map(edge => `<div class="item-card"><div class="row-meta" style="margin-top:0"><span class="badge orange">candidate</span><b>${esc(edge.relation_type)}</b><span class="subtle">confidence ${esc(edge.confidence)}</span></div><p class="subtle">${esc(edge.source_label || "#" + edge.source_node_id)} → ${esc(edge.target_label || "#" + edge.target_node_id)}</p><p class="subtle">${esc(edge.evidence_text || edge.reason || "")}</p><div class="decision-options"><button class="btn btn-primary btn-small" data-action="kg-review" data-id="${edge.id}" data-decision="verified">Approve</button><button class="btn btn-danger btn-small" data-action="kg-review" data-id="${edge.id}" data-decision="rejected">Reject</button></div></div>`).join("")}</div>`;
}

function kgView() {
  const kg = kgState();
  if (!kg.overview) return `<div class="empty"><div class="empty-icon">…</div><h3>${t("Loading the knowledge graph…")}</h3></div>`;
  const types = Object.keys(kg.overview.nodes_by_type || {});
  const relations = Object.keys(kg.overview.edges_by_type || {});
  const typeOptions = `<option value="">${t("All node types")}</option>${types.map(type => `<option value="${esc(type)}"${kg.typeFilter === type ? " selected" : ""}>${esc(type)}</option>`).join("")}`;
  const relationOptions = `<option value="">${t("All relationships")}</option>${relations.map(rel => `<option value="${esc(rel)}"${kg.relationFilter === rel ? " selected" : ""}>${esc(rel)}</option>`).join("")}`;
  const nodeChips = kg.nodes.map(node => `<button class="btn btn-small ${node.id === kg.focusId ? "btn-primary" : "btn-secondary"}" data-action="kg-focus" data-id="${node.id}" title="${esc(node.node_type)}">${esc((node.label || "").slice(0, 32))}</button>`).join("");
  return `<div class="page-head"><div><div class="eyebrow">M9 · GraphRAG</div><h1>${t("Knowledge Graph")}</h1><p>${t("Deterministic edges from real foreign keys, plus candidate concepts extracted from notes. PM review decides what becomes verified.")}</p></div><div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-secondary btn-small" data-action="kg-refresh">↻ ${t("Refresh")}</button>${isPM() ? `<button class="btn btn-primary btn-small" data-action="kg-rebuild">${t("Rebuild graph")}</button>` : ""}</div></div>
    <div class="grid stats kg-stats">${["total_nodes", "total_edges"].map(key => `<div class="stat"><div class="stat-icon">${key === "total_nodes" ? "◎" : "⇄"}</div><div><div class="label">${key === "total_nodes" ? t("Nodes") : t("Edges")}</div><div class="value">${esc(kg.overview[key])}</div></div></div>`).join("")}<div class="stat"><div class="stat-icon green">✓</div><div><div class="label">${t("Last rebuilt")}</div><div class="value" style="font-size:13px" title="${esc(kg.overview.last_rebuilt_at ? fmtDateTime(kg.overview.last_rebuilt_at) : t("Never"))}">${esc(kg.overview.last_rebuilt_at ? fmtDate(String(kg.overview.last_rebuilt_at).slice(0, 10)) : t("Never"))}</div></div></div></div>
    <section class="card section-card"><div class="card-body kg-toolbar"><input id="kg-search" class="kg-search" value="${esc(kg.searchQuery || "")}" placeholder="${t("Search nodes by label…")}" maxlength="200"><button class="btn btn-secondary btn-small" data-action="kg-search">${t("Search")}</button><select onchange="kgSetType(this.value)">${typeOptions}</select><select onchange="kgSetRelation(this.value)">${relationOptions}</select><label class="subtle">${t("Depth")} <input type="range" min="1" max="3" value="${kg.depth}" onchange="kgSetDepth(this.value)"></label></div>${nodeChips ? `<div class="card-body" style="padding-top:0"><div class="subtle" style="margin-bottom:6px">${t("Project nodes")} (${kg.nodes.length}) — ${t("click any node to inspect its neighborhood")}:</div><div class="row-meta" style="max-height:110px;overflow-y:auto">${nodeChips}</div></div>` : ""}</section>
    <div class="grid" style="margin-bottom:16px"><section class="card section-card"><h2>${t("Graph")}</h2><div class="kg-canvas">${kgSvg(kg)}</div><p class="hint">${t("Click a node to inspect it. Dashed orange edges are candidate (unverified); solid edges are verified.")}</p></section></div>
    <div class="grid two-col" style="margin-bottom:16px"><section class="card section-card"><h2>${t("Selected entity")}</h2>${kgDetailPanel(kg)}</section><section class="card section-card"><h2>${t("Ask the graph")}</h2><div class="kg-ask"><textarea id="kg-question" rows="2" maxlength="500" placeholder="${t("e.g. What depends on the login task?")}"></textarea><button class="btn btn-primary btn-small" data-action="kg-ask"${kg.busy ? " disabled" : ""}>${t("Ask")}</button></div><div class="pf-panel" style="margin-top:12px"><div class="pf-chat-scroll" style="height:auto;min-height:0;max-height:360px">${kgAnswerPanel(kg)}</div></div></section></div>
    ${isPM() ? `<section class="card section-card"><h2>${t("Candidate edges")}</h2>${kgCandidatePanel(kg)}</section>` : ""}`;
}

async function kgSetType(value) {
  const context = projectContext, kg = kgState();
  if (!isCurrentProject(context)) return;
  kg.typeFilter = value;
  const qs = new URLSearchParams({ limit: "100" });
  if (value) qs.set("node_type", value);
  if (kg.searchQuery) qs.set("q", kg.searchQuery);
  const page = await api(`/projects/${context.id}/knowledge-graph/nodes?${qs.toString()}`);
  if (!isCurrentProject(context)) return;
  kg.nodes = page.items || [];
  if (!kg.nodes.length) {
    kg.focusId = null; kg.detail = null; kg.subgraph = null;
    state.notice = { type: "warning", text: t("No node of that type in this project.") };
    render();
    return;
  }
  await kgLoadFocus(context, kg.nodes[0].id);
  render();
}
function kgSetRelation(value) { kgState().relationFilter = value; render(); }
async function kgSetDepth(value) {
  const context = projectContext, kg = kgState();
  const depth = Math.max(1, Math.min(3, Number(value) || 2));
  kg.depth = depth;
  if (kg.focusId != null) await kgLoadFocus(context, kg.focusId);
  render();
}
window.kgSetType = kgSetType;
window.kgSetRelation = kgSetRelation;
window.kgSetDepth = kgSetDepth;

function portfolioView() {
  const pf = pfState();
  const body = pf.tab === "resources" ? pfResources() : pf.tab === "risks" ? pfRisks() : pf.tab === "decisions" ? pfDecisions() : pf.tab === "assistant" ? pfAssistant() : pfProjects();
  return `<div class="page-head"><div><div class="eyebrow">M7 · Command center</div><h1>${isPM() ? "Portfolio" : "My projects"}</h1><p>${isPM() ? "Projects, resources and risks in one screen — plus an assistant that reads the live snapshot." : "Everything shown here is loaded from the database."}</p></div><div style="display:flex;gap:8px">${isPM() ? '<button class="btn btn-primary" data-action="modal" data-modal="create-project">＋ Create project</button>' : ""}<button class="btn btn-secondary btn-small" data-action="pf-refresh">↻ Refresh</button></div></div><div class="tabs">${pfTabs()}</div>${body}`;
}

function projectView() {
  const p = state.project;
  const tabs = [["overview", "Overview"], ["sources", "Sources (" + (p.sources || []).length + ")"], ["team", "Team (" + state.team.length + ")"], ["updates", "Updates"]];
  if (isPM()) tabs.push(["scope", "Scope review"], ["plan", "Work plan"], ["schedule", "Schedule"], ["planreview", "Plan review"], ["changes", "Changes"], ["decisions", "Decisions"], ["knowledge", t("Knowledge Graph")]);
  const later = [];
  return `<div class="workspace-head"><div class="workspace-title"><div class="project-monogram">${esc((p.name || "P")[0].toUpperCase())}</div><div><h1>${esc(p.name)}</h1><p>${esc(p.goal || "No goal added")}</p></div></div><div style="display:flex;gap:8px;align-items:center">${statusBadge(p.status)}${isPM() ? `<button class="btn btn-secondary btn-small" data-action="export-pdf">⬇ ${t("Export PDF")}</button><button class="btn btn-secondary btn-small" data-action="modal" data-modal="edit-project">${t("Edit project")}</button>` : ""}</div></div><div class="tabs">${tabs.map(t => `<button class="${state.tab === t[0] ? "active" : ""}" data-action="tab" data-tab="${t[0]}">${esc(t[1])}</button>`).join("")}${later.map(l => `<button disabled style="opacity:.45;cursor:not-allowed" title="${esc(t("Planned for the next phase"))}">${esc(t(l))}</button>`).join("")}</div>${state.tab === "sources" ? sourcesView() : state.tab === "team" ? teamView() : state.tab === "updates" ? '<div id="updates-tab-root"></div>' : state.tab === "scope" ? scopeView() : state.tab === "plan" ? planView() : state.tab === "schedule" ? scheduleView() : state.tab === "planreview" ? planReviewView() : state.tab === "changes" ? changeView() : state.tab === "decisions" ? '<div id="decisions-tab-root"></div>' : state.tab === "knowledge" ? kgView() : overviewView()}`;
}

function overviewView() {
  const p = state.project, leader = state.team.find(m => m.is_leader);
  const hours = state.team.reduce((n, m) => n + Number(m.capacity_hours_per_week || 0), 0);
  return `${isPM() ? orchestratorPanel() : ""}<div class="grid two-col"><section class="card section-card"><h2>Project snapshot</h2><p class="section-intro">Saved in PostgreSQL; survives a browser refresh.</p><div class="keyvals">${kv("Status", STATUS[p.status] || p.status)}${kv("Start", fmtDate(p.start_date))}${kv("Target end", fmtDate(p.end_date))}${kv("Team", state.team.length + " members · " + hours + " h/week")}${kv("Team Leader", leader ? leader.name + (leader.user_email ? " (" + leader.user_email + ")" : "") : "Not assigned")}${kv("Sources", String((p.sources || []).length))}</div></section><section class="card section-card"><h2>Project brief</h2><p class="section-intro">${esc(p.goal || "No goal added")}</p><div style="white-space:pre-wrap;font-size:13px">${esc(p.brief || "No brief")}</div></section></div>${isPM() ? `<div class="callout">${t("Open Scope review to extract and approve requirements. Build the work plan with Agent 2, then review and approve the schedule in Plan review.")}</div>` : ""}`;
}

function isUserEditing() {
  if (state.modal) return true;
  const el = document.activeElement;
  if (!el) return false;
  const tag = el.tagName;
  return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || el.isContentEditable;
}

async function refreshOrchestrator(context = projectContext) {
  if (!isCurrentProject(context)) return;
  const previousGateKind = state.orchestrator?.gate?.kind;
  const previousSnapshot = JSON.stringify({ o: state.orchestrator, e: state.orchestratorError });
  try { state.orchestrator = await api(`/projects/${context.id}/orchestrator`); state.orchestratorError = null; }
  catch (e) { if (e.message === "unauthorized") return; state.orchestratorError = e.message; }
  if (!isCurrentProject(context)) return;

  // The orchestrator polls every 3s; keep the open review tab in sync when a gate
  // opens in the background instead of waiting for a manual refresh.
  const newGateKind = state.orchestrator?.gate?.kind;
  const gateJustOpened = newGateKind && newGateKind !== previousGateKind;
  if (gateJustOpened || (newGateKind && state.tab === "scope" && newGateKind === "scope_approval")) {
    if (state.tab === "scope") await reloadScope(context).catch(() => {});
    if (state.tab === "plan") await reloadPlan(context).catch(() => {});
    if (state.tab === "planreview") await reloadPlanReview(false, context).catch(() => {});
  }
  const changed = JSON.stringify({ o: state.orchestrator, e: state.orchestratorError }) !== previousSnapshot;
  if (state.page === "project" && !isUserEditing() && (changed || gateJustOpened)) render();
}
function orchestratorPanel() {
  const o = state.orchestrator || {}, j = o.job, gate = o.gate;
  const pending = !!gate && j?.status === "waiting_for_pm";
  const gateTab = gate?.kind === "scope_approval" ? "scope" : "planreview";
  const gateName = gate?.kind === "scope_approval" ? "Scope review" : "Plan review";
  return `<section class="card section-card"><h2>Orchestrator</h2>${state.orchestratorError ? `<div class="callout warning" style="white-space:pre-wrap">${esc(state.orchestratorError)}</div>` : ""}<div class="keyvals">${kv("Current stage", o.stage || "Not started")}${kv("Job status", j?.status || "Not started")}</div>${j?.error ? `<div class="callout warning" style="white-space:pre-wrap">${esc(j.error)}</div>` : ""}${pending ? `<div class="callout warning">PM decision pending: ${esc(gateName)} <button class="btn btn-secondary btn-small" data-action="tab" data-tab="${gateTab}">Open ${gateName}</button></div>` : ""}<div style="display:flex;gap:8px;flex-wrap:wrap">${state.project.status === "setup" ? `<button class="btn btn-primary btn-small" data-action="orchestrator-start"${j ? " disabled" : ""}>Start</button>` : '<button class="btn btn-secondary btn-small" data-action="orchestrator-rebuild">Rebuild</button>'}${j?.status === "failed" ? '<button class="btn btn-secondary btn-small" data-action="orchestrator-retry">Retry</button>' : ""}${["queued", "waiting_for_pm"].includes(j?.status) ? '<button class="btn btn-secondary btn-small" data-action="orchestrator-cancel">Cancel</button>' : ""}</div></section>`;
}

function sourcesView() {
  const p = state.project;
  const rows = (p.sources || []).map(s => `<div class="project-row"><div><div class="project-title">${esc(s.title)} <span class="badge blue">${esc(KIND[s.kind] || s.kind)}</span></div><div class="project-sub">${s.original_filename ? esc(s.original_filename) + " · " : ""}${fmtDateTime(s.created_at)} · ${esc(s.phase)}</div></div><button class="btn btn-secondary btn-small" data-action="view-source" data-id="${s.id}">View text</button></div>`).join("");
  return `<div class="page-head"><div><div class="eyebrow">US01</div><h1>Sources</h1><p>Brief and transcripts. Only extracted text is stored (.txt, .md, .docx, .pdf up to 5 MB).</p></div>${isPM() ? '<button class="btn btn-primary" data-action="modal" data-modal="add-source">＋ Add source</button>' : ""}</div><section class="card"><div class="card-body"><div class="project-list">${rows}</div></div></section>`;
}

function availability(m) {
  if (!m.available_from && !m.available_to) return "Always available";
  return fmtDate(m.available_from) + " → " + fmtDate(m.available_to);
}

function teamView() {
  const leader = state.team.find(m => m.is_leader);
  const rows = state.team.map(m => `<div class="project-row"><div><div class="project-title">${esc(m.name)} ${m.is_leader ? '<span class="badge green">Team Leader</span>' : ""}</div><div class="project-sub">${esc(m.role_title || "No role title")} · ${esc(m.capacity_hours_per_week)} h/week · ${availability(m)}</div><div class="row-meta">${(m.skills || []).map(s => `<span class="badge blue">${esc(s)}</span>`).join("")}${m.user_email ? `<span class="subtle">Login: ${esc(m.user_email)}</span>` : ""}</div></div>${isPM() ? `<div class="item-actions" style="margin:0"><button class="btn btn-secondary btn-small" data-action="edit-member" data-id="${m.id}">Edit</button><button class="btn btn-danger btn-small" data-action="delete-member" data-id="${m.id}">Delete</button></div>` : ""}</div>`).join("");
  const tools = isPM() ? `<div style="display:flex;gap:8px;flex-wrap:wrap"><button class="btn btn-primary" data-action="modal" data-modal="member">＋ Add member</button><button class="btn btn-secondary" data-action="modal" data-modal="import-csv">Import CSV</button><button class="btn btn-secondary" data-action="open-leader">Set Team Leader</button>${leader ? '<button class="btn btn-quiet" data-action="remove-leader">Remove leader</button>' : ""}</div>` : "";
  return `<div class="page-head"><div><div class="eyebrow">US01</div><h1>Team</h1><p>Members and weekly capacity. A linked Team Leader can see this project.</p></div>${tools}</div><section class="card"><div class="card-body">${state.team.length ? `<div class="project-list">${rows}</div>` : '<div class="empty"><div class="empty-icon">☺</div><h3>No team members yet</h3><p>Add members one by one or import a CSV.</p></div>'}</div></section>`;
}

/* ---------- modals ---------- */
function modalShell(title, subtitle, formName, body, submitLabel) {
  return `<div class="modal-backdrop" data-action="backdrop-close"><section class="modal" role="dialog" aria-modal="true"><div class="modal-head"><div><h2>${esc(title)}</h2>${subtitle ? `<p>${esc(subtitle)}</p>` : ""}</div><button type="button" class="close-x" data-action="close-modal">×</button></div><form data-form="${formName}"><div class="modal-body">${body}<p id="modal-error" class="callout warning" style="white-space:pre-wrap" hidden></p></div><div class="modal-foot"><button type="button" class="btn btn-secondary" data-action="close-modal">Cancel</button><button type="submit" class="btn btn-primary">${esc(submitLabel)}</button></div></form></section></div>`;
}

function modalView() {
  const m = state.modal, p = state.project;
  if (m.type === "create-project") return modalShell("Create a project", "Start with a brief. A kickoff transcript is optional.", "create-project",
    `<div class="form-grid">${field("Project name *", '<input name="name" required maxlength="200">')}${field("Goal", '<input name="goal">')}${field("Start date", '<input name="start_date" type="date">')}${field("Target end date", '<input name="end_date" type="date">')}${field("Project brief *", '<textarea name="brief" required></textarea>', true)}${field("Kickoff transcript (optional, pasted)", '<textarea name="transcript"></textarea>', true)}${field("Or upload a transcript file (.txt .md .docx .pdf, max 5 MB)", '<input name="transcriptFile" type="file" accept=".txt,.md,.docx,.pdf">', true)}</div>`, "Create project");
  if (m.type === "edit-project") return modalShell("Edit project", "", "edit-project",
    `<div class="form-grid">${field("Project name *", `<input name="name" required maxlength="200" value="${esc(p.name)}">`)}${field("Goal", `<input name="goal" value="${esc(p.goal || "")}">`)}${field("Start date", `<input name="start_date" type="date" value="${esc(p.start_date || "")}">`)}${field("Target end date", `<input name="end_date" type="date" value="${esc(p.end_date || "")}">`)}${field("Project brief *", `<textarea name="brief" required>${esc(p.brief || "")}</textarea>`, true)}</div>`, "Save changes");
  if (m.type === "add-source") return modalShell("Add a source", "Paste text or upload one file.", "add-source",
    `<div class="form-grid">${field("Type", '<select name="kind"><option value="transcript">Transcript</option><option value="note">Note</option><option value="file">Other file</option></select>')}${field("Title (optional)", '<input name="title" maxlength="255">')}${field("Pasted text", '<textarea name="text"></textarea>', true)}${field("Or file (.txt .md .docx .pdf, max 5 MB)", '<input name="file" type="file" accept=".txt,.md,.docx,.pdf">', true)}</div>`, "Add source");
  if (m.type === "view-source") return `<div class="modal-backdrop" data-action="backdrop-close"><section class="modal"><div class="modal-head"><div><h2>${esc(m.source.title)}</h2><p>${esc(KIND[m.source.kind] || m.source.kind)} · ${m.source.content_length} characters</p></div><button type="button" class="close-x" data-action="close-modal">×</button></div><div class="modal-body"><div style="white-space:pre-wrap;font-size:13px">${esc(m.source.content_text)}</div></div></section></div>`;
  if (m.type === "member") { const x = m.member || {}; return modalShell(m.member ? "Edit team member" : "Add team member", "", "member",
    `<div class="form-grid">${field("Name *", `<input name="name" required maxlength="120" value="${esc(x.name || "")}">`)}${field("Role title", `<input name="role_title" maxlength="120" value="${esc(x.role_title || "")}">`)}${field("Skills (separate with ; or ,)", `<input name="skills" value="${esc((x.skills || []).join("; "))}">`, true)}${field("Capacity (hours / week)", `<input name="capacity" type="number" min="0" max="168" step="0.5" required value="${esc(x.capacity_hours_per_week != null ? x.capacity_hours_per_week : 40)}">`)}${field("&nbsp;", "")}${field("Available from", `<input name="available_from" type="date" value="${esc(x.available_from || "")}">`)}${field("Available to", `<input name="available_to" type="date" value="${esc(x.available_to || "")}">`)}</div>`, m.member ? "Save" : "Add member"); }
  if (m.type === "import-csv") return modalShell("Import team from CSV", "All rows are validated first; if any row is invalid nothing is saved.", "import-csv",
    `<div class="callout">Columns: <b>name</b> (required), role_title, skills (separated by <b>;</b>), capacity_hours_per_week, available_from, available_to (YYYY-MM-DD).</div>${field("CSV file (UTF-8)", '<input name="file" type="file" accept=".csv" required>')}`, "Import");
  if (m.type === "leader") {
    const members = state.team.map(t => `<option value="${t.id}">${esc(t.name)}</option>`).join("");
    const users = state.leaders.map(u => `<option value="${esc(u.email)}">${esc(u.name)} (${esc(u.email)})</option>`).join("");
    if (!members || !users) return modalShell("Set Team Leader", "", "none", `<div class="callout warning">${!members ? "Add at least one team member first." : "No users with the TEAM_LEADER role exist."}</div>`, "OK");
    return modalShell("Set Team Leader", "The linked user gets read access to this project.", "leader",
      `<div class="form-grid">${field("Team member", `<select name="member_id">${members}</select>`)}${field("Team Leader login", `<select name="user_email">${users}</select>`)}</div>`, "Assign");
  }
  if (m.type === "propose-change") return proposeChangeModal(m.task);
  return "";
}

/* ---------- render ---------- */
function render() {
  const notice = state.notice; state.notice = null;
  const body = state.page === "project" && state.project ? projectView() : portfolioView();
  app.innerHTML = `<div class="app-shell">${sidebar()}<div class="main-area">${topbar()}<main class="content">${notice ? noticeHtml(notice) : ""}${body}</main></div></div>${state.modal ? (state.modal.type === "decide-req" || state.modal.type === "decide-req-bulk" ? scopeModal() : state.modal.type === "decide-story" || state.modal.type === "decide-task" ? planModal() : state.modal.type === "plan-approve" || state.modal.type === "plan-reject" ? planGateModal() : modalView()) : ""}`;
  translateDom(app);
  const projectId = state.page === "project" && state.project ? state.project.id : null;
  if (projectId && state.tab === "updates") {
    const root = document.getElementById("updates-tab-root");
    if (root && typeof renderUpdatesModule === "function") renderUpdatesModule(root, projectId);
  }
  if (projectId && state.tab === "decisions") {
    const root = document.getElementById("decisions-tab-root");
    if (root && typeof renderDecisionsModule === "function") renderDecisionsModule(root, projectId);
  }
  // The tab strip is rebuilt on every render, which resets its scroll position; a wide
  // project (11 tabs) would otherwise hide the active tab off-screen.
  const activeTab = app.querySelector(".tabs .active");
  if (activeTab) activeTab.scrollIntoView({ inline: "nearest", block: "nearest" });
}

function showModalError(msg) {
  const el = document.getElementById("modal-error");
  if (el) { el.textContent = msg; el.hidden = false; el.scrollIntoView({ block: "nearest" }); }
  else { state.notice = { type: "error", text: msg }; render(); }
}
function closeModal() { state.modal = null; render(); }

/* ---------- actions (clicks) ---------- */
const actions = {
  "orchestrator-start": async () => { const c = projectContext; await post(`/projects/${c.id}/orchestrator/start`, {}); await refreshOrchestrator(c); },
  "orchestrator-rebuild": async () => { const c = projectContext; await post(`/projects/${c.id}/orchestrator/rebuild`, {}); await refreshOrchestrator(c); },
  "orchestrator-retry": async () => { const c = projectContext; await post(`/projects/${c.id}/orchestrator/retry`, {}); await refreshOrchestrator(c); },
  "orchestrator-cancel": async () => { const c = projectContext; await post(`/projects/${c.id}/orchestrator/cancel`, {}); await refreshOrchestrator(c); },
  "toggle-nav": () => { state.navOpen = !state.navOpen; render(); },
  "toggle-theme": () => { state.theme = state.theme === "dark" ? "light" : "dark"; localStorage.setItem("nx-theme", state.theme); applyPrefs(); render(); },
  "toggle-notifications": async () => {
    state.notificationsOpen = !state.notificationsOpen;
    render();
    if (state.notificationsOpen) {
      const res = await apiFetch("/notifications"); const list = res.ok ? await res.json() : [];
      state.notifications = Array.isArray(list) ? list : [];
      state.unreadNotificationsCount = state.notifications.filter(n => !n.is_read).length;
      render();
    }
  },
  "read-notification": async el => {
    const id = el.dataset.id;
    const linkTab = el.dataset.linkTab || "";
    const projectId = el.dataset.projectId || "";
    await apiFetch(`/notifications/${id}/read`, { method: "POST" });
    state.notifications = (state.notifications || []).map(n => String(n.id) === String(id) ? { ...n, is_read: true } : n);
    state.unreadNotificationsCount = state.notifications.filter(n => !n.is_read).length;
    state.notificationsOpen = false;
    render();

    if (linkTab === "supervisor") {
      resetProject();
      const request = tabRequest;
      const pf = pfState();
      pf.tab = "decisions";
      pf.recommendations = null;
      render();
      try {
        await reloadProjects();
        if (request === tabRequest) await loadPf();
      } catch (e) {
        if (request !== tabRequest || e.message === "unauthorized") return;
        state.notice = { type: "error", text: e.message };
        render();
      }
      return;
    }

    if (projectId) {
      const tab = linkTab === "updates" ? "updates" : linkTab === "decisions" ? "decisions" : "overview";
      await openProject(Number(projectId), tab);
    }
  },
  "change-decide-4": async el => {
    const context = projectContext;
    const id = el.dataset.id;
    const action = el.dataset.decision;
    const comment = window.prompt(`Optional PM comment for "${action}":`, "") || "";
    let edits = null;
    if (action === "edit_accept") {
      const raw = window.prompt("Enter JSON edits (e.g. {\"title\": \"Updated title\"}):", "{}");
      if (raw === null) return;
      try {
        edits = JSON.parse(raw || "{}");
      } catch (_) {
        state.notice = { type: "warning", text: "Those edits are not valid JSON. Nothing was changed." };
        render();
        return;
      }
    }
    el.disabled = true;
    try {
      const change = await post(`/projects/${context.id}/changes/${id}/decision`, {
        decision: action, comment, pm_comment: comment || null, edits,
      });
      if (!isCurrentProject(context)) return;
      state.changes = state.changes.map(row => row.id === change.id ? change : row);
      const text = change.publication_status === "pending"
        ? "Proposal accepted. Review the draft plan to publish the change. The current plan stays live in the meantime."
        : action === "request_info"
          ? "More information requested. The change stays open."
          : action === "rejected" ? "Change request rejected." : "Change request updated.";
      state.notice = { type: "ok", text };
    } catch (err) {
      state.notice = { type: "warning", text: `Change request #${id} was not updated: ${err.message}` };
    } finally {
      el.disabled = false;
    }
    render();
  },
  "toggle-lang": () => { state.lang = state.lang === "ar" ? "en" : "ar"; localStorage.setItem("nx-lang", state.lang); applyPrefs(); render(); },
  "logout": () => logout(),
  "go-portfolio": async () => {
    resetProject();
    const request = tabRequest;
    if (state.pf) state.pf.overview = state.pf.resources = state.pf.risks = null;
    render();
    try {
      await reloadProjects();
      if (request === tabRequest) await loadPf();
    } catch (e) {
      if (request !== tabRequest || e.message === "unauthorized") return;
      state.notice = { type: "error", text: e.message };
      render();
    }
  },
  "pf-tab": t => { const pf = pfState(); pf.tab = t.dataset.tab; if (pf.tab === "decisions") { pf.recommendations = null; pf.recommendationsGeneratedAt = null; pf.decisionHistory = null; } render(); loadPf(); if (pf.tab === "assistant") pfScrollChat(); },
  "pf-decision-filter": el => {
    const pf = pfState();
    if (el.dataset.key === "severity") pf.decisionSeverity = el.value;
    if (el.dataset.key === "project") pf.decisionProject = el.value;
    render();
  },
  "pf-decision-reset": () => {
    const pf = pfState();
    pf.decisionSeverity = "all";
    pf.decisionProject = "all";
    render();
  },
  "supervisor-decision": async el => {
    if (!isPM()) return;
    const pf = pfState(), recommendation = pf.recommendations?.[Number(el.dataset.index)];
    if (!recommendation) return;
    const decision = el.dataset.decision;
    const card = el.closest(".dc-card");
    const note = (card?.querySelector('[data-role="decision-note"]')?.value || "").trim();
    const changeTask = Number(card?.querySelector('[data-role="change-task"]')?.value || 0);
    const changeTitle = (card?.querySelector('[data-role="change-title"]')?.value || "").trim();
    const changeReason = (card?.querySelector('[data-role="change-reason"]')?.value || "").trim();
    if (decision === "approve" && changeTask && changeTitle && changeTitle.length < 5) {
      state.notice = { type: "warning", text: "The new task title must be at least 5 characters." };
      render();
      return;
    }
    try {
      const saved = await post(`/supervisor/projects/${recommendation.project_id}/recommendations/decision`, { recommendation, decision, note });
      let changeCreated = false;
      let changeWarning = null;
      if (decision === "approve" && changeTask) {
        const reason = changeReason || note || recommendation.reason || "Approved supervisor recommendation";
        try {
          const change = { task_id: changeTask, reason };
          if (changeTitle) change.title = changeTitle;
          await post(`/supervisor/projects/${recommendation.project_id}/decisions/${saved.id}/proposed_changes`, change);
          changeCreated = true;
        } catch (err) {
          changeWarning = `The decision was recorded, but the change draft failed: ${err.message}`;
        }
      }
      pf.recommendations = null;
      pf.recommendationsGeneratedAt = null;
      pf.decisionHistory = null;
      pf.pendingNote = null;
      pfPersist();
      state.notice = changeWarning
        ? { type: "warning", text: changeWarning }
        : { type: "ok", text: changeCreated ? "PM decision recorded and a change draft was created." : "PM decision recorded." };
    } catch (e) { state.notice = { type: "error", text: e.message }; }
    render();
    if (pf.tab === "decisions") loadPf();
  },
  "pf-send": () => {
    const input = document.getElementById("pf-input");
    return pfSend(((input && input.value) || "").trim());
  },
  "pf-starter": t => pfSend(t.dataset.text),
  "pf-option": t => {
    const pf = pfState();
    const msg = pf.chat[Number(t.dataset.msg)];
    const opt = msg && msg.options && msg.options[Number(t.dataset.i)];
    if (!opt) return;
    return pfSend(state.lang === "ar"
      ? `خلينا نتعمق في الخيار "${opt.title}": إيه اللي أحتاج أتأكد منه قبل ما أختاره، وإيه أول خطوة عملية؟`
      : `Let's go deeper on "${opt.title}": what should I verify before choosing it, and what is the first concrete step?`);
  },
  "pf-record": el => {
    const pf = pfState();
    const msg = pf.chat[Number(el.dataset.msg)];
    const opt = msg && msg.options && msg.options[Number(el.dataset.i)];
    if (!opt || !isPM()) return;
    const ids = [...new Set((opt.evidence || []).map(e => e.project_id).filter(id => id != null))];
    pf.pendingNote = { text: pfOptionNote(opt), project_ids: ids };
    pfPersist();
    pf.tab = "decisions";
    pf.recommendations = null;
    pf.recommendationsGeneratedAt = null;
    pf.decisionHistory = null;
    state.notice = { type: "ok", text: t("Note ready in the Decision center. Open the matching recommendation — you still record the decision.") };
    render();
    loadPf();
  },
  "pf-copy": async el => {
    const pf = pfState();
    const m = pf.chat[Number(el.dataset.msg)];
    if (!m) return;
    try {
      await navigator.clipboard.writeText(pfMessageMarkdown(m));
      state.notice = { type: "ok", text: t("Copied to the clipboard.") };
    } catch {
      state.notice = { type: "warning", text: t("Copy failed — select the text manually.") };
    }
    render();
  },
  "pf-export": () => {
    const blob = new Blob([pfTranscript()], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `nexus-assistant-${new Date().toISOString().slice(0, 10)}.md`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  },
  "pf-new": () => {
    const pf = pfState();
    pf.chat = [];
    pf.pendingNote = null;
    pfPersist();
    render();
  },
  "pf-clear-note": () => {
    const pf = pfState();
    pf.pendingNote = null;
    pfPersist();
    render();
  },
  "pf-evidence": t => {
    const pid = Number(t.dataset.project);
    if (!pid) return;
    return openProject(pid, t.dataset.tab || "overview");
  },
  "pf-retry": t => {
    const pf = pfState();
    if (pf.busy) return;
    const idx = Number(t.dataset.msg);
    const failed = pf.chat[idx];
    if (!failed || !failed.failed) return;
    let userIdx = -1;
    for (let i = idx - 1; i >= 0; i--) {
      if (pf.chat[i].role === "user") { userIdx = i; break; }
    }
    if (userIdx < 0) return;
    const text = pf.chat[userIdx].content;
    pf.chat.splice(idx, 1);
    pf.chat.splice(userIdx, 1);
    render();
    return pfSend(text);
  },
  "pf-refresh": async () => {
    const pf = pfState();
    pf.overview = pf.resources = pf.risks = pf.recommendations = null;
    pf.recommendationsGeneratedAt = pf.decisionHistory = null;
    render();
    loadPf();
  },
  "pf-suggest": async t => {
    const pf = pfState();
    const m = pf.chat[Number(t.dataset.msg)];
    const s = m && m.suggestions && m.suggestions[Number(t.dataset.i)];
    if (!s) return;
    if (s.action === "view_risks") { pf.tab = "risks"; render(); loadPf(); return; }
    if (s.action === "view_resources") { pf.tab = "resources"; render(); loadPf(); return; }
    if (s.project_id != null) {
      const linkedTab = { review_drafts: "scope", schedule: "schedule" }[s.action];
      await openProject(s.project_id, linkedTab);
    }
  },
  "open-project": t => openProject(Number(t.dataset.id)),
  "open-project-tab": t => openProject(Number(t.dataset.id), t.dataset.tab || "overview"),
  "tab": el => loadProjectTab(el.dataset.tab, projectContext, el.dataset.version ? Number(el.dataset.version) : null),
  "kg-refresh": async () => { await reloadKnowledgeGraph(projectContext); render(); },
  "kg-focus": async el => { await kgLoadFocus(projectContext, Number(el.dataset.id)); render(); },
  "kg-search": async () => {
    const context = projectContext, kg = kgState();
    const input = document.getElementById("kg-search");
    const query = (input && input.value || "").trim();
    if (!isCurrentProject(context)) return;
    kg.searchQuery = query;
    const qs = new URLSearchParams({ limit: "100" });
    if (query) qs.set("q", query);
    if (kg.typeFilter) qs.set("node_type", kg.typeFilter);
    const page = await api(`/projects/${context.id}/knowledge-graph/nodes?${qs.toString()}`);
    if (!isCurrentProject(context)) return;
    kg.nodes = page.items || [];
    kg.detail = null;
    kg.subgraph = null;
    if (kg.nodes.length) await kgLoadFocus(context, kg.nodes[0].id);
    else { kg.focusId = null; state.notice = { type: "warning", text: "No graph node matched that search." }; }
    render();
  },
  "kg-rebuild": async el => {
    const context = projectContext;
    el.disabled = true;
    await post(`/projects/${context.id}/knowledge-graph/rebuild`, {});
    if (!isCurrentProject(context)) return;
    state.notice = { type: "ok", text: "Rebuild queued. The graph refreshes when the worker finishes." };
    render();
    setTimeout(async () => {
      if (!isCurrentProject(context) || state.tab !== "knowledge") return;
      try { await reloadKnowledgeGraph(context); if (!isUserEditing()) render(); } catch (_) { /* keep the last view */ }
    }, 5000);
  },
  "kg-ask": async () => {
    const context = projectContext, kg = kgState();
    const input = document.getElementById("kg-question");
    const question = (input && input.value || "").trim();
    if (!isCurrentProject(context) || !question || kg.busy) return;
    kg.busy = true;
    render();
    try {
      kg.answer = await post(`/projects/${context.id}/knowledge-graph/query`, { question });
    } catch (e) {
      if (e.message === "unauthorized") throw e;
      kg.answer = { error: e.message };
    }
    kg.busy = false;
    if (isCurrentProject(context)) render();
  },
  "kg-review": async el => {
    const context = projectContext, kg = kgState();
    const decision = el.dataset.decision;
    await post(`/projects/${context.id}/knowledge-graph/edges/${el.dataset.id}/verify`, { decision });
    if (!isCurrentProject(context)) return;
    kg.candidates = await api(`/projects/${context.id}/knowledge-graph/candidates`);
    if (kg.focusId != null) await kgLoadFocus(context, kg.focusId);
    state.notice = { type: "ok", text: `Candidate edge ${decision}.` };
    render();
  },
  "modal": t => { state.modal = { type: t.dataset.modal }; render(); },
  "close-modal": closeModal,
  "backdrop-close": (t, ev) => { if (ev.target === t) closeModal(); },
  "view-source": async t => {
    const s = await api(`/projects/${state.project.id}/sources/${t.dataset.id}`);
    state.modal = { type: "view-source", source: s }; render();
  },
  "edit-member": t => { state.modal = { type: "member", member: state.team.find(m => m.id === Number(t.dataset.id)) }; render(); },
  "delete-member": async t => {
    const m = state.team.find(x => x.id === Number(t.dataset.id));
    if (!m || !confirm(`Delete ${m.name} from this project?`)) return;
    await api(`/projects/${state.project.id}/team/${m.id}`, { method: "DELETE" });
    await reloadProject(); state.notice = { type: "ok", text: "Team member deleted." }; render();
  },
  "open-leader": async () => { state.leaders = await api("/users/team-leaders"); state.modal = { type: "leader" }; render(); },
  "remove-leader": async () => {
    if (!confirm("Remove the Team Leader from this project? They will lose access.")) return;
    await api(`/projects/${state.project.id}/leader`, { method: "DELETE" });
    await reloadProject(); state.notice = { type: "ok", text: "Team Leader removed." }; render();
  },
};

/* ---------- submitters (forms) ---------- */
const nul = v => (v && String(v).trim() ? String(v).trim() : null);

const submitters = {
  "create-project": async form => {
    const d = new FormData(form), file = form.elements.transcriptFile.files[0];
    if (file && file.size > MAX_UPLOAD) throw new Error("The transcript file is larger than 5 MB.");
    const project = await post("/projects", { name: d.get("name"), goal: nul(d.get("goal")), start_date: nul(d.get("start_date")), end_date: nul(d.get("end_date")), brief: d.get("brief"), transcript: nul(d.get("transcript")) });
    let notice = { type: "ok", text: "Project created." };
    if (file) {
      try { await uploadSource(project.id, { kind: "transcript", file }); notice = { type: "ok", text: "Project created and transcript file saved." }; }
      catch (e) { notice = { type: "warn", text: "Project created, but the transcript file was rejected: " + e.message }; }
    }
    state.modal = null; await reloadProjects(); state.notice = notice; await openProject(project.id);
  },
  "edit-project": async form => {
    const d = new FormData(form);
    state.project = Object.assign(state.project, await patch(`/projects/${state.project.id}`, { name: d.get("name"), goal: nul(d.get("goal")), start_date: nul(d.get("start_date")), end_date: nul(d.get("end_date")), brief: d.get("brief") }));
    await reloadProjects(); state.modal = null; state.notice = { type: "ok", text: "Project updated." }; render();
  },
  "add-source": async form => {
    const d = new FormData(form), file = form.elements.file.files[0];
    if (file && file.size > MAX_UPLOAD) throw new Error("The file is larger than 5 MB.");
    await uploadSource(state.project.id, { kind: d.get("kind"), title: nul(d.get("title")), text: nul(d.get("text")), file });
    await reloadProject(); state.modal = null; state.notice = { type: "ok", text: "Source added." }; render();
  },
  "member": async form => {
    const d = new FormData(form), cap = parseFloat(d.get("capacity"));
    if (Number.isNaN(cap)) throw new Error("Capacity must be a number.");
    const body = { name: d.get("name"), role_title: nul(d.get("role_title")), skills: String(d.get("skills") || "").split(/[;,]/).map(s => s.trim()).filter(Boolean), capacity_hours_per_week: cap, available_from: nul(d.get("available_from")), available_to: nul(d.get("available_to")) };
    const existing = state.modal.member, base = `/projects/${state.project.id}/team`;
    if (existing) await patch(`${base}/${existing.id}`, body); else await post(base, body);
    await reloadProject(); state.modal = null; state.notice = { type: "ok", text: existing ? "Team member updated." : "Team member added." }; render();
  },
  "propose-change": async form => {
    const context = projectContext;
    const modal = state.modal;
    const request = tabRequest;
    const d = new FormData(form);
    const num = v => { const x = String(v).trim(); return x === "" ? null : Number(x); };
    const body = {
      task_id: Number(d.get("task_id")),
      title: nul(d.get("title")),
      estimate_hours: num(d.get("estimate_hours")),
      start: nul(d.get("start")),
      end: nul(d.get("end")),
      assignee_member_id: num(d.get("assignee_member_id")),
      reason: d.get("reason"),
    };
    await post(`/projects/${context.id}/changes`, body);
    if (!isCurrentProject(context) || state.modal !== modal || tabRequest !== request) return;
    state.modal = null;
    state.notice = { type: "ok", text: t("Change request submitted. Review the impact before accepting the proposal.") };
    await loadProjectTab("changes", context);
  },
  "import-csv": async form => {
    const file = form.elements.file.files[0];
    if (!file) throw new Error("Choose a CSV file.");
    const fd = new FormData(); fd.append("file", file);
    const created = await api(`/projects/${state.project.id}/team/import`, { method: "POST", body: fd });
    await reloadProject(); state.modal = null; state.notice = { type: "ok", text: `Imported ${created.length} team member(s).` }; render();
  },
  "leader": async form => {
    const d = new FormData(form);
    await api(`/projects/${state.project.id}/leader`, { method: "PUT", body: JSON.stringify({ member_id: Number(d.get("member_id")), user_email: d.get("user_email") }) });
    await reloadProject(); state.modal = null; state.notice = { type: "ok", text: "Team Leader linked to the project." }; render();
  },
  "none": async () => closeModal(),
};

app.addEventListener("click", async ev => {
  const t = ev.target.closest("[data-action]");
  if (!t || !actions[t.dataset.action]) return;
  const context = projectContext;
  try { await actions[t.dataset.action](t, ev); }
  catch (e) { if (e.message !== "unauthorized" && context === projectContext) { state.notice = { type: "error", text: e.message }; render(); } }
});

app.addEventListener("change", async ev => {
  const t = ev.target.closest("[data-action]");
  if (!t || !actions[t.dataset.action]) return;
  const context = projectContext;
  try { await actions[t.dataset.action](t, ev); }
  catch (e) { if (e.message !== "unauthorized" && context === projectContext) { state.notice = { type: "error", text: e.message }; render(); } }
});

app.addEventListener("submit", async ev => {
  const form = ev.target.closest("form[data-form]");
  if (!form) return;
  ev.preventDefault();
  const context = projectContext, modal = state.modal;
  const btn = form.querySelector('button[type="submit"]');
  if (btn) btn.disabled = true;
  try { await submitters[form.dataset.form](form); }
  catch (e) { if (e.message !== "unauthorized" && context === projectContext && modal === state.modal) { showModalError(e.message); if (btn) btn.disabled = false; } }
});

/* ---------- boot ---------- */
(async function init() {
  try {
    applyPrefs();
    state.me = await api("/auth/me");
    await reloadProjects();
    render();
    loadPf();
  } catch (e) {
    if (e.message !== "unauthorized") app.innerHTML = `<div style="max-width:480px;margin:12vh auto;font-family:system-ui"><h2>Cannot load NEXUS</h2><p>${esc(e.message)}</p><button onclick="location.reload()">Retry</button></div>`;
  }
})();

/* ===== Scope review (M4) ===== */
const REQ_TYPES = ["functional", "non_functional", "feature", "decision"];
const REQ_PRIORITIES = ["high", "medium", "low"];
const SUSPICIOUS = /ignore (all )?(the )?(previous|prior)|disregard (all )?(the )?(previous|prior)|تجاهل (كل )?التعليمات/i;

async function reloadScope(context = projectContext) {
  const { id } = context;
  const [reqs, scope, gaps] = await Promise.all([
    api(`/projects/${id}/requirements`),
    api(`/projects/${id}/scope/status`).catch(e => { if (e.message === "unauthorized") throw e; return null; }),
    api(`/projects/${id}/requirements/gaps`).catch(e => { if (e.message === "unauthorized") throw e; return null; }),
  ]);
  if (isCurrentProject(context)) Object.assign(state, { reqs, scope, gaps });
  return gaps;
}

/* M10: download the deterministic PDF report (fetch -> blob, token in header). */
async function downloadReport() {
  const res = await apiFetch(`/projects/${state.project.id}/report.pdf`); // raw Response (not JSON)
  if (!res.ok) throw new Error((await res.text()) || `HTTP ${res.status}`);
  const blob = await res.blob();
  if (!blob.size || blob.type.split(";")[0] !== "application/pdf") {
    throw new Error(t("No PDF was received. Try exporting again."));
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `nexus-report-${state.project.id}-${new Date().toISOString().slice(0, 10)}.pdf`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(a.href);
}

async function waitForJob(id, timeoutMs = 300000) {  /** Await a job until it finishes; used by the accept-all chain (throws on failure). */
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    await new Promise(r => setTimeout(r, 2500));
    const j = await api(`/jobs/${id}`);
    if (["done", "waiting_for_pm"].includes(j.status)) return j;
    if (["failed", "cancelled"].includes(j.status)) throw new Error(j.error || `job ${j.status}`);
  }
  throw new Error("the job took too long");
}

function reqCounts() {
  const c = { all: state.reqs.length, draft: 0, approved: 0, rejected: 0, unverified: 0 };
  state.reqs.forEach(r => { if (c[r.status] != null) c[r.status]++; if (!r.quote_verified) c.unverified++; });
  return c;
}
function filteredReqs() {
  const f = state.reqFilter;
  return state.reqs.filter(r => f === "all" ? true : f === "unverified" ? !r.quote_verified : r.status === f);
}

function reqCard(r) {
  const pct = Math.round((Number(r.confidence) || 0) * 100);
  const sus = SUSPICIOUS.test(r.text || "") || SUSPICIOUS.test(r.quote || "");
  const b = (txt, bg, fg) => `<span class="badge" style="background:${bg};color:${fg}">${esc(txt)}</span>`;
  const verified = r.quote_verified ? '<span class="badge green">Quote verified</span>' : b("Unverified quote", "#fff4e0", "#8a5a00");
  const warn = sus ? b("Looks like an instruction, not a requirement", "#fde8e8", "#b00020") : "";
  const status = r.status === "approved" ? '<span class="badge green">Approved</span>' : r.status === "rejected" ? b("Rejected", "#fde8e8", "#b00020") : '<span class="badge blue">Draft</span>';
  const src = r.source_id ? `<button class="btn btn-quiet btn-small" data-action="view-source" data-id="${r.source_id}">View source</button>` : '<span class="subtle">No source linked</span>';
  const act = r.status === "draft" ? `<div class="item-actions" style="margin:0"><button class="btn btn-primary btn-small" data-action="req-approve" data-id="${r.id}">Approve</button><button class="btn btn-secondary btn-small" data-action="req-edit" data-id="${r.id}">Edit</button><button class="btn btn-danger btn-small" data-action="req-reject" data-id="${r.id}">Reject</button></div>` : "";
  const question = r.clarify_question ? `<div class="row-meta" style="margin-top:6px">${b("❓ " + r.clarify_question, "#fff4e5", "#9a5b00")}</div><div class="subtle">Answer it with Edit or a decision comment — your answer reaches Agent 2.</div>` : "";
  return `<div class="project-row" style="align-items:flex-start"><div style="flex:1;min-width:0"><div class="project-title">${esc(r.text)}</div><blockquote style="margin:8px 0;padding:6px 10px;border-left:3px solid #dde5ef;font-size:13px;white-space:pre-wrap">${esc(r.quote || "No quote")}</blockquote><div class="row-meta">${status}<span class="badge">${esc(r.type)}</span>${r.priority ? `<span class="badge">${esc(r.priority)}</span>` : ""}${verified}<span class="subtle">Confidence ${pct}%</span>${warn}${src}</div>${question}${r.pm_comment ? `<div class="subtle">PM: ${esc(r.pm_comment)}</div>` : ""}</div>${act}</div>`;
}

function reqGroupHtml(mod, items) {
  const drafts = items.filter(r => r.status === "draft");
  const ids = JSON.stringify(drafts.map(r => r.id));
  const bulk = drafts.length
    ? `<div class="item-actions" style="margin:10px 0 0"><button class="btn btn-primary btn-small" data-action="req-approve-group" data-ids='${esc(ids)}'>Approve all (${drafts.length})</button><button class="btn btn-danger btn-small" data-action="req-reject-group" data-ids='${esc(ids)}'>Reject all (needs a reason)</button></div>`
    : "";
  return `<section class="card section-card" style="margin-bottom:14px"><h2 style="display:flex;align-items:center;gap:8px">${esc(mod)} <span class="badge blue">${items.length}</span></h2>${bulk}<div class="card-body" style="margin-top:${bulk ? "10" : "0"}px"><div class="project-list">${items.map(reqCard).join("")}</div></div></section>`;
}

function gapsSection() {
  const g = state.gaps;
  if (!g || g.empty) return "";
  const llm = !!(g.llm && g.llm.prompt_version); // stored LLM verdict for THIS project
  const chip = a => {
    const tip = a.note ? ` title="${esc(a.note)}"` : "";
    const mark = a.covered ? "✓" : "✗";
    const cls = a.covered ? "badge green" : 'badge" style="background:#fde8e8;color:#b00020';
    const src = a.source === "llm" ? "" : ` <span class="subtle">(keywords)</span>`;
    return `<span class="${cls}"${tip}>${mark} ${esc(a.area)}${src}</span>`;
  };
  const verdict = llm
    ? `LLM-judged${g.missing_count ? `: ${g.missing_count} area(s) nobody mentioned — good questions for the next client meeting.` : ": every standard area was genuinely covered."}`
    : `${g.missing_count} area(s) matched by keywords only. Judge meaning, not words — run the LLM analysis.`;
  const notes = g.areas.filter(a => a.note).map(a => `<div class="row-meta"><span class="badge ${a.covered ? "green" : ""}">${esc(a.area)}</span><span class="subtle">${esc(a.note)}</span></div>`).join("");
  const analyzed = llm ? `<p class="subtle" style="margin-top:8px">Analyzed ${esc(String(g.llm.analyzed_requirements))} requirement(s) with the LLM at ${esc(fmtDateTime(g.llm.created_at))} — stored for this project, survives a refresh.</p>` : "";
  return `<section class="card section-card" style="margin-top:16px"><h2 style="display:flex;align-items:center;gap:8px">Coverage gaps <span class="badge ${g.missing_count ? "" : "green"}">${g.covered_count}/${g.areas.length} covered</span>${llm ? '<span class="badge blue">LLM-judged</span>' : ""}<span style="flex:1"></span><button class="btn btn-secondary btn-small" data-action="run-gap-analysis">${llm ? "Re-analyze with LLM" : "Analyze with LLM"}</button></h2><p class="section-intro">Standard product areas vs your requirements. A missing area is a question for the review meeting, not a fact.</p><div style="display:flex;gap:6px;flex-wrap:wrap">${g.areas.map(chip).join("")}</div>${notes ? `<div class="project-list" style="margin-top:10px">${notes}</div>` : ""}<p class="subtle" style="margin-top:8px">${esc(verdict)}</p>${analyzed}</section>`;
}

function scopeView() {
  const c = reqCounts(), job = state.job, sc = state.scope;
  const running = job && ["queued", "running"].includes(job.status);
  const gate = sc ? (typeof sc.gate === "string" ? sc.gate : JSON.stringify(sc.gate)) : "unknown";
  const jobLine = job ? `<div class="callout${job.status === "failed" ? " warning" : ""}">Extraction job #${esc(job.id)}: <b>${esc(job.status)}</b> (${esc(job.progress)}%)${job.error ? "<br>" + esc(job.error) : ""}</div>` : "";
  const chips = [["all", "All", c.all], ["draft", "To review", c.draft], ["approved", "Approved", c.approved], ["rejected", "Rejected", c.rejected], ["unverified", "Unverified", c.unverified]]
    .map(f => `<button class="btn ${state.reqFilter === f[0] ? "btn-primary" : "btn-secondary"} btn-small" data-action="scope-filter" data-f="${f[0]}">${f[1]} (${f[2]})</button>`).join(" ");
  const groups = [...filteredReqs().reduce((m, r) => {
    const mod = r.module || "General";
    if (!m.has(mod)) m.set(mod, []);
    m.get(mod).push(r);
    return m;
  }, new Map())]
    .sort(([a], [b]) => (a === "General") - (b === "General") || a.localeCompare(b))
    .map(([mod, items]) => reqGroupHtml(mod, items))
    .join("");
  const canApprove = c.draft === 0 && c.all > 0;
  const chainLine = state.chain ? `<div class="callout"><b>${esc(state.chain)}</b> <span class="subtle">The whole chain is running — keep this tab open.</span></div>` : "";
  return `<div class="page-head"><div><div class="eyebrow">US02</div><h1>Scope review</h1><p>Requirements grouped by feature area. Approve a whole module in one click, or drill into any item.</p></div><div><button class="btn btn-primary" data-action="accept-all"${state.chain || c.all === 0 ? " disabled" : ""} title="Approve every draft, approve the scope, run the LLM gap analysis, then Agent 2 and Agent 3">${state.chain ? "Working..." : "✓ Accept all & run agents"}</button><button class="btn btn-secondary" data-action="run-extract"${running || state.chain ? " disabled" : ""}>${running ? "Extracting..." : "Run extraction"}</button></div></div>${chainLine}${jobLine}<div class="callout">Gate: <b>${esc(gate)}</b> · Project status: <b>${esc(sc ? sc.project_status : state.project.status)}</b></div><div style="display:flex;gap:6px;flex-wrap:wrap;margin:12px 0">${chips}</div>${groups ? groups : '<section class="card"><div class="card-body"><div class="empty"><div class="empty-icon">◈</div><h3>No requirements here</h3><p>Run the extraction, or change the filter.</p></div></div></section>'}${gapsSection()}<section class="card section-card" style="margin-top:16px"><h2>Approve scope</h2><p class="section-intro">Every requirement must be decided first.</p><div class="form-grid">${field("Comment (optional)", '<input id="scope-comment" maxlength="2000">', true)}</div><div style="display:flex;gap:8px;margin-top:12px"><button class="btn btn-primary" data-action="approve-scope"${canApprove ? "" : " disabled"}>Approve scope</button><button class="btn btn-quiet" data-action="open-gate">Re-open gate</button></div>${canApprove ? "" : `<p class="subtle">${c.all === 0 ? "Run the extraction first." : c.draft + " draft(s) still need a decision."}</p>`}</section>`;
}

function scopeModal() {
  const m = state.modal, r = m.req;
  if (m.type === "decide-req-bulk")
    return modalShell("Reject a whole module", `${m.ids.length} requirement(s) will be rejected. No dates, no stories — nothing is lost, you can re-run the extraction.`, "decide-req-bulk", field("Reason *", '<textarea name="comment" required></textarea>', true), "Reject all");
  if (m.mode === "rejected")
    return modalShell("Reject requirement", r.text, "decide-req", field("Reason *", '<textarea name="comment" required></textarea>', true), "Reject");
  const types = REQ_TYPES.includes(r.type) ? REQ_TYPES : REQ_TYPES.concat(r.type);
  const typeOpts = types.map(t => `<option value="${esc(t)}"${t === r.type ? " selected" : ""}>${esc(t)}</option>`).join("");
  const prioOpts = '<option value="">Not set</option>' + REQ_PRIORITIES.map(p => `<option value="${esc(p)}"${p === r.priority ? " selected" : ""}>${esc(p)}</option>`).join("");
  return modalShell("Edit requirement", "Your edit is saved as a PM decision.", "decide-req",
    `<div class="form-grid">${field("Requirement text *", `<textarea name="text" required minlength="3" maxlength="1000">${esc(r.text)}</textarea>`, true)}${field("Type", `<select name="type">${typeOpts}</select>`)}${field("Priority", `<select name="priority">${prioOpts}</select>`)}${field("Comment *", '<textarea name="comment" required></textarea>', true)}</div>`, "Save edit");
}

const reqById = id => state.reqs.find(r => r.id === Number(id));
const projectTabs = {
  scope: { load: reloadScope, jobKey: "job", types: ["agent1.extract"] },
  plan: { load: reloadPlan, jobKey: "planJob", types: ["agent2.plan"] },
  schedule: { load: reloadSchedule, jobKey: "scheduleJob", types: ["agent3.schedule"] },
  planreview: {
    load: (context, version) => Promise.all([reloadPlanReview(version == null, context, version ?? state.planVersionSel), reloadProject(context)]),
    jobKey: "planReviewJob", types: ["agent3.schedule", "agent4.review"],
  },
  changes: { load: reloadChanges },
  decisions: { id: "decisions", label: "Decisions", load: () => {} },
  knowledge: { id: "knowledge", label: "Knowledge Graph", load: reloadKnowledgeGraph },
};

async function loadProjectJobs(context) {
  return api(`/projects/${context.id}/jobs`).catch(e => { if (e.message === "unauthorized") throw e; return null; });
}

async function loadProjectTab(tab, context = projectContext, version = null) {
  if (!isCurrentProject(context)) return;
  const request = ++tabRequest;
  const modal = state.modal;
  const current = () => isCurrentProject(context) && request === tabRequest && state.modal === modal;
  const config = projectTabs[tab];
  try {
    if (config) await config.load(context, version);
    const jobs = current() && config?.jobKey ? await loadProjectJobs(context) : null;
    if (!current()) return;
    state.tab = tab;
    state.modal = null;
    if (jobs) {
      const active = jobs.find(job => config.types.includes(job.type) && isActiveJob(job));
      if (active) pollProjectJob(context, tab, active);
      else if (state[config.jobKey]) state[config.jobKey] = jobs.find(job => job.id === state[config.jobKey].id) || null;
    }
    render();
  } catch (e) {
    if (current()) throw e;
  }
}

function pollProjectJob(context, tab, job) {
  if (!isCurrentProject(context)) return;
  const { jobKey, load } = projectTabs[tab];
  const previous = context.polls[tab];
  if (previous?.id === job.id) return;
  if (previous) clearTimeout(previous.timer);
  const poll = { id: job.id, timer: null };
  context.polls[tab] = poll;
  state[jobKey] = job;
  const current = () => isCurrentProject(context) && context.polls[tab] === poll;
  const visible = () => current() && state.tab === tab && !isUserEditing();

  const tick = async () => {
    try {
      const updated = await api(`/jobs/${poll.id}`);
      if (!current()) return;
      state[jobKey] = updated;
      const finished = ["done", "failed", "cancelled", "waiting_for_pm"].includes(updated.status);
      if (finished && tab === "planreview") {
        if (updated.type === "agent4.review" && state.planRulesOnly) {
          state.planRulesOnly = false;
          if (updated.status === "done" && visible()) state.notice = { type: "ok", text: t("Review saved from automatic checks.") };
        }
        if (updated.type === "agent3.schedule" && updated.status === "done") {
          const jobs = await loadProjectJobs(context);
          if (!current()) return;
          const next = jobs?.find(item => item.type === "agent4.review" && isActiveJob(item));
          if (next) {
            pollProjectJob(context, tab, next);
            if (state.tab === tab && !state.modal) render();
            return;
          }
        }
      }
      if (finished && state.tab === tab) await load(context);
      if (!current()) return;
      if (visible()) render();
      if (finished) delete context.polls[tab];
      else poll.timer = setTimeout(tick, 3000);
    } catch (e) {
      if (!current()) return;
      if (e.message !== "unauthorized" && isActiveJob(state[jobKey])) {
        state[jobKey] = null;
        if (tab === "planreview") state.planRulesOnly = false;
        if (visible()) render();
      }
      delete context.polls[tab];
    }
  };
  tick();
}

Object.assign(actions, {
  "scope-filter": t => { state.reqFilter = t.dataset.f; render(); },
  "req-approve": async t => {
    await post(`/projects/${state.project.id}/requirements/${t.dataset.id}/decision`, { decision: "approved" });
    await reloadScope(); render();
  },
  "req-reject": t => { state.modal = { type: "decide-req", mode: "rejected", req: reqById(t.dataset.id) }; render(); },
  "req-edit": t => { state.modal = { type: "decide-req", mode: "modified", req: reqById(t.dataset.id) }; render(); },
  "req-approve-group": async t => {
    const ids = JSON.parse(t.dataset.ids);
    if (!ids.length || !confirm(`Approve ${ids.length} requirement(s) in this module?`)) return;
    await post(`/projects/${state.project.id}/requirements/decision`, { ids, decision: "approved" });
    await reloadScope(); state.notice = { type: "ok", text: `${ids.length} requirement(s) approved.` }; render();
  },
  "req-reject-group": t => { state.modal = { type: "decide-req-bulk", ids: JSON.parse(t.dataset.ids) }; render(); },
  "run-gap-analysis": async t => {
    t.disabled = true; t.textContent = "Analyzing...";
    try {
      const report = await post(`/projects/${state.project.id}/requirements/gaps/analyze`, {});
      state.gaps = report;
      state.notice = { type: "ok", text: "LLM coverage analysis done." };
    } finally { render(); }
  },
  "run-extract": async () => {
    if (!confirm("Run extraction? New draft requirements will be added for review.")) return;
    const context = projectContext;
    const job = await post(`/projects/${context.id}/jobs`, { type: "agent1.extract" });
    if (!isCurrentProject(context)) return;
    pollProjectJob(context, "scope", job);
    if (state.tab === "scope" && !state.modal) render();
  },
  "open-gate": async () => {
    await api(`/projects/${state.project.id}/scope/open`, { method: "POST" });
    await reloadScope(); state.notice = { type: "ok", text: "Scope gate opened." }; render();
  },
  "approve-scope": async () => {
    const el = document.getElementById("scope-comment");
    await post(`/projects/${state.project.id}/scope/approve`, { comment: el ? el.value : "" });
    await reloadProject(); await reloadScope();
    state.notice = { type: "ok", text: "Scope approved." }; render();
  },
  "accept-all": async () => {
    const context = projectContext;
    const { id } = context;
    if (!confirm(t("Approve all draft requirements and the scope, run coverage analysis, then generate and approve all draft stories and tasks? Agent 3 will build a draft plan for review. The final plan approval stays in Plan review."))) return;
    const startedTabRequest = tabRequest;
    const drafts = state.reqs.filter(r => r.status === "draft").map(r => r.id);
    const updateStep = message => {
      if (!isCurrentProject(context)) return;
      state.chain = message;
      if (state.tab === "scope" && !state.modal) render();
    };
    updateStep("Approving requirements...");
    try {
      if (drafts.length) await post(`/projects/${id}/requirements/decision`, { ids: drafts, decision: "approved" });
      updateStep("Checking the scope...");
      const scopeStatus = await api(`/projects/${id}/scope/status`);
      if (scopeStatus?.gate !== "completed") {
        updateStep("Approving the scope...");
        await post(`/projects/${id}/scope/approve`, { comment: "Accepted all requirements." });
      }
      await reloadProject(context);
      const gaps = await reloadScope(context);
      updateStep("Analyzing coverage gaps with the LLM...");
      if (!gaps?.llm?.prompt_version) {
        try {
          const report = await post(`/projects/${id}/requirements/gaps/analyze`, {});
          if (isCurrentProject(context)) state.gaps = report;
        }
        catch (e) { if (e.message === "unauthorized") throw e; }
      }
      updateStep("Running Agent 2 (stories & tasks)...");
      const j2 = await post(`/projects/${id}/jobs`, { type: "agent2.plan" });
      if (isCurrentProject(context)) state.planJob = j2;
      await waitForJob(j2.id);
      const plan = await reloadPlan(context);
      updateStep("Approving the plan drafts...");
      const sIds = plan.stories.filter(s => s.review_status === "draft").map(s => s.id);
      if (sIds.length) await post(`/projects/${id}/stories/decision`, { ids: sIds, decision: "approved" });
      const reviewed = await reloadPlan(context);
      const rejectedStories = new Set(reviewed.stories.filter(s => s.review_status === "rejected").map(s => s.id));
      const tIds = reviewed.tasks.filter(x => x.review_status === "draft" && !rejectedStories.has(x.story_id)).map(x => x.id);
      if (tIds.length) await post(`/projects/${id}/tasks/decision`, { ids: tIds, decision: "approved" });
      await reloadPlan(context);
      updateStep("Running Agent 3 (schedule)...");
      const j3 = await post(`/projects/${id}/plan/generate`, {});
      if (isCurrentProject(context)) state.scheduleJob = j3;
      const generated = await waitForJob(j3.id);
      if (!isCurrentProject(context)) return;
      state.scheduleJob = generated;
      state.chain = null;
      state.notice = { type: "ok", text: t("Agent 3 built the draft. Open Plan review to check the findings and decide on the plan.") };
      if (tabRequest === startedTabRequest && !state.modal) await loadProjectTab("planreview", context);
      else if (!state.modal) render();
    } catch (e) {
      if (!isCurrentProject(context) || e.message === "unauthorized") return;
      state.chain = null;
      state.notice = { type: "error", text: "Stopped here: " + (e.message || "unknown error") + " — you can continue manually from this step." };
      if (!state.modal) render();
    }
  },
});

Object.assign(submitters, {
  "decide-req": async form => {
    const m = state.modal, d = new FormData(form);
    const body = { decision: m.mode, comment: String(d.get("comment") || "").trim() };
    if (m.mode === "modified") {
      body.text = d.get("text"); body.type = d.get("type");
      if (d.get("priority")) body.priority = d.get("priority");
    }
    await post(`/projects/${state.project.id}/requirements/${m.req.id}/decision`, body);
    state.modal = null; await reloadScope();
    state.notice = { type: "ok", text: m.mode === "rejected" ? "Requirement rejected." : "Requirement updated." }; render();
  },
  "decide-req-bulk": async form => {
    const m = state.modal, d = new FormData(form);
    await post(`/projects/${state.project.id}/requirements/decision`, { ids: m.ids, decision: "rejected", comment: String(d.get("comment") || "").trim() });
    state.modal = null; await reloadScope();
    state.notice = { type: "ok", text: `${m.ids.length} requirement(s) rejected.` }; render();
  },
});

/* ===== Work plan / Agent 2 (M5) ===== */
async function reloadPlan(context = projectContext) {
  const { id } = context;
  const [stories, tasks, coverage, reqs] = await Promise.all([
    api(`/projects/${id}/stories`),
    api(`/projects/${id}/tasks`),
    api(`/projects/${id}/planning/coverage`),
    api(`/projects/${id}/requirements`).catch(e => { if (e.message === "unauthorized") throw e; return []; }),
  ]);
  if (isCurrentProject(context)) Object.assign(state, { stories, tasks, coverage, planReqs: reqs });
  return { stories, tasks };
}

const planBadge = s => s === "approved" ? '<span class="badge green">Approved</span>' : s === "rejected" ? '<span class="badge" style="background:#fde8e8;color:#b00020">Rejected</span>' : '<span class="badge blue">Draft</span>';
const planMatch = x => state.planFilter === "all" ? true : x.review_status === state.planFilter;
const planStoryById = id => state.stories.find(s => s.id === Number(id));
const planTaskById = id => state.tasks.find(t => t.id === Number(id));
const reqLabel = id => { const r = (state.planReqs || []).find(x => x.id === id); return r ? r.text : "Requirement #" + id; };
const taskLabel = id => { const t = planTaskById(id); return t ? t.title : "Task #" + id; };

function planTaskRow(t) {
  const deps = (t.depends_on || []).map(id => `<span class="badge">${esc(taskLabel(id))}</span>`).join(" ");
  const actions = t.review_status === "draft"
    ? `<div class="item-actions" style="margin:0"><button class="btn btn-primary btn-small" data-action="task-approve" data-id="${t.id}">Approve</button><button class="btn btn-secondary btn-small" data-action="task-edit" data-id="${t.id}">Edit</button><button class="btn btn-danger btn-small" data-action="task-reject" data-id="${t.id}">Reject</button></div>`
    : t.review_status === "approved"
      ? `<div class="item-actions" style="margin:0"><button class="btn btn-secondary btn-small" data-action="modal-change" data-id="${t.id}">${tr("Change…")}</button></div>`
      : "";
  const order = t.plan_order ? `<span class="badge">Step ${esc(t.plan_order)}</span>` : "";
  const critical = t.is_critical ? '<span class="badge" style="background:#fff4e5;color:#9a5b00">Critical path</span>' : "";
  return `<div class="project-row" style="align-items:flex-start"><div style="flex:1;min-width:0"><div class="project-title">${esc(t.title)} ${planBadge(t.review_status)}${critical}</div><div class="row-meta">${order}<span class="badge">${esc(t.estimate_hours)} h</span><span class="badge">${esc(t.status)}</span><span class="subtle">Confidence ${Math.round((Number(t.confidence) || 0) * 100)}%</span>${deps ? `<span class="subtle">Depends on:</span> ${deps}` : ""}</div>${t.rationale ? `<div class="subtle">Why: ${esc(t.rationale)}</div>` : ""}${t.pm_comment ? `<div class="subtle">PM: ${esc(t.pm_comment)}</div>` : ""}</div>${actions}</div>`;
}

function planStoryCard(s) {
  const tasks = state.tasks.filter(t => t.story_id === s.id && planMatch(t));
  const criteria = (s.acceptance_criteria || []).map(c => `<li>${esc(c)}</li>`).join("");
  const actions = s.review_status === "draft"
    ? `<div class="item-actions" style="margin:8px 0 0"><button class="btn btn-primary btn-small" data-action="story-approve" data-id="${s.id}">Approve</button><button class="btn btn-secondary btn-small" data-action="story-edit" data-id="${s.id}">Edit</button><button class="btn btn-danger btn-small" data-action="story-reject" data-id="${s.id}">Reject</button></div>`
    : "";
  const order = s.plan_order ? `<span class="badge">Order ${esc(s.plan_order)}</span>` : "";
  const taskBlock = tasks.length ? `<div class="project-list" style="margin-top:10px">${tasks.map(planTaskRow).join("")}</div>` : '<p class="subtle" style="margin:10px 0 0">No tasks under this story (or hidden by the filter).</p>';
  return `<div class="project-row" style="display:block;align-items:stretch"><div class="project-title">${esc(s.text)} ${planBadge(s.review_status)}</div><div class="row-meta">${order}<span class="badge">Requirement #${s.requirement_id}</span><span class="subtle">Confidence ${Math.round((Number(s.confidence) || 0) * 100)}%</span></div><div class="subtle">${esc(reqLabel(s.requirement_id))}</div>${criteria ? `<ul style="margin:8px 0 0 18px;font-size:13px">${criteria}</ul>` : ""}${actions}${taskBlock}</div>`;
}

function coverageSection(c) {
  const gaps = [];
  if (c.requirements_without_story.length) gaps.push(`${c.requirements_without_story.length} approved requirement(s) without a story: ${c.requirements_without_story.map(id => "#" + id).join(", ")}`);
  if (c.stories_without_tasks.length) gaps.push(`${c.stories_without_tasks.length} story(ies) without tasks: ${c.stories_without_tasks.map(id => "#" + id).join(", ")}`);
  if (c.tasks_without_estimate.length) gaps.push(`${c.tasks_without_estimate.length} task(s) without a valid estimate: ${c.tasks_without_estimate.map(id => "#" + id).join(", ")}`);
  if (c.dependency_cycles.length) gaps.push(`Dependency cycle(s): ${c.dependency_cycles.map(x => x.join(" → ")).join("; ")}`);
  const gapHtml = gaps.length ? `<div class="callout warning">${gaps.map(esc).join("<br>")}</div>` : '<div class="callout">Every approved requirement has a story, every story has a task, and no dependency cycle exists.</div>';
  return `<section class="card section-card"><h2>Coverage <span class="badge ${c.clean ? "green" : ""}">${c.clean ? "Clean" : "Needs review"}</span></h2><p class="section-intro">Deterministic checks over the saved plan. Nothing here is produced by the LLM.</p><div class="keyvals">${kv("Approved requirements", c.approved_requirements)}${kv("Stories", c.stories + " · " + c.approved_stories + " approved · " + c.unreviewed_stories + " to review")}${kv("Tasks", c.tasks + " · " + c.approved_tasks + " approved · " + c.unreviewed_tasks + " to review")}${kv("Total estimate", c.total_estimate_hours + " h")}</div>${gapHtml}</section>`;
}

function planView() {
  const c = state.coverage || { approved_requirements: 0, requirements_without_story: [], stories: 0, approved_stories: 0, unreviewed_stories: 0, stories_without_tasks: [], tasks: 0, approved_tasks: 0, unreviewed_tasks: 0, tasks_without_estimate: [], total_estimate_hours: 0, dependency_cycles: [], clean: false };
  const job = state.planJob;
  const running = job && ["queued", "running"].includes(job.status);
  const plannable = ["planning", "plan_review"].includes(state.project.status);
  const jobLine = job ? `<div class="callout${job.status === "failed" ? " warning" : ""}">Planning job #${esc(job.id)}: <b>${esc(job.status)}</b> (${esc(job.progress)}%)${job.error ? "<br>" + esc(job.error) : ""}</div>` : "";
  const counts = { all: state.stories.length, draft: 0, approved: 0, rejected: 0 };
  state.stories.forEach(s => { if (counts[s.review_status] != null) counts[s.review_status]++; });
  const chips = [["all", "All", counts.all], ["draft", "To review", counts.draft], ["approved", "Approved", counts.approved], ["rejected", "Rejected", counts.rejected]]
    .map(f => `<button class="btn ${state.planFilter === f[0] ? "btn-primary" : "btn-secondary"} btn-small" data-action="plan-filter" data-f="${f[0]}">${f[1]} (${f[2]})</button>`).join(" ");
  const stories = state.stories.filter(planMatch);
  const list = stories.map(planStoryCard).join("");
  const hint = !plannable ? `<p class="subtle">Agent 2 only runs after the scope is approved (project status: ${esc(state.project.status)}).</p>` : "";
  return `<div class="page-head"><div><div class="eyebrow">US03</div><h1>Work plan</h1><p>Stories and tasks generated from approved requirements. The PM reviews every draft before it becomes the plan.</p></div><div><button class="btn btn-primary" data-action="plan-approve-all"${state.chain ? " disabled" : ""} title="Approve every draft story and task in one transaction each">Approve all drafts</button><button class="btn btn-secondary" data-action="run-plan"${running || !plannable ? " disabled" : ""}>${running ? "Planning..." : "Run Agent 2"}</button>${hint}</div></div>${jobLine}${coverageSection(c)}<div class="page-head" style="margin-top:18px"><div><h1 style="font-size:18px">Stories & tasks</h1><p>Approve, edit or reject every draft. Your decisions survive an Agent 2 re-run.</p></div></div><div style="display:flex;gap:6px;flex-wrap:wrap;margin:12px 0">${chips}</div><section class="card"><div class="card-body">${list ? `<div class="project-list">${list}</div>` : '<div class="empty"><div class="empty-icon">◈</div><h3>No stories yet</h3><p>Approve the scope, then run Agent 2.</p></div>'}</div></section>`;
}

function planModal() {
  const m = state.modal, x = m.item;
  if (m.type === "decide-story") {
    if (m.mode === "rejected")
      return modalShell("Reject story", x.text, "decide-story", field("Reason *", '<textarea name="comment" required></textarea>', true), "Reject");
    return modalShell("Edit story", "Your edit is saved as a PM decision and approves this story.", "decide-story",
      `<div class="form-grid">${field("Story *", `<textarea name="text" required minlength="10" maxlength="500">${esc(x.text)}</textarea>`, true)}${field("Acceptance criteria * (one per line)", `<textarea name="criteria" required>${esc((x.acceptance_criteria || []).join("\n"))}</textarea>`, true)}${field("Comment *", '<textarea name="comment" required></textarea>', true)}</div>`, "Save & approve");
  }
  if (m.mode === "rejected")
    return modalShell("Reject task", x.title, "decide-task", field("Reason *", '<textarea name="comment" required></textarea>', true), "Reject");
  return modalShell("Edit task", "Your edit is saved as a PM decision and approves this task.", "decide-task",
    `<div class="form-grid">${field("Task title *", `<input name="title" required minlength="5" maxlength="200" value="${esc(x.title)}">`)}${field("Estimate (hours) *", `<input name="estimate_hours" type="number" min="0.5" max="80" step="0.5" required value="${esc(x.estimate_hours)}">`)}${field("Comment *", '<textarea name="comment" required></textarea>', true)}</div>`, "Save & approve");
}

Object.assign(actions, {
  "plan-filter": t => { state.planFilter = t.dataset.f; render(); },
  "story-approve": async t => {
    await post(`/projects/${state.project.id}/stories/${t.dataset.id}/decision`, { decision: "approved" });
    await reloadPlan(); state.notice = { type: "ok", text: "Story approved." }; render();
  },
  "story-edit": t => { state.modal = { type: "decide-story", mode: "modified", item: planStoryById(t.dataset.id) }; render(); },
  "story-reject": t => { state.modal = { type: "decide-story", mode: "rejected", item: planStoryById(t.dataset.id) }; render(); },
  "task-approve": async t => {
    await post(`/projects/${state.project.id}/tasks/${t.dataset.id}/decision`, { decision: "approved" });
    await reloadPlan(); state.notice = { type: "ok", text: "Task approved." }; render();
  },
  "task-edit": t => { state.modal = { type: "decide-task", mode: "modified", item: planTaskById(t.dataset.id) }; render(); },
  "task-reject": t => { state.modal = { type: "decide-task", mode: "rejected", item: planTaskById(t.dataset.id) }; render(); },
  "run-plan": async () => {
    if (!confirm("Run Agent 2? New draft stories and tasks will be generated from the approved requirements. PM decisions are kept.")) return;
    const context = projectContext;
    const job = await post(`/projects/${context.id}/jobs`, { type: "agent2.plan" });
    if (!isCurrentProject(context)) return;
    pollProjectJob(context, "plan", job);
    if (state.tab === "plan" && !state.modal) render();
  },
  "plan-approve-all": async () => {
    const context = projectContext;
    const { id } = context;
    const sIds = state.stories.filter(s => s.review_status === "draft").map(s => s.id);
    if (!sIds.length && !state.tasks.some(x => x.review_status === "draft")) { state.notice = { type: "ok", text: "Nothing to approve — every story and task is decided." }; render(); return; }
    if (!confirm(`Approve all draft stories (${sIds.length}) and their draft tasks in one go?`)) return;
    if (sIds.length) await post(`/projects/${id}/stories/decision`, { ids: sIds, decision: "approved" });
    const { stories, tasks } = await reloadPlan(context);
    const rejectedStories = new Set(stories.filter(s => s.review_status === "rejected").map(s => s.id));
    const tIds = tasks.filter(x => x.review_status === "draft" && !rejectedStories.has(x.story_id)).map(x => x.id);
    if (tIds.length) await post(`/projects/${id}/tasks/decision`, { ids: tIds, decision: "approved" });
    await reloadPlan(context);
    if (!isCurrentProject(context) || state.tab !== "plan" || state.modal) return;
    state.notice = { type: "ok", text: t("Draft stories and tasks approved. Run Agent 3 to build the plan for review.") };
    render();
  },
});

Object.assign(submitters, {
  "decide-story": async form => {
    const m = state.modal, d = new FormData(form);
    const body = { decision: m.mode, comment: String(d.get("comment") || "").trim() };
    if (m.mode === "modified") {
      body.text = String(d.get("text") || "").trim();
      body.acceptance_criteria = String(d.get("criteria") || "").split("\n").map(x => x.trim()).filter(Boolean);
    }
    await post(`/projects/${state.project.id}/stories/${m.item.id}/decision`, body);
    state.modal = null; await reloadPlan();
    state.notice = { type: "ok", text: m.mode === "rejected" ? "Story rejected." : "Story edited and approved." }; render();
  },
  "decide-task": async form => {
    const m = state.modal, d = new FormData(form);
    const body = { decision: m.mode, comment: String(d.get("comment") || "").trim() };
    if (m.mode === "modified") {
      body.title = String(d.get("title") || "").trim();
      body.estimate_hours = Number(d.get("estimate_hours"));
    }
    await post(`/projects/${state.project.id}/tasks/${m.item.id}/decision`, body);
    state.modal = null; await reloadPlan();
    state.notice = { type: "ok", text: m.mode === "rejected" ? "Task rejected." : "Task edited and approved." }; render();
  },
});

/* ===== Schedule / Agent 3 (M6.1) ===== */
async function reloadSchedule(context = projectContext) {
  const { id } = context;
  const [draft, tasks] = await Promise.all([
    api(`/projects/${id}/scheduling`).catch(e => { if (e.message === "unauthorized") throw e; return null; }),
    api(`/projects/${id}/tasks`),
  ]);
  if (isCurrentProject(context)) Object.assign(state, { schedule: draft, tasks });
}

const estimateBadge = s => s === "llm" ? '<span class="badge blue">LLM</span>' : s === "pm" ? '<span class="badge green">PM</span>' : '<span class="badge">Hours→days</span>';
const memberName = id => { const m = state.team.find(x => String(x.id) === String(id)); return m ? m.name : null; };

function scheduleTaskRow(t, titles) {
  const assignee = t.assignee_id ? memberName(t.assignee_id) : null;
  const critical = t.is_critical ? '<span class="badge" style="background:#fff4e5;color:#9a5b00">Critical</span>' : "";
  const float = t.total_float > 0 ? `<span class="subtle">Float: ${esc(t.total_float)} working day${t.total_float === 1 ? "" : "s"}</span>` : '<span class="subtle">Float: 0 (critical)</span>';
  return `<div class="project-row"><div style="flex:1;min-width:0"><div class="project-title">${esc(titles[t.id] || t.title || "Task #" + t.id)} ${critical}</div><div class="row-meta"><span class="badge">${esc(fmtDate(t.start_date))} → ${esc(fmtDate(t.end_date))}</span><span class="badge">${esc(t.duration_days)} working day${t.duration_days === 1 ? "" : "s"}</span><span class="badge">${esc(assignee || "Unassigned")}</span>${float}</div></div></div>`;
}

function conflictRow(c, titles) {
  const tasks = c.task_ids.map(id => titles[id] || "Task #" + id).join(", ");
  const ratio = c.overload_ratio != null ? ` · peak ${(Number(c.overload_ratio) * 100).toFixed(0)}% of capacity` : "";
  return `<div class="project-row"><div><div class="project-title"><span class="badge" style="background:#fde8e8;color:#b00020">${esc(c.kind === "overallocation" ? "Overallocation" : "Outside availability")}</span> ${esc(memberName(c.assignee_id) || c.assignee_id)}</div><div class="row-meta"><span class="subtle">${esc(tasks)}</span><span class="subtle">${esc(fmtDate(c.start_date))} → ${esc(fmtDate(c.end_date))}</span><span class="subtle">${esc(c.working_days)} working day${c.working_days === 1 ? "" : "s"}${ratio}</span></div></div></div>`;
}

/* ---------- M9 Gantt + delivery tracking (approved, dated tasks only) ---------- */
function ganttView() {
  const T = t; // translation alias (the map callback shadows `t` with a task)
  const rows = state.tasks
    .filter(t => t.review_status === "approved" && t.start && t.end)
    .sort((a, b) => (a.start < b.start ? -1 : a.start > b.start ? 1 : a.id - b.id));
  if (!rows.length) return "";
  const DAY = 86400000;
  const at = v => Date.parse(v + "T00:00:00Z");
  const shift = (v, days) => new Date(at(v) + days * DAY).toISOString().slice(0, 10);
  const now = new Date();
  const today = now.getFullYear() + "-" + String(now.getMonth() + 1).padStart(2, "0") + "-" + String(now.getDate()).padStart(2, "0");
  const min = rows.reduce((m, t) => t.start < m ? t.start : m, rows[0].start);
  const max = rows.reduce((m, t) => t.end > m ? t.end : m, rows[0].end);
  // End dates are inclusive: the chart must cover min .. max+1 so a task on the
  // last day still gets a full slot instead of a 2% sliver at the edge.
  const span = Math.max(DAY, at(shift(max, 1)) - at(min));
  const pos = v => Math.max(0, Math.min(100, 100 * (at(v) - at(min)) / span));
  const doneH = rows.reduce((n, t) => n + Number(t.estimate_hours || 0) * (t.status === "done" ? 1 : (t.progress_pct || 0) / 100), 0);
  const totalH = rows.reduce((n, t) => n + Number(t.estimate_hours || 0), 0);
  const overall = totalH ? Math.round(100 * doneH / totalH) : 0;
  const todayPos = today >= min && today <= max ? pos(today) : null;
  const nameOf = task => { const m = state.team.find(x => x.id === task.assignee_member_id); return m ? m.name : t("Not assigned"); };

  const rowsHtml = rows.map(task => {
    const t = task;
    const left = pos(t.start), width = Math.max(0.8, pos(shift(t.end, 1)) - left);
    const pct = t.status === "done" ? 100 : (t.progress_pct || 0);
    const overdue = t.end < today && t.status !== "done";
    const cls = t.status === "done" ? "done" : t.is_critical ? "critical" : "";
    return `<div class="pf-gantt-row${overdue ? " overdue" : ""}">
  <div class="pf-gantt-label">
    <span class="project-title" title="${esc(t.title)}">${esc(t.title)}${t.is_critical ? ' <span class="badge red">CP</span>' : ""}${overdue ? ' <span class="badge red">' + T("Overdue") + '</span>' : ""}</span>
    <span class="row-meta"><span class="badge ${t.status === "done" ? "green" : t.status === "in_progress" ? "blue" : ""}">${T(DELIVERY_STATUS[t.status] || t.status)}</span><span class="subtle">${esc(fmtDate(t.start))} → ${esc(fmtDate(t.end))}</span><span class="subtle">${esc(nameOf(t))}</span></span>
  </div>
  <div class="pf-gantt-track">
    <div class="pf-gantt-bar ${cls}" style="margin-inline-start:${left}%;width:${width}%">
      <span class="pf-gantt-fill" style="width:${pct}%"></span>
      <span class="pf-gantt-pct">${pct}%</span>
    </div>
    ${todayPos != null ? '<span class="pf-gantt-today" style="inset-inline-start:' + todayPos + '%"></span>' : ""}
  </div>
  <div class="pf-gantt-actions">
    <button class="btn btn-secondary btn-small" data-action="task-status" data-id="${t.id}" data-status="todo"${t.status === "todo" ? " disabled" : ""}>${T("Todo")}</button>
    <button class="btn btn-secondary btn-small" data-action="task-status" data-id="${t.id}" data-status="in_progress"${t.status === "in_progress" ? " disabled" : ""}>${T("▶ Start")}</button>
    <button class="btn btn-primary btn-small" data-action="task-status" data-id="${t.id}" data-status="done"${t.status === "done" ? " disabled" : ""}>${T("Done")}</button>
    <input class="pf-progress-input" type="number" min="0" max="100" value="${pct}" data-progress-input="${t.id}" title="${T("Progress %")}">
    <button class="btn btn-secondary btn-small" data-action="task-progress" data-id="${t.id}" title="${T("Set in-progress percent")}">%</button>
  </div>
</div>`;
  }).join("");

  const chips = `<div class="pf-chips">${pfChip(overall + "%", t("Overall progress (hours-weighted)"), overall >= 100 ? "ok" : "")}${pfChip(rows.filter(t => t.status === "done").length + "/" + rows.length, t("Tasks done"), "")}${pfChip(rows.filter(t => t.status === "in_progress").length, t("In progress"), "")}${pfChip(rows.filter(t => t.end < today && t.status !== "done").length, t("Overdue"), "")}</div>`;
  return `<section class="card section-card"><h2>${t("Gantt — delivery tracking")}</h2>
  <p class="section-intro">${t("Approved, dated tasks only. Todo = 0%, Done = 100%; the PM records execution — agents never do.")}</p>
  ${chips}
  <div class="pf-gantt">${rowsHtml}</div>
</section>`;
}

const DELIVERY_STATUS = { todo: "To do", in_progress: "In progress", done: "Done" };

/* ---------- M11 change management (approved-task edits as formal change requests) ---------- */
async function reloadChanges(context = projectContext) {
  const { id } = context;
  const [changes, tasks] = await Promise.all([
    api(`/projects/${id}/changes`),
    api(`/projects/${id}/tasks`),
  ]);
  if (isCurrentProject(context)) Object.assign(state, { changes, tasks });
}

const CHANGE_FIELD_LABEL = { title: "Title", estimate_hours: "Estimate (h)", start: "Start", end: "End", assignee_member_id: "Assignee" };
const CHANGE_PUBLICATION = {
  pending: ["Awaiting plan approval", "blue"],
  published: ["Published", "green"],
  rejected: ["Draft plan rejected", "red"],
  superseded: ["Draft plan superseded", ""],
};

function changeView() {
  const list = state.changes || [];
  const open = list.filter(c => c.status === "draft");
  const high = open.filter(c => c.impact?.severity === "high");
  const pending = list.filter(c => c.publication_status === "pending");
  const applied = list.filter(c => c.publication_status === "published" || (c.status === "approved" && c.publication_status == null));
  const memberName = id => { const m = state.team.find(x => x.id === id); return m ? m.name : "#" + id; };
  const fmtVal = (k, v) => k === "assignee_member_id" ? (v == null ? "—" : memberName(v)) : (v == null ? "—" : String(v));

  const cards = list.map(c => {
    const p = c.payload || {}, imp = c.impact || {};
    const task = state.tasks.find(t => t.id === c.target_task_id);
    const title = task?.title || p.before?.title || t("Task") + (c.target_task_id ? ` #${c.target_task_id}` : "");
    const diffs = Object.keys(p.after || {}).map(k =>
      `<tr><td style="padding:3px 8px;border-top:1px solid var(--line)">${t(CHANGE_FIELD_LABEL[k] || k)}</td><td style="padding:3px 8px;border-top:1px solid var(--line);color:var(--ink-soft)">${esc(fmtVal(k, (p.before || {})[k]))}</td><td style="padding:3px 8px;border-top:1px solid var(--line)">→</td><td style="padding:3px 8px;border-top:1px solid var(--line);font-weight:700">${esc(fmtVal(k, p.after[k]))}</td></tr>`
    ).join("");
    const sev = imp.severity === "high" ? '<span class="badge red">High impact</span>' : imp.severity === "medium" ? '<span class="badge blue">Medium impact</span>' : '<span class="badge green">Low impact</span>';
    const impacts = (imp.impacts || []).map(i => `<div class="row-meta"><span class="subtle">• ${esc(i.message)}</span></div>`).join("");
    const [label, color] = c.status === "draft" ? ["Proposed", "blue"] : c.status === "rejected" ? ["Proposal rejected", "red"] : CHANGE_PUBLICATION[c.publication_status] || ["Applied", "green"];
    const linkedVersion = c.plan_version == null ? "" : `<span class="subtle">${t("Plan")} v${esc(c.plan_version)}</span>`;
    const decided = c.status === "draft"
      ? `<div class="item-actions" style="margin-top:8px"><button class="btn btn-primary btn-small" data-action="change-decide-4" data-id="${esc(c.id)}" data-decision="approve">${t("Approve")}</button><button class="btn btn-secondary btn-small" data-action="change-decide-4" data-id="${esc(c.id)}" data-decision="edit_accept">${t("Edit & Accept")}</button><button class="btn btn-danger btn-small" data-action="change-decide-4" data-id="${esc(c.id)}" data-decision="rejected">${t("Reject")}</button><button class="btn btn-quiet btn-small" data-action="change-decide-4" data-id="${esc(c.id)}" data-decision="request_info">${t("Request Info")}</button></div>`
      : c.publication_status === "pending" && c.plan_version != null
        ? `<div class="item-actions" style="margin-top:8px"><button class="btn btn-primary btn-small" data-action="tab" data-tab="planreview" data-version="${esc(c.plan_version)}">${t("Review plan")}</button></div>`
        : "";
    return `<div class="pf-card"><div style="display:flex;gap:12px;align-items:flex-start;flex:1;min-width:0"><div style="flex:1;min-width:0">
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap"><span class="project-title">${esc(title)}</span><span class="badge ${color}">${t(label)}</span>${sev}</div>
      <div class="row-meta"><span class="subtle">${t("Change request")} #${esc(c.id)}</span>${linkedVersion}</div>
      <div class="row-meta"><span class="subtle">${esc(c.reason)}</span></div>
      ${c.publication_status === "pending" ? `<p class="subtle">${t("The proposal is accepted. The current plan stays live while this version awaits approval.")}</p>` : ""}
      <table style="border-collapse:collapse;margin:6px 0;font-size:13px"><tbody>${diffs}</tbody></table>
      ${impacts}
      <div class="row-meta"><span class="subtle">${esc(c.created_by)} · ${esc(fmtDateTime(c.created_at))}</span>${c.reviewed_at ? `<span class="subtle">${t("Decided")} ${esc(fmtDateTime(c.reviewed_at))}</span>` : ""}</div>
    </div></div>${decided}</div>`;
  }).join("");

  const chips = `<div class="pf-chips">${pfChip(open.length, t("Proposed changes"), open.length ? "warn" : "ok")}${pfChip(high.length, t("High impact"), high.length ? "bad" : "ok")}${pfChip(pending.length, t("Awaiting plan approval"), pending.length ? "warn" : "")}${pfChip(applied.length, t("Applied"), "")}</div>`;
  const empty = `<div class="empty"><div class="empty-icon">✎</div><h3>${t("No change requests")}</h3><p>${t("Propose a task change from the Work plan to see its impact.")}</p></div>`;
  return `<div class="page-head"><div><h1>${t("Changes")}</h1><p>${t("Accept a proposal to create a draft plan. Approve the draft in Plan review to publish the changes.")}</p></div></div>${chips}<section class="card"><div class="card-body">${list.length ? `<div class="project-list">${cards}</div>` : empty}</div></section>${isPM() ? rebuildPmControlsHtml() : ""}`;
}

function proposeChangeModal(task) {
  const opts = state.team.map(m => `<option value="${m.id}"${m.id === task.assignee_member_id ? " selected" : ""}>${esc(m.name)}</option>`).join("");
  const dv = v => v ? esc(String(v).slice(0, 10)) : "";
  return modalShell(t("Propose a change"), t("Propose edits to this approved task and review their impact. Accepting the proposal creates a draft plan for approval."),
    "propose-change",
    `<div class="form-grid">
      <input type="hidden" name="task_id" value="${task.id}">
      ${field(t("Title"), `<input name="title" minlength="5" maxlength="200" value="${esc(task.title)}">`)}
      ${field(t("Estimate (h)"), `<input name="estimate_hours" type="number" step="0.5" min="0.5" max="500" value="${esc(String(task.estimate_hours))}">`)}
      ${field(t("Start date"), `<input name="start" type="date" value="${dv(task.start)}">`)}
      ${field(t("End date"), `<input name="end" type="date" value="${dv(task.end)}">`)}
      ${field(t("Assignee"), `<select name="assignee_member_id"><option value="">${t("Not assigned")}</option>${opts}</select>`)}
      ${field(t("Why this change *"), '<textarea name="reason" required minlength="5" maxlength="2000"></textarea>', true)}
    </div>`, t("Propose with impact analysis"));
}

function scheduleView() {
  const d = state.schedule;
  const job = state.scheduleJob;
  const running = job && ["queued", "running"].includes(job.status);
  const schedulable = ["planning", "plan_review", "active"].includes(state.project.status) && state.tasks.some(t => t.review_status === "approved");
  const jobLine = job ? `<div class="callout${job.status === "failed" ? " warning" : ""}">Scheduling job #${esc(job.id)}: <b>${esc(job.status)}</b> (${esc(job.progress)}%)${job.error ? "<br>" + esc(job.error) : ""}</div>` : "";
  const hint = !schedulable ? `<p class="subtle">Agent 3 needs the work plan approved: review the plan tasks first (project status: ${esc(state.project.status)}).</p>` : "";

  const head = `<div class="page-head"><div><h1>Schedule</h1><p>Track delivery and preview the schedule calculated by Agent 3. Use Plan review to approve proposed dates.</p></div><div><div class="item-actions" style="margin:0"><button class="btn btn-primary" data-action="tab" data-tab="planreview">Review plan</button><button class="btn btn-secondary" data-action="run-schedule"${running || !schedulable ? " disabled" : ""}>${running ? "Scheduling..." : "Run Agent 3"}</button></div>${hint}</div></div>`;
  const liveGantt = ganttView();
  if (!d) return `${head}${jobLine}${liveGantt}<section class="card"><div class="card-body"><div class="empty"><div class="empty-icon">◷</div><h3>No schedule preview</h3><p>Run Agent 3 after approving the work plan tasks to generate a preview.</p></div></div></section>`;

  const p = d.payload || {};
  const schedule = p.schedule || { tasks: [], critical_path: [], project_start: d.project_start, project_end: d.project_end, total_duration_days: d.total_duration_days };
  const titles = {};
  schedule.tasks.forEach(t => { titles[t.id] = t.title || state.tasks.find(x => String(x.id) === String(t.id))?.title || "Task #" + t.id; });
  const conflicts = p.conflicts || [];
  const capacity = p.capacity || { members: [], total_available_hours: 0, total_assigned_hours: 0 };
  const explanation = p.explanation || {};
  const planVersion = d.plan_version == null ? "" : ` <span class="subtle">v${esc(d.plan_version)}</span> ${pvBadge(d.review_status)}`;

  const chain = (schedule.critical_path || []).map(id => esc(titles[id] || id)).join(' <span class="subtle">→</span> ');
  const taskRows = schedule.tasks.map(t => scheduleTaskRow(t, titles)).join("");
  const conflictRows = conflicts.map(c => conflictRow(c, titles)).join("");
  const capacityRows = (capacity.members || []).map(m => {
    const util = m.utilization == null ? "—" : Math.round(Number(m.utilization) * 100) + "%";
    const avail = m.available_days ? `${esc(m.available_days)} days · ${esc(Math.round(Number(m.available_hours)))} h available` : "No availability in this window";
    return `<div class="project-row"><div><div class="project-title">${esc(m.name || m.member_id)} ${m.is_overloaded ? '<span class="badge" style="background:#fde8e8;color:#b00020">Overloaded</span>' : ""}</div><div class="row-meta"><span class="badge">${esc(m.hours_per_day)} h/day</span><span class="badge">Utilization ${esc(util)}</span><span class="subtle">${avail}</span><span class="subtle">${esc(Math.round(Number(m.assigned_hours)))} h assigned</span></div></div></div>`;
  }).join("");
  const estimateRows = (p.estimates || []).map(e => {
    const planned = schedule.tasks.find(task => String(task.id) === String(e.task_id));
    const hours = planned && "estimate_hours" in planned ? planned.estimate_hours
      : state.tasks.find(task => String(task.id) === String(e.task_id))?.estimate_hours;
    return `<div class="project-row"><div><div class="project-title">${esc(titles[e.task_id] || "Task #" + e.task_id)} ${estimateBadge(e.source)}</div><div class="row-meta"><span class="badge">${esc(e.duration_days)} working day${e.duration_days === 1 ? "" : "s"}</span>${hours != null ? `<span class="subtle">${esc(hours)} h estimate</span>` : ""}${e.rationale ? `<span class="subtle">Why: ${esc(e.rationale)}</span>` : ""}</div></div></div>`;
  }).join("");
  const explainLines = [explanation.summary, explanation.critical_path].filter(Boolean).map(x => `<p style="margin:6px 0">${esc(x)}</p>`).join("");
  const explainList = (explanation.conflicts || []).concat(explanation.estimates || []).map(x => `<li>${esc(x)}</li>`).join("");
  const explainSource = explanation.source === "template" ? '<span class="badge">Template wording</span>' : explanation.source === "llm" ? '<span class="badge blue">LLM wording</span>' : "";
  const explainIntro = p.change_request_id != null
    ? "The schedule explanation uses the dates and resource calculations for this change request."
    : explanation.source === "template"
      ? "Deterministic template (the LLM was unavailable)."
      : "Written by the LLM from numbers the code computed.";

  return `${head}${jobLine}${liveGantt}
<div class="grid two-col">
  <section class="card section-card"><h2>Agent 3 schedule preview${planVersion}</h2><p class="section-intro">The preview uses the critical path method with a Friday–Saturday weekend.</p>
    <div class="keyvals">${kv("Project start", fmtDate(schedule.project_start))}${kv("Project end", fmtDate(schedule.project_end))}${kv("Total duration", schedule.total_duration_days + " working days")}${kv("Tasks scheduled", String(schedule.tasks.length))}${kv("Conflicts", String(conflicts.length))}</div>
  </section>
  <section class="card section-card"><h2>Why this schedule ${explainSource}</h2><p class="section-intro">${esc(explainIntro)}</p>
    ${explainLines || '<p class="subtle">No explanation stored.</p>'}${explainList ? `<ul style="margin:8px 0 0 18px;font-size:13px">${explainList}</ul>` : ""}
    <p class="subtle" style="margin-top:10px">${t("Preview generated")} ${esc(fmtDateTime(d.created_at))}</p>
  </section>
</div>
<section class="card section-card"><h2>Critical path</h2><p class="section-intro">One representative chain with zero float. Any delay here moves the project end.</p>
  ${chain ? `<p style="margin:4px 0">${chain}</p>` : '<p class="subtle">No critical chain stored.</p>'}
</section>
<section class="card section-card"><h2>Tasks (${schedule.tasks.length})</h2><div class="card-body"><div class="project-list">${taskRows}</div></div></section>
<section class="card section-card"><h2>Resource conflicts</h2>${conflicts.length ? `<div class="card-body"><div class="project-list">${conflictRows}</div></div>` : '<div class="card-body"><div class="callout">No resource conflicts: nobody is overallocated and every task fits its assignee availability.</div></div>'}</section>
<section class="card section-card"><h2>Team capacity</h2><div class="card-body"><div class="project-list">${capacityRows || '<div class="empty"><div class="empty-icon">☺</div><h3>No members</h3><p>Add team members to see capacity.</p></div>'}</div></div></section>
<section class="card section-card"><h2>How durations were estimated</h2><p class="section-intro">PM duration &gt; hours→days conversion &gt; LLM initial estimate (validated by code).</p><div class="card-body"><div class="project-list">${estimateRows}</div></div></section>`;
}

Object.assign(actions, {
  "run-schedule": async () => {
    if (!confirm(t("Run Agent 3? It generates a schedule preview and a draft for Plan review."))) return;
    const context = projectContext;
    const job = await post(`/projects/${context.id}/plan/generate`, {});
    if (!isCurrentProject(context)) return;
    pollProjectJob(context, "schedule", job);
    if (state.tab === "schedule" && !state.modal) render();
  },
  "task-status": async el => {
    const context = projectContext;
    const id = el.dataset.id, status = el.dataset.status;
    await patch(`/projects/${context.id}/tasks/${id}/progress`, { status });
    await reloadSchedule(context);
    if (!isCurrentProject(context) || state.tab !== "schedule" || state.modal) return;
    state.notice = { type: "ok", text: status === "done" ? "Task done — 100% recorded." : status === "todo" ? "Task reset to to-do (0%)." : "Task started — record progress with the % button as work advances." };
    render();
  },
  "task-progress": async el => {
    const context = projectContext;
    const id = el.dataset.id;
    const input = document.querySelector(`[data-progress-input="${id}"]`);
    const pct = Math.max(0, Math.min(100, Number(input && input.value) || 0));
    await patch(`/projects/${context.id}/tasks/${id}/progress`, { status: "in_progress", progress_pct: pct });
    await reloadSchedule(context);
    if (!isCurrentProject(context) || state.tab !== "schedule" || state.modal) return;
    state.notice = { type: "ok", text: `Progress saved: ${pct}%.` };
    render();
  },
  "modal-change": t => {
    const task = planTaskById(t.dataset.id);
    if (!task) return;
    state.modal = { type: "propose-change", task }; render();
  },
  "change-decide": async el => {
    const context = projectContext;
    const request = tabRequest;
    const decision = el.dataset.status;
    const accept = decision === "approved";
    if (!confirm(t(accept ? "Accept this proposal and create a draft plan for review?" : "Reject this change proposal?"))) return;
    el.disabled = true;
    try {
      const change = await post(`/projects/${context.id}/changes/${el.dataset.id}/decision`, { decision, comment: "" });
      if (!isCurrentProject(context)) return;
      state.changes = state.changes.map(row => row.id === change.id ? change : row);
      if (request !== tabRequest || state.tab !== "changes" || state.modal) return;
      const acceptedMessage = change.publication_status === "pending"
        ? "Proposal accepted. Review the draft plan to publish the change. The current plan stays live in the meantime."
        : "Change approved and applied.";
      state.notice = { type: "ok", text: t(accept ? acceptedMessage : "Change request rejected.") };
      render();
    } finally {
      el.disabled = false;
    }
  },
  "export-pdf": async () => {    state.notice = { type: "ok", text: "Building the PDF report…" }; render();
    try {
      await downloadReport();
      state.notice = { type: "ok", text: "PDF report downloaded." }; render();
    } catch (e) {
      if (e.message === "unauthorized") throw e;
      state.notice = { type: "bad", text: "PDF export failed: " + e.message }; render();
    }
  },
});

/* ---------- M6-B plan versions, Agent 4 review and the PM approval gate ---------- */

const PV_LABEL = { draft: "Draft", approved: "Approved", rejected: "Rejected", superseded: "Superseded" };
const RISK_BADGE = { low: "green", medium: "blue", high: "", critical: "red" };
const RISK_STATUS = { draft: "Draft", open: "Open", dismissed: "Dismissed", superseded: "Superseded" };
const VERDICT_VIEW = { ready: ["Ready", "green"], needs_attention: ["Needs attention", ""], blocked: ["Blocked", "red"] };
const RECOMMENDATION_VIEW = { approve: ["Approve", "green"], approve_with_changes: ["Approve with changes", "blue"], revise: ["Revise first", "red"] };

const pvBadge = s => `<span class="badge ${s === "approved" ? "green" : s === "rejected" ? "red" : s === "draft" ? "blue" : ""}">${esc(t(PV_LABEL[s] || s))}</span>`;

async function reloadPlanReview(preferDraft = false, context = projectContext, selectedVersion = state.planVersionSel) {
  const { id } = context;
  const request = ++context.reviewRequest;
  const current = () => isCurrentProject(context) && request === context.reviewRequest;
  const versions = await api(`/projects/${id}/plan/versions`).catch(e => { if (e.message === "unauthorized") throw e; return []; });
  if (!current()) return null;
  const draft = versions.find(v => v.status === "draft");
  if ((preferDraft && draft) || !versions.some(v => v.version === selectedVersion)) {
    const approved = versions.find(v => v.status === "approved");
    selectedVersion = draft?.version ?? approved?.version ?? versions.at(-1)?.version ?? null;
  }
  const [detail, gate, health] = selectedVersion === null ? [null, null, null] : await Promise.all([
    api(`/projects/${id}/plan/versions/${selectedVersion}`).catch(e => { if (e.message === "unauthorized") throw e; return null; }),
    api(`/projects/${id}/plan/versions/${selectedVersion}/gate`).catch(e => { if (e.message === "unauthorized") throw e; return null; }),
    api(`/projects/${id}/plan/versions/${selectedVersion}/health`).catch(e => { if (e.message === "unauthorized") throw e; return null; }),
  ]);
  if (!current()) return null;
  Object.assign(state, { planVersions: versions, planVersionSel: selectedVersion, planVersionDetail: detail, planGate: gate, planHealth: health });
  return detail;
}

function pvValue(v) {
  if (v == null) return "—";
  if (Array.isArray(v)) return v.length ? v.join(", ") : "—";
  return String(v);
}

function pvDiffTable(diff) {
  if (!diff) return "";
  if (diff.initial) return `<p class="subtle">${t("This is the first version — there is nothing to compare against.")}</p>`;
  const s = diff.summary || {};
  const chips = `<div class="pf-chips">${pfChip(String(s.changes || 0), t("Changes"), (s.changes || 0) ? "warn" : "ok")}${pfChip(String(s.tasks_changed || 0), t("Tasks changed"), "")}${pfChip(String(s.tasks_added || 0), t("Tasks added"), "")}${pfChip(String(s.tasks_removed || 0), t("Tasks removed"), "")}${pfChip(String(s.risks_added || 0), t("Risks added"), (s.risks_added || 0) ? "warn" : "")}${s.end_date_shift_calendar_days != null ? pfChip((s.end_date_shift_calendar_days > 0 ? "+" : "") + s.end_date_shift_calendar_days + "d", t("End-date shift"), s.end_date_shift_calendar_days > 0 ? "bad" : "ok") : ""}</div>`;
  const rows = (diff.changes || []).slice(0, 60).map(c => `<tr><td style="padding:3px 8px;border-top:1px solid var(--line)">${esc(t(c.scope === "task" ? "Task" : c.scope === "risk" ? "Risk" : c.scope === "conflict" ? "Conflict" : "Project"))}</td><td style="padding:3px 8px;border-top:1px solid var(--line)">${esc(c.label || "")}</td><td style="padding:3px 8px;border-top:1px solid var(--line)"><span class="badge ${c.change === "added" ? "green" : c.change === "removed" ? "red" : "blue"}">${esc(t(c.change === "added" ? "Added" : c.change === "removed" ? "Removed" : "Changed"))}</span></td><td style="padding:3px 8px;border-top:1px solid var(--line);color:var(--ink-soft)">${esc(c.field ? t(c.field) : "")}</td><td style="padding:3px 8px;border-top:1px solid var(--line);color:var(--ink-soft)">${esc(pvValue(c.old))}</td><td style="padding:3px 8px;border-top:1px solid var(--line);font-weight:700">${esc(pvValue(c.new))}</td></tr>`).join("");
  return `${chips}${rows ? `<table style="border-collapse:collapse;margin:8px 0;font-size:13px"><tbody>${rows}</tbody></table>` : ""}${(diff.changes || []).length > 60 ? `<p class="subtle">${t("Showing the first 60 changes.")}</p>` : ""}`;
}

function pvReviewCard(snapshot) {
  const review = (snapshot || {}).review;
  if (!review) return `<div class="callout warning">${t("Agent 4 has not reviewed this draft yet. Run the review before opening the gate.")}</div>`;
  const v = VERDICT_VIEW[review.verdict] || [review.verdict, ""];
  const rv = RECOMMENDATION_VIEW[review.recommendation] || [review.recommendation, "blue"];
  const verdict = `<span class="badge ${v[1]}">${esc(t(v[0]))}</span>`;
  const rec = review.recommendation ? `<span class="badge ${rv[1]}">${esc(t(rv[0]))}</span>` : `<span class="subtle">${esc(t("Not stated"))}</span>`;
  const conf = `<span class="badge">${esc(t(review.confidence || "medium"))}</span>`;
  const findings = (review.findings || []).map(f => `<li>${esc(f)}</li>`).join("");
  const questions = (review.open_questions || []).map(q => `<li>${esc(q)}</li>`).join("");
  const limitations = (review.limitations || []).map(x => `<li>${esc(x)}</li>`).join("");
  const meta = [review.source === "rules" ? t("Automatic checks") : "Agent 4", review.reviewed_at ? fmtDateTime(review.reviewed_at) : ""].filter(Boolean).join(" · ");
  return `<div class="keyvals">${kvHtml(t("Verdict"), verdict)}${kvHtml(t("Recommendation"), rec)}${kvHtml(t("Confidence"), conf)}${kv(t("Summary"), review.summary || "—")}</div>${findings ? `<div style="margin-top:10px"><b>${t("Findings")}</b><ul style="margin:6px 0 0 18px;font-size:13px">${findings}</ul></div>` : ""}${questions ? `<div style="margin-top:10px"><b>${t("Open questions for the PM")}</b><ul style="margin:6px 0 0 18px;font-size:13px">${questions}</ul></div>` : ""}${limitations ? `<div style="margin-top:10px"><b>${t("Limitations")}</b><ul style="margin:6px 0 0 18px;font-size:13px">${limitations}</ul></div>` : ""}${meta ? `<p class="subtle" style="margin-top:10px">${esc(meta)}</p>` : ""}`;
}

const DELIVERY_VIEW = { on_track: ["On track", "green"], at_risk: ["At risk", "orange"], late: ["Late", "red"] };
const SIGNAL_SEV = { critical: "red", high: "orange", medium: "blue", low: "" };

function pvHealthCard(payload) {
  const health = (payload || {}).health;
  if (!health) return `<div class="callout">${t("Plan health is not available for this version.")}</div>`;
  const s = health.schedule || {};
  const cap = (payload || {}).confidence_cap || {};
  const dv = DELIVERY_VIEW[health.delivery_signal] || [health.delivery_signal || "—", ""];
  const overloaded = (health.workload || []).filter(w => w.is_overloaded).length;
  const chips = `<div class="pf-chips">${pfChip(dv[0], t("Delivery signal"), dv[1])}${s.days_late != null && s.days_late > 0 ? pfChip("+" + s.days_late + "d", t("Days late"), "bad") : s.days_early != null ? pfChip("-" + s.days_early + "d", t("Days early"), "ok") : ""}${pfChip(String(s.working_days || 0), t("working days"), "")}${pfChip(String(s.tasks || 0), t("Tasks"), "")}${pfChip(String(s.critical_tasks || 0) + " / " + Math.round((s.critical_share || 0) * 100) + "%", t("Critical tasks"), "")}${pfChip(String(s.zero_float_tasks || 0), t("Zero-float tasks"), (s.zero_float_tasks || 0) ? "warn" : "")}${pfChip(String(overloaded), t("Overloaded members"), overloaded ? "bad" : "ok")}${pfChip(String(s.total_estimate_hours || 0) + " h", t("Total estimate"), "")}</div>`;
  const attention = (health.attention || []).map(a => `<li><span class="badge ${SIGNAL_SEV[a.severity] || ""}">${esc(t(a.severity))}</span> ${esc(a.detail)}</li>`).join("");
  const capLine = cap.level ? `<p class="subtle" style="margin-top:8px">${t("Evidence cap")}: <span class="badge">${esc(t(cap.level))}</span> ${t("The review's confidence cannot exceed this level with the data available.")}</p>` : "";
  const capReasons = (cap.reasons || []).length ? `<ul style="margin:4px 0 0 18px;font-size:12px" class="subtle">${cap.reasons.map(x => `<li>${esc(x)}</li>`).join("")}</ul>` : "";
  return `${chips}${capLine}${capReasons}${attention ? `<div style="margin-top:10px"><b>${t("Attention points")}</b><ul style="margin:6px 0 0 18px;font-size:13px">${attention}</ul></div>` : `<p class="subtle" style="margin-top:10px">${t("No attention points: the deterministic checks found nothing to flag.")}</p>`}`;
}

function pvRiskRow(r) {
  const sev = `<span class="badge ${RISK_BADGE[r.severity] || ""}">${esc(t(r.severity))}</span>`;
  const ev = (r.evidence_refs || []).map(e => `<span class="badge">${esc(e.type)}${e.id ? " #" + esc(e.id) : ""}</span>`).join(" ");
  const origin = r.created_by && r.created_by.startsWith("rule:") ? `<span class="badge">${esc(t("Rule"))}: ${esc(r.created_by.slice(5))}</span>` : `<span class="badge blue">${esc(t("Agent 4"))}</span>`;
  return `<div class="project-row" style="align-items:flex-start"><div style="flex:1;min-width:0"><div class="project-title">${esc(r.title)} ${sev}<span class="badge">${esc(t(RISK_STATUS[r.status] || r.status))}</span></div><div class="row-meta">${origin}${ev}<span class="subtle">${esc(t("Likelihood"))}: ${esc(t(r.likelihood))}</span></div><div class="subtle">${esc(r.description)}</div>${r.mitigation ? `<div class="subtle">${esc(t("Mitigation"))}: ${esc(r.mitigation)}</div>` : ""}</div></div>`;
}

function planReviewView() {
  const versions = state.planVersions || [];
  const d = state.planVersionDetail;
  const gate = state.planGate;
  const job = state.planReviewJob;
  const running = job && ["queued", "running"].includes(job.status);
  const openable = ["planning", "plan_review", "active"].includes(state.project.status);
  const canReview = !!d && d.status === "draft";
  const snap = d?.snapshot || {};
  const changePlan = snap.change_request_id != null;
  const genHint = openable
    ? t("Agent 3 builds the schedule from the approved tasks and saves a new draft version. Task dates are written only when you approve the plan.")
    : t("Agent 3 needs an approved work plan first. Current status:") + " " + t(STATUS[state.project.status] || state.project.status);
  const reviewHint = !d
    ? t("Run Agent 3 first - there is no draft to review.")
    : !canReview
      ? t("Only a draft can be reviewed. This version is") + " " + t(PV_LABEL[d.status] || d.status) + "."
      : t("Ask Agent 4 to review the current draft again; it replaces the stored review.");
  const jobLine = job ? `<div class="callout${job.status === "failed" ? " warning" : ""}">${t("Agent job")} #${esc(job.id)} (${esc(job.type)}): <b>${esc(job.status)}</b> (${esc(job.progress)}%)${job.error ? "<br>" + esc(job.error) : ""}</div>` : "";
  const steps = `<div class="callout" style="margin-top:10px"><b>${t("How it works")}</b><br>${t(changePlan ? "Review the proposed task edits and their schedule impact. Approve the plan to publish both." : "1. Run Agent 3: it schedules the approved tasks and saves a draft version. 2. Agent 4 reviews that draft automatically and stores its risks. 3. Open the gate, then approve or reject the plan.")}</div>`;
  const reviewed = !!snap.review;
  const gateState0 = gate ? gate.state : "not_started";
  // The line under the actions explains the PRIMARY button, so the screen tells one story.
  const nextHint = running
    ? t("Agent 4 is reviewing this draft now…")
    : !versions.length
      ? genHint
      : !d
        ? t("Reload the version details to continue.")
        : d.status !== "draft"
          ? t("Only a draft can be reviewed. This version is") + " " + t(PV_LABEL[d.status] || d.status) + "."
          : !reviewed
            ? t("Agent 4 has not reviewed this draft yet. Run the review before opening the gate.")
            : gateState0 === "waiting_for_pm"
              ? t(changePlan ? "Choose whether to publish this change." : "The gate is open: approve to write the dates, or reject to archive the draft.")
              : t("Reviewed. Open the approval gate when you are ready to decide.");
  // One primary button = the PM's next step in the flow; everything else is a light tool below it.
  const primary = running
    ? `<button class="btn btn-primary btn-small" disabled>${t("Working...")}</button>`
    : !versions.length
      ? `<button class="btn btn-primary btn-small" data-action="plan-generate"${openable ? "" : " disabled"} title="${esc(genHint)}">${t("Run Agent 3")}</button>`
      : !d
        ? `<button class="btn btn-primary btn-small" data-action="plan-refresh">${t("Refresh")}</button>`
        : d.status !== "draft"
          ? (openable
            ? `<button class="btn btn-primary btn-small" data-action="plan-generate" title="${esc(genHint)}">${t("Run Agent 3 again")}</button>`
            : `<button class="btn btn-primary btn-small" disabled>${t("Review with Agent 4")}</button>`)
          : !reviewed
            ? `<button class="btn btn-primary btn-small" data-action="plan-review" title="${esc(reviewHint)}">${t("Review with Agent 4")}</button>`
            : gateState0 === "waiting_for_pm"
              ? `<button class="btn btn-primary btn-small" data-action="plan-approve">${t("Approve plan")}</button>`
              : `<button class="btn btn-primary btn-small" data-action="plan-open-gate"${openable ? "" : " disabled"}>${t("Open approval gate")}</button>`;
  const tools = `<details class="head-menu"><summary class="btn btn-quiet btn-small" title="${esc(t("More actions"))}">⋯ ${t("More")}</summary><div>${[
    canReview && reviewed ? `<button class="btn btn-quiet btn-small" data-action="plan-review" title="${esc(reviewHint)}">${t("Review with Agent 4 again")}</button>` : "",
    openable && canReview && !changePlan ? `<button class="btn btn-quiet btn-small" data-action="plan-generate" title="${esc(genHint)}">${t("Re-run Agent 3")}</button>` : "",
    `<button class="btn btn-quiet btn-small" data-action="plan-refresh">${t("Refresh")}</button>`,
  ].filter(Boolean).join("")}</div></details>`;
  const head = `<div class="page-head"><div><div class="eyebrow">M6-B · Agent 4</div><h1>${t("Plan review")}</h1><p>${t("One versioned snapshot of the whole plan. Agent 4 stores risks and findings; the PM approves or rejects the plan as a unit through the gate.")}</p>${steps}</div><div style="display:flex;flex-direction:column;gap:8px;align-items:flex-end"><div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;justify-content:flex-end">${primary}<button class="btn btn-secondary btn-small" data-action="plan-rules-review"${running || !canReview ? " disabled" : ""} title="${esc(t("Runs only the deterministic checks (no LLM): instant, free, and always available when the model is rate-limited."))}">${t("Automatic checks only")}</button>${tools}</div><p class="subtle" style="max-width:320px;text-align:end;margin:0">${esc(nextHint)}</p></div></div>`;
  if (!versions.length) return `${head}${jobLine}<section class="card"><div class="card-body"><div class="empty"><div class="empty-icon">◈</div><h3>${t("No plan versions yet")}</h3><p>${t("Approve the work plan tasks, then run Agent 3 — each run persists a draft version that Agent 4 reviews.")}</p></div></div></section>`;

  const versionChips = versions.map(v => `<button class="btn ${state.planVersionSel === v.version ? "btn-primary" : "btn-secondary"} btn-small" data-action="plan-version" data-v="${v.version}">v${esc(v.version)} · ${t(PV_LABEL[v.status] || v.status)}</button>`).join(" ");
  if (!d) return `${head}${jobLine}<div style="display:flex;gap:6px;flex-wrap:wrap;margin:12px 0">${versionChips}</div>`;

  const sched = snap.schedule || {};
  const tasks = snap.tasks || [];
  const conflicts = snap.conflicts || [];
  const risks = d.risks || [];
  const warnings = d.warnings || [];
  const gateState = gate ? gate.state : "not_started";
  const gateBadge = gateState === "waiting_for_pm" ? `<span class="badge" style="background:#fff4e5;color:#9a5b00">${t("Waiting for your decision")}</span>` : gateState === "completed" ? `<span class="badge green">${t("Gate completed")}</span>` : `<span class="badge">${t("Gate closed")}</span>`;
  const draft = d.status === "draft";

  const closedNotes = {
    approved: changePlan ? "This version is published. The task changes and schedule are live." : "This plan is approved. Its snapshot dates are live on the tasks.",
    rejected: changePlan ? "The change draft was rejected. Delivery continues on the current plan." : "This version was rejected. Nothing was written to the tasks.",
    superseded: "A newer version replaced this plan.",
  };
  const canDiscardUnreviewedChange = changePlan && draft && !reviewed && openable;
  const gateActions = !draft
    ? `<div class="callout">${t(closedNotes[d.status] || PV_LABEL[d.status])}</div>`
    : canDiscardUnreviewedChange
      ? `<div class="item-actions" style="margin-top:12px"><button class="btn btn-secondary" data-action="plan-reject">${t("Reject plan")}</button></div><p class="subtle" style="margin-top:6px">${t("Agent 4 has not reviewed this draft yet. Run the review before opening the gate.")}</p>`
    : `<div class="item-actions" style="margin-top:12px;flex-wrap:wrap">${gateState === "waiting_for_pm"
        ? `<button class="btn btn-primary" data-action="plan-approve"${running ? " disabled" : ""}>${t("Approve plan")}</button><button class="btn btn-secondary" data-action="plan-reject">${t("Reject plan")}</button>`
        : `<button class="btn btn-primary" data-action="plan-open-gate"${openable ? "" : " disabled"}>${t("Open approval gate")}</button>`}</div>
      <p class="subtle" style="margin-top:6px">${gateState === "waiting_for_pm" ? t(changePlan ? "Approval publishes the proposed task edits and the dates from this version. Rejection closes the draft and archives its risks." : "The gate is open. Approval applies the planned dates and activates the project. Rejection archives the draft risks.") : t("Opening the gate moves the project to Plan review and waits for your decision.")}</p>`;

  const warningsHtml = warnings.length ? `<div class="callout warning"><b>${t("Warnings to acknowledge")}</b><br>${warnings.map(esc).join("<br>")}</div>` : `<div class="callout">${t("No warnings: the conflicts, verdict and critical risks do not block this approval.")}</div>`;
  const reviewHtml = pvReviewCard(snap);
  const healthHtml = pvHealthCard(state.planHealth);
  const taskRows = tasks.map(x => `<div class="project-row"><div style="flex:1;min-width:0"><div class="project-title">${esc(x.title)} ${x.is_critical ? `<span class="badge" style="background:#fff4e5;color:#9a5b00">${t("Critical")}</span>` : ""}</div><div class="row-meta"><span class="badge">${esc(fmtDate(x.start))} → ${esc(fmtDate(x.end))}</span><span class="badge">${esc(x.duration_days)} ${t("working days")}</span><span class="badge">${esc(x.assignee_member_id ? (memberName(x.assignee_member_id) || "#" + x.assignee_member_id) : t("Unassigned"))}</span>${x.total_float > 0 ? `<span class="subtle">${t("Float")}: ${esc(x.total_float)}</span>` : ""}</div></div></div>`).join("");

  const approvedNote = d.approved_at ? `<p class="subtle" style="margin-top:8px">${t("Approved")} ${esc(fmtDateTime(d.approved_at))}</p>` : "";
  const vsApproved = d.diff_vs_approved ? `<section class="card section-card"><h2>${t("Changes vs the approved plan")}</h2><p class="section-intro">${t("Everything that would change if this draft replaced the currently approved version.")}</p>${pvDiffTable(d.diff_vs_approved)}</section>` : "";
  const sourceChange = changePlan ? `<div class="row-meta" style="margin-bottom:8px"><span>${t("Source change request")} #${esc(snap.change_request_id)}</span><button class="btn btn-secondary btn-small" data-action="tab" data-tab="changes">${t("Changes")}</button></div>` : "";

  return `${head}${jobLine}
<div style="display:flex;gap:6px;flex-wrap:wrap;margin:12px 0">${versionChips}</div>
<div class="grid two-col">
  <section class="card section-card"><h2>${t("Version")} ${esc(d.version)} ${pvBadge(d.status)} ${gateBadge}</h2>
    <p class="section-intro">${t("Built by")} ${esc(d.created_by)} · ${esc(fmtDateTime(d.created_at))}${d.base_version ? " · " + t("based on v") + esc(d.base_version) : ""}</p>${sourceChange}
    <div class="keyvals">${kv(t("Project start"), fmtDate(sched.project_start))}${kv(t("Project end"), fmtDate(sched.project_end))}${kv(t("Duration"), (sched.total_duration_days || 0) + " " + t("working days"))}${kv(t("Tasks"), String(tasks.length))}${kv(t("Critical path"), String((sched.critical_path || []).length) + " " + t("tasks"))}${kv(t("Resource conflicts"), String(conflicts.length))}${kv(t("Open risks"), String(risks.filter(r => r.status === "draft" || r.status === "open").length))}</div>
    ${approvedNote}${gateActions}
  </section>
  <section class="card section-card"><h2>${t("Agent 4 review")}</h2><p class="section-intro">${t("Agent 4 reads a deterministic brief, records evidence-backed risks and recommends a verdict. The automatic checks and the saved risks can raise that verdict, never lower it — and the recommendation is advice: you decide.")}</p>${reviewHtml}</section>
</div>
<section class="card section-card"><h2>${t("Plan health")}</h2><p class="section-intro">${t("Computed by code from this exact snapshot — no LLM, no cost.")}</p>${healthHtml}</section>
<section class="card section-card"><h2>${t("Approval warnings")}</h2><p class="section-intro">${t("Shown before approval; the PM must acknowledge them explicitly.")}</p>${warningsHtml}</section>
${vsApproved}
<section class="card section-card"><h2>${t("Changes vs the previous version")}</h2><p class="section-intro">${t("Deterministic diff of the two snapshots.")}</p>${pvDiffTable(d.diff_from_prev)}</section>
<section class="card section-card"><h2>${t("Risks")} (${risks.length})</h2><p class="section-intro">${t("Stored per plan version. Approving promotes the draft risks to open; rejecting archives them.")}</p><div class="card-body">${risks.length ? `<div class="project-list">${risks.map(pvRiskRow).join("")}</div>` : `<div class="callout">${t("No risks stored for this version.")}</div>`}</div></section>
<section class="card section-card"><h2>${t("Planned tasks")} (${tasks.length})</h2><div class="card-body"><div class="project-list">${taskRows}</div></div></section>`;
}

function planGateModal() {
  const m = state.modal;
  const d = m.detail;
  const changePlan = d.snapshot?.change_request_id != null;
  const warnings = d.warnings || [];
  if (m.type === "plan-reject")
    return modalShell(t("Reject plan"), t(changePlan ? "Rejecting closes the change draft and archives its risks. Delivery continues on the current plan." : "The draft is rejected and its risks are archived. Nothing is written to the tasks."), "plan-reject",
      field(t("Reason *"), '<textarea name="comment" required minlength="3" maxlength="2000"></textarea>', true), t("Reject plan"));
  return modalShell(t("Approve plan"), t(changePlan ? "Approving publishes the proposed task edits and the schedule from this version." : "Approving applies the dates from this plan version and moves the project to active."), "plan-approve",
    `${warnings.length ? `<div class="callout warning"><b>${t("Warnings to acknowledge")}</b><br>${warnings.map(esc).join("<br>")}</div><label style="display:flex;gap:8px;align-items:center;margin:8px 0"><input type="checkbox" name="ack" required> ${t("I acknowledge these warnings")}</label>` : ""}${field(t("Comment"), `<textarea name="comment" maxlength="2000">${esc(m.comment)}</textarea>`, true)}`, t("Approve plan"));
}

async function queuePlanReview(path, body) {
  const context = projectContext;
  const job = await post(`/projects/${context.id}/plan/${path}`, body);
  if (!isCurrentProject(context)) return;
  state.planRulesOnly = !!body.rules_only;
  pollProjectJob(context, "planreview", job);
  if (state.tab === "planreview" && !state.modal) render();
}

Object.assign(actions, {
  "plan-refresh": async () => {
    const context = projectContext;
    await Promise.all([reloadPlanReview(true, context), reloadProject(context)]);
    if (isCurrentProject(context) && state.tab === "planreview" && !state.modal) render();
  },
  "plan-version": async el => {
    const context = projectContext;
    await reloadPlanReview(false, context, Number(el.dataset.v));
    if (isCurrentProject(context) && state.tab === "planreview" && !state.modal) render();
  },
  "plan-generate": async () => {
    if (!confirm(t("Run Agent 3? A new draft plan version is stored and Agent 4 reviews it next. Task dates are written only when you approve the plan."))) return;
    await queuePlanReview("generate", {});
  },
  "plan-review": () => queuePlanReview("review", {}),
  "plan-rules-review": () => queuePlanReview("review", { rules_only: true }),
  "plan-open-gate": async () => {
    const context = projectContext;
    const version = state.planVersionSel;
    await post(`/projects/${context.id}/plan/versions/${version}/open-gate`, {});
    if (!isCurrentProject(context)) return;
    await Promise.all([reloadProject(context), reloadPlanReview(false, context)]);
    if (!isCurrentProject(context) || state.tab !== "planreview" || state.modal) return;
    state.notice = { type: "ok", text: t("The approval gate is open — the project is in Plan review.") };
    render();
  },
  "plan-approve": () => { state.modal = { type: "plan-approve", detail: state.planVersionDetail }; render(); },
  "plan-reject": () => { state.modal = { type: "plan-reject", detail: state.planVersionDetail }; render(); },
  "trigger-risk-rebuild": async () => {
    const context = projectContext;
    if (!confirm("Trigger risk-only rebuild (reusing published dates without recalculating schedule)?")) return;
    try {
      await post(`/projects/${context.id}/rebuild`, { trigger_type: "risk_only", input_revision: "risk-" + Date.now(), risk_only: true });
      await Promise.all([reloadProject(context), reloadPlanReview(false, context)]);
      state.notice = { type: "ok", text: "Risk-only rebuild executed successfully." };
    } catch (err) {
      state.notice = { type: "warning", text: `Rebuild was not started: ${err.message}` };
    }
    render();
  },
  "trigger-full-rebuild": async () => {
    const context = projectContext;
    if (!confirm("Trigger full selective rebuild?")) return;
    try {
      await post(`/projects/${context.id}/rebuild`, { trigger_type: "manual", input_revision: "full-" + Date.now(), risk_only: false });
      await Promise.all([reloadProject(context), reloadPlanReview(false, context)]);
      state.notice = { type: "ok", text: "Full selective rebuild executed successfully." };
    } catch (err) {
      state.notice = { type: "warning", text: `Rebuild was not started: ${err.message}` };
    }
    render();
  },
  "create-milestone": async () => {
    const context = projectContext;
    const title = prompt("Enter milestone title:");
    if (!title) return;
    const due_date = prompt("Enter due date (YYYY-MM-DD, optional):") || null;
    try {
      await post(`/projects/${context.id}/milestones`, { title, due_date: due_date || null });
      state.notice = { type: "ok", text: "Milestone created successfully." };
    } catch (err) {
      state.notice = { type: "warning", text: `Milestone was not created: ${err.message}` };
    }
    render();
  },
  "toggle-task-lock": async t => {
    const context = projectContext;
    const taskId = t.dataset.taskId;
    const currentLocked = t.dataset.locked === "true";
    try {
      await patch(`/projects/${context.id}/tasks/${taskId}/lock`, { is_locked: !currentLocked });
      state.notice = { type: "ok", text: !currentLocked ? "Task locked." : "Task unlocked." };
      await reloadPlan(context);
    } catch (err) {
      state.notice = { type: "warning", text: `Task lock was not changed: ${err.message}` };
    }
    render();
  },
});

function rebuildPmControlsHtml() {
  return `<div class="card section-card" style="margin-top:16px"><h2>PM Rebuild & Milestones Controls</h2><div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px"><button class="btn btn-secondary" data-action="trigger-risk-rebuild">Risk-only Rebuild</button><button class="btn btn-primary" data-action="trigger-full-rebuild">Full Selective Rebuild</button><button class="btn btn-quiet" data-action="create-milestone">+ New Milestone</button></div></div>`;
}

Object.assign(submitters, {
  "plan-approve": async form => {
    const context = projectContext;
    const modal = state.modal;
    const { version, warnings, warnings_token } = modal.detail;
    const changePlan = modal.detail.snapshot?.change_request_id != null;
    const fd = new FormData(form);
    const comment = String(fd.get("comment") || "").trim();
    const body = { comment, acknowledge_warnings: !!fd.get("ack") };
    if (warnings?.length) body.warnings_token = warnings_token;
    const currentModal = () => isCurrentProject(context) && state.modal === modal;
    let res;
    try {
      res = await post(`/projects/${context.id}/plan/versions/${version}/approve`, body);
    } catch (e) {
      if (!currentModal() || e.message === "unauthorized") return;
      if (!["warnings_changed", "warnings_not_acknowledged"].includes(e.code)) throw e;
      const detail = await reloadPlanReview(false, context, version);
      if (!currentModal()) return;
      if (!detail || detail.version !== version || detail.status !== "draft") throw e;
      state.modal = { ...modal, detail, comment };
      render();
      showModalError(t("The approval warnings changed. Read the current warnings and submit again."));
      return;
    }
    if (!isCurrentProject(context)) return;
    if (currentModal()) state.modal = null;
    let message = changePlan
      ? t("Change published. The task edits and schedule are live.")
      : t("Plan") + " v" + res.version + " " + t("approved") + " — " + (res.tasks_applied || 0) + " " + t("task date(s) written.");
    try {
      const refresh = [reloadProject(context), reloadPlanReview(false, context), reloadSchedule(context)];
      if (changePlan && state.tab === "changes") refresh.push(reloadChanges(context));
      await Promise.all(refresh);
    } catch (e) {
      if (e.message === "unauthorized") return;
      message = t("The decision was saved. Refresh to load the latest project data.");
    }
    if (!isCurrentProject(context) || state.modal) return;
    state.notice = { type: "ok", text: message };
    render();
  },
  "plan-reject": async form => {
    const context = projectContext;
    const modal = state.modal;
    const changePlan = modal.detail.snapshot?.change_request_id != null;
    const fd = new FormData(form);
    await post(`/projects/${context.id}/plan/versions/${modal.detail.version}/reject`, { comment: String(fd.get("comment") || "").trim() });
    if (!isCurrentProject(context)) return;
    if (state.modal === modal) state.modal = null;
    let message = t(changePlan ? "The change draft was rejected. Delivery continues on the current plan." : "Plan rejected. Nothing was written to the tasks.");
    try {
      const refresh = [reloadProject(context), reloadPlanReview(false, context)];
      if (changePlan && state.tab === "changes") refresh.push(reloadChanges(context));
      await Promise.all(refresh);
    } catch (e) {
      if (e.message === "unauthorized") return;
      message = t("The decision was saved. Refresh to load the latest project data.");
    }
    if (!isCurrentProject(context) || state.modal) return;
    state.notice = { type: "ok", text: message };
    render();
  },
});



async function refreshNotifications() {
  try {
    if (typeof apiFetch !== "function" || !state.me) return;
    const res = await apiFetch("/notifications");
    if (!res.ok) return;
    const list = await res.json();
    state.notifications = Array.isArray(list) ? list : [];
    const nextUnread = state.notifications.filter(n => !n.is_read).length;
    if (nextUnread !== state.unreadNotificationsCount) {
      state.unreadNotificationsCount = nextUnread;
      const badge = document.querySelector('[data-action="toggle-notifications"] .badge');
      if (badge) badge.textContent = String(nextUnread);
    }
  } catch (_) {}
}
setTimeout(refreshNotifications, 800);
setInterval(refreshNotifications, 15000);
