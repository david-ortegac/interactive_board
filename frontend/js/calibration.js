/**
 * Optical Calibration Controller:
 * - Full-screen ArUco 4-corner auto-calibration stage
 * - Interactive manual 4-corner warp handles on live camera preview
 * - Live HSV Color Eyedropper on camera preview
 */

export class CalibrationController {
  constructor({ onCalibrationSaved, onColorSampled, onToast }) {
    this.onCalibrationSaved = onCalibrationSaved || (() => {});
    this.onColorSampled = onColorSampled || (() => {});
    this.onToast = onToast || (() => {});

    this.corners = [
      [0.1, 0.1],
      [0.9, 0.1],
      [0.9, 0.9],
      [0.1, 0.9],
    ];
    this.arucoActive = false;
    this.manualActive = false;
    this.eyedropperActive = false;
    this._draggingCorner = null;

    this._el = {
      arucoStage: document.getElementById("aruco-stage"),
      arucoFill: document.getElementById("aruco-progress-fill"),
      arucoBadges: Array.from(document.querySelectorAll(".aruco-badge")),
      cameraStage: document.getElementById("camera-stage"),
      manualSvg: document.getElementById("manual-quad-svg"),
      manualPoly: document.getElementById("manual-quad-poly"),
      manualHandles: document.getElementById("manual-handles"),
      handles: Array.from(document.querySelectorAll(".corner-handle")),
      camHint: document.getElementById("camera-overlay-hint"),
      btnEyedropper: document.getElementById("btn-eyedropper"),
      btnManual: document.getElementById("btn-manual-corners"),
      calStatus: document.getElementById("cal-status-text"),
    };

    this._bindEvents();
  }

