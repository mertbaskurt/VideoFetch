const SERVER_BASE = "http://127.0.0.1:17890";
const STORAGE_PREFIX = "vf_tab_";
const MAX_STREAMS_PER_TAB = 25;

// Track outgoing request headers briefly by requestId
const requestHeadersCache = new Map();

// Major sites where page URL itself is best handled directly by yt-dlp
const DIRECT_SITE_HOSTS = [
  "youtube.com",
  "youtu.be",
  "vimeo.com",
  "x.com",
  "twitter.com",
  "instagram.com",
  "tiktok.com",
  "reddit.com",
  "twitch.tv",
  "dailymotion.com",
  "facebook.com",
  "fb.watch",
  "kick.com",
  "rumble.com",
  "bilibili.com",
  "soundcloud.com",
];

function isSegmentOrNoise(urlStr, contentType, contentLength) {
  const lowerUrl = urlStr.toLowerCase();
  // Filter out search hover previews, analytics, and individual media segments
  if (lowerUrl.includes("gstatic.com/video") || lowerUrl.includes("doubleclick.net") || lowerUrl.includes("googlesyndication.com")) {
    return true;
  }
  if (/\.(ts|m4s|cmfv|cmfa|vtt|srt|jpg|jpeg|png|webp|gif|svg|css|js|woff2?)(\?|$)/i.test(lowerUrl)) {
    return true;
  }
  if (/(\/seg[-_]?\d|\/chunk[-_]?\d|\/frag[-_]?\d|init\.mp4|range=\d+-\d+)/i.test(lowerUrl)) {
    return true;
  }
  if (contentType && (contentType.includes("video/mp2t") || contentType.includes("image/"))) {
    return true;
  }
  // Ignore tiny direct video/audio files (< 150 KB) unless they are manifests/playlists
  const isManifest =
    /\.m3u8?(\?|$)/i.test(lowerUrl) ||
    /\.mpd(\?|$)/i.test(lowerUrl) ||
    /\/hls\/.*(master|playlist|index)\.(txt|m3u8?)(\?|$)/i.test(lowerUrl) ||
    (contentType && (contentType.includes("mpegurl") || contentType.includes("dash+xml")));
  if (!isManifest && contentLength > 0 && contentLength < 150 * 1024) {
    return true;
  }
  return false;
}

function classifyMedia(urlStr, contentType) {
  const lowerUrl = urlStr.toLowerCase();
  const ct = (contentType || "").toLowerCase();

  const isHls =
    ct.includes("application/vnd.apple.mpegurl") ||
    ct.includes("application/x-mpegurl") ||
    /\.m3u8?(\?|$)/i.test(lowerUrl) ||
    /\/hls\/.*(master|playlist|index)\.(txt|m3u8?)(\?|$)/i.test(lowerUrl);

  if (isHls) {
    const isVariant = /(sublist|chunklist|media[_-]|aud\d|audio[_-]|video[_-]|_720|_1080|_480|_360)/i.test(lowerUrl);
    const isMaster = /(master|manifest|index)\.(m3u8?|txt)(\?|$)/i.test(lowerUrl) && !isVariant;
    if (isMaster) return { type: "HLS MASTER", priority: 110 };
    if (isVariant) return { type: "HLS ALT", priority: 35 };
    return { type: "HLS", priority: 85 };
  }

  if (ct.includes("application/dash+xml") || /\.mpd(\?|$)/i.test(lowerUrl)) {
    return { type: "DASH", priority: 95 };
  }

  if (ct.startsWith("video/mp4") || /\.mp4(\?|$)/i.test(lowerUrl)) {
    return { type: "MP4", priority: 75 };
  }

  if (ct.startsWith("video/webm") || /\.webm(\?|$)/i.test(lowerUrl)) {
    return { type: "WEBM", priority: 70 };
  }

  if (ct.startsWith("video/") || /\.(mov|mkv|m4v)(\?|$)/i.test(lowerUrl)) {
    return { type: "VIDEO", priority: 65 };
  }

  if (
    ct.startsWith("audio/mpeg") ||
    ct.startsWith("audio/mp4") ||
    /\.(mp3|m4a|aac|flac)(\?|$)/i.test(lowerUrl)
  ) {
    return { type: "AUDIO", priority: 40 };
  }

  return null;
}

