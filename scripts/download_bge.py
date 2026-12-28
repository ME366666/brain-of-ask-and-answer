"""显式下载固定版本 ONNX 数据，校验仓库文件摘要后原子安装。"""
import hashlib
import os
from pathlib import Path

import requests

if __name__ == "__main__":
    os.environ["GENERATION_MODE"] = "extract"

from backend.app.ai.neural import MODELS

ROOT = Path(__file__).resolve().parents[1] / "data" / "models"


def install(name, revision):
    repo = f"Xenova/{name}"
    url = f"https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true"
    res = requests.get(url, timeout=30)
    res.raise_for_status()
    files = {f["rfilename"]: f for f in res.json()["siblings"]}
    folder = ROOT / name / revision
    folder.mkdir(parents=True, exist_ok=True)
    for filename in ("tokenizer.json", "onnx/model_quantized.onnx"):
        info = files[filename]
        target = folder / Path(filename).name
        expected = info["lfs"]["sha256"] if "lfs" in info else info["blobId"]
        def valid(path):
            if not path.exists() or path.stat().st_size != info["size"]:
                return False
            h = hashlib.sha256() if "lfs" in info else hashlib.sha1(f"blob {info['size']}\0".encode())
            with path.open("rb") as f:
                for block in iter(lambda: f.read(1024**2), b""):
                    h.update(block)
            return h.hexdigest() == expected
        if not valid(target):
            print("Downloading", name, filename, info["size"], flush=True)
            part = target.with_suffix(".part")
            with requests.get(f"https://huggingface.co/{repo}/resolve/{revision}/{filename}",
                              stream=True, timeout=90) as response:
                response.raise_for_status()
                with part.open("wb") as out:
                    for block in response.iter_content(1024**2):
                        out.write(block)
            if not valid(part):
                raise ValueError("Invalid model checksum")
            part.replace(target)
        print(name, filename, expected, flush=True)


if __name__ == "__main__":
    for name, revision in MODELS.items():
        install(name, revision)
