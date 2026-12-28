"""显式开启 DeepSeek + 本地 BGE 的 RAGAS 语义评测。默认不运行。"""
import argparse
import asyncio
import json
import math
import os
from pathlib import Path
from statistics import mean

from scripts.score_qa50 import validated
from ragas import SingleTurnSample
from ragas.metrics import Faithfulness, AnswerRelevancy
from ragas.llms.base import LangchainLLMWrapper
from ragas.run_config import RunConfig
from langchain_core.embeddings import Embeddings
from langchain_openai import ChatOpenAI


class LocalEmbeddings(Embeddings):
    def embed_documents(self, texts):
        from backend.app.ai.neural import encode
        return encode(texts).tolist()

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def metrics(chat, embeddings):
    settings = RunConfig(timeout=90, max_retries=1, max_workers=1)
    llm = LangchainLLMWrapper(chat, run_config=settings, bypass_n=True)
    fidelity = Faithfulness(llm=llm)
    relevance = AnswerRelevancy(llm=llm, embeddings=embeddings, strictness=1)
    relevance.question_generation.instruction += " 请用简体中文生成问题，保留指定的 JSON 字段。"
    return {"faithfulness": fidelity, "answer_relevancy": relevance}


async def judge(rows, output, judges, model):
    summary = {}
    failures = 0
    with output.open("x", encoding="utf8") as out:
        for gold, answer in rows:
            mode = answer["search"]
            record = dict(id=gold["id"], mode=mode, model=model, status=answer["status"])
            if answer["status"] == "answered":
                sample = SingleTurnSample(
                    user_input=gold["question"], response=answer["answer"],
                    retrieved_contexts=[c["text"] for c in answer["attempts"][-1]["contexts"]])
                for name, metric in judges.items():
                    try:
                        score = float(await metric.single_turn_ascore(sample, timeout=100))
                        if not math.isfinite(score):
                            raise ValueError("invalid score")
                        record[name] = score
                        summary.setdefault((mode, name), []).append(score)
                    except Exception as exc:
                        failures += 1
                        record[name] = None
                        record[name + "_error"] = type(exc).__name__
            print(json.dumps(record, ensure_ascii=False), file=out, flush=True)
    for (mode, name), values in summary.items():
        print(mode, name, "scored", len(values), "mean", round(mean(values), 4))
    if failures:
        raise SystemExit(f"{failures} metric calls failed. Inspect per-row status before reporting.")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--allow-deepseek", action="store_true",
                     help="Send validated benchmark questions, extracts and contexts. Charges may apply.")
    args = cli.parse_args()
    if not args.allow_deepseek:
        cli.error("Explicit --allow-deepseek required for network access")
    rows = list(validated(args.input))
    os.environ["GENERATION_MODE"] = "deepseek"
    from backend.app import config
    from backend.app.ai import neural
    if args.output.resolve().parent != (config.ROOT / "data").resolve() or args.output.suffix != ".jsonl":
        cli.error("Choose a new data/<name>.jsonl output")
    if not config.API_KEY:
        cli.error("No DeepSeek credential is configured")
    neural.model(neural.ENCODER)
    chat = ChatOpenAI(api_key=config.API_KEY, base_url="https://api.deepseek.com",
                      model=config.MODEL, temperature=0, timeout=60, max_retries=0,
                      extra_body={"thinking": {"type": "disabled"}})
    asyncio.run(judge(rows, args.output, metrics(chat, LocalEmbeddings()), config.MODEL))


if __name__ == "__main__":
    main()
