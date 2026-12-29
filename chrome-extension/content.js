(() => {
  const PILL_CLASS = "vf-floating-download-pill";
  let floatingEnabled = true;
  const attachedVideos = new WeakSet();

  chrome.storage.local.get({ floatingButton: true }, (res) => {
    floatingEnabled = res.floatingButton !== false;
    scanVideos();
  });

  chrome.storage.onChanged.addListener((changes) => {
    if (changes.floatingButton) {
      floatingEnabled = changes.floatingButton.newValue !== false;
      document.querySelectorAll(`.${PILL_CLASS}`).forEach((node) => {
        node.style.display = floatingEnabled ? "inline-flex" : "none";
      });
      if (floatingEnabled) scanVideos();
    }
  });

  function reportDirectSrc(video) {
    const candidates = [];
    if (video.currentSrc && /^https?:\/\//i.test(video.currentSrc)) {
      candidates.push(video.currentSrc);
    }
    if (video.src && /^https?:\/\//i.test(video.src)) {
      candidates.push(video.src);
    }
    video.querySelectorAll("source[src]").forEach((s) => {
      if (s.src && /^https?:\/\//i.test(s.src)) candidates.push(s.src);
    });
    for (const url of new Set(candidates)) {
      chrome.runtime.sendMessage({ type: "REPORT_DOM_VIDEO", url }).catch(() => {});
    }
  }

  function attachFloatingButton(video) {
    if (attachedVideos.has(video)) return;
    const rect = video.getBoundingClientRect();
    if (rect.width < 260 || rect.height < 140) return;
    const parent = video.parentElement;
    if (!parent) return;

    attachedVideos.add(video);

    const parentStyle = window.getComputedStyle(parent);
    if (parentStyle.position === "static") {
      parent.style.position = "relative";
    }

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = PILL_CLASS;
    btn.textContent = "⬇ VideoFetch İndir";
    Object.assign(btn.style, {
      position: "absolute",
      top: "10px",
      right: "10px",
      zIndex: "2147483640",
      display: floatingEnabled ? "inline-flex" : "none",
      alignItems: "center",
      gap: "6px",
      padding: "6px 11px",
      borderRadius: "999px",
      border: "1px solid rgba(255,255,255,0.22)",
      background: "rgba(15, 23, 42, 0.84)",
      color: "#f8fafc",
      fontFamily: "-apple-system, BlinkMacSystemFont, sans-serif",
      fontSize: "12px",
      fontWeight: "600",
      cursor: "pointer",
      backdropFilter: "blur(6px)",
      boxShadow: "0 4px 14px rgba(0,0,0,0.35)",
      opacity: "0.78",
      transition: "opacity 0.15s ease, transform 0.15s ease, background 0.15s ease",
    });

    btn.addEventListener("mouseenter", () => {
      btn.style.opacity = "1";
      btn.style.background = "rgba(37, 99, 235, 0.94)";
    });
    btn.addEventListener("mouseleave", () => {
      btn.style.opacity = "0.78";
      btn.style.background = "rgba(15, 23, 42, 0.84)";
    });

    btn.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      btn.textContent = "Gönderiliyor...";
      chrome.runtime.sendMessage({ type: "QUICK_DOWNLOAD_FROM_PAGE" }, (resp) => {
        if (resp && resp.ok) {
          btn.textContent = "✓ Kuyruğa Eklendi";
          btn.style.background = "rgba(22, 163, 74, 0.94)";
        } else {
          btn.textContent = "Sunucu Kapalı";
          btn.style.background = "rgba(220, 38, 38, 0.92)";
        }
        setTimeout(() => {
          btn.textContent = "⬇ VideoFetch İndir";
          btn.style.background = "rgba(15, 23, 42, 0.84)";
        }, 2400);
      });
    });

    parent.appendChild(btn);
  }

  function scanVideos() {
    document.querySelectorAll("video").forEach((video) => {
      reportDirectSrc(video);
      attachFloatingButton(video);
    });
  }

  scanVideos();
  setInterval(scanVideos, 2500);
})();
