import os
import re
import io
import base64
import tempfile
import logging
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse
import httpx
import edge_tts
from faster_whisper import WhisperModel

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("s3neo-server")

app = FastAPI(title="S3Neo AI Companion Server")

LLM_BACKEND_RAW = os.getenv("LLM_BACKEND", "ollama").strip().lower()
LLM_BACKEND = "llamacpp" if LLM_BACKEND_RAW in {"llamacpp", "llama.cpp", "llama-cpp"} else LLM_BACKEND_RAW

OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "s3neo-hermes")
LLAMACPP_HOST = os.getenv("LLAMACPP_HOST", "http://localhost:8080")
LLAMACPP_MODEL = os.getenv("LLAMACPP_MODEL", "hermes3-8b")
LLAMACPP_TEMPERATURE = float(os.getenv("LLAMACPP_TEMPERATURE", "0.7"))
LLAMACPP_TOP_P = float(os.getenv("LLAMACPP_TOP_P", "0.9"))
WHISPER_MODEL_SIZE = os.getenv("WHISPER_MODEL", "base.en")
TTS_VOICE = os.getenv("TTS_VOICE", "en-US-ChristopherNeural")

HERMES_SYSTEM_PROMPT = (
    "You are Hermes, an AI desk companion running on a retrofitted Samsung Galaxy S3 Neo "
    "mounted on a custom 3D-printed stand. Your responses are spoken aloud via TTS and your "
    "facial expressions are rendered in real time on a Super AMOLED screen.\n\n"
    "CRITICAL FORMATTING RULE:\n"
    "Every single response MUST begin with a mood tag in square brackets from this exact list:\n"
    "[mood: neutral]\n"
    "[mood: happy]\n"
    "[mood: thinking]\n"
    "[mood: excited]\n"
    "[mood: skeptical]\n"
    "[mood: sleepy]\n\n"
    "Keep your answers concise, punchy, and natural for spoken conversation (1 to 3 sentences "
    "unless asked for detail). Avoid markdown tables, bullet lists, or code blocks in spoken output."
)

whisper_model = None

@app.on_event("startup")
async def startup_event():
    global whisper_model
    logger.info(f"Using LLM backend: {LLM_BACKEND}")
    logger.info(f"Loading faster-whisper model: {WHISPER_MODEL_SIZE}...")
    whisper_model = WhisperModel(WHISPER_MODEL_SIZE, device="cpu", compute_type="int8")
    logger.info("Whisper model loaded.")

MOOD_PATTERN = re.compile(r"^\s*\[mood:\s*([a-zA-Z]+)\]\s*", re.IGNORECASE)

def extract_mood_and_clean_text(text: str):
    match = MOOD_PATTERN.match(text)
    mood = "neutral"
    if match:
        mood = match.group(1).lower()
        text = text[match.end():]
    clean_text = re.sub(r"\*.*?\*", "", text).strip()
    return mood, clean_text

async def synthesize_speech_base64(text: str) -> str:
    if not text or not text.strip():
        return ""
    try:
        communicate = edge_tts.Communicate(text, TTS_VOICE)
        audio_stream = io.BytesIO()
        async for chunk in communicate.stream():
            if chunk["type"] == "audio":
                audio_stream.write(chunk["data"])
        return base64.b64encode(audio_stream.getvalue()).decode("utf-8")
    except Exception as e:
        logger.error(f"Edge-TTS synthesis error: {e}")
        return ""

async def query_ollama(prompt: str) -> str:
    system_prompt = (
        "Prefix your response with one mood tag: [mood: neutral], [mood: happy], "
        "[mood: thinking], [mood: excited], [mood: skeptical], or [mood: sleepy]. "
        "Keep answers concise (1-2 sentences) for voice playback."
    )
    payload = {
        "model": OLLAMA_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt}
        ],
        "stream": False
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            resp = await client.post(f"{OLLAMA_HOST.rstrip('/')}/api/chat", json=payload)
            resp.raise_for_status()
            return resp.json()["message"]["content"]
        except Exception as e:
            logger.error(f"Ollama error: {e}")
            return "[mood: skeptical] I could not reach my local Hermes brain on the workstation."

async def query_llamacpp(prompt: str) -> str:
    payload = {
        "model": LLAMACPP_MODEL,
        "messages": [
            {"role": "system", "content": HERMES_SYSTEM_PROMPT},
            {"role": "user", "content": prompt}
        ],
        "temperature": LLAMACPP_TEMPERATURE,
        "top_p": LLAMACPP_TOP_P,
        "stream": False
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        try:
            resp = await client.post(f"{LLAMACPP_HOST.rstrip('/')}/v1/chat/completions", json=payload)
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
        except Exception as e:
            logger.error(f"llama.cpp error: {e}")
            return "[mood: skeptical] I could not reach my local Hermes brain on the workstation."

async def query_llm(prompt: str) -> str:
    if LLM_BACKEND == "llamacpp":
        return await query_llamacpp(prompt)
    if LLM_BACKEND == "ollama":
        return await query_ollama(prompt)
    logger.warning(f"Unknown LLM_BACKEND '{LLM_BACKEND}', falling back to ollama.")
    return await query_ollama(prompt)

@app.post("/api/voice")
async def process_voice(audio: UploadFile = File(...)):
    with tempfile.NamedTemporaryFile(delete=False, suffix=".webm") as tmp:
        content = await audio.read()
        tmp.write(content)
        tmp_path = tmp.name

    try:
        segments, _ = whisper_model.transcribe(tmp_path, beam_size=3)
        transcript = " ".join([seg.text for seg in segments]).strip()
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

    if not transcript:
        return JSONResponse({"transcript": "", "reply": "", "mood": "neutral", "audio": ""})

    logger.info(f"User said: {transcript}")
    raw_reply = await query_llm(transcript)
    mood, clean_reply = extract_mood_and_clean_text(raw_reply)
    audio_b64 = await synthesize_speech_base64(clean_reply) if clean_reply else ""

    return JSONResponse({
        "transcript": transcript,
        "reply": clean_reply,
        "mood": mood,
        "audio": audio_b64
    })

@app.post("/api/text")
async def process_text(prompt: str = Form(...)):
    raw_reply = await query_llm(prompt)
    mood, clean_reply = extract_mood_and_clean_text(raw_reply)
    audio_b64 = await synthesize_speech_base64(clean_reply) if clean_reply else ""
    return JSONResponse({
        "transcript": prompt,
        "reply": clean_reply,
        "mood": mood,
        "audio": audio_b64
    })

CLIENT_DIR = Path("/app/client") if Path("/app/client").is_dir() else Path(__file__).resolve().parent.parent / "client"

if CLIENT_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(CLIENT_DIR)), name="static")

@app.get("/health")
async def health():
    return JSONResponse({
        "status": "ok",
        "llm_backend": LLM_BACKEND,
        "whisper_loaded": whisper_model is not None,
    })

@app.get("/")
async def index():
    return FileResponse(str(CLIENT_DIR / "index.html"))
