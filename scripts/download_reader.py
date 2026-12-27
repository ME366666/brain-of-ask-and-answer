"""下载冻结的多语种抽取式阅读理解模型并核对摘要。"""
from scripts.download_hyde import DATA, fetch

REV = "484112fae76dde6ad01b640192d559cbc2d488e1"
SOURCE = f"https://huggingface.co/onnx-community/xlm-roberta-base-squad2-distilled-ONNX/resolve/{REV}"
FILES = {"config.json": "db7b94636ed275fdc4bd4fae51eff3d77c68c923",
         "tokenizer.json": "3a56def25aa40facc030ea8b0b87f3688e4b3c39eb8b45d5702b3a1300fe2a20",
         "onnx/model_quantized.onnx": "7e9eb6a4b524a076b137eb976d0457378216e195b218a4d63fd6f4f694bc26cc"}

if __name__ == "__main__":
    for name, checksum in FILES.items():
        fetch(SOURCE+"/"+name, DATA/"models"/"reader"/REV/name.split("/")[-1], checksum)