function getHeader(headers, name) {
  if (!Array.isArray(headers)) return "";
  const target = name.toLowerCase();
  const found = headers.find((h) => h.name && h.name.toLowerCase() === target);
  return found && found.value ? found.value : "";
}

async function getTabStreams(tabId) {
  const key = STORAGE_PREFIX + tabId;
  const data = await chrome.storage.session.get(key);
  return Array.isArray(data[key]) ? data[key] : [];
}

async function saveTabStreams(tabId, streams) {
  const key = STORAGE_PREFIX + tabId;
  await chrome.storage.session.set({ [key]: streams });
  await updateBadge(tabId, streams.length);
}

async function updateBadge(tabId, count) {
  try {
    if (count > 0) {
      await chrome.action.setBadgeText({ tabId, text: String(count > 99 ? "99+" : count) });
      await chrome.action.setBadgeBackgroundColor({ tabId, color: "#2563eb" });
    } else {
      await chrome.action.setBadgeText({ tabId, text: "" });
    }
  } catch {
    // tab may have closed
  }
}

async function notifyLocalServer(entry) {
  try {
    await fetch(`${SERVER_BASE}/api/detected`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(entry),
    });
  } catch {
    // local server may be closed; ignore silently
  }
}

async function recordStream(tabId, stream) {
  if (tabId < 0) return;
  let pageTitle = stream.page_title || "";
  let pageUrl = stream.page_url || "";
  try {
    const tab = await chrome.tabs.get(tabId);
    if (tab) {
      if (!pageTitle) pageTitle = tab.title || "";
      if (!pageUrl) pageUrl = tab.url || "";
    }
  } catch {
    // ignore
  }

  const entry = {
    url: stream.url,
    media_type: stream.media_type,
    priority: stream.priority || 50,
    content_type: stream.content_type || "",
    content_length: stream.content_length || 0,
    referer: stream.referer || pageUrl || "",
    origin: stream.origin || "",
    user_agent: stream.user_agent || "",
    page_url: pageUrl,
    page_title: pageTitle || "Video",
    detected_at: Date.now(),
  };

  const existing = await getTabStreams(tabId);
  const filtered = existing.filter((s) => s.url !== entry.url);
  filtered.unshift(entry);
  filtered.sort((a, b) => (b.priority - a.priority) || (b.content_length - a.content_length) || (b.detected_at - a.detected_at));
  const trimmed = filtered.slice(0, MAX_STREAMS_PER_TAB);

  await saveTabStreams(tabId, trimmed);
  notifyLocalServer(entry);
}

// Capture outgoing Referer / Origin / User-Agent
chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    if (details.tabId < 0) return;
    if (details.url.startsWith(SERVER_BASE)) return;
    const referer = getHeader(details.requestHeaders, "referer");
    const origin = getHeader(details.requestHeaders, "origin");
    const userAgent = getHeader(details.requestHeaders, "user-agent");
    requestHeadersCache.set(details.requestId, {
      referer,
      origin,
      userAgent,
      ts: Date.now(),
    });
    if (requestHeadersCache.size > 600) {
      const cutoff = Date.now() - 30000;
      for (const [k, v] of requestHeadersCache.entries()) {
        if (v.ts < cutoff) requestHeadersCache.delete(k);
      }
    }
  },
  { urls: ["http://*/*", "https://*/*"] },
  ["requestHeaders", "extraHeaders"]
);

// Detect media responses
chrome.webRequest.onHeadersReceived.addListener(
  (details) => {
    if (details.tabId < 0) return;
    if (details.url.startsWith(SERVER_BASE)) return;
    if (details.statusCode && (details.statusCode < 200 || details.statusCode >= 400)) return;

    const contentType = getHeader(details.responseHeaders, "content-type");
    const contentLength = parseInt(getHeader(details.responseHeaders, "content-length"), 10) || 0;

    if (isSegmentOrNoise(details.url, contentType, contentLength)) {
      return;
    }

    const media = classifyMedia(details.url, contentType);
    if (!media) return;

    const reqMeta = requestHeadersCache.get(details.requestId) || {};
    requestHeadersCache.delete(details.requestId);

    recordStream(details.tabId, {
      url: details.url,
      media_type: media.type,
      priority: media.priority,
      content_type: contentType,
      content_length: contentLength,
      referer: reqMeta.referer || details.initiator || "",
      origin: reqMeta.origin || "",
      user_agent: reqMeta.userAgent || "",
    });
  },
  { urls: ["http://*/*", "https://*/*"] },
  ["responseHeaders"]
);

