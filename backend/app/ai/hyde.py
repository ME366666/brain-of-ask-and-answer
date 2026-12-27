"""只接收问题的本地 HyDE 生成器，输出限于向量检索。"""
from functools import lru_cache
import logging
import threading
import time

import numpy as np

from .. import config

REV = "22942cb7d7ba4cc81bb4673549ca4d4614469b5e"
MODEL = config.ROOT / "data/models/Qwen2.5-0.5B-Instruct" / REV
_lock = threading.Lock()


@lru_cache(maxsize=1)
def load():
    import onnxruntime as ort
    from tokenizers import Tokenizer
    options = ort.SessionOptions()
    options.intra_op_num_threads = 4
    session = ort.InferenceSession(str(MODEL / "model_q4.onnx"), options,
                                   providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(MODEL / "tokenizer.json")).compile()
    return session, tokenizer


def generate(question, timeout=12):
    deadline = time.monotonic() + timeout
    if not _lock.acquire(timeout=timeout):
        raise TimeoutError("HyDE busy")
    try:
        session, tokenizer = load()
        text = question.replace("<|", "").replace("|>", "")
        if len(text) > 240:
            text = text[:120] + text[-120:]
        prompt = ("<|im_start|>system\n你是检索助手。用一句简短的中文陈述句写出可能回答问题的资料原文。"
                  "用正式术语，不编造具体数字，不重复问题，只输出正文。<|im_end|>\n"
                  "<|im_start|>user\n快递一直没来，怎么查？<|im_end|>\n"
                  "<|im_start|>assistant\n收件人可凭运单号查询物流配送进度和预计送达时间。<|im_end|>\n"
                  f"<|im_start|>user\n{text}<|im_end|>\n<|im_start|>assistant\n")
        tokens = tokenizer.encode(prompt).ids
        cache_names = [i.name for i in session.get_inputs()[3:]]
        cache = {name: np.empty((1, 2, 0, 64), dtype=np.float32) for name in cache_names}
        offset = 0
        generated = []
        for _ in range(40):
            if time.monotonic() >= deadline:
                raise TimeoutError("HyDE timeout")
            size = offset + len(tokens)
            feed = dict(cache, input_ids=np.array([tokens], dtype=np.int64),
                        attention_mask=np.ones((1, size), dtype=np.int64),
                        position_ids=np.arange(offset, size, dtype=np.int64)[None, :])
            logits, *present = session.run(None, feed)
            token = int(logits[0, -1].argmax())
            if token in (151643, 151645, 151644):
                break
            generated.append(token)
            if tokenizer.decode(generated).endswith(("。", "\n", "！")):
                break
            tokens, offset = [token], size
            cache = dict(zip(cache_names, present, strict=True))
        return tokenizer.decode(generated).strip()
    finally:
        _lock.release()


def hypothesis(question):
    try:
        text = generate(question)
        if len(text) >= 6 and text != question and not text.endswith(("?", "？")):
            return text
    except Exception as exc:
        logging.getLogger("uvicorn.error").warning("HyDE unavailable: %s", type(exc).__name__)
    return ""
