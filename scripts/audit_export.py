"""US42: audit the exact data being exported, before anything is written."""
from backend.app.graph import REASONS, fallback
from backend.app.schemas import EvaluationOut


def checked_result(raw, request, sources):
    result = EvaluationOut.model_validate(raw).model_dump()
    if (result["generation"] != "extract" or result["search"] not in {"local", "mock"}
            or result["kb_id"] != request["kb_id"] or result["question"] != request["question"]
            or result["top_k"] != request["top_k"]
            or result["previous_question"] != request.get("previous_question", "")
            or result["rerank_enabled"] != request.get("rerank_enabled", True)
            or not result["attempts"]):
        raise ValueError("Unexpected evaluation settings")

    def source(chunk):
        return sources[(request["kb_id"], chunk["doc_id"], chunk["chunk_id"])]

    evidence = list(result["citations"])
    for attempt in result["attempts"]:
        hits = attempt["retrieved"]
        if len(hits) > request["top_k"]:
            raise ValueError("Too many retrieval candidates")
        for i, hit in enumerate(hits, 1):
            if hit["rank"] != i or not source(hit):
                raise ValueError("Invalid retrieval rank")
        evidence.extend(attempt["contexts"])
    for chunk in evidence:
        if chunk["text"] != source(chunk):
            raise ValueError("Evidence is not from this fixture")
    if result["status"] == "answered":
        text = "\n".join(f"{c['text']} [{i}]" for i, c in enumerate(result["citations"], 1))
        if not text or text != result["answer"]:
            raise ValueError("Unverified answer")
    else:
        messages = set(REASONS.values())
        messages.add(fallback({"reason": "refused", "resolved": "提前几天"})["answer"])
        if result["citations"] or result["answer"] not in messages:
            raise ValueError("Unexpected fallback output")
    return result
