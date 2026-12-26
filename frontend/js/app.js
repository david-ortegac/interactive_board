import { CalibrationController } from "./calibration.js";
import { Whiteboard } from "./whiteboard.js";

let appState = null;
let toastTimer = null;

function showToast(message) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.classList.remove("hidden");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), 2800);
}

async function patchSettings(updates) {
  const res = await fetch("/api/settings", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(updates),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    showToast(err.detail || "Error actualizando configuración");
    return null;
  }
  const data = await res.json();
  appState = data.state;
  syncUiFromState(appState);
  return appState;
}

function toggleFullscreen() {
  if (!document.fullscreenElement) {
    document.documentElement.requestFullscreen?.().catch(() => {});
  } else {
    document.exitFullscreen?.().catch(() => {});
  }
}

// Initialize Whiteboard
const board = new Whiteboard({
  bgCanvas: document.getElementById("bg-canvas"),
  drawCanvas: document.getElementById("draw-canvas"),
  overlayCanvas: document.getElementById("overlay-canvas"),
  onPageChange: (current, total) => {
    document.getElementById("page-indicator").textContent = `${current} / ${total}`;
  },
  onToast: showToast,
});

// Initialize Optical Calibration Controller
const calibration = new CalibrationController({
  onCalibrationSaved: () => {},
  onColorSampled: (_colorRange, settings) => {
    if (appState) {
      appState.settings = settings;
      syncUiFromState(appState);
    }
  },
  onToast: showToast,
});

// --- UI Sync ---
function syncUiFromState(state) {
  if (!state) return;
  const s = state.settings;

  // Segmented controls
  document.querySelectorAll("#app-mode-seg .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.appMode === s.app_mode);
  });
  document.querySelectorAll("#tracking-mode-seg .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.trackMode === s.tracking_mode);
  });
  document.querySelectorAll("#camera-type-seg .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.camType === s.camera_type);
  });

  // Conditional panels
  const osBox = document.getElementById("os-mouse-controls");
  osBox.classList.toggle("hidden", s.app_mode !== "os_mouse");

  const osActiveBanner = document.getElementById("os-mouse-banner");
  const osLive = s.app_mode === "os_mouse" && s.os_mouse_enabled;
  osActiveBanner.classList.toggle("hidden", !osLive);

  document.getElementById("hand-settings-box").classList.toggle("hidden", s.tracking_mode === "color");
  document.getElementById("color-settings-box").classList.toggle("hidden", s.tracking_mode === "hand");

  document.getElementById("cam-demo-box").classList.toggle("hidden", s.camera_type !== "demo");
  document.getElementById("cam-usb-box").classList.toggle("hidden", s.camera_type !== "usb");
  document.getElementById("cam-ip-box").classList.toggle("hidden", s.camera_type !== "ip");

  // Values
  document.getElementById("chk-os-mouse-enabled").checked = Boolean(s.os_mouse_enabled);
  document.getElementById("os-mouse-hint").textContent =
    state.os_mouse?.error || state.os_mouse?.hint || "";

  // Populate monitors
  const monSel = document.getElementById("select-monitor");
  const monitors = state.os_mouse?.monitors || [];
  if (monSel.options.length !== monitors.length) {
    monSel.innerHTML = "";
    for (const m of monitors) {
      const opt = document.createElement("option");
      opt.value = String(m.index);
      opt.textContent = `${m.name} (${m.width}×${m.height})${m.is_primary ? " ★" : ""}`;
      monSel.appendChild(opt);
    }
  }
  monSel.value = String(s.target_monitor);

  // Populate color presets
  const presetSel = document.getElementById("select-color-preset");
  const presets = state.color_presets || {};
  if (presetSel.options.length === 0) {
    for (const [key, val] of Object.entries(presets)) {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = val.name;
      presetSel.appendChild(opt);
    }
    const customOpt = document.createElement("option");
    customOpt.value = "custom";
    customOpt.textContent = "Personalizado (Cuentagotas)";
    presetSel.appendChild(customOpt);
  }
  presetSel.value = s.color_preset in presets ? s.color_preset : "custom";

  // Sliders & checkboxes
  const handGesture = s.hand_write_gesture || "index_finger";
  document.querySelectorAll("#hand-gesture-seg .seg-btn").forEach((b) => {
    b.classList.toggle("active", b.dataset.handGesture === handGesture);
  });
  document.getElementById("pinch-slider-row").classList.toggle("hidden", handGesture !== "pinch");
  document.getElementById("hand-gesture-help").innerHTML =
    handGesture === "index_finger"
      ? "<strong>Modo 1 dedo:</strong> Solo índice levantado = <strong>escribir</strong> · 2 dedos o puño = mover sin rayar · Palma abierta = borrar."
      : "<strong>Modo pinza:</strong> Índice = mover · Pinza (pulgar+índice) = dibujar/clic · 2 dedos = láser / clic derecho · Palma abierta = borrar.";

  document.getElementById("rng-pinch").value = s.pinch_threshold;
  document.getElementById("val-pinch").textContent = Number(s.pinch_threshold).toFixed(2);
  document.getElementById("chk-palm-erase").checked = Boolean(s.open_palm_erases);

  document.getElementById("rng-min-area").value = s.color_min_area;
  document.getElementById("val-min-area").textContent = `${s.color_min_area} px`;
  document.getElementById("chk-color-autodraw").checked = Boolean(s.color_draws_automatically);

  document.getElementById("input-ip-url").value = s.camera_url || "";
  document.getElementById("chk-flip-h").checked = Boolean(s.flip_horizontal);
  document.getElementById("chk-flip-v").checked = Boolean(s.flip_vertical);

  document.getElementById("rng-cutoff").value = s.smoothing_min_cutoff;
  document.getElementById("val-cutoff").textContent = Number(s.smoothing_min_cutoff).toFixed(1);
  document.getElementById("rng-beta").value = s.smoothing_beta;
  document.getElementById("val-beta").textContent = Number(s.smoothing_beta).toFixed(2);

  if (state.camera?.demo) {
    document.getElementById("chk-demo-animate").checked = Boolean(state.camera.demo.auto_animate);
  }

  calibration.syncFromCalibration(state.calibration);
}

