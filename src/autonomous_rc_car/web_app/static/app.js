(() => {
  const $ = (id) => document.getElementById(id);

  let currentMode = "IDLE";
  let manualSpeedCap = 40;
  let selectedVideoPath = null;
  let uploadingVideo = false;
  const held = { w: false, s: false, a: false, d: false };
  let keepaliveTimer = null;

  async function api(path, method = "GET", body = null) {
    const opts = { method, headers: {} };
    if (body !== null) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    const res = await fetch(path, opts);
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function showToast(msg) {
    const el = $("bannerToast");
    el.textContent = msg;
    el.classList.remove("hidden");
    setTimeout(() => el.classList.add("hidden"), 2500);
  }

  function showError(msg) {
    const el = $("bannerError");
    if (!msg) {
      el.classList.add("hidden");
      return;
    }
    el.textContent = msg;
    el.classList.remove("hidden");
  }

  function setActiveTab(name) {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.tab === name);
    });
    document.querySelectorAll(".panel").forEach((p) => {
      p.classList.toggle("active", p.id === `tab-${name}`);
    });
    if (name === "runs") loadRuns();
  }

  function updateUI(snap) {
    currentMode = snap.mode || "IDLE";
    manualSpeedCap = snap.manual_speed_cap ?? 40;
    const badge = $("modeBadge");
    badge.textContent = currentMode;
    badge.className = `badge badge-${currentMode.toLowerCase()}`;

    $("tFps").textContent = Number(snap.fps || 0).toFixed(1);
    $("tWheel").textContent = `${Number(snap.wheel ?? 50).toFixed(0)}%`;
    $("tSpeed").textContent = `${Number(snap.speed ?? 0).toFixed(0)}%`;
    $("tConf").textContent = Number(snap.confidence || 0).toFixed(2);
    $("tTime").textContent = `${Number(snap.elapsed_s || 0).toFixed(1)}s`;
    $("tLaps").textContent = `${snap.laps_completed || 0} / ${snap.lane_exits || 0}`;
    if (document.activeElement !== $("sliderTrim")) {
      $("lblTrim").textContent = String(snap.steer_trim ?? 0);
      $("sliderTrim").value = String(snap.steer_trim ?? 0);
    }
    if (document.activeElement !== $("sliderCap")) {
      $("lblCap").textContent = `${manualSpeedCap}%`;
      $("sliderCap").value = String(manualSpeedCap);
    }

    showError(snap.error || "");

    const isAuto = currentMode === "AUTONOMOUS";
    const isManual = currentMode === "MANUAL";
    const locked = isAuto || isManual;

    $("btnStartAuto").disabled = locked || uploadingVideo;
    $("btnStopAuto").disabled = !isAuto;
    $("btnStartManual").disabled = locked;
    $("btnStopManual").disabled = !isManual;

    document.querySelectorAll(".tab-btn").forEach((b) => {
      if (isAuto && b.dataset.tab === "manual") b.disabled = true;
      else if (isManual && b.dataset.tab === "auto") b.disabled = true;
      else b.disabled = false;
    });

    if (!isManual) clearHeldInputs(false);
  }

  function computeManualCommand() {
    let wheel = 50.0;
    if (held.a && !held.d) wheel = 15.0;
    else if (held.d && !held.a) wheel = 85.0;

    let speed = 0.0;
    let reverse = false;
    if (held.w && !held.s) {
      speed = manualSpeedCap;
    } else if (held.s && !held.w) {
      speed = manualSpeedCap;
      reverse = true;
    }
    return { wheel, speed, reverse };
  }

  function pushManualInput() {
    if (currentMode !== "MANUAL") return;
    api("/api/manual/input", "POST", computeManualCommand()).catch((e) => showError(e.message));
  }

  function clearHeldInputs(sendStop = true) {
    const anyHeld = held.w || held.s || held.a || held.d;
    held.w = held.s = held.a = held.d = false;
    ["padLeft", "padRight", "padFwd", "padRev"].forEach((id) => $(id).classList.remove("held"));
    if (keepaliveTimer) {
      clearInterval(keepaliveTimer);
      keepaliveTimer = null;
    }
    if (sendStop && anyHeld && currentMode === "MANUAL") {
      api("/api/manual/input", "POST", { wheel: 50.0, speed: 0.0, reverse: false }).catch(() => {});
    }
  }

  function setHold(key, isDown, btnId) {
    if (currentMode !== "MANUAL") return;
    if (held[key] === isDown) return;
    held[key] = isDown;
    if (btnId) $(btnId).classList.toggle("held", isDown);
    pushManualInput();
    const anyHeld = held.w || held.s || held.a || held.d;
    if (anyHeld && !keepaliveTimer) {
      keepaliveTimer = setInterval(pushManualInput, 100);
    } else if (!anyHeld && keepaliveTimer) {
      clearInterval(keepaliveTimer);
      keepaliveTimer = null;
    }
  }

  function bindTouchPad(btnId, key) {
    const el = $(btnId);
    if (!el) return;
    el.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      try {
        el.setPointerCapture(e.pointerId);
      } catch (_) {}
      setHold(key, true, btnId);
    });
    const up = (e) => {
      e.preventDefault();
      setHold(key, false, btnId);
    };
    el.addEventListener("pointerup", up);
    el.addEventListener("pointercancel", up);
    el.addEventListener("lostpointercapture", up);
    el.addEventListener("contextmenu", (e) => e.preventDefault());
  }

  function updateSourceFields() {
    const src = $("autoSource").value;
    $("wrapTrack").classList.toggle("hidden", src !== "sim");
    $("wrapVideo").classList.toggle("hidden", src !== "video");
    $("wrapDryRun").classList.toggle("hidden", src !== "car");
    $("btnCheckCar").classList.toggle("hidden", src !== "car");
  }

  async function loadRuns() {
    try {
      const data = await api("/api/runs");
      const list = $("runsList");
      list.textContent = "";
      if (!data.runs.length) {
        const empty = document.createElement("p");
        empty.className = "hint";
        empty.textContent = "No recorded runs yet.";
        list.appendChild(empty);
        return;
      }
      data.runs.forEach((r) => {
        const div = document.createElement("div");
        div.className = "run-item";
        const header = document.createElement("div");
        const title = document.createElement("strong");
        title.textContent = r.run_id;
        header.appendChild(title);
        const lapsTxt =
          r.laps_completed !== null && r.laps_completed !== undefined
            ? ` | laps=${r.laps_completed} exits=${r.lane_exits}`
            : "";
        const metaTxt = ` (${r.source}) — ${r.created_at || ""} — ${r.frames} frames, ${Number(r.duration_s || 0).toFixed(1)}s, ${Number(r.mean_fps || 0).toFixed(1)} FPS${lapsTxt}`;
        header.appendChild(document.createTextNode(metaTxt));
        div.appendChild(header);

        const links = document.createElement("div");
        links.className = "run-links";
        r.files.forEach((f) => {
          const a = document.createElement("a");
          a.href = `/api/runs/${encodeURIComponent(r.run_id)}/${encodeURIComponent(f)}`;
          a.textContent = f;
          links.appendChild(a);
        });
        div.appendChild(links);
        list.appendChild(div);
      });
    } catch (e) {
      showError(e.message);
    }
  }

  function collectTuningPayload() {
    const payload = {
      "perception.debug_overlay": $("autoDebug").checked,
      "run.record": $("autoRecord").checked,
    };
    if ($("cfgMaxSpeed")) payload["control.max_speed"] = parseFloat($("cfgMaxSpeed").value);
    if ($("cfgMinSpeed")) payload["control.min_speed"] = parseFloat($("cfgMinSpeed").value);
    if ($("cfgKOffset")) payload["control.k_offset"] = parseFloat($("cfgKOffset").value);
    if ($("cfgKHeading")) payload["control.k_heading"] = parseFloat($("cfgKHeading").value);
    if ($("cfgSteerSmooth")) payload["control.steer_smoothing"] = parseFloat($("cfgSteerSmooth").value);
    return payload;
  }

  function applyConfigInputs(cfg) {
    if ($("cfgMaxSpeed") && $("lblMaxSpeed")) {
      $("cfgMaxSpeed").value = cfg.control.max_speed;
      $("lblMaxSpeed").textContent = cfg.control.max_speed;
    }
    if ($("cfgMinSpeed") && $("lblMinSpeed")) {
      $("cfgMinSpeed").value = cfg.control.min_speed;
      $("lblMinSpeed").textContent = cfg.control.min_speed;
    }
    if ($("cfgKOffset") && $("lblKOffset")) {
      $("cfgKOffset").value = cfg.control.k_offset;
      $("lblKOffset").textContent = cfg.control.k_offset;
    }
    if ($("cfgKHeading") && $("lblKHeading")) {
      $("cfgKHeading").value = cfg.control.k_heading;
      $("lblKHeading").textContent = cfg.control.k_heading;
    }
    if ($("cfgSteerSmooth") && $("lblSteerSmooth")) {
      $("cfgSteerSmooth").value = cfg.control.steer_smoothing;
      $("lblSteerSmooth").textContent = cfg.control.steer_smoothing;
    }
    $("autoDebug").checked = Boolean(cfg.perception.debug_overlay);
    $("autoRecord").checked = Boolean(cfg.run.record);
    if (cfg.car) {
      if ($("sliderTrim") && $("lblTrim") && document.activeElement !== $("sliderTrim")) {
        $("sliderTrim").value = String(cfg.car.steer_trim ?? 0);
        $("lblTrim").textContent = String(cfg.car.steer_trim ?? 0);
      }
      if ($("sliderCap") && $("lblCap") && document.activeElement !== $("sliderCap")) {
        $("sliderCap").value = String(cfg.car.manual_speed_pct ?? 40);
        $("lblCap").textContent = `${cfg.car.manual_speed_pct ?? 40}%`;
      }
    }
  }

  async function init() {
    document.querySelectorAll(".tab-btn").forEach((b) => {
      b.addEventListener("click", () => setActiveTab(b.dataset.tab));
    });
    $("autoSource").addEventListener("change", updateSourceFields);

    $("btnEstop").addEventListener("click", () => {
      clearHeldInputs(false);
      api("/api/estop", "POST").then(updateUI).catch((e) => showError(e.message));
    });
    $("btnStopAuto").addEventListener("click", () => {
      api("/api/stop", "POST").then(updateUI).catch((e) => showError(e.message));
    });
    $("btnStopManual").addEventListener("click", () => {
      clearHeldInputs(false);
      api("/api/stop", "POST").then(updateUI).catch((e) => showError(e.message));
    });

    $("btnCheckCar").addEventListener("click", async () => {
      try {
        const res = await api("/api/car/check", "POST");
        if (res.ok) showToast(res.message);
        else showError(res.message);
      } catch (e) {
        showError(e.message);
      }
    });

    $("btnPickVideo").addEventListener("click", () => {
      $("autoVideoFile").click();
    });

    $("autoVideoFile").addEventListener("change", async (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      uploadingVideo = true;
      selectedVideoPath = null;
      $("btnStartAuto").disabled = true;
      $("lblVideoFile").textContent = `Uploading ${file.name}…`;
      showError("");
      try {
        const formData = new FormData();
        formData.append("file", file);
        const res = await fetch("/api/videos/upload", { method: "POST", body: formData });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          throw new Error(data.error || `HTTP ${res.status}`);
        }
        selectedVideoPath = data.video_path;
        const framesTxt = data.frames ? ` (${data.frames} frames)` : "";
        $("lblVideoFile").textContent = `${data.filename}${framesTxt}`;
        showToast(`Loaded ${data.filename}`);
      } catch (err) {
        selectedVideoPath = null;
        $("lblVideoFile").textContent = "No video selected";
        showError(err.message);
      } finally {
        uploadingVideo = false;
        e.target.value = "";
        $("btnStartAuto").disabled = (currentMode === "AUTONOMOUS" || currentMode === "MANUAL");
      }
    });

    $("btnStartAuto").addEventListener("click", async () => {
      const src = $("autoSource").value;
      if (src === "video") {
        if (uploadingVideo) {
          showError("Video upload is still in progress.");
          return;
        }
        if (!selectedVideoPath) {
          showError("Please choose a video file from your computer first.");
          return;
        }
      }
      try {
        const snap = await api("/api/autonomous/start", "POST", {
          source: src,
          track: $("autoTrack").value,
          video_path: src === "video" ? selectedVideoPath : null,
          record: $("autoRecord").checked,
          debug_overlay: $("autoDebug").checked,
          dry_run: $("autoDryRun").checked,
          realtime: true,
        });
        updateUI(snap);
      } catch (e) {
        showError(e.message);
      }
    });

    $("btnStartManual").addEventListener("click", async () => {
      try {
        const snap = await api("/api/manual/start", "POST", {
          dry_run: $("manualDryRun").checked,
          no_camera: $("manualNoCam").checked,
        });
        updateUI(snap);
      } catch (e) {
        showError(e.message);
      }
    });

    bindTouchPad("padLeft", "a");
    bindTouchPad("padRight", "d");
    bindTouchPad("padFwd", "w");
    bindTouchPad("padRev", "s");

    $("sliderTrim").addEventListener("input", (e) => {
      const val = parseInt(e.target.value, 10);
      $("lblTrim").textContent = String(val);
      api("/api/manual/trim", "POST", { steer_trim: val }).catch((err) => showError(err.message));
    });

    $("sliderCap").addEventListener("input", (e) => {
      const val = parseFloat(e.target.value);
      $("lblCap").textContent = `${val}%`;
      api("/api/manual/speed-cap", "POST", { speed_cap_pct: val }).catch((err) => showError(err.message));
    });

    $("btnSaveTrim").addEventListener("click", async () => {
      try {
        await api("/api/config/save", "POST");
        showToast("Saved to config/default.yaml");
      } catch (e) {
        showError(e.message);
      }
    });

    $("btnSaveConfig").addEventListener("click", async () => {
      try {
        const cfg = await api("/api/config", "POST", collectTuningPayload());
        applyConfigInputs(cfg);
        await api("/api/config/save", "POST");
        showToast("Saved to config/default.yaml");
      } catch (e) {
        showError(e.message);
      }
    });

    $("btnApplyConfig").addEventListener("click", async () => {
      try {
        const cfg = await api("/api/config", "POST", collectTuningPayload());
        applyConfigInputs(cfg);
        showToast("Applied session tuning");
      } catch (e) {
        showError(e.message);
      }
    });

    $("btnResetConfig").addEventListener("click", async () => {
      try {
        const cfg = await api("/api/config/reset", "POST");
        applyConfigInputs(cfg);
        showToast("Reset to config/default.yaml");
      } catch (e) {
        showError(e.message);
      }
    });

    ["cfgMaxSpeed", "cfgMinSpeed", "cfgKOffset", "cfgKHeading", "cfgSteerSmooth"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("input", () => {
        if ($("lblMaxSpeed") && $("cfgMaxSpeed")) $("lblMaxSpeed").textContent = $("cfgMaxSpeed").value;
        if ($("lblMinSpeed") && $("cfgMinSpeed")) $("lblMinSpeed").textContent = $("cfgMinSpeed").value;
        if ($("lblKOffset") && $("cfgKOffset")) $("lblKOffset").textContent = $("cfgKOffset").value;
        if ($("lblKHeading") && $("cfgKHeading")) $("lblKHeading").textContent = $("cfgKHeading").value;
        if ($("lblSteerSmooth") && $("cfgSteerSmooth")) $("lblSteerSmooth").textContent = $("cfgSteerSmooth").value;
      });
    });

    $("btnRefreshRuns").addEventListener("click", loadRuns);

    const keyMap = { w: "padFwd", s: "padRev", a: "padLeft", d: "padRight" };
    const codeToKey = { KeyW: "w", KeyS: "s", KeyA: "a", KeyD: "d" };
    const resolveKey = (e) => codeToKey[e.code] || (e.key ? e.key.toLowerCase() : "");
    window.addEventListener("keydown", (e) => {
      if (e.repeat) return;
      if (e.code === "Space" && currentMode !== "IDLE") {
        e.preventDefault();
        clearHeldInputs(false);
        api("/api/estop", "POST").then(updateUI).catch(() => {});
        return;
      }
      const k = resolveKey(e);
      if (k in keyMap && currentMode === "MANUAL") {
        e.preventDefault();
        setHold(k, true, keyMap[k]);
      }
    });
    window.addEventListener("keyup", (e) => {
      const k = resolveKey(e);
      if (k in keyMap) setHold(k, false, keyMap[k]);
    });
    window.addEventListener("blur", () => clearHeldInputs(true));
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) clearHeldInputs(true);
    });

    const opts = await api("/api/options");
    opts.tracks.forEach((t) => {
      const o = document.createElement("option");
      o.value = t;
      o.textContent = t;
      $("autoTrack").appendChild(o);
    });
    applyConfigInputs(opts.config);
    updateSourceFields();
    updateUI(await api("/api/state"));

    const es = new EventSource("/api/events");
    es.onmessage = (ev) => {
      try {
        updateUI(JSON.parse(ev.data));
      } catch (_) {}
    };
  }

  init().catch((e) => showError(e.message));
})();
