import shutil
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _prepare_temp_repo(tmp_path: Path) -> Path:
    shutil.copy2(REPO_ROOT / "setup.sh", tmp_path / "setup.sh")
    shutil.copy2(REPO_ROOT / ".env.example", tmp_path / ".env.example")
    return tmp_path


def test_setup_help(tmp_path):
    work = _prepare_temp_repo(tmp_path)
    res = subprocess.run(
        ["bash", str(work / "setup.sh"), "--help"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "--backend" in res.stdout


def test_setup_llamacpp_no_start(tmp_path):
    work = _prepare_temp_repo(tmp_path)
    res = subprocess.run(
        ["bash", str(work / "setup.sh"), "--backend", "llama.cpp", "--model", "custom.gguf", "--no-start"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    env_text = (work / ".env").read_text()
    assert "LLM_BACKEND=llamacpp" in env_text
    assert "COMPOSE_PROFILES=llamacpp" in env_text
    assert "LLAMACPP_GGUF_FILE=custom.gguf" in env_text
    assert (work / "models").is_dir()


def test_setup_ollama_no_start(tmp_path):
    work = _prepare_temp_repo(tmp_path)
    res = subprocess.run(
        ["bash", str(work / "setup.sh"), "--backend", "ollama", "--model", "my-hermes", "--no-start"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    env_text = (work / ".env").read_text()
    assert "LLM_BACKEND=ollama" in env_text
    assert "COMPOSE_PROFILES=ollama" in env_text
    assert "OLLAMA_MODEL=my-hermes" in env_text


def test_setup_invalid_backend_fails(tmp_path):
    work = _prepare_temp_repo(tmp_path)
    res = subprocess.run(
        ["bash", str(work / "setup.sh"), "--backend", "unknown", "--no-start"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    assert "Unsupported backend" in res.stderr


def test_setup_gpu_flag_no_start(tmp_path):
    work = _prepare_temp_repo(tmp_path)
    res = subprocess.run(
        ["bash", str(work / "setup.sh"), "--backend", "ollama", "--gpu", "--no-start"],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert "LLM_BACKEND=ollama" in (work / ".env").read_text()
