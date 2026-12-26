/**
 * Multi-page High-DPI Whiteboard Engine
 * Stores all strokes in normalized [0..1] coordinates so resizing or toggling
 * fullscreen on a projector preserves every stroke with crisp vector quality.
 */

const BG_STYLES = [
  { id: "light", label: "Blanco" },
  { id: "grid", label: "Cuadrícula" },
  { id: "lined", label: "Rayado" },
  { id: "dots", label: "Puntos" },
  { id: "dark", label: "Pizarra oscura" },
];

export class Whiteboard {
  constructor({ bgCanvas, drawCanvas, overlayCanvas, onPageChange, onToast }) {
    this.bgCanvas = bgCanvas;
    this.drawCanvas = drawCanvas;
    this.overlayCanvas = overlayCanvas;
    this.bgCtx = bgCanvas.getContext("2d");
    this.drawCtx = drawCanvas.getContext("2d");
    this.overlayCtx = overlayCanvas.getContext("2d");

    this.onPageChange = onPageChange || (() => {});
    this.onToast = onToast || (() => {});

    this.width = window.innerWidth;
    this.height = window.innerHeight;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);

    this.tool = "pen";
    this.color = "#111827";
    this.strokeSize = 5;
    this.opticalInputEnabled = true;

    this.pages = [this._createEmptyPage("light")];
    this.pageIndex = 0;

    // Active stroke state (local mouse/touch or optical tracker)
    this._localDrawing = false;
    this._localStroke = null;

    this._opticalDrawing = false;
    this._opticalStroke = null;
    this._opticalPointer = {
      visible: false,
      x: 0.5,
      y: 0.5,
      active: false,
      gesture: "none",
      source: "none",
    };
    this._lastOpticalUiClick = 0;

    // Fading laser trail points: [{x, y, t}]
    this._laserPoints = [];

