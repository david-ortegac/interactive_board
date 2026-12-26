# Tablero Interactivo con Videobeam y Webcam

Convierte cualquier pared o pantalla proyectada con un **videobeam** y una **webcam** (USB, integrada o celular por Wi-Fi) en un tablero interactivo multiplataforma (**Windows, Linux y macOS**).

## Características principales

- **Calibración óptica de perspectiva (Homografía 4 puntos):**
  - **Automática con ArUco:** proyecta 4 marcadores en las esquinas; la cámara los detecta y corrige automáticamente la inclinación (*keystone*) entre el videobeam y la cámara.
  - **Ajuste manual de respaldo:** arrastra las 4 esquinas (`TL`, `TR`, `BR`, `BL`) directamente sobre la vista en vivo de la cámara.
- **Dos modos de seguimiento (y modo Híbrido):**
  - **Mano / Dedo (MediaPipe Hands):** sin hardware adicional.
    - **Índice levantado:** mover puntero.
    - **Pinza (pulgar + índice):** dibujar / clic izquierdo y arrastrar.
    - **Dos dedos (índice + medio):** puntero láser temporal en pizarra / clic derecho en Mouse OS.
    - **Palma abierta (5 dedos):** borrador rápido.
  - **Objeto o marcador de color (OpenCV HSV):** súper fluido y preciso con una tapa brillante, marcador fluorescente o pelota de color. Incluye **Cuentagotas en vivo** (haz clic sobre el objeto en el video de la cámara para calibrar su color al instante).
- **Dos modos de operación:**
  - **Pizarra Digital:** lápiz suavizado (Filtro One Euro), resaltador, borrador que respeta fondos, líneas, flechas, rectángulos, elipses, puntero láser, múltiples páginas, fondos (blanco, oscuro, cuadrícula, rayado, puntos), importación de **imágenes y PDFs**, exportación a **PNG** y control táctil de la barra desde la pared.
  - **Control de Mouse del Sistema (OS):** controla cualquier aplicación (navegador, PowerPoint, GeoGebra, PDFs) eligiendo en qué **monitor** está el videobeam. Presiona `Esc` para detenerlo de inmediato.
- **Modo Simulador / Demo sin cámara:** prueba la calibración ArUco y el dibujo óptico antes de conectar tu videobeam físico.

---

## Instalación y ejecución rápida

Recomendamos **[uv](https://docs.astral.sh/uv/)** porque descarga automáticamente Python 3.12 e instala todas las dependencias de forma idéntica en Windows, Linux y macOS.

### Linux / macOS
```bash
uv sync
chmod +x run.sh
./run.sh
```

### Windows
```powershell
uv sync
run.bat
```

Luego abre en el navegador (y muévelo a la pantalla del videobeam en pantalla completa con `F` o `F11`):
- **http://127.0.0.1:8765**

> El modelo `models/hand_landmarker.task` de MediaPipe se descarga automáticamente si no existe.

---

## Guía física de instalación (Videobeam + Webcam)

1. **Posición de la cámara:** ubica la webcam en un trípode o sobre el videobeam apuntando a toda el área proyectada con un pequeño margen alrededor. Evita apuntarla directamente hacia el lente del proyector.
2. **Pantalla completa antes de calibrar:** mueve la ventana del navegador a la pantalla del videobeam y presiona **Pantalla completa (`F`)**.
3. **Calibrar (`C` o botón "Calibrar"):**
   - Aparecerán 4 marcadores ArUco en las esquinas sobre fondo blanco.
   - Apártate de la proyección 1–2 segundos: cuando la cámara detecte los 4 IDs (`0, 1, 2, 3`), la homografía se guardará automáticamente en `config/calibration.json`.
   - Si hay mucha luz ambiental o un ángulo extremo, usa el botón **"4 Esquinas"** en el Panel Óptico para ajustarlas a mano.
4. **Cámara desde celular (opcional):** instala *IP Webcam* (Android) o *DroidCam*, conéctalo al mismo Wi-Fi, selecciona **Celular / IP** en el Panel Óptico e ingresa la URL (ej. `http://192.168.1.50:8080/video`).
5. **Consejos para objeto de color:** usa un objeto mate de color muy contrastante con la proyección (por ejemplo, verde neón, fucsia o naranja brillante) y usa el botón **Cuentagotas** haciendo clic sobre él en la vista de cámara.

---

## Notas del modo Mouse del Sistema por SO

- **Windows:** funciona de forma nativa. Si usas el videobeam como pantalla extendida, selecciona su monitor en **Monitor del videobeam**.
- **macOS:** otorga permiso de **Accesibilidad** a tu terminal/Python en *Configuración del Sistema → Privacidad y seguridad → Accesibilidad*.
- **Linux:** en sesiones **X11** el control global funciona en todo el escritorio. En **Wayland**, `pynput` controla ventanas XWayland; para control global sobre cualquier app Wayland se recomienda iniciar sesión en X11.

---

## Pruebas automatizadas

```bash
uv run pytest
```