// --- Bind Whiteboard Toolbar ---
document.querySelectorAll(".tool-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tool-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    board.setTool(btn.dataset.tool);
  });
});

document.querySelectorAll(".swatch").forEach((sw) => {
  sw.addEventListener("click", () => {
    document.querySelectorAll(".swatch").forEach((s) => s.classList.remove("active"));
    sw.classList.add("active");
    board.setColor(sw.dataset.color);
    document.getElementById("custom-color").value = sw.dataset.color;
  });
});

document.getElementById("custom-color").addEventListener("input", (e) => {
  document.querySelectorAll(".swatch").forEach((s) => s.classList.remove("active"));
  board.setColor(e.target.value);
});

const strokeSlider = document.getElementById("stroke-size");
strokeSlider.addEventListener("input", (e) => {
  board.setStrokeSize(e.target.value);
  document.getElementById("stroke-size-val").textContent = `${e.target.value}px`;
});

document.getElementById("btn-undo").addEventListener("click", () => board.undo());
document.getElementById("btn-redo").addEventListener("click", () => board.redo());
document.getElementById("btn-clear").addEventListener("click", () => board.clearPage());
document.getElementById("btn-bg-cycle").addEventListener("click", () => board.cycleBackground());
document.getElementById("btn-export-png").addEventListener("click", () => board.exportPng());
document.getElementById("file-import").addEventListener("change", (e) => {
  const file = e.target.files?.[0];
  if (file) board.importFile(file);
  e.target.value = "";
});