    this._bindEvents();
    this.resize();
    this._startOverlayLoop();
  }

  _createEmptyPage(bgStyle = "light", bgImage = null) {
    return {
      bgStyle,
      bgImage, // HTMLImageElement | HTMLCanvasElement | null
      strokes: [],
      redoStack: [],
    };
  }

  get currentPage() {
    return this.pages[this.pageIndex];
  }

  _bindEvents() {
    window.addEventListener("resize", () => this.resize());

    this.drawCanvas.addEventListener("pointerdown", (e) => {
      if (e.button !== 0) return;
      this.drawCanvas.setPointerCapture(e.pointerId);
      const pt = this._eventToNorm(e);
      this._localDrawing = true;
      this._localStroke = this._beginStroke(pt, this.tool, this.color, this.strokeSize);
    });

    this.drawCanvas.addEventListener("pointermove", (e) => {
      if (!this._localDrawing) return;
      const pt = this._eventToNorm(e);
      this._extendStroke(this._localStroke, pt);
    });

    const endLocal = () => {
      if (!this._localDrawing) return;
      this._localDrawing = false;
      this._commitStroke(this._localStroke);
      this._localStroke = null;
    };

    this.drawCanvas.addEventListener("pointerup", endLocal);
    this.drawCanvas.addEventListener("pointercancel", endLocal);
  }

  _eventToNorm(e) {
    const rect = this.drawCanvas.getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (e.clientX - rect.left) / Math.max(1, rect.width))),
      y: Math.max(0, Math.min(1, (e.clientY - rect.top) / Math.max(1, rect.height))),
    };
  }

  resize() {
    this.width = window.innerWidth;
    this.height = window.innerHeight;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);

    for (const canvas of [this.bgCanvas, this.drawCanvas, this.overlayCanvas]) {
      canvas.width = Math.round(this.width * this.dpr);
      canvas.height = Math.round(this.height * this.dpr);
      canvas.style.width = `${this.width}px`;
      canvas.style.height = `${this.height}px`;
    }

    this.bgCtx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this.drawCtx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    this.overlayCtx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);

    this.renderBackground();
    this.renderStrokes();
  }

  setTool(tool) {
    this.tool = tool;
  }

  setColor(color) {
    this.color = color;
  }

  setStrokeSize(size) {
    this.strokeSize = Number(size);
  }

  setOpticalInputEnabled(enabled) {
    this.opticalInputEnabled = Boolean(enabled);
    if (!this.opticalInputEnabled && this._opticalDrawing) {
      this._opticalDrawing = false;
      this._commitStroke(this._opticalStroke);
      this._opticalStroke = null;
    }
  }

  // --- Multi-page operations ---
  addPage(bgStyle = null, bgImage = null) {
    const style = bgStyle || this.currentPage.bgStyle;
    this.pages.splice(this.pageIndex + 1, 0, this._createEmptyPage(style, bgImage));
    this.pageIndex += 1;
    this._syncPageView();
  }

  prevPage() {
    if (this.pageIndex > 0) {
      this.pageIndex -= 1;
      this._syncPageView();
    }
  }

  nextPage() {
    if (this.pageIndex < this.pages.length - 1) {
      this.pageIndex += 1;
      this._syncPageView();
    }
  }

  deleteCurrentPage() {
    if (this.pages.length <= 1) {
      this.clearPage();
      return;
    }
    this.pages.splice(this.pageIndex, 1);
    this.pageIndex = Math.max(0, Math.min(this.pageIndex, this.pages.length - 1));
    this._syncPageView();
  }

  _syncPageView() {
    this.renderBackground();
    this.renderStrokes();
    this.onPageChange(this.pageIndex + 1, this.pages.length);
  }

  // --- History & Background ---
  undo() {
    const page = this.currentPage;
    if (page.strokes.length === 0) return;
    page.redoStack.push(page.strokes.pop());
    this.renderStrokes();
  }

  redo() {
    const page = this.currentPage;
    if (page.redoStack.length === 0) return;
    page.strokes.push(page.redoStack.pop());
    this.renderStrokes();
  }

  clearPage() {
    const page = this.currentPage;
    if (page.strokes.length === 0 && !page.bgImage) return;
    page.strokes = [];
    page.redoStack = [];
    this.renderStrokes();
    this.onToast("Página limpiada");
  }

  cycleBackground() {
    const page = this.currentPage;
    const idx = BG_STYLES.findIndex((s) => s.id === page.bgStyle);
    const next = BG_STYLES[(idx + 1) % BG_STYLES.length];
    page.bgStyle = next.id;
    this.renderBackground();
    this.onToast(`Fondo: ${next.label}`);
    return next.id;
  }

  async importFile(file) {
    if (!file) return;
    if (file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf")) {
      await this._importPdf(file);
      return;
    }
    if (file.type.startsWith("image/")) {
      await this._importImage(file);
      return;
    }
    this.onToast("Formato no soportado. Usa PNG, JPG, WebP o PDF.");
  }

  async _importImage(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = await new Promise((resolve, reject) => {
        const el = new Image();
        el.onload = () => resolve(el);
        el.onerror = reject;
        el.src = url;
      });
      this.currentPage.bgImage = img;
      this.renderBackground();
      this.onToast(`Imagen cargada: ${file.name}`);
    } catch {
      this.onToast("No se pudo cargar la imagen");
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  async _importPdf(file) {
    this.onToast("Cargando páginas del PDF…");
    try {
      const pdfjsLib = await import("https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.min.mjs");
      pdfjsLib.GlobalWorkerOptions.workerSrc =
        "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.8.69/build/pdf.worker.min.mjs";

      const buffer = await file.arrayBuffer();
      const pdf = await pdfjsLib.getDocument({ data: buffer }).promise;
      const total = Math.min(pdf.numPages, 25);

      for (let i = 1; i <= total; i += 1) {
        const pdfPage = await pdf.getPage(i);
        const viewport = pdfPage.getViewport({ scale: 1.6 });
        const offscreen = document.createElement("canvas");
        offscreen.width = viewport.width;
        offscreen.height = viewport.height;
        await pdfPage.render({
          canvasContext: offscreen.getContext("2d"),
          viewport,
        }).promise;

        if (i === 1 && this.currentPage.strokes.length === 0 && !this.currentPage.bgImage) {
          this.currentPage.bgImage = offscreen;
        } else {
          this.addPage("light", offscreen);
        }
      }
      this.pageIndex = Math.max(0, this.pages.length - total);
      this._syncPageView();
      this.onToast(`PDF importado (${total} ${total === 1 ? "página" : "páginas"})`);
    } catch (err) {
      console.error(err);
      this.onToast("No se pudo cargar PDF (verifica conexión para PDF.js)");
    }
  }

  exportPng() {
    const out = document.createElement("canvas");
    out.width = this.bgCanvas.width;
    out.height = this.bgCanvas.height;
    const ctx = out.getContext("2d");
    ctx.drawImage(this.bgCanvas, 0, 0);
    ctx.drawImage(this.drawCanvas, 0, 0);

    const link = document.createElement("a");
    link.download = `tablero-pagina-${this.pageIndex + 1}.png`;
    link.href = out.toDataURL("image/png");
    link.click();
    this.onToast("Página guardada como PNG");
  }

  // --- Optical Pointer Handling (from Python CV Engine via WebSocket) ---
  handleOpticalPacket(pkt, appMode) {
    if (!pkt.detected || !pkt.inside) {
      this._opticalPointer.visible = false;
      if (this._opticalDrawing) {
        this._opticalDrawing = false;
        this._commitStroke(this._opticalStroke);
        this._opticalStroke = null;
      }
      return;
    }

    this._opticalPointer = {
      visible: true,
      x: pkt.x,
      y: pkt.y,
      active: Boolean(pkt.active),
      gesture: pkt.gesture,
      source: pkt.source,
    };

    if (appMode !== "whiteboard" || !this.opticalInputEnabled) {
      if (this._opticalDrawing) {
        this._opticalDrawing = false;
        this._commitStroke(this._opticalStroke);
        this._opticalStroke = null;
      }
      return;
    }

    const pt = { x: pkt.x, y: pkt.y };

    // Secondary gesture (2 fingers) acts as live laser pointer in whiteboard mode
    if (pkt.gesture === "secondary") {
      if (this._opticalDrawing) {
        this._opticalDrawing = false;
        this._commitStroke(this._opticalStroke);
        this._opticalStroke = null;
      }
      this._addLaserPoint(pt);
      return;
    }

    // Check if user is tapping a floating toolbar/slide UI button right on the projected wall
    const screenX = pt.x * this.width;
    const screenY = pt.y * this.height;
    const hitEl = document.elementFromPoint(screenX, screenY);
    const uiButton = hitEl ? hitEl.closest(".toolbar-dock button, .slide-dock button, .top-hud button") : null;

    if (uiButton && pkt.active) {
      if (this._opticalDrawing) {
        this._opticalDrawing = false;
        this._commitStroke(this._opticalStroke);
        this._opticalStroke = null;
      }
      const now = performance.now();
      if (now - this._lastOpticalUiClick > 480) {
        this._lastOpticalUiClick = now;
        uiButton.click();
      }
      return;
    }

    // Open palm gesture forces eraser temporarily
    const effectiveTool = pkt.gesture === "erase" ? "eraser" : this.tool;
    const effectiveSize = pkt.gesture === "erase" ? Math.max(24, this.strokeSize * 3.2) : this.strokeSize;

    if (pkt.active) {
      if (!this._opticalDrawing) {
        this._opticalDrawing = true;
        this._opticalStroke = this._beginStroke(pt, effectiveTool, this.color, effectiveSize);
      } else {
        this._extendStroke(this._opticalStroke, pt);
      }
    } else if (this._opticalDrawing) {
      this._opticalDrawing = false;
      this._commitStroke(this._opticalStroke);
      this._opticalStroke = null;
    }
  }

  // --- Stroke Lifecycle ---
  _beginStroke(pt, tool, color, size) {
    if (tool === "laser") {
      this._addLaserPoint(pt);
      return { tool: "laser", points: [pt] };
    }
    const stroke = {
      tool,
      color,
      size,
      points: [pt],
    };
    this.renderStrokes();
    return stroke;
  }

  _extendStroke(stroke, pt) {
    if (!stroke) return;
    if (stroke.tool === "laser") {
      this._addLaserPoint(pt);
      return;
    }

    const last = stroke.points[stroke.points.length - 1];
    const distPx = Math.hypot((pt.x - last.x) * this.width, (pt.y - last.y) * this.height);
    if (distPx < 1.5) return;

    if (["line", "arrow", "rect", "ellipse"].includes(stroke.tool)) {
      if (stroke.points.length === 1) {
        stroke.points.push(pt);
      } else {
        stroke.points[1] = pt;
      }
    } else {
      stroke.points.push(pt);
    }
    this.renderStrokes();
  }

  _commitStroke(stroke) {
    if (!stroke || stroke.tool === "laser") return;
    this.currentPage.strokes.push(stroke);
    this.currentPage.redoStack = [];
    this.renderStrokes();
  }

  _addLaserPoint(pt) {
    this._laserPoints.push({ x: pt.x, y: pt.y, t: performance.now() });
    if (this._laserPoints.length > 90) {
      this._laserPoints.shift();
    }
  }

  // --- Rendering ---
  renderBackground() {
    const ctx = this.bgCtx;
    const w = this.width;
    const h = this.height;
    const page = this.currentPage;

    ctx.clearRect(0, 0, w, h);

    const isDark = page.bgStyle === "dark";
    ctx.fillStyle = isDark ? "#131720" : "#F8F9FA";
    ctx.fillRect(0, 0, w, h);

    if (page.bgStyle === "grid") {
      ctx.strokeStyle = "rgba(15, 23, 42, 0.08)";
      ctx.lineWidth = 1;
      const step = 36;
      ctx.beginPath();
      for (let x = step; x < w; x += step) {
        ctx.moveTo(x, 0);
        ctx.lineTo(x, h);
      }
      for (let y = step; y < h; y += step) {
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
      }
      ctx.stroke();
    } else if (page.bgStyle === "lined") {
      ctx.strokeStyle = "rgba(37, 99, 235, 0.14)";
      ctx.lineWidth = 1;
      const step = 42;
      ctx.beginPath();
      for (let y = step * 1.5; y < h; y += step) {
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
      }
      ctx.stroke();
    } else if (page.bgStyle === "dots") {
      ctx.fillStyle = "rgba(15, 23, 42, 0.18)";
      const step = 32;
      for (let x = step; x < w; x += step) {
        for (let y = step; y < h; y += step) {
          ctx.beginPath();
          ctx.arc(x, y, 1.3, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    // Draw imported image / PDF slide centered with aspect-ratio fit
    if (page.bgImage) {
      const iw = page.bgImage.width;
      const ih = page.bgImage.height;
      const scale = Math.min((w * 0.94) / iw, (h * 0.9) / ih);
      const dw = iw * scale;
      const dh = ih * scale;
      const dx = (w - dw) * 0.5;
      const dy = (h - dh) * 0.5;
      ctx.drawImage(page.bgImage, dx, dy, dw, dh);
    }
  }

  renderStrokes() {
    const ctx = this.drawCtx;
    ctx.clearRect(0, 0, this.width, this.height);

    for (const s of this.currentPage.strokes) {
      this._drawSingleStroke(ctx, s);
    }
    if (this._localStroke && this._localStroke.tool !== "laser") {
      this._drawSingleStroke(ctx, this._localStroke);
    }
    if (this._opticalStroke && this._opticalStroke.tool !== "laser") {
      this._drawSingleStroke(ctx, this._opticalStroke);
    }
  }

  _drawSingleStroke(ctx, stroke) {
    const pts = stroke.points;
    if (!pts || pts.length === 0) return;

    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    if (stroke.tool === "eraser") {
      ctx.globalCompositeOperation = "destination-out";
      ctx.strokeStyle = "rgba(0,0,0,1)";
      ctx.lineWidth = Math.max(16, stroke.size * 3.2);
    } else if (stroke.tool === "highlighter") {
      ctx.globalAlpha = 0.34;
      ctx.strokeStyle = stroke.color;
      ctx.lineWidth = Math.max(14, stroke.size * 3.0);
    } else {
      ctx.strokeStyle = stroke.color;
      ctx.lineWidth = stroke.size;
    }

    const toPx = (p) => ({ x: p.x * this.width, y: p.y * this.height });

    if (["pen", "highlighter", "eraser"].includes(stroke.tool)) {
      const p0 = toPx(pts[0]);
      ctx.beginPath();
      if (pts.length === 1) {
        ctx.fillStyle = stroke.tool === "eraser" ? "rgba(0,0,0,1)" : stroke.color;
        ctx.arc(p0.x, p0.y, ctx.lineWidth * 0.5, 0, Math.PI * 2);
        ctx.fill();
      } else {
        ctx.moveTo(p0.x, p0.y);
        for (let i = 1; i < pts.length - 1; i += 1) {
          const curr = toPx(pts[i]);
          const next = toPx(pts[i + 1]);
          const midX = (curr.x + next.x) * 0.5;
          const midY = (curr.y + next.y) * 0.5;
          ctx.quadraticCurveTo(curr.x, curr.y, midX, midY);
        }
        const last = toPx(pts[pts.length - 1]);
        ctx.lineTo(last.x, last.y);
        ctx.stroke();
      }
    } else if (pts.length >= 2) {
      const a = toPx(pts[0]);
      const b = toPx(pts[pts.length - 1]);
      ctx.beginPath();
      if (stroke.tool === "line") {
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
      } else if (stroke.tool === "arrow") {
        ctx.moveTo(a.x, a.y);
        ctx.lineTo(b.x, b.y);
        ctx.stroke();
        const angle = Math.atan2(b.y - a.y, b.x - a.x);
        const head = Math.max(12, stroke.size * 3.2);
        ctx.beginPath();
        ctx.moveTo(b.x, b.y);
        ctx.lineTo(b.x - head * Math.cos(angle - Math.PI / 6), b.y - head * Math.sin(angle - Math.PI / 6));
        ctx.moveTo(b.x, b.y);
        ctx.lineTo(b.x - head * Math.cos(angle + Math.PI / 6), b.y - head * Math.sin(angle + Math.PI / 6));
        ctx.stroke();
      } else if (stroke.tool === "rect") {
        ctx.strokeRect(a.x, a.y, b.x - a.x, b.y - a.y);
      } else if (stroke.tool === "ellipse") {
        const cx = (a.x + b.x) * 0.5;
        const cy = (a.y + b.y) * 0.5;
        const rx = Math.abs(b.x - a.x) * 0.5;
        const ry = Math.abs(b.y - a.y) * 0.5;
        ctx.ellipse(cx, cy, Math.max(1, rx), Math.max(1, ry), 0, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  _startOverlayLoop() {
    const drawFrame = () => {
      const ctx = this.overlayCtx;
      ctx.clearRect(0, 0, this.width, this.height);

      // 1. Render fading laser pointer trail
      const now = performance.now();
      const maxAge = 850;
      this._laserPoints = this._laserPoints.filter((p) => now - p.t < maxAge);
      if (this._laserPoints.length > 1) {
        ctx.save();
        ctx.lineCap = "round";
        for (let i = 1; i < this._laserPoints.length; i += 1) {
          const p1 = this._laserPoints[i - 1];
          const p2 = this._laserPoints[i];
          const alpha = Math.max(0, 1 - (now - p2.t) / maxAge);
          ctx.strokeStyle = `rgba(244, 63, 94, ${alpha.toFixed(3)})`;
          ctx.lineWidth = 3 + alpha * 5;
          ctx.beginPath();
          ctx.moveTo(p1.x * this.width, p1.y * this.height);
          ctx.lineTo(p2.x * this.width, p2.y * this.height);
          ctx.stroke();
        }
        const tip = this._laserPoints[this._laserPoints.length - 1];
        ctx.fillStyle = "#fff";
        ctx.shadowColor = "#f43f5e";
        ctx.shadowBlur = 14;
        ctx.beginPath();
        ctx.arc(tip.x * this.width, tip.y * this.height, 5, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }

      // 2. Render live optical pointer reticle
      if (this._opticalPointer.visible) {
        const px = this._opticalPointer.x * this.width;
        const py = this._opticalPointer.y * this.height;
        const { active, gesture } = this._opticalPointer;

        ctx.save();
        if (gesture === "erase") {
          const r = Math.max(18, this.strokeSize * 1.8);
          ctx.strokeStyle = "#f43f5e";
          ctx.lineWidth = 2.5;
          ctx.setLineDash([6, 4]);
          ctx.beginPath();
          ctx.arc(px, py, r, 0, Math.PI * 2);
          ctx.stroke();
        } else if (gesture === "secondary") {
          ctx.fillStyle = "rgba(244, 63, 94, 0.9)";
          ctx.shadowColor = "#f43f5e";
          ctx.shadowBlur = 16;
          ctx.beginPath();
          ctx.arc(px, py, 7, 0, Math.PI * 2);
          ctx.fill();
        } else if (active) {
          ctx.fillStyle = this.color;
          ctx.strokeStyle = "#ffffff";
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.arc(px, py, Math.max(6, this.strokeSize * 0.75), 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else {
          // Hover crosshair ring
          ctx.strokeStyle = "#2563eb";
          ctx.lineWidth = 2.2;
          ctx.beginPath();
          ctx.arc(px, py, 13, 0, Math.PI * 2);
          ctx.stroke();

          ctx.fillStyle = "#10b981";
          ctx.beginPath();
          ctx.arc(px, py, 3, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.restore();
      }

      requestAnimationFrame(drawFrame);
    };
    requestAnimationFrame(drawFrame);
  }
}
