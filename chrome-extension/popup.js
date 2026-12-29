const DASHBOARD_URL = "http://127.0.0.1:17890";

let activeTab = null;
let tabStreams = [];
let isDirectSite = false;

const el = (id) => document.getElementById(id);

function showFeedback(text, isError = false) {
  const box = el("feedback");
  box.textContent = text;
  box.className = isError ? "feedback error" : "feedback";
  setTimeout(() => box.classList.add("hidden"), 3500);
}

function formatBytes(bytes) {
  if (!bytes || bytes <= 0) return "";
  const units = ["B", "KB", "MB", "GB"];
  let val = bytes;
  let i = 0;
  while (val >= 1024 && i < units.length - 1) {
    val /= 1024;
    i++;
  }
  return `${val.toFixed(1)} ${units[i]}`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function currentOptions() {
  return {
    quality: el("qualitySelect").value,
    container: el("containerSelect").value,
    cookies_browser: el("cookiesCheckbox").checked ? "chrome" : "none",
  };
}

function savePrefs() {
  chrome.storage.local.set({
    quality: el("qualitySelect").value,
    container: el("containerSelect").value,
    useCookies: el("cookiesCheckbox").checked,
    floatingButton: el("floatingCheckbox").checked,
  });
}

async function checkServer() {
  chrome.runtime.sendMessage({ type: "CHECK_HEALTH" }, (resp) => {
    const status = el("serverStatus");
    if (resp && resp.ok) {
      status.className = "status online";
      el("statusText").textContent = "Sunucu bağlı";
    } else {
      status.className = "status offline";
      el("statusText").textContent = "Kapalı · VideoFetch'i başlatın";
    }
  });
}

function updatePrimaryAction() {
  const mainBtn = el("btnDownloadPage");
  const forceBtn = el("btnForcePageUrl");
  if (!isDirectSite && tabStreams.length > 0) {
    const best = tabStreams[0];
    mainBtn.textContent = `Yakalanan Videoyu İndir (${best.media_type})`;
    mainBtn.disabled = false;
    forceBtn.classList.remove("hidden");
  } else if (!isDirectSite && tabStreams.length === 0) {
    mainBtn.textContent = "Akış bekleniyor — videoyu oynatın (Play)";
    mainBtn.disabled = true;
    forceBtn.textContent = "Yine de Sayfa Linkiyle Dene (yt-dlp)";
    forceBtn.classList.remove("hidden");
  } else {
    mainBtn.textContent = "Bu Sayfanın Videosunu İndir (yt-dlp)";
    mainBtn.disabled = false;
    forceBtn.classList.add("hidden");
  }
}

function renderStreams() {
  el("streamCount").textContent = String(tabStreams.length);
  updatePrimaryAction();
  const container = el("streamList");
  if (!tabStreams.length) {
    container.innerHTML = `<div class="empty">Sayfada videoyu oynattığınızda .m3u8, .mpd ve .mp4 akışları burada otomatik listelenir.</div>`;
    return;
  }

  container.innerHTML = tabStreams.map((s, idx) => `
    <div class="stream-card">
      <div class="stream-meta">
        <div class="stream-badges">
          <span class="badge">${escapeHtml(s.media_type)}</span>
          ${s.content_length ? `<span class="size">${escapeHtml(formatBytes(s.content_length))}</span>` : ""}
        </div>
        <div class="stream-url" title="${escapeHtml(s.url)}">${escapeHtml(s.url)}</div>
      </div>
      <button class="btn-sm" data-idx="${idx}">İndir</button>
    </div>
  `).join("");
}

function sendDownload(payload) {
  chrome.runtime.sendMessage({ type: "SEND_TO_VIDEOFETCH", payload }, (resp) => {
    if (resp && resp.ok) {
      showFeedback("İndirme VideoFetch kuyruğuna eklendi!");
    } else {
      showFeedback(resp?.error || "VideoFetch sunucusuna bağlanılamadı. Önce VideoFetch uygulamasını başlatın.", true);
    }
  });
}

async function init() {
  const prefs = await chrome.storage.local.get({
    quality: "best",
    container: "mp4",
    useCookies: false,
    floatingButton: true,
  });
  el("qualitySelect").value = prefs.quality;
  el("containerSelect").value = prefs.container;
  el("cookiesCheckbox").checked = Boolean(prefs.useCookies);
  el("floatingCheckbox").checked = prefs.floatingButton !== false;

  ["qualitySelect", "containerSelect", "cookiesCheckbox", "floatingCheckbox"].forEach((id) => {
    el(id).addEventListener("change", savePrefs);
  });

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  activeTab = tab || null;
  if (activeTab) {
    el("currentPageTitle").textContent = activeTab.title || activeTab.url || "";
    chrome.runtime.sendMessage({ type: "GET_TAB_STREAMS", tabId: activeTab.id }, (resp) => {
      if (resp && resp.ok) {
        tabStreams = resp.streams || [];
        isDirectSite = Boolean(resp.isDirectSite);
        renderStreams();
      }
    });
  }

  checkServer();
}

el("btnOpenDashboard").addEventListener("click", () => {
  chrome.tabs.create({ url: DASHBOARD_URL });
});

el("btnDownloadPage").addEventListener("click", () => {
  if (!activeTab || !activeTab.url || !/^https?:\/\//i.test(activeTab.url)) {
    showFeedback("Bu sekmede geçerli bir web sayfası yok.", true);
    return;
  }
  if (!isDirectSite && tabStreams.length > 0) {
    const stream = tabStreams[0];
    sendDownload({
      url: stream.url,
      title: stream.page_title || activeTab.title || undefined,
      referer: stream.referer || activeTab.url || undefined,
      origin: stream.origin || undefined,
      user_agent: stream.user_agent || undefined,
      ...currentOptions(),
    });
    return;
  }
  sendDownload({
    url: activeTab.url,
    title: activeTab.title || undefined,
    ...currentOptions(),
  });
});

el("btnForcePageUrl").addEventListener("click", () => {
  if (!activeTab || !activeTab.url || !/^https?:\/\//i.test(activeTab.url)) {
    showFeedback("Bu sekmede geçerli bir web sayfası yok.", true);
    return;
  }
  sendDownload({
    url: activeTab.url,
    title: activeTab.title || undefined,
    ...currentOptions(),
  });
});

el("streamList").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-idx]");
  if (!btn) return;
  const stream = tabStreams[Number(btn.dataset.idx)];
  if (!stream) return;
  sendDownload({
    url: stream.url,
    title: stream.page_title || activeTab?.title || undefined,
    referer: stream.referer || activeTab?.url || undefined,
    origin: stream.origin || undefined,
    user_agent: stream.user_agent || undefined,
    ...currentOptions(),
  });
});

el("btnClearStreams").addEventListener("click", () => {
  if (!activeTab) return;
  chrome.runtime.sendMessage({ type: "CLEAR_TAB_STREAMS", tabId: activeTab.id }, () => {
    tabStreams = [];
    renderStreams();
  });
});

init();