// Clear per-tab list on navigation or close
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.url) {
    saveTabStreams(tabId, []);
  }
});

chrome.tabs.onRemoved.addListener((tabId) => {
  chrome.storage.session.remove(STORAGE_PREFIX + tabId);
});

function isDirectYtDlpSite(urlStr) {
  try {
    const host = new URL(urlStr).hostname.toLowerCase();
    return DIRECT_SITE_HOSTS.some((d) => host === d || host.endsWith("." + d));
  } catch {
    return false;
  }
}

async function sendToVideoFetch(payload) {
  const res = await fetch(`${SERVER_BASE}/api/downloads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Sunucu hatası (${res.status})`);
  }
  return data;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    try {
      if (msg.type === "GET_TAB_STREAMS") {
        const streams = await getTabStreams(msg.tabId);
        let tabUrl = "";
        try {
          const tab = await chrome.tabs.get(msg.tabId);
          tabUrl = tab?.url || "";
        } catch {
          // ignore
        }
        sendResponse({ ok: true, streams, isDirectSite: isDirectYtDlpSite(tabUrl) });
        return;
      }

      if (msg.type === "CLEAR_TAB_STREAMS") {
        await saveTabStreams(msg.tabId, []);
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "REPORT_DOM_VIDEO" && sender.tab && sender.tab.id >= 0) {
        const url = msg.url;
        if (url && /^https?:\/\//i.test(url) && !isSegmentOrNoise(url, "", 0)) {
          const media = classifyMedia(url, "") || { type: "VIDEO", priority: 60 };
          await recordStream(sender.tab.id, {
            url,
            media_type: media.type,
            priority: media.priority,
            referer: sender.tab.url || "",
            page_url: sender.tab.url || "",
            page_title: sender.tab.title || "",
          });
        }
        sendResponse({ ok: true });
        return;
      }

      if (msg.type === "QUICK_DOWNLOAD_FROM_PAGE" && sender.tab) {
        const tabId = sender.tab.id;
        const pageUrl = sender.tab.url || "";
        const pageTitle = sender.tab.title || "";
        const prefs = await chrome.storage.local.get({
          quality: "best",
          container: "mp4",
          useCookies: false,
        });

        const streams = await getTabStreams(tabId);
        let targetUrl = pageUrl;
        let referer = "";
        let origin = "";
        let userAgent = "";

        if (!isDirectYtDlpSite(pageUrl) && streams.length > 0) {
          targetUrl = streams[0].url;
          referer = streams[0].referer || pageUrl;
          origin = streams[0].origin || "";
          userAgent = streams[0].user_agent || "";
        }

        const result = await sendToVideoFetch({
          url: targetUrl,
          title: pageTitle,
          referer: referer || undefined,
          origin: origin || undefined,
          user_agent: userAgent || undefined,
          quality: prefs.quality,
          container: prefs.container,
          cookies_browser: prefs.useCookies ? "chrome" : "none",
        });
        sendResponse({ ok: true, result });
        return;
      }

      if (msg.type === "SEND_TO_VIDEOFETCH") {
        const result = await sendToVideoFetch(msg.payload);
        sendResponse({ ok: true, result });
        return;
      }

      if (msg.type === "CHECK_HEALTH") {
        const res = await fetch(`${SERVER_BASE}/api/health`);
        const data = await res.json();
        sendResponse({ ok: res.ok, data });
        return;
      }

      sendResponse({ ok: false, error: "Bilinmeyen mesaj" });
    } catch (err) {
      sendResponse({ ok: false, error: err.message || "VideoFetch sunucusuna bağlanılamadı." });
    }
  })();
  return true;
});
