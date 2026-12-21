"""Install optional Whisper weights. This command never reads user recordings."""
import hashlib
import shutil
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from dotenv import load_dotenv
import os

ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "local_models" / "whisper-small"
PACK = ROOT / "LaborAI_Voice_RU.zip"
CHECKSUM = "ca732cb1379efc49417d028465f543d83a39de2c61f3027678de103dc404ce73"


def install():
    load_dotenv(ROOT / ".env")
    from faster_whisper import WhisperModel
    selected = os.getenv("LABOR_WHISPER_PATH")
    dest = Path(selected) if selected else MODEL
    if not (dest / "model.bin").exists():
        if selected:
            raise SystemExit("Check LABOR_WHISPER_PATH. The selected folder has no model.bin.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent) as tmp:
            folder = Path(tmp) / "whisper-small"
            folder.mkdir()
            if PACK.exists():
                with zipfile.ZipFile(PACK) as data:
                    for name in ("config.json", "model.bin", "preprocessor_config.json",
                                 "tokenizer.json", "vocabulary.json", "LICENSE"):
                        with data.open("whisper-small/"+name) as src, (folder/name).open("wb") as target:
                            shutil.copyfileobj(src, target)
                with (folder / "model.bin").open("rb") as src:
                    if hashlib.file_digest(src,"sha256").hexdigest() != CHECKSUM:
                        raise SystemExit("Unexpected speech model. Check the original voice pack.")
            else:
                print("Downloading Systran/faster-whisper-small from Hugging Face...")
                from huggingface_hub import snapshot_download
                snapshot_download("Systran/faster-whisper-small", local_dir=str(folder),
                                  allow_patterns=["config.json","model.bin","tokenizer.json",
                                                  "vocabulary.*","preprocessor_config.json"])
            WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True)
            if dest.exists():
                raise SystemExit("Check the existing local_models/whisper-small directory.")
            folder.rename(dest)
    else:
        WhisperModel(str(dest), device="cpu", compute_type="int8", local_files_only=True)
    print("Local Whisper is ready. Restart LaborAI.")


if __name__ == "__main__":
    install()
