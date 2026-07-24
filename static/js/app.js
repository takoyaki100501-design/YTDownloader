(() => {
  "use strict";

  const $ = (sel) => document.querySelector(sel);

  // ------------------------------------------------------------------
  // State
  // ------------------------------------------------------------------
  let currentAnalysis = null;   // full response from /api/analyze
  let currentMode = "combined"; // combined | video_only | audio_only
  let currentExt = null;        // selected extension chip (combined mode only)
  let selectedFormat = null;    // the chosen format object
  let downloadPollTimer = null;
  let config = {};

  // Playlist mode state
  let currentPlaylist = null;        // full response when data.is_playlist
  let playlistSelection = new Set(); // indices of checked entries
  let currentJobId = null;           // active single-item download job (for cancel)
  let currentPlaylistJobId = null;   // active playlist download job (for cancel)

  // ------------------------------------------------------------------
  // Init
  // ------------------------------------------------------------------
  document.addEventListener("DOMContentLoaded", async () => {
    await loadConfig();
    applyTheme(config.theme || "dark");
    wireEvents();
    tryAutoDetectClipboard();
  });

  async function loadConfig() {
    try {
      const res = await fetch("/api/config");
      config = await res.json();
    } catch {
      config = { theme: "dark", auto_open_folder: false, auto_open_browser: false, auto_numbering: true, auto_folder: true };
    }
    $("#cfgAutoOpenFolder").checked = !!config.auto_open_folder;
    $("#cfgAutoOpenBrowser").checked = !!config.auto_open_browser;
    $("#cfgAutoNumbering").checked = !!config.auto_numbering;
    $("#cfgAutoFolder").checked = !!config.auto_folder;
    $("#autoNumberToggle").checked = !!config.auto_numbering;
    $("#autoFolderToggle").checked = !!config.auto_folder;
  }

  async function saveConfig(partial) {
    config = { ...config, ...partial };
    try {
      await fetch("/api/config", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(partial),
      });
    } catch { /* best effort */ }
  }

  // ------------------------------------------------------------------
  // Theme
  // ------------------------------------------------------------------
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    $("#themeIconSun").style.display = theme === "dark" ? "block" : "none";
    $("#themeIconMoon").style.display = theme === "dark" ? "none" : "block";
  }

  // ------------------------------------------------------------------
  // Event wiring
  // ------------------------------------------------------------------
  function wireEvents() {
    $("#themeToggle").addEventListener("click", () => {
      const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
      applyTheme(next);
      saveConfig({ theme: next });
    });

    $("#urlInput").addEventListener("input", () => {
      $("#clearUrlBtn").style.display = $("#urlInput").value ? "flex" : "none";
    });
    $("#clearUrlBtn").addEventListener("click", () => {
      $("#urlInput").value = "";
      $("#clearUrlBtn").style.display = "none";
      $("#urlInput").focus();
    });
    $("#pasteBtn").addEventListener("click", async () => {
      try {
        const text = await navigator.clipboard.readText();
        if (text) {
          $("#urlInput").value = text.trim();
          $("#clearUrlBtn").style.display = "flex";
        }
      } catch {
        $("#urlInput").focus();
      }
    });

    $("#analyzeBtn").addEventListener("click", runAnalyze);
    $("#retryBtn").addEventListener("click", runAnalyze);

    document.querySelectorAll(".tab").forEach((tab) => {
      tab.addEventListener("click", () => switchTab(tab.dataset.tab));
    });

    $("#downloadBtn").addEventListener("click", startDownload);
    $("#newDownloadBtn").addEventListener("click", resetFlow);
    $("#saveDeviceBtn").addEventListener("click", saveToDevice);
    $("#openFolderBtn").addEventListener("click", openFolder);
    $("#cancelDownloadBtn").addEventListener("click", cancelSingleDownload);

    $("#selectAllBtn").addEventListener("click", () => setPlaylistSelection(true));
    $("#selectNoneBtn").addEventListener("click", () => setPlaylistSelection(false));
    $("#downloadPlaylistBtn").addEventListener("click", startPlaylistDownload);
    $("#cancelPlaylistBtn").addEventListener("click", cancelPlaylistDownload);
    $("#plNewDownloadBtn").addEventListener("click", resetFlow);
    $("#plOpenFolderBtn").addEventListener("click", () => {
      fetch("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ relative_path: currentPlaylist ? sanitizeForPath(currentPlaylist.playlist_title) : "" }),
      }).catch(() => {});
    });

    $("#autoNumberToggle").addEventListener("change", (e) => saveConfig({ auto_numbering: e.target.checked }));
    $("#autoFolderToggle").addEventListener("change", (e) => saveConfig({ auto_folder: e.target.checked }));

    $("#cfgAutoOpenFolder").addEventListener("change", (e) => saveConfig({ auto_open_folder: e.target.checked }));
    $("#cfgAutoOpenBrowser").addEventListener("change", (e) => saveConfig({ auto_open_browser: e.target.checked }));
    $("#cfgAutoNumbering").addEventListener("change", (e) => { saveConfig({ auto_numbering: e.target.checked }); $("#autoNumberToggle").checked = e.target.checked; });
    $("#cfgAutoFolder").addEventListener("change", (e) => { saveConfig({ auto_folder: e.target.checked }); $("#autoFolderToggle").checked = e.target.checked; });

    $("#historyBtn").addEventListener("click", openHistory);
    $("#settingsBtn").addEventListener("click", () => openModal("settingsModal"));
    document.querySelectorAll(".modal-close").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.close));
    });
    document.querySelectorAll(".modal").forEach((modal) => {
      modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(modal.id); });
    });
  }

  function tryAutoDetectClipboard() {
    if (!navigator.clipboard || !navigator.clipboard.readText) return;
    navigator.clipboard.readText().then((text) => {
      if (text && /^https?:\/\//i.test(text.trim())) {
        $("#urlInput").value = text.trim();
        $("#clearUrlBtn").style.display = "flex";
      }
    }).catch(() => {});
  }

  // ------------------------------------------------------------------
  // Analyze
  // ------------------------------------------------------------------
  async function runAnalyze() {
    const url = $("#urlInput").value.trim();
    if (!url) return;

    hide("#errorBox");
    hide("#videoInfoCard");
    hide("#formatSection");
    hide("#optionsSection");
    hide("#downloadProgress");
    hide("#completeCard");
    hide("#playlistCard");
    hide("#playlistProgress");
    hide("#playlistCompleteCard");
    show("#analyzeProgress");
    animateIndeterminate("#analyzeFill");
    $("#analyzeBtn").disabled = true;

    try {
      const res = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Gagal menganalisis URL");

      if (data.is_playlist) {
        currentPlaylist = data;
        currentAnalysis = null;
        renderPlaylistCard(data);
        show("#playlistCard");
        return;
      }

      currentAnalysis = data;
      currentPlaylist = null;
      renderVideoInfo(data);
      currentMode = "combined";
      document.querySelectorAll(".tab").forEach(t => t.classList.toggle("active", t.dataset.tab === "combined"));
      renderFormats();
      updateFfmpegAndSubtitleUI(data);
      show("#videoInfoCard");
      show("#formatSection");
      show("#optionsSection");
      $("#filenameInput").value = "";
      $("#filenameInput").placeholder = data.title || "Nama file";
    } catch (err) {
      $("#errorMessage").textContent = err.message || "Terjadi kesalahan";
      show("#errorBox");
    } finally {
      hide("#analyzeProgress");
      $("#analyzeBtn").disabled = false;
    }
  }

  // ------------------------------------------------------------------
  // Subtitle / ffmpeg-dependent UI toggles (single-video flow)
  // ------------------------------------------------------------------
  function updateFfmpegAndSubtitleUI(data) {
    $("#subtitleRow").hidden = !data.has_subtitles;
    $("#subtitleToggle").checked = false;
    $("#ffmpegWarning").hidden = !!data.ffmpeg_available;
    updateAudioFormatRow();
  }

  function updateAudioFormatRow() {
    $("#audioFormatRow").hidden = currentMode !== "audio_only";
  }

  function renderVideoInfo(data) {
    $("#videoThumb").src = data.thumbnail || "";
    $("#videoTitle").textContent = data.title || "Tanpa judul";
    $("#videoChannel").textContent = data.channel || "";
    $("#videoDuration").textContent = formatDuration(data.duration);
  }

  function formatDuration(sec) {
    if (!sec && sec !== 0) return "";
    sec = Math.round(sec);
    const h = Math.floor(sec / 3600);
    const m = Math.floor((sec % 3600) / 60);
    const s = sec % 60;
    const pad = (n) => String(n).padStart(2, "0");
    return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
  }

  // ------------------------------------------------------------------
  // Tabs / formats
  // ------------------------------------------------------------------
  function switchTab(mode) {
    currentMode = mode;
    document.querySelectorAll(".tab").forEach(t => t.classList.toggle("active", t.dataset.tab === mode));
    selectedFormat = null;
    $("#downloadBtn").disabled = true;
    renderFormats();
    updateAudioFormatRow();
  }

  function renderFormats() {
    const chipsEl = $("#extChips");
    const listEl = $("#formatList");
    chipsEl.innerHTML = "";
    listEl.innerHTML = "";
    if (!currentAnalysis) return;

    const formats = currentAnalysis.formats;

    if (currentMode === "combined") {
      const exts = Object.keys(formats.combined || {});
      if (!exts.length) {
        listEl.innerHTML = `<p style="color:var(--text-dim);text-align:center;padding:20px 0;">Tidak ada format video+audio tersedia.</p>`;
        chipsEl.style.display = "none";
        return;
      }
      chipsEl.style.display = "flex";
      if (!currentExt || !exts.includes(currentExt)) currentExt = exts[0];

      exts.forEach((ext) => {
        const chip = document.createElement("button");
        chip.className = "ext-chip" + (ext === currentExt ? " active" : "");
        chip.textContent = ext;
        chip.addEventListener("click", () => { currentExt = ext; selectedFormat = null; $("#downloadBtn").disabled = true; renderFormats(); });
        chipsEl.appendChild(chip);
      });

      (formats.combined[currentExt] || []).forEach((f) => listEl.appendChild(buildFormatRow(f, "combined")));
    } else if (currentMode === "video_only") {
      chipsEl.style.display = "none";
      (formats.video_only || []).forEach((f) => listEl.appendChild(buildFormatRow(f, "video_only")));
      if (!formats.video_only || !formats.video_only.length) {
        listEl.innerHTML = `<p style="color:var(--text-dim);text-align:center;padding:20px 0;">Tidak ada stream video-only.</p>`;
      }
    } else {
      chipsEl.style.display = "none";
      (formats.audio_only || []).forEach((f) => listEl.appendChild(buildFormatRow(f, "audio_only")));
      if (!formats.audio_only || !formats.audio_only.length) {
        listEl.innerHTML = `<p style="color:var(--text-dim);text-align:center;padding:20px 0;">Tidak ada stream audio-only.</p>`;
      }
    }
  }

  function buildFormatRow(f, mode) {
    const row = document.createElement("div");
    row.className = "format-row";

    let main, sub;
    if (mode === "combined") {
      main = `${f.resolution || f.height + "p" || "?"} · ${f.ext}`;
      sub = f.merged
        ? `${f.fps ? f.fps + "fps · " : ""}${f.vcodec || ""} (digabung otomatis)`
        : `${f.fps ? f.fps + "fps · " : ""}${f.vcodec || ""} / ${f.acodec || ""}`;
    } else if (mode === "video_only") {
      main = `${f.resolution || (f.height ? f.height + "p" : "?")}`;
      sub = `${f.fps ? f.fps + "fps · " : ""}${f.vcodec || ""} · ${f.ext}`;
    } else {
      main = `${f.abr ? Math.round(f.abr) + " kbps" : (f.tbr ? Math.round(f.tbr) + " kbps" : "Audio")}`;
      sub = `${f.acodec || ""} · ${f.ext}`;
    }

    row.innerHTML = `
      <div>
        <div class="fmt-main">${escapeHtml(main)}</div>
        <div class="fmt-sub">${escapeHtml(sub)}</div>
      </div>
      <div class="fmt-size">${f.filesize_str || ""}</div>
    `;
    row.addEventListener("click", () => {
      document.querySelectorAll(".format-row").forEach(r => r.classList.remove("selected"));
      row.classList.add("selected");
      selectedFormat = f;
      $("#downloadBtn").disabled = false;
    });
    return row;
  }

  function escapeHtml(str) {
    return String(str).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  // ------------------------------------------------------------------
  // Download
  // ------------------------------------------------------------------
  async function startDownload() {
    if (!selectedFormat || !currentAnalysis) return;

    hide("#formatSection");
    hide("#optionsSection");
    hide("#videoInfoCard");
    show("#downloadProgress");
    setProgress(0, "", "");

    const payload = {
      url: currentAnalysis.url,
      format_id: selectedFormat.format_id,
      mode: currentMode,
      filename: $("#filenameInput").value.trim() || null,
      channel: currentAnalysis.channel,
      title: currentAnalysis.title,
      subtitles: !$("#subtitleRow").hidden && $("#subtitleToggle").checked,
      audio_format: currentMode === "audio_only" ? ($("#audioFormatSelect").value || null) : null,
    };

    try {
      const res = await fetch("/api/download", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Gagal memulai download");
      currentJobId = data.job_id;
      pollProgress(data.job_id);
    } catch (err) {
      hide("#downloadProgress");
      $("#errorMessage").textContent = err.message;
      show("#errorBox");
    }
  }

  async function cancelSingleDownload() {
    if (!currentJobId) return;
    clearInterval(downloadPollTimer);
    try { await fetch(`/api/cancel/${currentJobId}`, { method: "POST" }); } catch { /* best effort */ }
    hide("#downloadProgress");
    resetFlow();
  }

  function pollProgress(jobId) {
    clearInterval(downloadPollTimer);
    downloadPollTimer = setInterval(async () => {
      try {
        const res = await fetch(`/api/progress/${jobId}`);
        const job = await res.json();
        if (job.error && res.status === 404) {
          clearInterval(downloadPollTimer);
          return;
        }
        setProgress(job.percent || 0, job.speed || "", job.eta ? `ETA ${job.eta}` : "");

        if (job.status === "done") {
          clearInterval(downloadPollTimer);
          onDownloadComplete(job);
        } else if (job.status === "error") {
          clearInterval(downloadPollTimer);
          hide("#downloadProgress");
          $("#errorMessage").textContent = job.error || "Download gagal";
          show("#errorBox");
        } else if (job.status === "cancelled") {
          clearInterval(downloadPollTimer);
          hide("#downloadProgress");
        }
      } catch {
        /* keep polling */
      }
    }, 900);
  }

  function setProgress(percent, speed, eta) {
    $("#downloadFill").style.width = `${Math.min(100, percent)}%`;
    $("#downloadPercent").textContent = `${Math.round(percent)}%`;
    $("#downloadSpeed").textContent = speed || "";
    $("#downloadEta").textContent = eta || "";
  }

  let lastCompletedJob = null;
  function onDownloadComplete(job) {
    lastCompletedJob = job;
    hide("#downloadProgress");
    $("#completeFilename").textContent = job.filename || "";
    show("#completeCard");

    // Mobile: auto-trigger save to device
    if (/Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)) {
      saveToDevice();
    }
  }

  function saveToDevice() {
    if (!lastCompletedJob) return;
    const path = lastCompletedJob.relative_path || lastCompletedJob.filename;
    const a = document.createElement("a");
    a.href = `/api/download-file/${encodeURIComponent(path).replace(/%2F/g, "/")}`;
    a.download = lastCompletedJob.filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  async function openFolder() {
    if (!lastCompletedJob) return;
    try {
      await fetch("/api/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ relative_path: lastCompletedJob.relative_path }),
      });
    } catch { /* best effort, server-only feature */ }
  }

  function resetFlow() {
    currentAnalysis = null;
    selectedFormat = null;
    currentExt = null;
    lastCompletedJob = null;
    currentPlaylist = null;
    playlistSelection = new Set();
    currentJobId = null;
    currentPlaylistJobId = null;
    $("#urlInput").value = "";
    $("#clearUrlBtn").style.display = "none";
    hide("#completeCard");
    hide("#errorBox");
    hide("#videoInfoCard");
    hide("#formatSection");
    hide("#optionsSection");
    hide("#downloadProgress");
    hide("#playlistCard");
    hide("#playlistProgress");
    hide("#playlistCompleteCard");
    $("#urlInput").focus();
  }

  // ------------------------------------------------------------------
  // Playlist flow
  // ------------------------------------------------------------------
  function sanitizeForPath(name) {
    return String(name || "").replace(/[<>:"/\\|?*\x00-\x1f]/g, "_").trim().slice(0, 180) || "download";
  }

  function renderPlaylistCard(data) {
    $("#playlistTitle").textContent = data.playlist_title || "Playlist";
    $("#playlistCount").textContent = `${data.count} item`;
    $("#ffmpegWarningPlaylist").hidden = !!data.ffmpeg_available;

    playlistSelection = new Set(data.entries.map((_, i) => i));

    const listEl = $("#playlistEntries");
    listEl.innerHTML = "";
    data.entries.forEach((entry, idx) => {
      const row = document.createElement("label");
      row.className = "playlist-entry";
      row.innerHTML = `
        <input type="checkbox" checked data-idx="${idx}">
        ${entry.thumbnail ? `<img class="playlist-entry-thumb" src="${entry.thumbnail}" alt="">` : `<span class="playlist-entry-thumb"></span>`}
        <span class="playlist-entry-title">${escapeHtml(entry.title || entry.url)}</span>
      `;
      row.querySelector("input").addEventListener("change", (e) => {
        if (e.target.checked) playlistSelection.add(idx);
        else playlistSelection.delete(idx);
        updatePlaylistDownloadBtn();
      });
      listEl.appendChild(row);
    });

    updatePlaylistDownloadBtn();
  }

  function setPlaylistSelection(selectAll) {
    if (!currentPlaylist) return;
    playlistSelection = selectAll ? new Set(currentPlaylist.entries.map((_, i) => i)) : new Set();
    document.querySelectorAll("#playlistEntries input[type=checkbox]").forEach((cb) => { cb.checked = selectAll; });
    updatePlaylistDownloadBtn();
  }

  function updatePlaylistDownloadBtn() {
    $("#downloadPlaylistBtn").disabled = playlistSelection.size === 0;
  }

  async function startPlaylistDownload() {
    if (!currentPlaylist || playlistSelection.size === 0) return;

    const entries = currentPlaylist.entries.filter((_, i) => playlistSelection.has(i));
    const audioOnly = $("#playlistAudioOnly").checked;
    const payload = {
      entries,
      quality: $("#playlistQuality").value,
      audio_only: audioOnly,
      audio_format: "mp3",
      playlist_title: currentPlaylist.playlist_title,
    };

    hide("#playlistCard");
    show("#playlistProgress");
    $("#plItemsList").innerHTML = entries.map((e) =>
      `<div class="playlist-item-row"><span>${escapeHtml(e.title || e.url)}</span><span class="status-badge queued">Menunggu</span></div>`
    ).join("");

    try {
      const res = await fetch("/api/download-playlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Gagal memulai download playlist");
      currentPlaylistJobId = data.job_id;
      pollPlaylistProgress(data.job_id);
    } catch (err) {
      hide("#playlistProgress");
      $("#errorMessage").textContent = err.message;
      show("#errorBox");
    }
  }

  function pollPlaylistProgress(jobId) {
    clearInterval(downloadPollTimer);
    downloadPollTimer = setInterval(async () => {
      try {
        const res = await fetch(`/api/progress/${jobId}`);
        const job = await res.json();
        if (res.status === 404) { clearInterval(downloadPollTimer); return; }

        $("#plCurrentIndex").textContent = `(${job.current_index || 0}/${job.total || 0})`;
        $("#plCurrentTitle").textContent = job.current_title || "";
        $("#plItemFill").style.width = `${Math.min(100, job.percent || 0)}%`;
        $("#plItemPercent").textContent = `${Math.round(job.percent || 0)}%`;
        $("#plSpeed").textContent = job.speed || "";
        $("#plEta").textContent = job.eta ? `ETA ${job.eta}` : "";

        const rows = document.querySelectorAll("#plItemsList .playlist-item-row");
        (job.items || []).forEach((item, idx) => {
          const row = rows[idx];
          if (!row) return;
          const badge = row.querySelector(".status-badge");
          const labelMap = { queued: "Menunggu", downloading: "Mengunduh", done: "Selesai", error: "Gagal", cancelled: "Dibatalkan" };
          badge.className = `status-badge ${item.status}`;
          badge.textContent = labelMap[item.status] || item.status;
        });

        if (job.status === "done") {
          clearInterval(downloadPollTimer);
          hide("#playlistProgress");
          $("#plCompleteSummary").textContent = `${job.done_count || 0} dari ${job.total || 0} item berhasil diunduh ke folder "${currentPlaylist.playlist_title}".`;
          show("#playlistCompleteCard");
        } else if (job.status === "cancelled") {
          clearInterval(downloadPollTimer);
          hide("#playlistProgress");
        } else if (job.status === "error") {
          clearInterval(downloadPollTimer);
          hide("#playlistProgress");
          $("#errorMessage").textContent = job.error || "Download playlist gagal";
          show("#errorBox");
        }
      } catch {
        /* keep polling */
      }
    }, 900);
  }

  async function cancelPlaylistDownload() {
    if (!currentPlaylistJobId) return;
    clearInterval(downloadPollTimer);
    try { await fetch(`/api/cancel/${currentPlaylistJobId}`, { method: "POST" }); } catch { /* best effort */ }
    hide("#playlistProgress");
    resetFlow();
  }

  // ------------------------------------------------------------------
  // History modal
  // ------------------------------------------------------------------
  async function openHistory() {
    openModal("historyModal");
    const listEl = $("#historyList");
    listEl.innerHTML = `<p style="color:var(--text-dim);text-align:center;">Memuat…</p>`;
    try {
      const res = await fetch("/api/history");
      const items = await res.json();
      if (!items.length) {
        listEl.innerHTML = `<p style="color:var(--text-dim);text-align:center;padding:20px 0;">Belum ada riwayat download.</p>`;
        return;
      }
      listEl.innerHTML = "";
      items.forEach((item) => {
        const row = document.createElement("div");
        row.className = "history-item";
        row.innerHTML = `
          <div class="history-meta">
            <div class="h-title">${escapeHtml(item.title || item.filename)}</div>
            <div class="h-sub">${escapeHtml(item.date || "")} · ${escapeHtml(item.size || "")}</div>
          </div>
          <button class="history-redownload" aria-label="Unduh ulang">
            <svg viewBox="0 0 24 24" width="18" height="18"><path d="M12 3v12m0 0l-4-4m4 4l4-4M5 19h14" stroke="currentColor" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>
          </button>
        `;
        row.querySelector(".history-redownload").addEventListener("click", () => {
          const a = document.createElement("a");
          a.href = `/api/download-file/${encodeURIComponent(item.relative_path).replace(/%2F/g, "/")}`;
          a.download = item.filename;
          document.body.appendChild(a);
          a.click();
          a.remove();
        });
        listEl.appendChild(row);
      });
    } catch {
      listEl.innerHTML = `<p style="color:var(--text-dim);text-align:center;">Gagal memuat riwayat.</p>`;
    }
  }

  // ------------------------------------------------------------------
  // Modal helpers
  // ------------------------------------------------------------------
  function openModal(id) { $("#" + id).hidden = false; }
  function closeModal(id) { $("#" + id).hidden = true; }

  function show(sel) { $(sel).hidden = false; }
  function hide(sel) { $(sel).hidden = true; }

  function animateIndeterminate(sel) {
    let p = 0;
    const el = $(sel);
    el.style.width = "0%";
    clearInterval(el._timer);
    el._timer = setInterval(() => {
      p = p >= 90 ? 90 : p + Math.random() * 12;
      el.style.width = `${p}%`;
      if ($("#analyzeProgress").hidden) clearInterval(el._timer);
    }, 300);
  }
})();
