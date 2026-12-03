/* KrishiKavach — farmer app (vanilla JS, no build step). */
(() => {
  "use strict";

  // ---------------------------------------------------------------- storage
  const store = {
    get(k, d) { try { const v = localStorage.getItem("kk_" + k); return v ? JSON.parse(v) : d; } catch { return d; } },
    set(k, v) { try { localStorage.setItem("kk_" + k, JSON.stringify(v)); } catch { /* private mode */ } },
  };

  const month = new Date().getMonth() + 1;
  const defaultSeason = month >= 10 || month <= 2 ? "rabi" : "kharif";

  const S = {
    lang: store.get("lang", "mr"),
    profile: store.get("profile", {
      district: null, land_area: 5, area_unit: "acre", soil: null, water: null,
      previous_crop: "other", sowing_window: "normal", risk_preference: "balanced", season: "kharif"
    }),
    results: store.get("results", null),
    demoProfile: {
      district: "akola", land_area: 5, area_unit: "acre", soil: "black", water: "rain",
      previous_crop: "other", sowing_window: "normal", risk_preference: "balanced",
    },
    demoResults: null,
    demoWatchResults: null,
    meta: null,
    summary: null,
    chat: [],
    fb: { crop: null, quintals: 5, rating: null },
    lastRoute: "home",
  };

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const view = $("#view");
  const phone = $("#phone");
  const LOCALE = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" };
  const API_BASE = String(window.KRISHI_API_BASE || "").replace(/\/+$/, "");

  // ---------------------------------------------------------------- i18n
  function t(key, vars = {}) {
    const dict = window.I18N[S.lang] || window.I18N.en;
    let s = dict[key] ?? window.I18N.en[key] ?? key;
    if (typeof s === "string") s = s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
    return s;
  }
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (n) => new Intl.NumberFormat(LOCALE[S.lang]).format(n);
  const cropName = (id) => S.meta?.crops[id]?.name[S.lang] || id;
  const distName = (id) => S.meta?.districts[id]?.[S.lang] || id;

  function applyStatic() {
    document.documentElement.lang = S.lang;
    $$("[data-t]").forEach((el) => { el.textContent = t(el.dataset.t); });
    $$(".lang button").forEach((b) => b.classList.toggle("on", b.dataset.lang === S.lang));
    $("#chatText").placeholder = t("chat_ph");
    renderChips();
    setChatMode();
  }

  // ---------------------------------------------------------------- photos
  function photo(key, extra = "") {
    const imageKey = window.IMAGES[key] ? key : "hero";
    const im = window.IMAGES[imageKey];
    return `<div class="ph ${extra}" style="--tint:${im.tint}"><div class="ph-fallback">${im.emoji}</div><img alt="" data-key="${imageKey}"></div>`;
  }
  function hydrate(root = document) {
    $$("img[data-key]:not([src])", root).forEach((img) => {
      const key = img.dataset.key;
      const im = window.IMAGES[key];
      const local = S.meta?.local_images?.includes(key);
      img.onload = () => { img.classList.add("ok"); img.parentElement.classList.add("loaded"); };
      img.onerror = () => {
        if (img.dataset.tried !== "remote" && local) { img.dataset.tried = "remote"; img.src = im.url; return; }
        img.remove();
      };
      img.referrerPolicy = "no-referrer";
      img.src = local ? `img/${key}.jpg` : im.url;
    });
  }

  // ---------------------------------------------------------------- speech
  let speakingBtn = null;
  let voices = [];
  const refreshVoices = () => { voices = window.speechSynthesis?.getVoices() || []; };
  const speechLocale = () => S.lang === "mr" ? "hi-IN" : LOCALE[S.lang];
  function speak(text, btn) {
    if (!("speechSynthesis" in window)) return;
    const synth = window.speechSynthesis;
    if (synth.speaking && speakingBtn === btn) { synth.cancel(); btn?.classList.remove("talking"); speakingBtn = null; return; }
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text.replace(/[•✓]/g, ""));
    refreshVoices();
    const want = speechLocale();
    const v = voices.find((x) => x.lang.toLowerCase() === want.toLowerCase())
      || voices.find((x) => x.lang.toLowerCase().startsWith(S.lang + "-"))
      || voices.find((x) => x.lang.toLowerCase().startsWith(want.slice(0, 2).toLowerCase() + "-"))
      || (S.lang !== "en" && voices.find((x) => x.lang.toLowerCase().startsWith("en-")));
    u.lang = v ? v.lang : want;
    if (v) u.voice = v;
    u.rate = 0.92;
    u.volume = 1;
    speakingBtn?.classList.remove("talking");
    speakingBtn = btn; btn?.classList.add("talking");
    u.onend = u.onerror = () => { btn?.classList.remove("talking"); if (speakingBtn === btn) speakingBtn = null; };
    synth.cancel();
    synth.resume();
    synth.speak(u);
  }
  const speakBtn = (text, cls = "") => `<button class="speak ${cls}" data-say="${esc(text)}" aria-label="${esc(t("listen"))}">🔊</button>`;
  view.addEventListener("click", (e) => {
    const b = e.target.closest("[data-say]");
    if (b) { e.preventDefault(); e.stopPropagation(); speak(b.dataset.say, b); }
  });

  // ---------------------------------------------------------------- api
  async function api(path, body) {
    const res = await fetch(API_BASE + "/api/" + path, body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : undefined);
    const payload = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(payload.error || `${path} ${res.status}`);
    return payload;
  }

  // ---------------------------------------------------------------- render
  let prevDepth = 0;
  const DEPTH = { home: 0, farm: 1, loading: 2, results: 3, demo: 3, surveillance: 2, guide: 4, harvest: 1, thanks: 2 };
  function render(name, html) {
    const d = DEPTH[name] ?? 0;
    const back = d < prevDepth;
    prevDepth = d;
    window.speechSynthesis?.cancel();
    view.innerHTML = `<section class="screen ${back ? "back" : ""}" data-screen="${name}">${html}</section>`;
    window.scrollTo({ top: 0 });
    hydrate(view);
    $$(".tabbar a, .navlinks a").forEach((a) => a.classList.toggle("on",
      a.dataset.tab === name || (["guide", "demo"].includes(name) && a.dataset.tab === "results") || (name === "thanks" && a.dataset.tab === "harvest")
      || (["farm", "loading"].includes(name) && a.dataset.tab === "results")));
  }

  // ---------------------------------------------------------------- home
  function screenHome() {
    const n = S.summary?.all_total ?? 0;
    const planningOpen = S.meta.kharif_planning_open;
    const weatherStale = S.meta.weather_data_stale;
    const canRecommend = planningOpen && !weatherStale;
    const dataDate = S.meta.weather_data_as_of || t("weather_date_unknown");
    const availability = [
      !planningOpen ? t("kharif_closed") : null,
      weatherStale ? t("weather_stale", { date: dataDate }) : null,
    ].filter(Boolean).join(" ") || t("weather_ready");
    const sayText = `${t("greeting")} ${t("weather_title")}. ${t("weather_as_of", { date: dataDate })} ${availability}`;
    render("home", `
      <div class="hero">
        ${photo("hero")}
        ${speakBtn(sayText)}
        <div class="hero-text">
          <h1>${esc(t("greeting"))}</h1>
          <p>${esc(t("tagline"))}</p>
        </div>
      </div>

      <div class="home-grid">
      <div class="weather">
        ${photo("dry")}
        <div>
          <span class="chip ${weatherStale ? "warn" : "green"}">${esc(t("weather_source_label"))}</span>
          <h3>${esc(t("weather_title"))}</h3>
          <p>${esc(t("weather_as_of", { date: dataDate }))}</p>
          <p>${esc(t("weather_disclaimer"))}</p>
          <p class="weather-status">${esc(availability)}</p>
        </div>
      </div>

      <div class="home-actions">
      <button class="cta" data-go="#farm/1" ${canRecommend ? "" : "disabled"}>
        <span class="cta-ico">🌱</span>
        <span><b>${esc(t("cta"))}</b><small>${esc(canRecommend ? t("cta_sub") : availability)}</small></span>
        <span class="arrow">➜</span>
      </button>
      <button class="btn ghost" data-go="#demo">${esc(t("demo_cta"))}</button>

      <div class="tiles2">
        <button class="mini" data-go="#harvest">${photo("farmer")}<div class="t"><b>${esc(t("harvest_card"))}</b><span>${esc(t("harvest_card_sub"))}</span></div></button>
        <button class="mini" data-go="#surveillance">${photo("clouds")}<div class="t"><b>📡 In-season crop watch</b><span>Check dry-spell and soil-water stress</span></div></button>
      </div>
      </div>
      </div>

      ${n > 0 ? `<div class="community"><div class="faces"><span>😊</span><span>🧑‍🌾</span><span>👩‍🌾</span></div>${esc(t("community", { n: num(n) }))}</div>` : ""}
      <a class="credits-link" href="#" data-credits>${esc(t("credits"))}</a>
    `);
  }

  // ---------------------------------------------------------------- wizard
  const STEPS = ["district", "land", "soil", "water", "crop", "timing"];
  const OPTIONS = {
    soil: ["black", "medium", "light"],
    water: ["rain", "drip", "well", "canal"],
    crop: ["soybean", "cotton", "pulses", "other"],
    timing: ["early", "normal", "delayed"]
  };

  function screenDemoIntro() {
    render("demo", `
      <section class="panel demo-intro">
        <span class="chip warn">${esc(t("demo_label"))}</span>
        <h2>${esc(t("demo_intro_title"))}</h2>
        <p>${esc(t("demo_intro_sub"))}</p>
        <div class="demo-pipeline">${[1, 2, 3, 4, 5].map((n) => `
          <div class="demo-pipeline-step"><span>${n}</span><div><b>${esc(t("demo_stage_" + n))}</b><small>${esc(t("demo_stage_desc_" + n))}</small></div></div>
        `).join("")}</div>
        <p class="note">${esc(t("demo_disclaimer", { issue_date: "2026-07-01", data_date: "2026-06-30" }))}</p>
        <button class="btn" data-go="#demo/1">${esc(t("demo_start"))} ➜</button>
      </section>
    `);
  }

  function screenDemoProcessing() {
    render("demo", `
      <section class="panel demo-processing">
        <span class="chip warn">${esc(t("demo_label"))}</span>
        <div class="demo-spinner" aria-hidden="true">🌱</div>
        <h2>${esc(t("demo_processing_title"))}</h2>
        <p>${esc(t("demo_processing_sub"))}</p>
        <div class="demo-pipeline">${[1, 2, 3, 4, 5].map((n) => `
          <div class="demo-pipeline-step"><span>${n}</span><div><b>${esc(t("demo_stage_" + n))}</b><small>${esc(t("demo_stage_desc_" + n))}</small></div></div>
        `).join("")}</div>
      </section>
    `);
  }

  function screenFarm(step, isDemo = false) {
    const profile = isDemo ? S.demoProfile : S.profile;
    step = Math.min(STEPS.length, Math.max(1, step || 1));
    const field = STEPS[step - 1];
    const q = t("q_" + field);
    let body = "";
    if (field === "district") {
      body = `<div class="districts">${Object.keys(S.meta.districts).map((id, i) => `
        <button class="dist ${profile.district === id ? "sel" : ""}" data-pick="district" data-val="${id}" style="animation-delay:${i * 0.03}s">${esc(distName(id))}</button>`).join("")}</div>`;
    } else if (field === "land") {
      body = `<div class="field-card">
        <label for="landArea">${esc(t("land_label"))}</label>
        <div class="land-input"><input id="landArea" type="number" min="0.1" max="10000" step="0.1" value="${Number(profile.land_area || 5)}">
          <select id="areaUnit"><option value="acre" ${profile.area_unit === "acre" ? "selected" : ""}>${esc(t("unit_acre"))}</option><option value="ha" ${profile.area_unit === "ha" ? "selected" : ""}>${esc(t("unit_hectare"))}</option></select></div>
        <button class="btn" data-next-field="land">${esc(t("continue_btn"))} ➜</button>
      </div>`;
    } else if (field === "timing") {
      body = `<div class="opts">${OPTIONS.timing.map((v) => `
        <button class="opt ${profile.sowing_window === v ? "sel" : ""}" data-pick="sowing_window" data-val="${v}">
          <div><b>${esc(t("timing_" + v))}</b><span>${esc(t("timing_" + v + "_sub"))}</span></div><i class="tick">✓</i>
        </button>`).join("")}</div>
        <div class="risk-card"><label for="riskPreference">${esc(t("risk_label"))}</label><input id="riskPreference" type="range" min="0" max="2" step="1" value="${profile.risk_preference === "cautious" ? 0 : profile.risk_preference === "return_seeking" ? 2 : 1}"><div class="range-labels"><span>${esc(t("risk_conservative"))}</span><span>${esc(t("risk_balanced"))}</span><span>${esc(t("risk_aggressive"))}</span></div><button class="btn" data-next-field="timing">${esc(isDemo ? t("demo_run") : "See my ACVE plan")} ➜</button></div>`;
    } else {
      body = `<div class="opts">${OPTIONS[field].map((v) => `
        <button class="opt ${profile[field === "crop" ? "previous_crop" : field] === v ? "sel" : ""}" data-pick="${field === "crop" ? "previous_crop" : field}" data-val="${v}">
          ${photo(field + "_" + v)}
          <div><b>${esc(t(field + "_" + v))}</b><span>${esc(t(field + "_" + v + "_sub"))}</span></div>
          <i class="tick">✓</i>
        </button>`).join("")}</div>`;
    }
    render("farm", `<div class="wiz">
      ${isDemo ? `<div class="demo-wizard-label"><span class="chip warn">${esc(t("demo_label"))}</span><small>${esc(t("demo_issue", { date: "2026-07-01" }))}</small></div>` : ""}
      <div class="wiz-top">
        <button class="back-btn" data-go="${step === 1 ? (isDemo ? "#demo" : "#home") : (isDemo ? "#demo/" : "#farm/") + (step - 1)}" aria-label="${esc(t("back"))}">←</button>
        <div class="progress"><i style="width:${(step - 1) * 100 / (STEPS.length - 1)}%"></i></div>
        <span class="step-lbl">${esc(t("step", { i: step, n: STEPS.length }))}</span>
      </div>
      <div class="q"><h2>${esc(q)}</h2>${speakBtn(q, "inline")}</div>
      ${body}
    </div>`);
    requestAnimationFrame(() => { const bar = $(".progress i", view); if (bar) bar.style.width = step * 100 / (STEPS.length - 1) + "%"; });
  }

  function pick(field, val, btn) {
    const isDemo = location.hash.startsWith("#demo/");
    const profile = isDemo ? S.demoProfile : S.profile;
    profile[field] = val;
    if (isDemo) {
      S.demoResults = null;
    } else {
      profile.selected_crop = null;
      profile.sowing_date = null;
      S.results = null;
      store.set("results", null);
      store.set("profile", S.profile);
    }
    $$(`[data-pick="${field}"]`, view).forEach((b) => b.classList.toggle("sel", b === btn));
    const step = field === "previous_crop" ? 5 : STEPS.indexOf(field) + 1;
    if (field === "sowing_window") return;
    setTimeout(() => {
      if (step < STEPS.length) location.hash = (isDemo ? "#demo/" : "#farm/") + (step + 1);
      else if (isDemo) runDemo(profile);
      else runRecommend();
    }, 380);
  }

  function screenSurveillance() {
    const p = S.profile;
    if (!S.results || !p.district) {
      render("surveillance", `${S.meta.weather_data_stale ? `<section class="panel warning-line"><h2>${esc(t("weather_stale_title"))}</h2><p>${esc(t("weather_stale", { date: S.meta.weather_data_as_of || t("weather_date_unknown") }))}</p></section>` : ""}
        <section class="panel phase-transition"><span class="eyebrow">Phase 2</span><h2>Choose your planted crop first</h2><p class="muted">Complete the Phase 1 recommendation, then tell ACVE which crop you decided to grow.</p><button class="btn" data-go="#results">Open my Phase 1 plan →</button><button class="btn ghost" data-go="#demo">${esc(t("demo_cta"))}</button></section>`);
      return;
    }
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const defaultSowing = p.sowing_date || `${new Date().getFullYear()}-06-25`;
    const planCrops = S.results?.crops || [];
    const selectedCrop = p.selected_crop || planCrops[0]?.id || "soybean";
    render("surveillance", `
      ${S.meta.weather_data_stale ? `<section class="panel warning-line"><h2>${esc(t("weather_stale_title"))}</h2><p>${esc(t("weather_stale", { date: S.meta.weather_data_as_of || t("weather_date_unknown") }))}</p></section>` : ""}
      <div class="res-head"><h2>📡 ${esc(t("phase2_title"))}</h2><p class="muted">${esc(t("phase2_sub"))}</p></div>
      <section class="panel surveillance-form">
        <label>${esc(t("planted_crops"))}</label>
        <div class="watch-crops">${(planCrops.length ? planCrops : [{id: selectedCrop, label: "Soybean"}]).map((c) => `
          <label class="watch-crop"><input type="checkbox" name="watchCrop" value="${esc(c.id)}" checked><span>${esc(c.label || c.id)}</span><small>${c.share ? `${Math.round(c.share * 100)}% ${esc(t("selected_plan"))}` : esc(t("selected_plan"))}</small></label>`).join("")}</div>
        <label>${esc(t("actual_sowing"))}<input id="watchSowing" type="date" value="${defaultSowing}"></label>
        <label>${esc(t("current_date"))}<input id="watchDate" type="date" value="${today}"></label>
        <label>${esc(t("auto_stage"))}</label>
        <button class="btn" data-surveillance-submit ${S.meta.weather_data_stale ? "disabled" : ""}>${esc(t("run_check"))} ➜</button>
      </section>
      <div id="surveillanceResult"></div>
    `);
  }

  function surveillanceCards(reports) {
    return reports.map((crop) => {
      const d = crop.dry_spell_risk, w = crop.soil_water;
      return `<section class="panel crop-watch-result"><div class="panel-title"><div><span class="eyebrow">${esc(t("crop_watch"))}</span><h2>${esc(crop.crop)}</h2></div></div>
        <section class="metric-grid">
          <div class="metric-card ${crop.alert.toLowerCase()}"><span>${esc(t("crop_alert"))}</span><b>${esc(crop.alert)} risk</b><small>${esc(t("after_sowing", { days: crop.days_after_sowing }))} · ${esc(crop.growth_stage)}</small></div>
          <div class="metric-card ${d.class.toLowerCase()}"><span>${esc(t("next_14_days"))}</span><b>${(d.p_ge7_consecutive_dry_days_next14 * 100).toFixed(0)}% dry-spell chance</b><small>7+ consecutive dry days</small></div>
          <div class="metric-card ${w.class.toLowerCase()}"><span>${esc(t("root_zone"))}</span><b>${esc(w.class)}</b><small>${(w.relative_available_water_now * 100).toFixed(0)}% now · ${(w.relative_available_water_in_14d * 100).toFixed(0)}% forecast</small></div>
        </section><h3>${esc(t("actions_now"))}</h3><ul class="action-list">${crop.actions.map((a) => `<li>✓ ${esc(a)}</li>`).join("")}</ul>
        <p class="note">${esc(crop.model_note)} ${esc(t("data_through", { date: crop.data_as_of || crop.current_date }))}.</p></section>`;
    }).join("");
  }

  function screenDemoSurveillance() {
    if (!S.demoResults) {
      location.hash = "#demo/results";
      return;
    }
    const profile = S.demoProfile;
    const planCrops = S.demoResults.crops || [];
    const selected = profile.watchCrops || [profile.selected_crop || planCrops[0]?.id].filter(Boolean);
    const issueDate = S.demoResults.demo.issue_date;
    render("surveillance", `
      <section class="panel warning-line demo-banner"><span class="chip warn">${esc(t("demo_label"))}</span><p>${esc(t("demo_disclaimer", { issue_date: issueDate, data_date: S.demoResults.demo.data_as_of }))}</p><p>${esc(t("demo_issue", { date: issueDate }))}</p></section>
      <div class="res-head"><h2>📡 ${esc(t("phase2_title"))}</h2><p class="muted">${esc(t("phase2_sub"))}</p></div>
      <section class="panel surveillance-form">
        <label>${esc(t("planted_crops"))}</label>
        <div class="watch-crops">${planCrops.map((crop) => `
          <label class="watch-crop"><input type="checkbox" name="demoWatchCrop" value="${esc(crop.id)}" ${selected.includes(crop.id) ? "checked" : ""}><span>${esc(crop.label || crop.id)}</span><small>${Math.round(crop.share * 100)}% ${esc(t("selected_plan"))}</small></label>`).join("")}</div>
        <label>${esc(t("actual_sowing"))}<input id="demoWatchSowing" type="date" min="2026-06-01" max="${esc(issueDate)}" value="${esc(profile.demoSowingDate || "2026-06-25")}"></label>
        <label>${esc(t("demo_date_label"))}<input type="date" value="${esc(issueDate)}" disabled></label>
        <label>${esc(t("auto_stage"))}</label>
        <button class="btn" data-demo-surveillance-submit>${esc(t("demo_run_watch"))} ➜</button>
      </section>
      <div id="demoSurveillanceResult">${S.demoWatchResults ? surveillanceCards(S.demoWatchResults.crops || [S.demoWatchResults]) : ""}</div>
    `);
  }

  async function runSurveillance() {
    const result = $("#surveillanceResult", view);
    if (S.meta.weather_data_stale) {
      result.innerHTML = `<section class="panel warning-line">${esc(t("weather_stale", { date: S.meta.weather_data_as_of || t("weather_date_unknown") }))}</section>`;
      return;
    }
    result.innerHTML = `<div class="loading compact"><div><h3>Updating crop-risk signals…</h3></div></div>`;
    const payload = {
      district: S.profile.district, soil: S.profile.soil, water: S.profile.water,
      crops: [...view.querySelectorAll("input[name='watchCrop']:checked")].map((input) => input.value),
      actual_sowing_date: $("#watchSowing", view).value,
      current_date: $("#watchDate", view).value, growth_stage: "auto"
    };
    try {
      const r = await api("surveillance", payload);
      result.innerHTML = surveillanceCards(r.crops || [r]);
    } catch (e) {
      result.innerHTML = `<section class="panel warning-line">Unable to calculate surveillance: ${esc(e.message)}</section>`;
    }
  }

  async function runDemoSurveillance() {
    const result = $("#demoSurveillanceResult", view);
    const crops = [...view.querySelectorAll("input[name='demoWatchCrop']:checked")].map((input) => input.value);
    if (!crops.length) {
      result.innerHTML = `<section class="panel warning-line">${esc(t("demo_select_crop"))}</section>`;
      return;
    }
    S.demoProfile.watchCrops = crops;
    S.demoProfile.demoSowingDate = $("#demoWatchSowing", view).value;
    result.innerHTML = `<div class="loading compact"><div><h3>${esc(t("demo_processing_title"))}</h3></div></div>`;
    try {
      const response = await api("demo/surveillance", {
        district: S.demoProfile.district,
        soil: S.demoProfile.soil,
        water: S.demoProfile.water,
        crops,
        actual_sowing_date: S.demoProfile.demoSowingDate,
      });
      S.demoWatchResults = response;
      result.innerHTML = surveillanceCards(response.crops || [response]);
    } catch (e) {
      result.innerHTML = `<section class="panel warning-line">Unable to calculate historical crop watch: ${esc(e.message)}</section>`;
    }
  }

  async function runDemo(profile = S.demoProfile) {
    screenDemoProcessing();
    try {
      const [res] = await Promise.all([
        api("demo/recommend", profile),
      ]);
      if (location.hash.startsWith("#demo/")) {
        S.demoResults = res;
        if (location.hash === "#demo/results") screenResults(true);
        else location.hash = "#demo/results";
      }
    } catch (e) {
      console.error(e);
      if (location.hash.startsWith("#demo/")) {
        render("demo", `<section class="panel warning-line"><h2>${esc(t("demo_cta"))}</h2><p>${esc(e.message)}</p>
          <button class="btn" data-retry-demo>${esc(t("retry"))}</button>
          <button class="btn ghost" data-go="#home">${esc(t("home"))}</button></section>`);
      }
    }
  }

  // ---------------------------------------------------------------- results
  async function runRecommend() {
    render("loading", `
      <div class="loading"><div>
        <svg class="sprout" viewBox="0 0 150 150" aria-hidden="true">
          <ellipse cx="75" cy="128" rx="46" ry="10" fill="#7a4a24" opacity=".85"/>
          <path class="stem" d="M75 126 C75 110 74 100 75 88" stroke="#2e8b57" stroke-width="6" fill="none" stroke-linecap="round"/>
          <path class="leafL" d="M75 92 C58 90 48 78 50 64 C64 64 74 74 75 92Z" fill="#7cc142"/>
          <path class="leafR" d="M75 92 C92 88 102 74 98 60 C84 62 76 74 75 92Z" fill="#5fae3a"/>
          <circle class="drop" cx="40" cy="30" r="4" fill="#6fb1ff"/>
          <circle class="drop" cx="75" cy="22" r="4" fill="#6fb1ff"/>
          <circle class="drop" cx="110" cy="30" r="4" fill="#6fb1ff"/>
        </svg>
        <h3>${esc(t("loading"))}</h3>
      </div></div>`);
    const p = S.profile;
    try {
      const [res] = await Promise.all([
        api("recommend", p),
        new Promise((r) => setTimeout(r, 1600)),
      ]);
      S.results = res;
      store.set("results", res);
      if (location.hash === "#results") screenResults(); else location.hash = "#results";
    } catch (e) {
      console.error(e);
      render("results", `<section class="panel warning-line"><h2>${esc(t("recommendation_error"))}</h2><p>${esc(e.message)}</p>
        <button class="btn" data-retry-recommend>${esc(t("retry"))}</button>
        <button class="btn ghost" data-go="#farm/1">${esc(t("change"))}</button></section>`);
    }
  }

  function countUp(el) {
    const [a, b] = el.dataset.range.split(",").map(Number);
    const t0 = performance.now(), dur = 1100;
    const tick = (now) => {
      const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
      el.textContent = `₹${num(Math.round((a * e) / 100) * 100)} – ${num(Math.round((b * e) / 100) * 100)}`;
      if (k < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  function screenResults(isDemo = false, demoResult = null) {
    if (!isDemo && !S.meta.kharif_planning_open) {
      render("results", `<section class="panel warning-line"><h2>${esc(t("kharif_closed_title"))}</h2><p>${esc(t("kharif_closed"))}</p><button class="btn" data-go="#demo">${esc(t("demo_cta"))}</button><button class="btn ghost" data-go="#home">${esc(t("home"))}</button></section>`);
      return;
    }
    if (!isDemo && S.meta.weather_data_stale) {
      render("results", `<section class="panel warning-line"><h2>${esc(t("weather_stale_title"))}</h2><p>${esc(t("weather_stale", { date: S.meta.weather_data_as_of || t("weather_date_unknown") }))}</p><button class="btn" data-go="#demo">${esc(t("demo_cta"))}</button><button class="btn ghost" data-go="#home">${esc(t("home"))}</button></section>`);
      return;
    }
    const r = isDemo ? (demoResult || S.demoResults) : S.results;
    if (isDemo && !r) { runDemo(S.demoProfile); return; }
    const p = isDemo ? { ...r.demo.inputs, district: r.demo.inputs.district.toLowerCase() } : S.profile;
    const ready = p.district && p.land_area && p.area_unit && p.soil && p.water && p.sowing_window;
    if (!isDemo && !ready) {
      render("results", `
        <div class="loading"><div>
          <div style="font-size:80px">🌱</div>
          <h2 style="margin:10px 0 16px">${esc(t("no_profile"))}</h2>
          <button class="btn" data-go="#farm/1">${esc(t("start"))} ➜</button>
        </div></div>`);
      return;
    }
    if (!isDemo && !S.results) { runRecommend(); return; }
    const cr = r.climate_risk;
    const ds = r.dry_spell_risk;
    const sw = r.soil_water;
    const demoScenario = isDemo
      ? `${esc(distName(p.district))} · ${esc(num(p.land_area))} ${esc(t(p.area_unit === "ha" ? "unit_hectare" : "unit_acre"))} · ${esc(t("soil_" + p.soil))} · ${esc(t("water_" + p.water))} · ${esc(t("timing_" + p.sowing_window))}`
      : "";
    const trade = r.best_single_crop ? `
      <div class="tradeoff">
        <div><span class="trade-label">Diversification trade-off</span>
          <b>Worst 20%: ${r.diversification_benefit_k_rs_ha >= 0 ? "+" : ""}${Number(r.diversification_benefit_k_rs_ha).toFixed(1)}k Rs/ha</b>
          <small>Expected return changes ${((r.recommended_plan.expected_net_return_k_rs_ha -
            r.best_single_crop.expected_net_return_k_rs_ha) >= 0 ? "+" : "")}${(r.recommended_plan.expected_net_return_k_rs_ha -
            r.best_single_crop.expected_net_return_k_rs_ha).toFixed(1)}k Rs/ha versus single-crop ${esc(r.best_single_crop.allocation[0].label)}.</small>
        </div>
      </div>` : "";
    const allocations = r.crops.map((c, i) => `
      <article class="ml-crop">
        <div class="ml-crop-head"><span class="rank">${i + 1}</span><div><h3>${esc(c.label)}</h3><small>${Math.round(c.share * 100)}% allocation · ${Number(c.area).toFixed(2)} ${c.area_unit === "ha" ? "ha" : "acres"}</small></div></div>
        <div class="return-grid">
          <div><span>Expected net return</span><b>Rs ${Number(c.expected_k_rs_ha).toFixed(1)}k/ha</b></div>
          <div><span>Worst 20% season</span><b>Rs ${Number(c.worst20_k_rs_ha).toFixed(1)}k/ha</b></div>
        </div>
        <p class="why">Why: ${esc(c.why)}</p>
        <button class="btn crop-decide" ${isDemo ? `data-demo-decide-crop="${esc(c.id)}"` : `data-decide-crop="${esc(c.id)}"`}>${esc(isDemo ? t("demo_decide_crop") : "I decided to grow this crop")} →</button>
      </article>`).join("");
    const excluded = (r.excluded_crops || []).map((c) => `
      <li><b>${esc(c.label)}</b><span>${esc(c.reason || "Filtered by feasibility rules.")}</span></li>`).join("");
    const sayText = `Recommended plan: ${r.crops.map((c) => `${c.label} ${Math.round(c.share * 100)} percent`).join(", ")}. Monsoon risk ${cr.class}.`;
    render("results", `
      ${isDemo ? `<section class="panel warning-line demo-banner"><span class="chip warn">${esc(t("demo_label"))}</span><p>${esc(t("demo_disclaimer", { issue_date: r.demo.issue_date, data_date: r.demo.data_as_of }))}</p><p>${demoScenario}</p></section>` : ""}
      <div class="res-head">
        <div style="display:flex;align-items:center;gap:10px"><h2 style="flex:1">${esc(isDemo ? t("demo_plan_title") : "Your ML-backed Kharif plan")}</h2>${speakBtn(sayText, "inline")}</div>
        <div class="profile-chips"><span class="chip">📍 ${esc(distName(p.district))}</span><span class="chip">📅 Kharif ${r.input.season_year}</span><span class="chip">🌾 ${Number(r.input.land_area).toFixed(1)} ${r.input.area_unit === "ha" ? "ha" : "acres"}</span></div>
      </div>
      <section class="panel allocation-panel">
        <div class="panel-title"><div><span class="eyebrow">1 · Recommended crop diversification</span><h2>Optimal allocation</h2></div><span class="status-pill">${esc(r.confidence.level)} confidence</span></div>
        <div class="allocation-table"><div class="allocation-row allocation-head"><span>Crop</span><span>Share</span><span>Area</span><span>Expected / worst return</span></div>${r.crops.map((c) => `<div class="allocation-row"><b>${esc(c.label)}</b><span>${Math.round(c.share * 100)}%</span><span>${Number(c.area).toFixed(2)} ${c.area_unit === "ha" ? "ha" : "ac"}</span><span>Rs ${Number(c.expected_k_rs_ha).toFixed(1)}k / Rs ${Number(c.worst20_k_rs_ha).toFixed(1)}k</span></div>`).join("")}</div>
      </section>
      ${isDemo ? "" : `<section class="panel phase-transition">
        <div class="panel-title"><div><span class="eyebrow">Phase 1 complete</span><h2>Which crop did you decide to grow?</h2></div></div>
        <p class="muted">Choose the crop you actually planted. ACVE will use it for the post-sowing dry-spell and soil-water watch.</p>
        <div class="decision-crops">${r.crops.map((c) => `<button class="decision-chip" data-decide-crop="${esc(c.id)}"><b>${esc(c.label)}</b><span>${Math.round(c.share * 100)}% planned</span></button>`).join("")}</div>
      </section>`}
      <section class="metric-grid">
        <div class="metric-card ${cr.class.toLowerCase()}"><span>Monsoon outlook</span><b>${esc(cr.class)} risk</b><small>${(cr.p_deficient_monsoon * 100).toFixed(0)}% deficient vs ${(cr.p_deficient_climatology * 100).toFixed(0)}% baseline · Niño-3.4 ${cr.nino34_latest >= 0 ? "+" : ""}${Number(cr.nino34_latest).toFixed(2)}°C</small></div>
        <div class="metric-card ${ds.class.toLowerCase()}"><span>14-day dry-spell risk</span><b>${esc(ds.class)}</b><small>${(ds.p_ge7_consecutive_dry_days_next14 * 100).toFixed(0)}% chance of 7+ dry days</small></div>
        <div class="metric-card ${sw.class.toLowerCase()}"><span>Soil water hydrology</span><b>${esc(sw.class)} soil water</b><small>${(sw.relative_available_water_now * 100).toFixed(0)}% now · ${(sw.relative_available_water_in_14d * 100).toFixed(0)}% in 14 days</small></div>
        <div class="metric-card ${r.overall_climate_stress.class.toLowerCase()}"><span>Overall stress</span><b>${esc(r.overall_climate_stress.class)}</b><small>${(r.overall_climate_stress.probability * 100).toFixed(0)}% probability above stress threshold</small></div>
      </section>
      ${trade}
      <section class="panel"><div class="panel-title"><div><span class="eyebrow">2 · Crop economics and reasoning</span><h2>Why these crops?</h2></div></div><div class="ml-crops">${allocations}</div></section>
      ${excluded ? `<section class="panel excluded"><div class="panel-title"><div><span class="eyebrow">Model filter</span><h2>Not recommended</h2></div></div><ul>${excluded}</ul></section>` : ""}
      <section class="panel transparency"><div class="panel-title"><div><span class="eyebrow">3 · Transparent advisory</span><h2>Sources and next steps</h2></div></div><p>${esc(r.confidence.statement)}</p><p><b>${esc(t("data_through", { date: ds.data_as_of || r.issue_date }))}.</b> This is the latest input available to the forecast, not a live weather-station reading.</p><p><b>Price baseline:</b> 2026–27 MSP projections and projected costs from PIB-linked data. <b>Climate:</b> IMD gridded rainfall with NASA POWER reanalysis quantile mapping where current IMD data is unavailable.</p>${r.warnings.map((w) => `<p class="warning-line">⚠ ${esc(w)}</p>`).join("")}</section>
      <div class="res-foot"><p class="note">${esc(isDemo ? t("demo_disclaimer", { issue_date: r.demo.issue_date, data_date: r.demo.data_as_of }) : "This is a district-scale research advisory, not a guarantee. Confirm seed, market, pest and water decisions with your local KVK/agricultural extension officer.")}</p><button class="btn ghost" data-go="${isDemo ? "#home" : "#farm/1"}">${esc(isDemo ? t("home") : "✏️ Change farm inputs")}</button></div>
    `);
    if (!isDemo && r.crops[0]) S.fb.crop = S.fb.crop || r.crops[0].id;
  }

  // ---------------------------------------------------------------- guide
  function screenGuide(id) {
    const c = S.meta.crops[id];
    if (!c) { location.hash = "#results"; return; }
    const order = [6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4, 5];
    const fmt = new Intl.DateTimeFormat(LOCALE[S.lang], { month: "short" });
    const months = order.map((m) => {
      const cls = c.sow.includes(m) ? "sow" : c.harvest.includes(m) ? "har" : "";
      return `<div class="month ${cls}">${esc(fmt.format(new Date(2026, m - 1, 1)))}</div>`;
    }).join("");
    const tips = c.tips.map((tp, i) => `<div class="tip"><div class="n">${i + 1}</div><p>${esc(tp[S.lang])}</p></div>`).join("");
    const sayText = `${c.name[S.lang]}. ${t("days_ready", { days: num(c.days) })}. ${c.tips.map((x) => x[S.lang]).join(" ")}`;
    render("guide", `
      <div class="g-hero">
        ${photo(id)}
        <button class="back-btn" data-go="#results" aria-label="${esc(t("back"))}">←</button>
        ${speakBtn(sayText)}
        <h1>${esc(c.name[S.lang])}</h1>
      </div>
      <div class="guide-body">
        <div class="guide-cal">
          <div class="months">${months}</div>
          <div class="legend">
            <span><i style="background:var(--green-2)"></i>${esc(t("sow"))}</span>
            <span><i style="background:var(--sun)"></i>${esc(t("harvest"))}</span>
            <span>⏱️ ${esc(t("days_ready", { days: num(c.days) }))}</span>
          </div>
        </div>
        <div class="guide-tips">
          <div class="section-t">💡 ${esc(t("tips"))}</div>
          <div>${tips}</div>
        </div>
        <div class="guide-actions">
          <a class="btn call" href="tel:18001801551">📞 ${esc(t("helpline"))} · 1800-180-1551</a>
          <button class="btn ghost" data-ask="${id}">💬 ${esc(t("ask_about"))}</button>
        </div>
      </div>
    `);
  }

  // ---------------------------------------------------------------- feedback
  function screenHarvest() {
    const season = S.profile.season || defaultSeason;
    const ids = Object.keys(S.meta.crops).filter((id) => S.meta.crops[id].season === season);
    if (!S.fb.crop || !ids.includes(S.fb.crop)) S.fb.crop = S.results?.crops?.[0]?.id && ids.includes(S.results.crops[0].id) ? S.results.crops[0].id : null;
    const fb = S.fb;
    render("harvest", `<div class="narrow">
      <div class="q" style="margin-top:12px"><h2>${esc(t("fb_title"))}</h2>${speakBtn(t("fb_title"), "inline")}</div>
      <div class="section-t">🌾 ${esc(t("fb_which"))}</div>
      <div class="fb-crops">${ids.map((id, i) => `
        <button class="fb-crop ${fb.crop === id ? "sel" : ""}" data-fbcrop="${id}" style="animation-delay:${i * 0.04}s">${photo(id)}<span>${esc(cropName(id))}</span></button>`).join("")}
      </div>
      <div class="fb-two"><div>
      <div class="section-t">⚖️ ${esc(t("fb_qty"))}</div>
      <div class="stepper">
        <button data-step="-0.5" aria-label="minus">−</button>
        <div class="val"><b id="qty">${num(fb.quintals)}</b><span>${esc(t("fb_unit"))}</span></div>
        <button data-step="0.5" aria-label="plus">+</button>
      </div>
      </div><div>
      <div class="section-t">🙂 ${esc(t("fb_feel"))}</div>
      <div class="feel">
        ${[["good", "😊"], ["okay", "😐"], ["bad", "😟"]].map(([k, e]) => `<button class="${fb.rating === k ? "sel" : ""}" data-feel="${k}"><span class="e">${e}</span><span>${esc(t(k))}</span></button>`).join("")}
      </div>
      </div></div>
      <button class="btn" id="sendFb" style="margin-top:22px">📤 ${esc(t("send"))}</button>
      <p class="note" id="fbNote">${esc(t("fb_note"))}</p>
    </div>`);
  }

  async function sendFeedback() {
    const fb = S.fb;
    if (!fb.crop || !fb.rating) {
      const n = $("#fbNote", view); n.textContent = t("fb_pick"); n.style.color = "var(--red)"; return;
    }
    const res = await api("feedback", { crop: fb.crop, rating: fb.rating, quintals: fb.quintals, district: S.profile.district, season: S.profile.season });
    S.summary = await api("feedback/summary");
    S.lastThanks = res.summary;
    S.fb = { crop: null, quintals: 5, rating: null };
    location.hash = "#thanks";
  }

  function screenThanks() {
    const district = S.profile.district ? distName(S.profile.district) : "Vidarbha";
    const n = Math.max(1, S.summary?.all_total ?? 1);
    render("thanks", `
      <div class="thanks narrow">
        <div class="big">🎉</div>
        <h1>${esc(t("thanks"))}</h1>
        <p class="muted" style="font-size:19px">${esc(t("thanks_sub", { district }))}</p>
        <div class="community"><div class="faces"><span>😊</span><span>🧑‍🌾</span><span>👩‍🌾</span></div>${esc(t("thanks_count", { n: num(n) }))}</div>
        <button class="btn" data-go="#home" style="margin-top:28px">🏠 ${esc(t("home"))}</button>
      </div>`);
    confetti();
  }

  function confetti() {
    const box = document.createElement("div");
    box.className = "confetti";
    const colors = ["#7cc142", "#f4b400", "#2e8b57", "#f08a24", "#6fb1ff", "#d64545"];
    for (let i = 0; i < 80; i++) {
      const p = document.createElement("i");
      p.style.left = Math.random() * 100 + "%";
      p.style.background = colors[i % colors.length];
      p.style.animationDuration = 1.8 + Math.random() * 1.6 + "s";
      p.style.animationDelay = Math.random() * 0.5 + "s";
      p.style.transform = `rotate(${Math.random() * 360}deg)`;
      box.appendChild(p);
    }
    document.body.appendChild(box);
    setTimeout(() => box.remove(), 4200);
  }

  // ---------------------------------------------------------------- chat
  function setChatMode() {
    const m = S.meta?.chat_mode || "offline";
    $("#chatMode").textContent = t("chat_mode_" + m);
  }
  function renderChips() {
    $("#chatChips").innerHTML = t("chips").map((c) => `<button type="button">${esc(c)}</button>`).join("");
  }
  function addMsg(role, text) {
    const log = $("#chatLog");
    const div = document.createElement("div");
    div.className = "msg " + (role === "user" ? "me" : "bot");
    div.textContent = text;
    if (role !== "user") {
      const b = document.createElement("button");
      b.className = "say"; b.type = "button"; b.textContent = "🔊 " + t("listen");
      b.onclick = () => speak(text, b);
      div.appendChild(document.createElement("br"));
      div.appendChild(b);
    }
    log.appendChild(div);
    log.scrollTop = log.scrollHeight;
    return div;
  }
  function openChat(prefill) {
    phone.classList.add("chat-open");
    $("#chat").setAttribute("aria-hidden", "false");
    if (!$("#chatLog").children.length) addMsg("bot", t("chat_hello"));
    if (prefill) { $("#chatText").value = prefill; }
    setTimeout(() => $("#chatText").focus({ preventScroll: true }), 350);
  }
  function closeChat() {
    phone.classList.remove("chat-open");
    $("#chat").setAttribute("aria-hidden", "true");
  }
  async function sendChat(text) {
    text = text.trim();
    if (!text) return;
    $("#chatText").value = "";
    addMsg("user", text);
    const typing = document.createElement("div");
    typing.className = "msg bot typing";
    typing.innerHTML = "<span></span><span></span><span></span>";
    $("#chatLog").appendChild(typing);
    $("#chatLog").scrollTop = 1e9;
    const p = S.profile;
    try {
      const [res] = await Promise.all([
        api("chat", { message: text, lang: S.lang, profile: p, history: S.chat }),
        new Promise((r) => setTimeout(r, 500)),
      ]);
      typing.remove();
      addMsg("bot", res.reply);
      S.chat.push({ role: "user", text }, { role: "assistant", text: res.reply });
      if (res.mode && S.meta) { S.meta.chat_mode = res.mode; setChatMode(); }
    } catch {
      typing.remove();
      addMsg("bot", "⚠️ " + (S.lang === "en" ? "Could not connect. Please try again." : S.lang === "hi" ? "कनेक्ट नहीं हो पाया. फिर कोशिश करें." : "जोडणी झाली नाही. पुन्हा प्रयत्न करा."));
    }
  }

  $("#chatForm").addEventListener("submit", (e) => { e.preventDefault(); sendChat($("#chatText").value); });
  $("#chatChips").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) sendChat(b.textContent); });
  $("#chatClose").addEventListener("click", () => { history.length > 1 && location.hash === "#chat" ? history.back() : (location.hash = "#" + S.lastRoute); });
  $("#fab").addEventListener("click", () => { location.hash = "#chat"; });

  // voice input
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const mic = $("#micBtn");
  if (!SR) mic.style.display = "none";
  else {
    let rec = null;
    mic.addEventListener("click", () => {
      if (rec) { rec.stop(); return; }
      rec = new SR();
      rec.lang = LOCALE[S.lang];
      rec.interimResults = false;
      rec.onresult = (e) => { const said = e.results[0][0].transcript; sendChat(said); };
      rec.onend = () => { mic.classList.remove("rec"); rec = null; };
      rec.onerror = () => { mic.classList.remove("rec"); rec = null; };
      mic.classList.add("rec");
      rec.start();
    });
  }

  // ---------------------------------------------------------------- events
  view.addEventListener("click", (e) => {
    const go = e.target.closest("[data-go]");
    if (go) { e.preventDefault(); location.hash = go.dataset.go; return; }
    const pk = e.target.closest("[data-pick]");
    if (pk) { pick(pk.dataset.pick, pk.dataset.val, pk); return; }
    const next = e.target.closest("[data-next-field]");
    if (next) {
      e.preventDefault();
      const isDemo = location.hash.startsWith("#demo/");
      const profile = isDemo ? S.demoProfile : S.profile;
      if (next.dataset.nextField === "land") {
        const value = Number($("#landArea", view).value);
        if (!Number.isFinite(value) || value <= 0) return;
        profile.land_area = value;
        profile.area_unit = $("#areaUnit", view).value;
        if (isDemo) {
          S.demoResults = null;
          location.hash = "#demo/3";
        } else {
          profile.selected_crop = null;
          profile.sowing_date = null;
          S.results = null;
          store.set("profile", S.profile);
          store.set("results", null);
          location.hash = "#farm/3";
        }
      } else {
        const risk = Number($("#riskPreference", view).value);
        profile.risk_preference = ["cautious", "balanced", "return_seeking"][risk];
        if (isDemo) runDemo(profile);
        else {
          store.set("profile", S.profile);
          runRecommend();
        }
      }
      return;
    }
    const decision = e.target.closest("[data-decide-crop]");
    if (decision) {
      S.profile.selected_crop = decision.dataset.decideCrop;
      S.profile.sowing_date = S.profile.sowing_date || `${new Date().getFullYear()}-06-25`;
      store.set("profile", S.profile);
      location.hash = "#surveillance";
      return;
    }
    const demoDecision = e.target.closest("[data-demo-decide-crop]");
    if (demoDecision) {
      S.demoProfile.selected_crop = demoDecision.dataset.demoDecideCrop;
      S.demoProfile.watchCrops = [demoDecision.dataset.demoDecideCrop];
      S.demoWatchResults = null;
      location.hash = "#demo/watch";
      return;
    }
    const ask = e.target.closest("[data-ask]");
    if (ask) {
      const q = { en: `Tips for ${cropName(ask.dataset.ask)}`, mr: `${cropName(ask.dataset.ask)} साठी टिप्स`, hi: `${cropName(ask.dataset.ask)} के लिए सुझाव` }[S.lang];
      location.hash = "#chat"; setTimeout(() => sendChat(q), 400); return;
    }
    const fc = e.target.closest("[data-fbcrop]");
    if (fc) { S.fb.crop = fc.dataset.fbcrop; $$("[data-fbcrop]", view).forEach((b) => b.classList.toggle("sel", b === fc)); return; }
    const st = e.target.closest("[data-step]");
    if (st) { S.fb.quintals = Math.max(0, Math.min(60, S.fb.quintals + Number(st.dataset.step))); $("#qty", view).textContent = num(S.fb.quintals); return; }
    const fl = e.target.closest("[data-feel]");
    if (fl) { S.fb.rating = fl.dataset.feel; $$("[data-feel]", view).forEach((b) => b.classList.toggle("sel", b === fl)); return; }
    if (e.target.closest("#sendFb")) { sendFeedback(); return; }
    if (e.target.closest("[data-retry-boot]")) { location.reload(); return; }
    if (e.target.closest("[data-retry-recommend]")) { runRecommend(); return; }
    if (e.target.closest("[data-retry-demo]")) { runDemo(); return; }
    if (e.target.closest("[data-credits]")) { e.preventDefault(); openCredits(); }
    if (e.target.closest("[data-surveillance-submit]")) { runSurveillance(); return; }
    if (e.target.closest("[data-demo-surveillance-submit]")) { runDemoSurveillance(); return; }
  });

  $$(".lang button").forEach((b) => b.addEventListener("click", () => {
    if (S.lang === b.dataset.lang) return;
    S.lang = b.dataset.lang; store.set("lang", S.lang);
    applyStatic();
    route(true);
  }));

  function openCredits() {
    const seen = new Set();
    $("#creditsList").innerHTML = Object.values(window.IMAGES).filter((im) => !seen.has(im.url) && seen.add(im.url))
      .map((im) => `<li>“${esc(im.title)}” — ${esc(im.src)}, ${esc(im.lic)}</li>`).join("");
    $("#credits").classList.add("open");
  }
  $("#creditsClose").addEventListener("click", () => $("#credits").classList.remove("open"));
  $("#footCredits").addEventListener("click", (e) => { e.preventDefault(); openCredits(); });

  // ---------------------------------------------------------------- router
  function route(sameScreen) {
    const h = (location.hash || "#home").slice(1);
    const [name, arg] = h.split("/");
    if (name === "chat") {
      if (!view.children.length) screenHome();
      openChat();
      return;
    }
    closeChat();
    S.lastRoute = h;
    if (sameScreen) prevDepth = DEPTH[name] ?? 0;
    switch (name) {
      case "farm": return screenFarm(Number(arg));
      case "results": return screenResults();
      case "demo":
        if (arg === "watch") return screenDemoSurveillance();
        if (arg === "results") return screenResults(true);
        if (arg) return screenFarm(Number(arg), true);
        return screenDemoIntro();
      case "surveillance": return screenSurveillance();
      case "guide": return screenGuide(arg);
      case "harvest": return screenHarvest();
      case "thanks": return screenThanks();
      default: return screenHome();
    }
  }
  window.addEventListener("hashchange", () => route(false));

  // ---------------------------------------------------------------- boot
  (async function boot() {
    try {
      [S.meta, S.summary] = await Promise.all([api("meta"), api("feedback/summary")]);
    } catch (e) {
      view.innerHTML = `<div class="loading"><div><div style="font-size:64px">🔌</div><h3>${esc(t("server_error"))}</h3>
        <p>${esc(e.message)}</p><button class="btn" type="button" data-retry-boot>${esc(t("retry"))}</button></div></div>`;
      return;
    }
    applyStatic();
    route(true);
    if ("speechSynthesis" in window) {
      refreshVoices();
      window.speechSynthesis.addEventListener("voiceschanged", refreshVoices);
    }
  })();
})();
