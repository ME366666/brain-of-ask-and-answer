"""只下载公开 ONNX 权重、分词器和独立验证集。文件在 data 下，不纳入 Git。"""
import hashlib
from pathlib import Path
import requests

DATA = Path(__file__).resolve().parents[1] / "data"
REV = "22942cb7d7ba4cc81bb4673549ca4d4614469b5e"
MODEL = DATA / "models" / "Qwen2.5-0.5B-Instruct" / REV
VALIDATION = DATA / "cmrc2018-validation.parquet"
SOURCE = "https://huggingface.co/onnx-community/Qwen2.5-0.5B-Instruct/resolve/" + REV
DATASET = "https://huggingface.co/datasets/hfl/cmrc2018/resolve/137f2c45a24275fb68f6961c4d357f46288886aa"


def fetch(url, target, digest):
    def valid(path):
        if not path.is_file():
            return False
        h = hashlib.sha256() if len(digest) == 64 else hashlib.sha1(f"blob {path.stat().st_size}\0".encode())
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024**2), b""):
                h.update(block)
        return h.hexdigest() == digest

    if valid(target):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".part")
    with requests.get(url, timeout=(20, 100), stream=True) as res:
        res.raise_for_status()
        with partial.open("wb") as stream:
            for block in res.iter_content(1024**2):
                stream.write(block)
    if not valid(partial):
        raise ValueError(f"Checksum mismatch: {target.name}")
    partial.replace(target)
    print("Verified", target.name, flush=True)


def download_validation():
    fetch(DATASET + "/data/validation-00000-of-00001.parquet", VALIDATION,
          "c3d3116e5845b8d3c44a863c1e2f973817c9f10a52e503b079ac49d4366f78b2")


if __name__ == "__main__":
    import sys
    if "--model-only" not in sys.argv:
        download_validation()
    fetch(SOURCE + "/tokenizer.json", MODEL / "tokenizer.json",
          "d24314ef7f0afd1b678c2e24c767e19f24f86b0e")
    fetch(SOURCE + "/onnx/model_q4.onnx", MODEL / "model_q4.onnx",
          "09235a3b1c135cd04ef570e5053b5c079e028078a2cc5f76ba6a251e91bf3296")