// Slide navigation
document.getElementById("btn-prev-page").addEventListener("click", () => board.prevPage());
document.getElementById("btn-next-page").addEventListener("click", () => board.nextPage());
document.getElementById("btn-add-page").addEventListener("click", () => board.addPage());
document.getElementById("btn-del-page").addEventListener("click", () => board.deleteCurrentPage());

// Top HUD & Drawer toggles
const drawer = document.getElementById("control-drawer");
document.getElementById("btn-toggle-drawer").addEventListener("click", () => {
  drawer.classList.toggle("collapsed");
});
document.getElementById("btn-close-drawer").addEventListener("click", () => {
  drawer.classList.add("collapsed");
});
document.getElementById("btn-fullscreen").addEventListener("click", toggleFullscreen);

// Calibration actions
document.getElementById("btn-calibrate").addEventListener("click", () => calibration.startAruco());
document.getElementById("btn-start-aruco").addEventListener("click", () => calibration.startAruco());
document.getElementById("btn-aruco-cancel").addEventListener("click", () => calibration.stopAruco());
document.getElementById("btn-aruco-fullscreen").addEventListener("click", toggleFullscreen);
document.getElementById("btn-aruco-manual").addEventListener("click", async () => {
  await calibration.stopAruco();
  drawer.classList.remove("collapsed");
  calibration.setManualMode(true);
});
document.getElementById("btn-manual-corners").addEventListener("click", () => {
  calibration.setManualMode(!calibration.manualActive);
});
document.getElementById("btn-eyedropper").addEventListener("click", () => {
  calibration.setEyedropperMode(!calibration.eyedropperActive);
});
document.getElementById("btn-reset-cal").addEventListener("click", () => calibration.resetCalibration());

// --- Drawer Settings Controls ---
document.querySelectorAll("#app-mode-seg .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => patchSettings({ app_mode: btn.dataset.appMode }));
});

document.getElementById("chk-os-mouse-enabled").addEventListener("change", (e) => {
  patchSettings({ os_mouse_enabled: e.target.checked });
});

document.getElementById("btn-stop-os-mouse").addEventListener("click", () => {
  patchSettings({ os_mouse_enabled: false });
  showToast("Control de mouse del sistema detenido");
});

document.getElementById("select-monitor").addEventListener("change", (e) => {
  patchSettings({ target_monitor: Number(e.target.value) });
});

document.getElementById("btn-refresh-monitors").addEventListener("click", async () => {
  const res = await fetch("/api/monitors");
  if (res.ok && appState) {
    appState.os_mouse = await res.json();
    document.getElementById("select-monitor").innerHTML = "";
    syncUiFromState(appState);
    showToast("Monitores actualizados");
  }
});

document.getElementById("chk-optical-input").addEventListener("change", (e) => {
  board.setOpticalInputEnabled(e.target.checked);
});

document.querySelectorAll("#tracking-mode-seg .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => patchSettings({ tracking_mode: btn.dataset.trackMode }));
});

document.querySelectorAll("#hand-gesture-seg .seg-btn").forEach((btn) => {
  btn.addEventListener("click", () => patchSettings({ hand_write_gesture: btn.dataset.handGesture }));
});

document.getElementById("rng-pinch").addEventListener("input", (e) => {
  document.getElementById("val-pinch").textContent = Number(e.target.value).toFixed(2);
});
document.getElementById("rng-pinch").addEventListener("change", (e) => {
  patchSettings({ pinch_threshold: Number(e.target.value) });
});

document.getElementById("chk-palm-erase").addEventListener("change", (e) => {
  patchSettings({ open_palm_erases: e.target.checked });
});

document.getElementById("select-color-preset").addEventListener("change", async (e) => {
  const key = e.target.value;
  if (key === "custom") return;
  const res = await fetch(`/api/color/preset/${encodeURIComponent(key)}`, { method: "POST" });
  if (res.ok) {
    const data = await res.json();
    if (appState) appState.settings = data.settings;
    showToast(`Preset aplicado: ${data.settings.color_range.name}`);
  }
});

