"""本地 BERT 实体序列标注和 MiniLM XNLI 三分类，不下载模型或记录问句。"""
from dataclasses import dataclass
from functools import lru_cache
import json
from threading import Lock

import numpy as np

from .model_files import folder


@dataclass(frozen=True)
class Span:
    text: str
    label: str
    confidence: float


@dataclass(frozen=True)
class Inference:
    entailment: float
    neutral: float
    contradiction: float


_lock = Lock()


@lru_cache(maxsize=2)
def load(kind):
    import onnxruntime as ort
    from tokenizers import Tokenizer

    path = folder(kind)
    labels = json.loads((path / "config.json").read_text(encoding="utf8"))["id2label"]
    labels = [labels[str(i)] for i in range(len(labels))]
    if kind == "nli" and labels != ["entailment", "neutral", "contradiction"]:
        raise ValueError("Unknown NLI labels")
    tokenizer = Tokenizer.from_file(str(path / "tokenizer.json")).compile()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(path / "model_quantized.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session, labels


def predict(kind, data):
    with _lock:
        tokenizer, session, labels = load(kind)
        encoding = tokenizer.encode(data)
        ids = encoding.ids
        if len(ids) > 512:
            raise ValueError("Token budget exceeded")
        tokens = tokenizer.tokenize(data) if kind == "ner" else []
        feed = {"input_ids": np.asarray([ids], dtype=np.int64),
                "attention_mask": np.ones((1, len(ids)), dtype=np.int64)}
        if kind == "ner":
            feed["token_type_ids"] = np.asarray([encoding.type_ids], dtype=np.int64)
        logits = session.run(None, feed)[0][0]
    if not np.isfinite(logits).all() or logits.shape[-1] != len(labels):
        raise ValueError("Invalid classification")
    weights = np.exp(logits - logits.max(axis=-1, keepdims=True))
    return tokens, labels, weights / weights.sum(axis=-1, keepdims=True)


def decode(tokens, labels, probs):
    pieces, scores, active = [], [], None
    spans = []
    for token, distribution in zip(tokens, probs, strict=True):
        index = int(distribution.argmax())
        tag, _, label = labels[index].partition("-")
        if token.startswith("[") or tag == "O":
            active = None
            continue
        if tag in ("B", "S"):
            pieces, scores, active = [], [], label
        if active != label:
            continue
        pieces.append(token.removeprefix("##"))
        scores.append(float(distribution[index]))
        if tag in ("E", "S"):
            spans.append(Span("".join(pieces), label, sum(scores)/len(scores)))
            active = None
    return spans


def entities(question):
    return decode(*predict("ner", question[:300]))


def infer(premise, hypothesis):
    _, _, probs = predict("nli", (premise[:260], hypothesis[:100]))
    return Inference(*map(float, probs))
