"""本地 CPU 量化推理。模型只从固定版本目录加载，不联网。"""
from functools import lru_cache
from threading import Lock
import numpy as np

from .. import config

MODELS = {
    "bge-small-zh-v1.5": "75c43b069aac4d136ba6bc1122f995fedcfd2781",
    "bge-reranker-base": "280bcc27a84e0b898c251e06fddb25171bd9b101",
}
ENCODER, RERANKER = MODELS
VERSION = f"{ENCODER}:{MODELS[ENCODER]}:cls-window-v1"
DIM = 512
_lock = Lock()


@lru_cache(maxsize=2)
def model(name):
    import onnxruntime as ort
    from tokenizers import Tokenizer
    folder = config.ROOT / "data/models" / name / MODELS[name]
    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json")).compile()
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(folder / "model_quantized.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    return tokenizer, session


def infer(name, inputs):
    # 保留结束标记，按批中最长序列动态填充。限制并发以控制 CPU 内存峰值。
    batches = []
    with _lock:
        tokenizer, session = model(name)
        for start in range(0, len(inputs), 8):
            encodings = tokenizer.encode_batch(inputs[start:start+8])
            length = min(512, max(len(e.ids) for e in encodings))
            ids = np.full((len(encodings), length), int(name == RERANKER), dtype=np.int64)
            mask = np.zeros_like(ids)
            for i, e in enumerate(encodings):
                tokens = e.ids
                n = min(length, len(tokens))
                ids[i, :n] = tokens[:n]
                ids[i, n-1] = tokens[-1]
                mask[i, :n] = 1
            feed = {"input_ids": ids, "attention_mask": mask}
            if name == ENCODER:
                feed["token_type_ids"] = np.zeros_like(ids)
            output = session.run(None, feed)[0]
            batches.append(output[:, 0, :].copy() if name == ENCODER else output[:, 0])
    result = np.concatenate(batches)
    if not np.isfinite(result).all():
        raise ValueError("Non-finite neural score")
    return result


def encode(texts):
    hidden = infer(ENCODER, texts)
    norms = np.linalg.norm(hidden, axis=1, keepdims=True)
    if hidden.shape[1] != DIM or not np.all(norms > 0):
        raise ValueError("Invalid embedding")
    return hidden / norms


def windows(chunk):
    prefix = chunk.title[:64] + "。"
    for start in range(0, len(chunk.text), 280):
        yield prefix + chunk.text[start:start+340]
        if start + 340 >= len(chunk.text):
            break


def passages(docs):
    parts = [list(windows(c)) for c in docs]
    values = encode([text for group in parts for text in group])
    starts = np.cumsum([0] + [len(group) for group in parts[:-1]])
    return np.add.reduceat(values, starts, axis=0) / np.array(
        [len(group) for group in parts], dtype=np.float32)[:, None]


def rerank(question, docs):
    pairs, starts = [], []
    query = question if len(question) <= 128 else question[:48] + question[-80:]
    for doc in docs:
        starts.append(len(pairs))
        pairs.extend((query, text) for text in windows(doc))
    return np.maximum.reduceat(infer(RERANKER, pairs), starts)