  _bindEvents() {
    // Manual corner dragging
    for (const handle of this._el.handles) {
      handle.addEventListener("pointerdown", (e) => {
        e.stopPropagation();
        this._draggingCorner = Number(handle.dataset.corner);
        handle.setPointerCapture(e.pointerId);
      });

      handle.addEventListener("pointermove", (e) => {
        if (this._draggingCorner === null) return;
        const rect = this._el.cameraStage.getBoundingClientRect();
        const x = Math.max(0.01, Math.min(0.99, (e.clientX - rect.left) / rect.width));
        const y = Math.max(0.01, Math.min(0.99, (e.clientY - rect.top) / rect.height));
        this.corners[this._draggingCorner] = [Number(x.toFixed(4)), Number(y.toFixed(4))];
        this._renderManualQuad();
      });

      const finishDrag = async () => {
        if (this._draggingCorner === null) return;
        this._draggingCorner = null;
        await this.saveManualCorners();
      };
      handle.addEventListener("pointerup", finishDrag);
      handle.addEventListener("pointercancel", finishDrag);
    }

    // Color Eyedropper click on camera preview
    this._el.cameraStage.addEventListener("click", async (e) => {
      if (!this.eyedropperActive) return;
      const rect = this._el.cameraStage.getBoundingClientRect();
      const xNorm = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const yNorm = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));

      try {
        const res = await fetch("/api/color/sample", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ x_norm: xNorm, y_norm: yNorm }),
        });
        if (!res.ok) throw new Error("No se pudo muestrear color");
        const data = await res.json();
        this.setEyedropperMode(false);
        this.onColorSampled(data.color_range, data.settings);
        this.onToast(`Color capturado: ${data.color_range.name}`);
      } catch (err) {
        this.onToast(err.message || "Error al capturar color");
      }
    });
  }

  syncFromCalibration(cal) {
    if (!cal) return;
    if (Array.isArray(cal.corners_norm) && cal.corners_norm.length === 4) {
      this.corners = cal.corners_norm.map((c) => [Number(c[0]), Number(c[1])]);
      this._renderManualQuad();
    }
    if (cal.calibrated) {
      const methodLabel = cal.method === "aruco" ? "ArUco auto" : "Manual";
      this._el.calStatus.textContent = `Calibrado (${methodLabel})`;
      this._el.calStatus.style.color = "#6ee7b7";
    } else {
      this._el.calStatus.textContent = "Sin calibrar";
      this._el.calStatus.style.color = "#98a4b8";
    }
  }

  async startAruco() {
    this.setManualMode(false);
    this.setEyedropperMode(false);
    this.arucoActive = true;
    this._el.arucoStage.classList.remove("hidden");
    this._el.arucoFill.style.width = "0%";
    for (const b of this._el.arucoBadges) b.classList.remove("locked");

    await fetch("/api/calibration/aruco/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ margin: 0.04 }),
    });
  }

  async stopAruco() {
    if (!this.arucoActive) return;
    this.arucoActive = false;
    this._el.arucoStage.classList.add("hidden");
    await fetch("/api/calibration/aruco/stop", { method: "POST" });
  }

  handleArucoPacket(aruco) {
    if (!aruco) return;
    if (!this.arucoActive) return;

    const detected = new Set(aruco.detected_ids || []);
    for (const badge of this._el.arucoBadges) {
      const id = Number(badge.dataset.id);
      badge.classList.toggle("locked", detected.has(id));
    }

    const pct = Math.round((aruco.progress || 0) * 100);
    this._el.arucoFill.style.width = `${pct}%`;

    if (aruco.completed) {
      this.arucoActive = false;
      this._el.arucoStage.classList.add("hidden");
      this.syncFromCalibration({
        calibrated: true,
        method: "aruco",
        corners_norm: aruco.corners_norm,
      });
      this.onCalibrationSaved(aruco.corners_norm);
      this.onToast("¡Calibración ArUco completada con éxito!");
    }
  }

  setManualMode(active) {
    this.manualActive = Boolean(active);
    if (this.manualActive) this.setEyedropperMode(false);
    this._el.btnManual.classList.toggle("active", this.manualActive);
    this._el.manualSvg.classList.toggle("hidden", !this.manualActive);
    this._el.manualHandles.classList.toggle("hidden", !this.manualActive);
    this._updateCameraHint();
    if (this.manualActive) this._renderManualQuad();
  }

  setEyedropperMode(active) {
    this.eyedropperActive = Boolean(active);
    if (this.eyedropperActive) this.setManualMode(false);
    this._el.btnEyedropper.classList.toggle("active", this.eyedropperActive);
    this._el.cameraStage.classList.toggle("eyedropper-active", this.eyedropperActive);
    this._updateCameraHint();
  }

  _updateCameraHint() {
    if (this.eyedropperActive) {
      this._el.camHint.textContent = "Haz clic sobre el marcador de color en el video";
      this._el.camHint.classList.remove("hidden");
    } else if (this.manualActive) {
      this._el.camHint.textContent = "Arrastra TL, TR, BR, BL a las esquinas proyectadas";
      this._el.camHint.classList.remove("hidden");
    } else {
      this._el.camHint.classList.add("hidden");
    }
  }

  _renderManualQuad() {
    const ptsStr = this.corners
      .map(([x, y]) => `${(x * 100).toFixed(2)},${(y * 100).toFixed(2)}`)
      .join(" ");
    this._el.manualPoly.setAttribute("points", ptsStr);

    this._el.handles.forEach((handle, i) => {
      const [x, y] = this.corners[i];
      handle.style.left = `${x * 100}%`;
      handle.style.top = `${y * 100}%`;
    });
  }

  async saveManualCorners() {
    const res = await fetch("/api/calibration/manual", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ corners_norm: this.corners }),
    });
    if (res.ok) {
      const data = await res.json();
      this.syncFromCalibration(data.calibration);
      this.onCalibrationSaved(data.calibration.corners_norm);
      this.onToast("Esquinas guardadas");
    }
  }

  async resetCalibration() {
    const res = await fetch("/api/calibration/reset", { method: "POST" });
    if (res.ok) {
      const data = await res.json();
      this.syncFromCalibration(data.calibration);
      this.onToast("Calibración reiniciada");
    }
  }
}
