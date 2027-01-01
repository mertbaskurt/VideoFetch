(() => {
  const state = {
    downloads: [],
    detected: [],
    filter: "all",
    settings: null,
    extensionDir: "",
    platform: "darwin",
    probeData: null,
    selectedProbeQuality: "best",
  };

  const el = (id) => document.getElementById(id);

  function toast(message, type = "info") {
    const box = document.createElement("div");
    box.className = `toast ${type}`;
    box.textContent = message;
    el("toastContainer").appendChild(box);
    setTimeout(() => box.remove(), 3800);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function formatBytes(bytes) {
    if (!bytes || bytes <= 0) return "";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let val = bytes;
    let idx = 0;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx++;
    }
    return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
  }

  function formatSpeed(bps) {
    if (!bps || bps <= 0) return "";
    return `${formatBytes(bps)}/sn`;
  }

  function formatDuration(sec) {
    if (sec === null || sec === undefined || Number.isNaN(sec)) return "";
    const s = Math.max(0, Math.floor(sec));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (h > 0) {
      return `${h}:${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
    }
    return `${String(m).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }

  async function api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  async function loadHealth() {
    try {
      const data = await api("/api/health");
      state.extensionDir = data.extension_dir || "";
      state.platform = data.platform || "darwin";
      el("extPathBox").textContent = state.extensionDir;
      const badge = el("engineBadge");
      badge.classList.remove("offline");
      badge.classList.add("online");
      const parts = [];
      if (data.yt_dlp) parts.push(`yt-dlp ${data.yt_dlp_version || ""}`.trim());
      if (data.ffmpeg) parts.push("FFmpeg");
      el("engineText").textContent = parts.length ? `Hazır · ${parts.join(" + ")}` : "Motor eksik";
    } catch {
      const badge = el("engineBadge");
      badge.classList.remove("online");
      badge.classList.add("offline");
      el("engineText").textContent = "Sunucu bağlantısı yok";
    }
  }

  async function loadSettings() {
    try {
      const { settings } = await api("/api/settings");
      state.settings = settings;
      el("qualitySelect").value = settings.default_quality || "best";
      el("containerSelect").value = settings.default_container || "mp4";
      el("cookiesSelect").value = settings.default_cookies || "none";
      el("subtitlesSelect").value = settings.default_subtitles || "none";

      el("setOutputDir").value = settings.output_dir || "";
      el("setQuality").value = settings.default_quality || "best";
      el("setContainer").value = settings.default_container || "mp4";
      el("setCookies").value = settings.default_cookies || "none";
      el("setMaxConcurrent").value = settings.max_concurrent || 3;
      el("setFragments").value = settings.concurrent_fragments || 8;
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function pollState() {
    try {
      const [dlRes, detRes] = await Promise.all([
        api("/api/downloads"),
        api("/api/detected"),
      ]);
      state.downloads = dlRes.downloads || [];
      state.detected = detRes.streams || [];
      renderDownloads();
      renderDetected();
    } catch {
      // ignore transient poll errors
    }
  }

  function statusLabel(job) {
    switch (job.status) {
      case "queued": return "Sırada";
      case "downloading": return "İndiriliyor";
      case "merging": return "Birleştiriliyor";
      case "paused": return "Duraklatıldı";
      case "completed": return "Tamamlandı";
      case "failed": return "Hatalı";
      case "cancelled": return "İptal";
      default: return job.status;
    }
  }

  function matchesFilter(job) {
    if (state.filter === "all") return true;
    if (state.filter === "active") return ["queued", "downloading", "merging"].includes(job.status);
    return job.status === state.filter;
  }

  function renderDownloads() {
    const all = state.downloads;
    el("countAll").textContent = String(all.length);
    el("countActive").textContent = String(all.filter((j) => ["queued", "downloading", "merging"].includes(j.status)).length);
    el("countPaused").textContent = String(all.filter((j) => j.status === "paused").length);
    el("countCompleted").textContent = String(all.filter((j) => j.status === "completed").length);
    el("countFailed").textContent = String(all.filter((j) => j.status === "failed").length);

    const list = all.filter(matchesFilter);
    const container = el("downloadList");
    if (!list.length) {
      container.innerHTML = `
        <div class="empty-state">
          <div class="empty-icon">⬇️</div>
          <p>Bu listede indirme yok</p>
          <span>Yukarıya bir video bağlantısı yapıştırın veya Chrome eklentisinden tek tıkla gönderin.</span>
        </div>`;
      return;
    }

    container.innerHTML = list.map((job) => {
      const pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
      const isActive = ["queued", "downloading", "merging"].includes(job.status);
      const isPausedOrFailed = ["paused", "failed", "cancelled"].includes(job.status);
      const qualityBadge = job.quality === "audio" ? "SES" : (job.quality === "best" ? "EN İYİ" : `${job.quality}P`);
      const sizeText = job.total_bytes
        ? `${formatBytes(job.downloaded_bytes)} / ${formatBytes(job.total_bytes)}`
        : (job.downloaded_bytes ? formatBytes(job.downloaded_bytes) : "");
      const speedText = formatSpeed(job.speed);
      const etaText = job.eta && job.status === "downloading" ? `Kalan: ${formatDuration(job.eta)}` : "";

      const rightStats = [sizeText, speedText, etaText].filter(Boolean).join(" · ");

      return `
        <article class="dl-item" data-id="${escapeHtml(job.id)}">
          <div class="dl-top">
            <div class="dl-title-wrap">
              <div class="dl-title">${escapeHtml(job.title || job.url)}</div>
              <div class="dl-sub">
                <span class="pill pill-${escapeHtml(job.status)}">${escapeHtml(statusLabel(job))}</span>
                <span class="pill pill-format">${escapeHtml(qualityBadge)} · ${escapeHtml((job.container || "mp4").toUpperCase())}</span>
                <span>${escapeHtml(job.domain || "")}</span>
                ${job.filename ? `<span>• ${escapeHtml(job.filename)}</span>` : ""}
              </div>
            </div>
            <div class="dl-actions">
              ${isActive ? `<button class="btn btn-ghost btn-sm" data-action="pause" data-id="${escapeHtml(job.id)}">Duraklat</button>` : ""}
              ${isPausedOrFailed ? `<button class="btn btn-secondary btn-sm" data-action="resume" data-id="${escapeHtml(job.id)}">${job.status === "failed" ? "Tekrar Dene" : "Devam Et"}</button>` : ""}
              ${job.status === "completed" ? `<button class="btn btn-secondary btn-sm" data-action="reveal" data-id="${escapeHtml(job.id)}">${state.platform === "darwin" ? "Finder'da Göster" : "Klasörde Göster"}</button>` : ""}
              <button class="btn btn-danger btn-sm" data-action="delete" data-id="${escapeHtml(job.id)}">Sil</button>
            </div>
          </div>

          <div class="progress-track">
            <div class="progress-fill ${escapeHtml(job.status)}" style="width: ${pct}%"></div>
          </div>

          <div class="dl-stats">
            <span>${escapeHtml(job.phase || statusLabel(job))} · %${pct.toFixed(1)}</span>
            <span>${escapeHtml(rightStats)}</span>
          </div>

          ${job.error ? `<div class="dl-error">${escapeHtml(job.error)}</div>` : ""}
          ${job.warning ? `<div class="dl-warning">⚠️ ${escapeHtml(job.warning)}</div>` : ""}
        </article>
      `;
    }).join("");
  }

  function renderDetected() {
    const container = el("detectedList");
    if (!state.detected.length) {
      container.innerHTML = `
        <div class="empty-state compact">
          <p>Henüz yakalanan akış yok</p>
          <span>Chrome'da video içeren bir sayfa açtığınızda .m3u8, .mpd ve .mp4 akışları burada otomatik listelenir.</span>
        </div>`;
      return;
    }

    container.innerHTML = state.detected.map((s) => {
      const sizeStr = s.content_length ? formatBytes(s.content_length) : "";
      return `
        <div class="stream-item">
          <div class="stream-top">
            <div class="stream-title" title="${escapeHtml(s.page_title)}">${escapeHtml(s.page_title)}</div>
            <span class="pill pill-format">${escapeHtml(s.media_type)}</span>
          </div>
          <div class="stream-url" title="${escapeHtml(s.url)}">${escapeHtml(s.url)}</div>
          <div class="stream-bottom">
            <span class="mini-sub">${escapeHtml(sizeStr || (s.referer ? new URL(s.referer).hostname : ""))}</span>
            <button class="btn btn-primary btn-sm" data-stream-id="${escapeHtml(s.id)}">İndir</button>
          </div>
        </div>
      `;
    }).join("");
  }

  function collectComposerPayload(overrides = {}) {
    return {
      url: el("urlInput").value.trim(),
      quality: el("qualitySelect").value,
      container: el("containerSelect").value,
      cookies_browser: el("cookiesSelect").value,
      subtitles: el("subtitlesSelect").value,
      referer: el("refererInput").value.trim() || undefined,
      audio_lang: el("audioLangInput").value.trim() || undefined,
      playlist: el("playlistCheckbox").checked,
      ...overrides,
    };
  }

  async function startDownload(payload) {
    if (!payload.url) {
      toast("Lütfen bir video bağlantısı girin.", "error");
      el("urlInput").focus();
      return;
    }
    try {
      await api("/api/downloads", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      toast("İndirme kuyruğa eklendi.", "success");
      pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function probeCurrentUrl() {
    const url = el("urlInput").value.trim();
    if (!url) {
      toast("Analiz etmek için bir bağlantı yapıştırın.", "error");
      el("urlInput").focus();
      return;
    }
    const btn = el("btnProbe");
    btn.disabled = true;
    btn.textContent = "Analiz ediliyor...";
    try {
      const { info } = await api("/api/probe", {
        method: "POST",
        body: JSON.stringify({
          url,
          referer: el("refererInput").value.trim() || undefined,
          cookies_browser: el("cookiesSelect").value,
        }),
      });
      state.probeData = info;
      state.selectedProbeQuality = "best";
      renderProbeCard(info);
    } catch (err) {
      toast(err.message, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = "Analiz Et";
    }
  }

  function renderProbeCard(info) {
    el("probeTitle").textContent = info.title || "Video";
    const metaParts = [
      info.extractor,
      info.uploader,
      info.duration ? `Süre: ${formatDuration(info.duration)}` : "",
      info.is_playlist ? "Oynatma Listesi" : "",
    ].filter(Boolean);
    el("probeMeta").textContent = metaParts.join(" · ");

    const img = el("probeThumb");
    if (info.thumbnail) {
      img.src = info.thumbnail;
      img.parentElement.classList.remove("hidden");
    } else {
      img.parentElement.classList.add("hidden");
    }

    const standardHeights = [2160, 1440, 1080, 720, 480, 360];
    const available = (info.heights || []).filter((h) => standardHeights.includes(h) || h >= 240);
    const uniqueTargets = [];
    for (const h of [2160, 1440, 1080, 720, 480, 360]) {
      if (available.some((ah) => ah >= h)) uniqueTargets.push(String(h));
    }

    const chips = [
      { value: "best", label: "En İyi" },
      ...uniqueTargets.map((h) => ({ value: h, label: `${h}p` })),
      { value: "audio", label: "Sadece Ses (MP3)" },
    ];

    const chipContainer = el("probeHeights");
    chipContainer.innerHTML = chips.map((c) => `
      <button type="button" class="chip ${c.value === state.selectedProbeQuality ? "selected" : ""}" data-probe-q="${c.value}">
        ${escapeHtml(c.label)}
      </button>
    `).join("");

    const audioSelect = el("probeAudioSelect");
    if (info.audio_langs && info.audio_langs.length > 1) {
      audioSelect.innerHTML = `<option value="">Varsayılan Ses</option>` + info.audio_langs
        .map((a) => `<option value="${escapeHtml(a.code)}">Ses: ${escapeHtml(a.label)} (${escapeHtml(a.code)})</option>`)
        .join("");
      audioSelect.classList.remove("hidden");
    } else {
      audioSelect.classList.add("hidden");
      audioSelect.innerHTML = "";
    }

    el("probeCard").classList.remove("hidden");
  }

  // Event bindings
  el("btnDownload").addEventListener("click", () => {
    startDownload(collectComposerPayload());
  });

  el("urlInput").addEventListener("keydown", (e) => {
    if (e.key === "Enter") {
      startDownload(collectComposerPayload());
    }
  });

  el("btnProbe").addEventListener("click", probeCurrentUrl);

  el("btnCloseProbe").addEventListener("click", () => {
    el("probeCard").classList.add("hidden");
  });

  el("probeHeights").addEventListener("click", (e) => {
    const chip = e.target.closest("[data-probe-q]");
    if (!chip) return;
    state.selectedProbeQuality = chip.dataset.probeQ;
    for (const c of el("probeHeights").querySelectorAll(".chip")) {
      c.classList.toggle("selected", c === chip);
    }
  });

  el("btnProbeDownload").addEventListener("click", () => {
    const q = state.selectedProbeQuality;
    const overrides = {
      quality: q,
      title: state.probeData?.title,
    };
    if (q === "audio") {
      overrides.container = "mp3";
    }
    const audioLang = el("probeAudioSelect").value;
    if (audioLang) overrides.audio_lang = audioLang;
    startDownload(collectComposerPayload(overrides));
  });

  el("btnToggleAdvanced").addEventListener("click", () => {
    const adv = el("advancedRow");
    adv.classList.toggle("hidden");
    el("btnToggleAdvanced").textContent = adv.classList.contains("hidden") ? "Gelişmiş ▾" : "Gelişmiş ▴";
  });

  el("filterTabs").addEventListener("click", (e) => {
    const tab = e.target.closest(".tab");
    if (!tab) return;
    state.filter = tab.dataset.filter;
    for (const t of el("filterTabs").querySelectorAll(".tab")) {
      t.classList.toggle("active", t === tab);
    }
    renderDownloads();
  });

  el("downloadList").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-action]");
    if (!btn) return;
    const { action, id } = btn.dataset;
    try {
      if (action === "delete") {
        await api(`/api/downloads/${id}`, { method: "DELETE" });
      } else {
        await api(`/api/downloads/${id}/${action}`, { method: "POST", body: "{}" });
      }
      pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("detectedList").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-stream-id]");
    if (!btn) return;
    const stream = state.detected.find((s) => s.id === btn.dataset.streamId);
    if (!stream) return;
    startDownload(collectComposerPayload({
      url: stream.url,
      referer: stream.referer || stream.page_url || undefined,
      origin: stream.origin || undefined,
      user_agent: stream.user_agent || undefined,
      title: stream.page_title || undefined,
    }));
  });

  el("btnClearCompleted").addEventListener("click", async () => {
    try {
      const { removed } = await api("/api/downloads/clear-completed", { method: "POST", body: "{}" });
      toast(`${removed} tamamlanmış kayıt temizlendi.`, "success");
      pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("btnClearDetected").addEventListener("click", async () => {
    try {
      await api("/api/detected", { method: "DELETE" });
      pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("btnOpenFolder").addEventListener("click", async () => {
    try {
      await api("/api/open-folder", { method: "POST", body: "{}" });
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("btnOpenExtFolder").addEventListener("click", async () => {
    try {
      await api("/api/open-extension-folder", { method: "POST", body: "{}" });
    } catch (err) {
      toast(err.message, "error");
    }
  });

  el("btnSettingsModal").addEventListener("click", () => {
    loadSettings();
    el("settingsModal").classList.remove("hidden");
  });

  el("btnExtensionModal").addEventListener("click", () => {
    el("extensionModal").classList.remove("hidden");
  });

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => {
      el(btn.dataset.closeModal).classList.add("hidden");
    });
  });

  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (e) => {
      if (e.target === backdrop) backdrop.classList.add("hidden");
    });
  });

  el("btnSaveSettings").addEventListener("click", async () => {
    try {
      await api("/api/settings", {
        method: "POST",
        body: JSON.stringify({
          output_dir: el("setOutputDir").value.trim(),
          default_quality: el("setQuality").value,
          default_container: el("setContainer").value,
          default_cookies: el("setCookies").value,
          max_concurrent: Number(el("setMaxConcurrent").value),
          concurrent_fragments: Number(el("setFragments").value),
        }),
      });
      await loadSettings();
      el("settingsModal").classList.add("hidden");
      toast("Ayarlar kaydedildi.", "success");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // Boot
  loadHealth();
  loadSettings();
  pollState();
  setInterval(pollState, 1000);
  setInterval(loadHealth, 12000);
})();