document.getElementById("rng-min-area").addEventListener("input", (e) => {
  document.getElementById("val-min-area").textContent = `${e.target.value} px`;
});
document.getElementById("rng-min-area").addEventListener("change", (e) => {
  patchSettings({ color_min_area: Number(e.target.value) });
});

document.getElementById("chk-color-autodraw").addEventListener("change", (e) => {
  patchSettings({ color_draws_automatically: e.target.checked });
});

// Camera source controls
async function scanUsbCameras({ autoSelect = false } = {}) {
  const res = await fetch("/api/cameras");
  if (!res.ok) return [];
  const data = await res.json();
  const sel = document.getElementById("select-usb-camera");
  sel.innerHTML = "";
  if (data.cameras.length === 0) {
    const opt = document.createElement("option");
    opt.value = "0";
    opt.textContent = "No se detectaron webcams USB";
    sel.appendChild(opt);
    showToast("No se encontraron cámaras USB conectadas");
    return [];
  }
  for (const c of data.cameras) {
    const opt = document.createElement("option");
    opt.value = String(c.index);
    opt.textContent = c.name;
    sel.appendChild(opt);
  }
  if (autoSelect) {
    const firstIdx = data.cameras[0].index;
    sel.value = String(firstIdx);
    await patchSettings({ camera_type: "usb", camera_index: firstIdx });
  }
  showToast(`${data.cameras.length} cámara(s) detectada(s)`);
  return data.cameras;
}

document.querySelectorAll("#camera-type-seg .seg-btn").forEach((btn) => {
  btn.addEventListener("click", async () => {
    const camType = btn.dataset.camType;
    if (camType === "usb") {
      await patchSettings({ camera_type: "usb" });
      await scanUsbCameras({ autoSelect: true });
    } else {
      await patchSettings({ camera_type: camType });
    }
  });
});

document.getElementById("select-usb-camera").addEventListener("change", (e) => {
  patchSettings({ camera_type: "usb", camera_index: Number(e.target.value) });
});

document.getElementById("btn-scan-cameras").addEventListener("click", async () => {
  showToast("Buscando cámaras locales…");
  await scanUsbCameras({ autoSelect: true });
});

document.getElementById("btn-connect-ip").addEventListener("click", () => {
  const url = document.getElementById("input-ip-url").value.trim();
  patchSettings({ camera_type: "ip", camera_url: url });
});

document.getElementById("chk-flip-h").addEventListener("change", (e) => {
  patchSettings({ flip_horizontal: e.target.checked });
});
document.getElementById("chk-flip-v").addEventListener("change", (e) => {
  patchSettings({ flip_vertical: e.target.checked });
});

// Smoothing sliders
document.getElementById("rng-cutoff").addEventListener("input", (e) => {
  document.getElementById("val-cutoff").textContent = Number(e.target.value).toFixed(1);
});
document.getElementById("rng-cutoff").addEventListener("change", (e) => {
  patchSettings({ smoothing_min_cutoff: Number(e.target.value) });
});
document.getElementById("rng-beta").addEventListener("input", (e) => {
  document.getElementById("val-beta").textContent = Number(e.target.value).toFixed(2);
});
document.getElementById("rng-beta").addEventListener("change", (e) => {
  patchSettings({ smoothing_beta: Number(e.target.value) });
});

// Interactive Demo Virtual Pointer Pad
const demoPad = document.getElementById("demo-pad");
let demoDragging = false;
let lastDemoSent = 0;

