# S3NeoProject — Containerized Voice AI Companion & Desk Satellite

Turn a legacy **Samsung Galaxy S3 Neo (`GT-I9301I` / `s3ve3g`)** into a dedicated, hands-free AI desk companion powered by **FastAPI**, **Docker Compose**, local open-source LLMs (**Hermes 3 8B** via **Ollama** or **llama.cpp**), **Faster-Whisper** speech-to-text, **Edge-TTS**, and a custom 3D-printed OpenSCAD acoustic dock.

---

## Overview

Because the Samsung Galaxy S3 Neo runs a 32-bit ARM Cortex-A7 processor (`Snapdragon 400 MSM8226`) with 1.5 GB of RAM, running modern 64-bit LLMs on-device isn't practical. **S3NeoProject** repurposes the phone's best hardware—its **4.8" Super AMOLED display (`1280x720`)**, microphone, and speaker—into a dedicated physical AI kiosk client, offloading speech recognition, local LLM inference, and speech synthesis to a containerized host server.

### Key Features

- **Real-Time Voice & Text Pipeline (`server/main.py`):** Asynchronous **FastAPI** backend combining `int8` CPU-quantized **Faster-Whisper** transcription (`/api/voice`), local **Ollama (`hermes3:8b`)** or **llama.cpp (`llama-server`)** chat inference, and streaming **Edge-TTS** base64 audio synthesis.
- **Structured Mood & Sentiment Parsing (`server/Modelfile.hermes`, `server/main.py`):** Custom system prompt and server-side regex parser extract deterministic `[mood: neutral|happy|thinking|excited|skeptical|sleepy]` tags while stripping non-spoken formatting before TTS synthesis.
- **60 FPS Super AMOLED Face Client (`client/index.html`, `plugins/s3neo-amoled-eyes.js`):** Pure `#000000` black canvas shuts off unused Super AMOLED pixels completely while animating expressive eyes synced to mood tags and `Web Audio API` playback, plus an **OpenVoiceUI** plugin.
- **Zero-Latency USB Provisioning & 24/7 Battery Protection (`android/`):**
  - `provision_s3neo.sh` configures `adb reverse tcp:8000 tcp:8000` (and `:5001`), routing traffic over USB `localhost` to bypass modern WebView microphone blocks on insecure LAN HTTP origins.
  - `battery_limiter.sh` runs on rooted LineageOS kernels to cycle charging between **65% and 75%**, preventing battery swelling during continuous desk operation.
- **Parametric 3D-Printed Acoustic Dock (`hardware/s3neo_stand.scad`):** Custom OpenSCAD stand (`136.6 x 70.6 x 8.6 mm` tolerances) featuring an internal acoustic horn that redirects rear-speaker audio forward and a 90-degree Micro-USB cable channel.

---

## System Architecture

```text
+-----------------------------------+        USB ADB Reverse (:8000 / :5001)     +-----------------------------------------+
|     Samsung Galaxy S3 Neo         | <========================================> |          Host PC / Home Server          |
|  (Physical Desk Satellite Node)   |                                            |        (Docker Compose AI Stack)        |
+-----------------------------------+                                            +-----------------------------------------+
| - LineageOS Fullscreen Kiosk      |  1. POST /api/voice (.webm mic audio) ---> | - FastAPI Server (server/main.py :8000) |
| - Super AMOLED Animated Face UI   |  <--- 2. JSON {transcript, reply, mood,    | - STT: Faster-Whisper (int8 CPU)        |
| - 3D-Printed OpenSCAD Dock        |          base64 Edge-TTS audio}            | - LLM: Ollama (:11434) or llama.cpp (:8080) |
| - Root 65-75% Battery Limiter     |                                            | - Optional: OpenVoiceUI (:5001)         |
+-----------------------------------+                                            +-----------------------------------------+
```

---

## Repository Structure

