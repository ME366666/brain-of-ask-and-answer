from backend.app.ai.model_files import SPECS, folder
from scripts.download_hyde import fetch

if __name__ == "__main__":
    for kind, (repo, rev, *checks) in SPECS.items():
        for name, digest in zip(("config.json", "tokenizer.json", "onnx/model_quantized.onnx"), checks, strict=True):
            fetch(f"https://huggingface.co/{repo}/resolve/{rev}/{name}", folder(kind) / name.split("/")[-1], digest)