async function sendDemoPointer(payload) {
  await fetch("/api/demo/pointer", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(() => {});
}

document.getElementById("chk-demo-animate").addEventListener("change", (e) => {
  sendDemoPointer({ auto_animate: e.target.checked, visible: true });
});

demoPad.addEventListener("pointerdown", (e) => {
  demoDragging = true;
  demoPad.setPointerCapture(e.pointerId);
  document.getElementById("chk-demo-animate").checked = false;
  const r = demoPad.getBoundingClientRect();
  sendDemoPointer({
    x: Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
    y: Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
    visible: true,
    drawing: true,
    auto_animate: false,
  });
});

demoPad.addEventListener("pointermove", (e) => {
  if (!demoDragging) return;
  const now = performance.now();
  if (now - lastDemoSent < 28) return;
  lastDemoSent = now;
  const r = demoPad.getBoundingClientRect();
  sendDemoPointer({
    x: Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)),
    y: Math.max(0, Math.min(1, (e.clientY - r.top) / r.height)),
    visible: true,
    drawing: true,
  });
});

const stopDemoDrag = () => {
  if (!demoDragging) return;
  demoDragging = false;
  sendDemoPointer({ drawing: false });
};
demoPad.addEventListener("pointerup", stopDemoDrag);
demoPad.addEventListener("pointercancel", stopDemoDrag);

// --- Keyboard Shortcuts ---
window.addEventListener("keydown", (e) => {
  if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;

  if (e.key === "Escape") {
    if (calibration.arucoActive) {
      calibration.stopAruco();
    } else if (appState?.settings?.os_mouse_enabled) {
      patchSettings({ os_mouse_enabled: false });
      showToast("Control de mouse detenido (Esc)");
    }
    return;
  }

  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") {
    e.preventDefault();
    if (e.shiftKey) board.redo();
    else board.undo();
    return;
  }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") {
    e.preventDefault();
    board.redo();
    return;
  }

  const toolMap = {
    1: "pen",
    2: "highlighter",
    3: "eraser",
    4: "line",
    5: "arrow",
    6: "rect",
    7: "ellipse",
    8: "laser",
  };
  if (toolMap[e.key]) {
    document.querySelector(`.tool-btn[data-tool="${toolMap[e.key]}"]`)?.click();
    return;
  }
  if (e.key.toLowerCase() === "c") calibration.startAruco();
  if (e.key.toLowerCase() === "f") toggleFullscreen();
});

// --- WebSocket Tracking Loop ---
function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws/tracking`);

  const dot = document.getElementById("status-dot");
  const label = document.getElementById("status-label");
  const fpsBadge = document.getElementById("fps-badge");

  ws.onopen = () => {
    dot.classList.remove("error");
    dot.classList.add("connected");
  };

  ws.onmessage = (event) => {
    const pkt = JSON.parse(event.data);
    fpsBadge.textContent = `${Math.round(pkt.fps || 0)} FPS`;

    if (!pkt.camera_connected) {
      dot.classList.remove("connected");
      dot.classList.add("error");
      label.textContent = "Sin señal de cámara";
    } else {
      dot.classList.remove("error");
      dot.classList.add("connected");
      const modeTag =
        appState?.settings?.app_mode === "os_mouse" && appState?.settings?.os_mouse_enabled
          ? "Mouse OS"
          : pkt.detected
            ? `${pkt.source === "hand" ? "Mano" : "Color"} · ${pkt.gesture}`
            : appState?.settings?.camera_type === "demo"
              ? "Demo listo"
              : "Esperando puntero";
      label.textContent = modeTag;
    }

    calibration.handleArucoPacket(pkt.aruco);
    board.handleOpticalPacket(pkt, appState?.settings?.app_mode || "whiteboard");
  };

  ws.onclose = () => {
    dot.classList.remove("connected");
    dot.classList.add("error");
    label.textContent = "Reconectando…";
    setTimeout(connectWebSocket, 1200);
  };
}

// --- Bootstrap ---
async function init() {
  const res = await fetch("/api/state");
  if (res.ok) {
    appState = await res.json();
    syncUiFromState(appState);
  }
  connectWebSocket();
}

init();
