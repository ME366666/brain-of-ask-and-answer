"""本地 NER / NLI 权重清单。"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "data/models"
SPECS = {
    "ner": ("Xenova/bert-base-chinese-ner", "be592940bc954f32492c831bdd1d086a04036597",
            "18e3a8ffe674a1fc8e7406e6ba1a0747e74e67a7", "cdb3043fc938fc918c06e66cf704c2ba58f88747",
            "7f8e1a4dac9c65d880b41c8ebedda02f074536f5ab249bdae66cfe41ae709dee"),
    "nli": ("onnx-community/multilingual-MiniLMv2-L6-mnli-xnli-ONNX", "ca5daf3d11b6c4b3143b1f4602a2edfb64c3ad7e",
            "c6b2a9ebeec877127ad50a3c88469599e6a887d0", "d0091a328b3441d754e481db5a390d7f3b8dabc6016869fd13ba350d23ddc4cd",
            "55614f3c7da74184742eaa0006b978744437aa91de9ba4913db42f94d7844a8f"),
}


def folder(kind):
    return ROOT / kind / SPECS[kind][1]
