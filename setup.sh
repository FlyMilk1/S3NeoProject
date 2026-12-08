#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

BACKEND="ollama"
MODEL=""
DOWNLOAD_MODEL=false
GPU=false
NO_START=false

DEFAULT_LLAMACPP_GGUF="Hermes-3-Llama-3.1-8B.Q4_K_M.gguf"
DEFAULT_LLAMACPP_URL="https://huggingface.co/NousResearch/Hermes-3-Llama-3.1-8B-GGUF/resolve/main/Hermes-3-Llama-3.1-8B.Q4_K_M.gguf"

usage() {
  cat <<EOF
Usage: ./setup.sh [OPTIONS]

Configure and launch the S3NeoProject AI stack with either Ollama or llama.cpp.

Options:
  -b, --backend <ollama|llamacpp>   LLM backend to use (default: ollama; also accepts llama.cpp)
  -m, --model <name_or_gguf>        Model name for Ollama or GGUF filename for llama.cpp
      --download-model              Download/pull the model during setup
      --gpu                         Enable NVIDIA GPU passthrough (docker-compose.gpu.yml)
      --no-start                    Generate .env and prepare directories without starting Docker
  -h, --help                        Show this help message

Examples:
  ./setup.sh --backend ollama --download-model
  ./setup.sh --backend ollama --download-model --gpu
  ./setup.sh --backend llamacpp --download-model --gpu
  ./setup.sh --backend llama.cpp --model my-model.gguf
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -b|--backend)
      if [[ $# -lt 2 ]]; then
        echo "Error: $1 requires a value." >&2
        exit 1
      fi
      BACKEND="$2"
      shift 2
      ;;
    -m|--model)
      if [[ $# -lt 2 ]]; then
        echo "Error: $1 requires a value." >&2
        exit 1
      fi
      MODEL="$2"
      shift 2
      ;;
    --download-model)
      DOWNLOAD_MODEL=true
      shift
      ;;
    --gpu)
      GPU=true
      shift
      ;;
    --no-start)
      NO_START=true
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: Unknown argument '$1'" >&2
      usage
      exit 1
      ;;
  esac
done

# Normalize backend name
BACKEND_LOWER="$(echo "$BACKEND" | tr '[:upper:]' '[:lower:]')"
case "$BACKEND_LOWER" in
  ollama)
    LLM_BACKEND="ollama"
    COMPOSE_PROFILES="ollama"
    ;;
  llamacpp|llama.cpp|llama-cpp)
    LLM_BACKEND="llamacpp"
    COMPOSE_PROFILES="llamacpp"
    ;;
  *)
    echo "Error: Unsupported backend '$BACKEND'. Choose 'ollama' or 'llamacpp'." >&2
    exit 1
    ;;
esac

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "[*] Created .env from .env.example"
fi

set_env_var() {
  local key="$1"
  local value="$2"
  if grep -qE "^${key}=" .env; then
    sed -i.bak "s|^${key}=.*|${key}=${value}|" .env && rm -f .env.bak
  else
    echo "${key}=${value}" >> .env
  fi
}

set_env_var "LLM_BACKEND" "$LLM_BACKEND"
set_env_var "COMPOSE_PROFILES" "$COMPOSE_PROFILES"

if [[ -n "$MODEL" ]]; then
  if [[ "$LLM_BACKEND" == "ollama" ]]; then
    set_env_var "OLLAMA_MODEL" "$MODEL"
  else
    set_env_var "LLAMACPP_GGUF_FILE" "$MODEL"
  fi
fi

echo "[*] Configured LLM_BACKEND=${LLM_BACKEND} (COMPOSE_PROFILES=${COMPOSE_PROFILES})"

if [[ "$LLM_BACKEND" == "llamacpp" ]]; then
  mkdir -p models
  GGUF_FILE="${MODEL:-$(grep -E '^LLAMACPP_GGUF_FILE=' .env | cut -d'=' -f2-)}"
  GGUF_FILE="${GGUF_FILE:-$DEFAULT_LLAMACPP_GGUF}"
  GGUF_PATH="models/${GGUF_FILE}"

  if [[ ! -f "$GGUF_PATH" ]]; then
    if [[ "$DOWNLOAD_MODEL" == true ]]; then
      if [[ "$GGUF_FILE" == "$DEFAULT_LLAMACPP_GGUF" ]]; then
        echo "[*] Downloading ${GGUF_FILE} into ./models/..."
        curl -fL "$DEFAULT_LLAMACPP_URL" -o "$GGUF_PATH"
      else
        echo "Error: Automatic download is only configured for default model '${DEFAULT_LLAMACPP_GGUF}'." >&2
        echo "Please place '${GGUF_FILE}' into ./models/ manually." >&2
        exit 1
      fi
    else
      echo "[!] Model file '${GGUF_PATH}' not found."
      echo "    Place your .gguf model at '${GGUF_PATH}' or re-run with --download-model."
    fi
  else
    echo "[*] Found llama.cpp model at ${GGUF_PATH}"
  fi
fi

if [[ "$NO_START" == true ]]; then
  echo "[+] Setup complete (--no-start specified)."
  exit 0
fi

COMPOSE_FILES=(-f docker-compose.yml)
if [[ "$GPU" == true ]]; then
  COMPOSE_FILES+=(-f docker-compose.gpu.yml)
  echo "[*] NVIDIA GPU passthrough enabled (docker-compose.gpu.yml)"
fi

echo "[*] Starting Docker Compose stack (profile: ${COMPOSE_PROFILES})..."
docker compose "${COMPOSE_FILES[@]}" --profile "$COMPOSE_PROFILES" up -d --build

if [[ "$LLM_BACKEND" == "ollama" && "$DOWNLOAD_MODEL" == true ]]; then
  echo "[*] Pulling hermes3:8b and creating s3neo-hermes in Ollama..."
  docker exec s3neo-ollama ollama pull hermes3:8b
  docker cp server/Modelfile.hermes s3neo-ollama:/tmp/Modelfile.hermes
  docker exec s3neo-ollama ollama create s3neo-hermes -f /tmp/Modelfile.hermes
fi

echo "[+] S3NeoProject is running with ${LLM_BACKEND}!"
