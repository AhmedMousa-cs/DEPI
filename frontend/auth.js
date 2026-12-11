const API = "http://localhost:8000";
const TOKEN_KEY = "nexus-token";
const LANG_KEY = "nx-lang";
const THEME_KEY = "nx-theme";

const AUTH_STR = {
  en: {
    brandSub: "Project intelligence",
    kicker: "Evidence over guesses",
    headline: "Plan with agents. Decide as the PM.",
    lede: "NEXUS drafts the scope, plan, schedule and risks with agents — and keeps every published date behind one approval gate.",
    point1: "Deterministic schedule, critical path and risk scoring",
    point2: "One versioned plan, one approval gate",
    point3: "Decision memory and computed trade-off options",
    foot: "DEPI 2026 · Graduation project",
    chip: "Human in the loop",
    welcome: "Welcome back",
    sub: "Sign in to your NEXUS workspace.",
    email: "Email",
    emailPh: "name@company.com",
    password: "Password",
    passPh: "Enter your password",
    show: "Show",
    hide: "Hide",
    submit: "Sign in",
    signing: "Signing in…",
    note: "Every change waits for your approval. Access is managed by the project manager.",
    langTitle: "Switch language",
    themeTitle: "Toggle dark mode",
    expired: "Your session expired. Sign in again.",
    invalid: "Invalid email or password.",
    server: "Server error. Please try again.",
    network: "Cannot reach the server. Is the backend running?",
    fillAll: "Enter your email and password.",
    invalidEmail: "Enter a valid email address."
  },
  ar: {
    brandSub: "ذكاء إدارة المشروعات",
    kicker: "قرارات مبنية على الأدلة",
    headline: "تخطيط بالوكلاء، والقرار النهائي لمدير المشروع.",
    lede: "NEXUS يجهّز النطاق والخطة والجدولة والمخاطر بالوكلاء — وكل تاريخ منشور يمر ببوابة اعتماد واحدة.",
    point1: "جدولة حتمية ومسار حرج وتقييم مخاطر",
    point2: "نسخة خطة واحدة وبوابة اعتماد واحدة",
    point3: "ذاكرة قرارات وخيارات مقايضة محسوبة",
    foot: "DEPI 2026 · مشروع التخرج",
    chip: "قرار بشري في كل خطوة",
    welcome: "أهلًا بعودتك",
    sub: "سجّل الدخول إلى مساحة عمل NEXUS.",
    email: "البريد الإلكتروني",
    emailPh: "name@company.com",
    password: "كلمة المرور",
    passPh: "أدخل كلمة المرور",
    show: "إظهار",
    hide: "إخفاء",
    submit: "تسجيل الدخول",
    signing: "جاري تسجيل الدخول…",
    note: "كل التغييرات تنتظر اعتمادك. الوصول يديره مدير المشروع.",
    langTitle: "تبديل اللغة",
    themeTitle: "تبديل الوضع الداكن",
    expired: "انتهت الجلسة. سجّل الدخول مرة أخرى.",
    invalid: "البريد الإلكتروني أو كلمة المرور غير صحيحة.",
    server: "خطأ في الخادم. حاول مرة أخرى.",
    network: "تعذّر الوصول إلى الخادم. تأكد أن الخادم يعمل.",
    fillAll: "أدخل البريد الإلكتروني وكلمة المرور.",
    invalidEmail: "أدخل بريدًا إلكترونيًا صحيحًا."
  }
};

function authLang() {
  return localStorage.getItem(LANG_KEY) === "ar" ? "ar" : "en";
}

function authTheme() {
  return localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light";
}

/* Apply the saved theme and language before app.js exists, so the login page
   already matches the workspace the user will see after signing in. */
function applyAuthPrefs() {
  const lang = authLang();
  const theme = authTheme();
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
  document.documentElement.dataset.theme = theme;
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = theme === "dark" ? "#0d1420" : "#f4f7fb";
  return { lang, theme };
}

applyAuthPrefs();

function getToken() {
  return sessionStorage.getItem(TOKEN_KEY);
}

function logout() {
  sessionStorage.removeItem(TOKEN_KEY);
  location.reload();
}

async function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (!(options.body instanceof FormData)) headers["Content-Type"] = "application/json";
  const token = getToken();
  if (token) headers.Authorization = "Bearer " + token;
  const res = await fetch(API + path, { ...options, headers });
  if (res.status === 401) {
    sessionStorage.removeItem(TOKEN_KEY);
    showLogin("Session expired. Please sign in again.");
    throw new Error("unauthorized");
  }
  return res;
}