```text
S3NeoProject/
├── README.md                        # Architecture & setup guide
├── .env.example                     # Environment configuration template
├── setup.sh                         # Linux/macOS/WSL2 setup script (--backend ollama|llamacpp --gpu)
├── setup.ps1                        # Windows PowerShell setup script (-Backend ollama|llamacpp -Gpu)
├── docker-compose.yml               # Multi-container stack (FastAPI + Ollama/llama.cpp + OpenVoiceUI)
├── docker-compose.gpu.yml           # Optional NVIDIA GPU passthrough override for Ollama & llama.cpp
├── server/
│   ├── Dockerfile                   # Python 3.11 + FFmpeg container image
│   ├── Modelfile.hermes             # Custom Ollama Modelfile for Hermes 3 8B mood tagging
│   ├── main.py                      # FastAPI STT -> Ollama/llama.cpp -> Mood Parser -> TTS pipeline
│   └── requirements.txt             # Python dependencies (FastAPI, faster-whisper, httpx, edge-tts)
├── client/
│   └── index.html                   # Pure-black Super AMOLED Face UI & Web Audio voice client
├── plugins/
│   └── s3neo-amoled-eyes.js         # Custom Super AMOLED eyes plugin for OpenVoiceUI
├── android/
│   ├── provision_s3neo.sh           # Linux/macOS/WSL2 ADB reverse port-forwarding & wake-lock script
│   ├── provision_s3neo.ps1          # Windows PowerShell ADB reverse port-forwarding & wake-lock script
│   └── battery_limiter.sh           # Root LineageOS daemon capping battery between 65% and 75%
└── hardware/
    └── s3neo_stand.scad             # Parametric OpenSCAD 3D model for the acoustic dock
```

---

## Quick Start

### 1. Launch the Containerized Stack

#### Windows (PowerShell — no WSL required)
Requires [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/) (with the WSL2 backend enabled). Add `-Gpu` to load Hermes onto an NVIDIA GPU:

- **With Ollama:**
  ```powershell
  .\setup.ps1 -Backend ollama -DownloadModel
  # With NVIDIA GPU VRAM offloading:
  .\setup.ps1 -Backend ollama -DownloadModel -Gpu
  ```

- **With llama.cpp:**
  ```powershell
  .\setup.ps1 -Backend llamacpp -DownloadModel
  # With NVIDIA GPU VRAM offloading (CUDA):
  .\setup.ps1 -Backend llamacpp -DownloadModel -Gpu
  ```
  *(Or place your own `.gguf` file in `.\models\` and pass `-Model <filename.gguf>`.)*

> **AMD / Intel GPU on Windows:** Run Ollama or `llama-server` natively on Windows and point `OLLAMA_HOST=http://host.docker.internal:11434` (or `LLAMACPP_HOST=http://host.docker.internal:8080`) in `.env`.

#### Linux / macOS / WSL2 (Bash)
Add `--gpu` to load Hermes onto an NVIDIA GPU:

- **With Ollama:**
  ```bash
  chmod +x setup.sh
  ./setup.sh --backend ollama --download-model
  # With NVIDIA GPU VRAM offloading:
  ./setup.sh --backend ollama --download-model --gpu
  ```

- **With llama.cpp:**
  ```bash
  chmod +x setup.sh
  ./setup.sh --backend llamacpp --download-model
  # With NVIDIA GPU VRAM offloading (CUDA):
  ./setup.sh --backend llamacpp --download-model --gpu
  ```
  *(Or place your own `.gguf` file in `./models/` and pass `--model <filename.gguf>`.)*

You can also configure `.env` manually from `.env.example` (setting `LLM_BACKEND=llamacpp` and `COMPOSE_PROFILES=llamacpp`) and run `docker compose up -d --build` (or include `-f docker-compose.gpu.yml` for NVIDIA GPU support).

### 2. Provision the Samsung Galaxy S3 Neo (USB ADB)

Connect the device via USB with **USB Debugging** enabled, then run:

- **Windows (PowerShell):**
  *(Install Android Platform Tools once via `winget install Google.PlatformTools` if `adb` isn't installed.)*
  ```powershell
  .\android\provision_s3neo.ps1
  ```

- **Linux / macOS:**
  ```bash
  chmod +x android/provision_s3neo.sh
  ./android/provision_s3neo.sh
  ```

For 24/7 operation on rooted LineageOS devices, deploy `android/battery_limiter.sh` as a background init script to maintain charge between 65% and 75%.

### 3. 3D Printing the Acoustic Stand

Open `hardware/s3neo_stand.scad` in [OpenSCAD](https://openscad.org/), render (**F6**), and export as `.stl` (recommended: PLA/PETG, `0.2 mm` layer height, 15% gyroid infill, buildplate-only tree supports for the USB channel).

---

## License

MIT License
