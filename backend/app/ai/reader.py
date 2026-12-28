"""本地抽取式阅读理解。答案必须能映射回原文，拒绝把解码文本当作引用。"""
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from threading import Lock
import unicodedata
import numpy as np

REV = "484112fae76dde6ad01b640192d559cbc2d488e1"
ROOT = Path(__file__).resolve().parents[3] / "data/models/reader" / REV
_lock = Lock()


@dataclass(frozen=True)
class Reading:
    start: int
    end: int
    margin: float
    confidence: float
    gap: float
    length: int
    null: float


@lru_cache(maxsize=1)
def load():
    from tokenizers import Tokenizer
    import onnxruntime as ort
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    model = ort.InferenceSession(str(ROOT/"model_quantized.onnx"), opts,
                                 providers=["CPUExecutionProvider"])
    return Tokenizer.from_file(str(ROOT/"tokenizer.json")).compile(), model


def normalize(text):
    chars, positions = [], []
    for i, char in enumerate(text):
        for c in unicodedata.normalize("NFKC",char):
            if not c.isspace():
                chars.append(c)
                positions.append(i)
    return "".join(chars), positions


def best_span(start, end, offset, count):
    # 只在文段内部搜索，起止必须有序，最大长度 48 个子词。
    a = start[offset:offset+count]
    b = end[offset:offset+count]
    i = np.arange(count)[:,None]
    j = i + np.arange(min(48,count))
    scores = np.where(j<count, a[:,None]+b[np.minimum(j,count-1)], -np.inf)
    left, width = np.unravel_index(scores.argmax(), scores.shape)
    right = left + width
    best = float(scores[left,width])
    null = float(start[0]+end[0])
    # 与不重叠的候选比较，避免把同一个答案的标点变体当成竞争答案。
    other = np.max(np.where((j<left)|(i>right), scores, -np.inf))
    gap = min(20., best-float(other))
    logp = best - float(np.logaddexp.reduce(a)) - float(np.logaddexp.reduce(b))
    return int(left), int(right), best-null, float(np.exp(logp/2)), gap, null


def read(question, text):
    with _lock:
        tok, model = load()
        prompt = tok.encode(question[:300]).ids[1:-1][:110]
        tokens = tok.encode(text).ids[1:-1]
        if not tokens:
            raise ValueError("Empty passage")
        prefix = [0,*prompt,2,2]
        size = 512-len(prefix)-1
        results = []
        for pos in range(0,len(tokens),size-64):
            window = tokens[pos:pos+size]
            data = np.array([[*prefix,*window,2]], dtype=np.int64)
            a,b = model.run(["start_logits","end_logits"],
                            {"input_ids":data,"attention_mask":np.ones_like(data)})
            if not np.isfinite(a).all() or not np.isfinite(b).all():
                raise ValueError("Non-finite logits")
            i,j,margin,confidence,gap,null = best_span(a[0],b[0],len(prefix),len(window))
            results.append((margin,pos+i,pos+j,confidence,gap,null))
            if pos + size >= len(tokens):
                break
        margin,i,j,confidence,gap,null = max(results)
        answer = normalize(tok.decode(tokens[i:j+1]))[0]
        body, indices = normalize(text)
        # 遇到重名时用前缀解码长度定位最接近预测位置的一次出现。
        expected = len(normalize(tok.decode(tokens[:i]))[0]) if i else 0
        left = body.rfind(answer,0,expected+len(answer)) if answer else -1
        right = body.find(answer,expected) if answer else -1
        found = min((p for p in (left,right) if p>=0),key=lambda p:abs(p-expected),default=-1)
        if found < 0:
            return Reading(-1,-1,margin,confidence,gap,j-i+1,null)
        return Reading(indices[found],indices[found+len(answer)-1]+1,margin,confidence,gap,j-i+1,null)
