"""Internal embeddings endpoint for the upstream image's bundled MiniLM model."""
import os
import secrets
from threading import Lock

from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
token = ("Bearer " + os.environ["HUB_EMBED_TOKEN"]).encode()
model = DefaultEmbeddingFunction()
lock = Lock()


class Batch(BaseModel):
    model: str
    dimensions: int
    input: list[str] = Field(min_length=1, max_length=10)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/embeddings")
def embeddings(body: Batch, authorization: str = Header("")):
    if not secrets.compare_digest(authorization.encode(), token):
        raise HTTPException(401, "Unauthorized")
    if body.model != "all-MiniLM-L6-v2" or body.dimensions != 384:
        raise HTTPException(422, "Unexpected embedding model or dimension")
    with lock:
        vectors = model(body.input)
    return {"data": [{"index": i, "embedding": list(map(float, vec))} for i, vec in enumerate(vectors)]}
