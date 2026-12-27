"""固定批次拟合与阈值选择。只读取历史候选，不加载独立测试题。"""
import json
import os
from pathlib import Path

if __name__ == "__main__":
    os.environ.update(GENERATION_MODE="extract", SEARCH_MODE="local")

import numpy as np
from backend.app.ai import reader, answerability as aa

TRAIN = (2,3,4,5,6,7,8,9,10,11,13)
VALID = (12,14)
DATA = reader.ROOT.parents[2]


def load(versions):
    if not set(versions).issubset(set(TRAIN+VALID+(15,))):
        raise ValueError("Only development examples allowed")
    return [r for v in versions for r in json.loads(
        (DATA/f"reader-dev-{v}.json").read_text(encoding="utf8")) if r["ranked"]]


def vector(r):
    return aa.features(r["question"],r["doc"],reader.Reading(**r["reading"]),r["ranks"])


def fit(rows):
    data = np.array([vector(r) for r in rows])
    y = np.array([r["target"] for r in rows])
    mean = data.mean(0)
    scale = np.maximum(data.std(0),.05)
    x = np.column_stack([np.ones(len(y)), (data-mean)/scale])
    beta = np.zeros(x.shape[1])
    penalty = np.diag([0.]+[3.]*(len(beta)-1))
    for _ in range(50):
        p = 1/(1+np.exp(-x@beta))
        step = np.linalg.solve(x.T @ ((p*(1-p))[:,None]*x) + penalty, x.T@(p-y)+penalty@beta)
        beta -= step
        if np.linalg.norm(step)<1e-9:
            break
    return dict(mean=mean.tolist(), scale=scale.tolist(), bias=float(beta[0]),coef=beta[1:].tolist(),
                reader=reader.REV, train=list(TRAIN), valid=list(VALID),
                positives=int(y.sum()), negatives=int(len(y)-y.sum()))


def diagnose(weights, versions):
    scores = [(aa.probability(vector(r),weights),r) for r in load(versions)]
    for p,r in sorted(scores,key=lambda pair:pair[0]):
        if (r["target"] and r["kept"] and p<.65) or (r["v"]==15 and r["target"]!=r["kept"]):
            print(round(p,3),r["v"],r["target"],round(r["reading"]["margin"],1),r["question"])
    for cut in (.05,.1,.15,.2,.25,.3,.4,.5):
        print(cut,[sum(p<cut and r["kept"] and r["target"]==k for p,r in scores) for k in [0,1]])


def choose_cutoff(weights, rows):
    # 在固定网格中优先保护历史命中，效果相同时取较小阈值。
    scored = [(aa.probability(vector(r),weights),reader.Reading(**r["reading"]),vector(r)[7],r["target"])
              for r in rows if r["kept"]]
    def objective(cut):
        removed = [target for p,span,overlap,target in scored if aa.reject(p,span,overlap,cut)]
        return -sum(removed), len(removed)-sum(removed), -cut
    return max([0,.01,.02,.03,.05,.075,.10,.15,.20],key=objective)


if __name__ == "__main__":
    weights = fit(load(TRAIN))
    weights["cutoff"] = choose_cutoff(weights, load(TRAIN+VALID))
    print(weights["positives"], weights["negatives"], weights["cutoff"])
    aa.PARAMETERS.write_text(json.dumps(weights,indent=2)+"\n",encoding="utf8")