function showLogin(message) {
  const { lang, theme } = applyAuthPrefs();
  const s = AUTH_STR[lang];
  const el = document.getElementById("app");
  const isExpiry = message === "Session expired. Please sign in again.";
  const initialError = message ? (isExpiry ? s.expired : message) : "";

  el.innerHTML = `
  <div class="auth-shell">
    <aside class="auth-brand">
      <div class="auth-brand-top">
        <span class="brand-mark auth-mark">N</span>
        <div class="auth-wordmark"><strong>NEXUS</strong><small>${s.brandSub}</small></div>
      </div>
      <div class="auth-brand-body">
        <p class="auth-kicker">${s.kicker}</p>
        <h1>${s.headline}</h1>
        <p class="auth-lede">${s.lede}</p>
        <ul class="auth-points">
          <li>${s.point1}</li>
          <li>${s.point2}</li>
          <li>${s.point3}</li>
        </ul>
      </div>
      <div class="auth-brand-foot">${s.foot}</div>
    </aside>

    <main class="auth-panel">
      <div class="auth-card">
        <div class="auth-card-top">
          <span class="auth-chip"><span class="auth-dot"></span>${s.chip}</span>
          <div class="auth-tools">
            <button type="button" class="btn btn-secondary btn-small" id="auth-lang" title="${s.langTitle}" aria-label="${s.langTitle}">${lang === "ar" ? "EN" : "ع"}</button>
            <button type="button" class="btn btn-secondary btn-small" id="auth-theme" title="${s.themeTitle}" aria-label="${s.themeTitle}">${theme === "dark" ? "☀️" : "🌙"}</button>
          </div>
        </div>

        <h2>${s.welcome}</h2>
        <p class="auth-sub">${s.sub}</p>

        <form id="login-form" class="auth-form" novalidate>
          <div class="auth-field">
            <label for="login-email">${s.email}</label>
            <input id="login-email" name="email" type="email" autocomplete="username" required placeholder="${s.emailPh}">
          </div>
          <div class="auth-field">
            <label for="login-password">${s.password}</label>
            <div class="auth-pass">
              <input id="login-password" name="password" type="password" autocomplete="current-password" required placeholder="${s.passPh}">
              <button type="button" class="auth-reveal" id="auth-reveal" aria-label="${s.show}">${s.show}</button>
            </div>
          </div>
          <p class="auth-error" id="login-error" role="alert" aria-live="polite">${initialError}</p>
          <button class="btn btn-primary auth-submit" id="login-submit" type="submit">${s.submit}</button>
        </form>

        <p class="auth-note">${s.note}</p>
      </div>
    </main>
  </div>`;

  const form = document.getElementById("login-form");
  const emailInput = document.getElementById("login-email");
  const passInput = document.getElementById("login-password");
  const err = document.getElementById("login-error");
  const submit = document.getElementById("login-submit");
  const reveal = document.getElementById("auth-reveal");

  emailInput.focus();

  document.getElementById("auth-lang").addEventListener("click", () => {
    const typedEmail = emailInput.value;
    localStorage.setItem(LANG_KEY, lang === "ar" ? "en" : "ar");
    showLogin();
    if (typedEmail) document.getElementById("login-email").value = typedEmail;
  });

  document.getElementById("auth-theme").addEventListener("click", ev => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    localStorage.setItem(THEME_KEY, next);
    applyAuthPrefs();
    ev.currentTarget.textContent = next === "dark" ? "☀️" : "🌙";
  });

  reveal.addEventListener("click", () => {
    const showing = passInput.type === "text";
    passInput.type = showing ? "password" : "text";
    reveal.textContent = showing ? s.show : s.hide;
    reveal.setAttribute("aria-label", showing ? s.show : s.hide);
    passInput.focus();
  });

  form.addEventListener("submit", async e => {
    e.preventDefault();
    const email = emailInput.value.trim();
    const password = passInput.value;
    err.textContent = "";
    if (!email || !password) {
      err.textContent = s.fillAll;
      (email ? passInput : emailInput).focus();
      return;
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) {
      err.textContent = s.invalidEmail;
      emailInput.focus();
      return;
    }
    submit.disabled = true;
    submit.textContent = s.signing;
    try {
      const res = await fetch(API + "/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password })
      });
      if (!res.ok) {
        err.textContent = res.status === 401 ? s.invalid : s.server;
        return;
      }
      const data = await res.json();
      sessionStorage.setItem(TOKEN_KEY, data.access_token);
      location.reload();
    } catch (_) {
      err.textContent = s.network;
    } finally {
      submit.disabled = false;
      submit.textContent = s.submit;
    }
  });
}
