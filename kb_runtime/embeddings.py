"""Embeddings da base de conhecimento. Consulta (orquestrador) e indexação (kb/scripts/ingest.py) usam este módulo,
para que os dois lados sempre produzam vetores do mesmo espaço.

Provedores (EMBEDDING_PROVIDER):
  gemini  API do Google (padrão; o contêiner não precisa carregar modelo, cabe em ~512 MB). Vetores de 768 dimensões.
  e5      Modelo local intfloat/multilingual-e5-base (exige `pip install ".[local]"` e ~2 GB de RAM).

ATENÇÃO: trocar de provedor ou de modelo exige REINDEXAR a base (`python kb/scripts/ingest.py kb --reindex`),
porque os vetores de provedores diferentes não são comparáveis, mesmo com a mesma dimensão.
"""

from __future__ import annotations

import math
import os
import re
import time
from typing import Protocol

import httpx

DIM = 768
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_LOTE = 20  # batchEmbedContents aceita até 100 itens; lotes menores evitam estourar o limite de tokens por minuto
_PAUSA_ENTRE_LOTES = 1.5  # s
_TENTATIVAS = 10
_ESPERA_MAX = 90  # s


def _espera_sugerida(r) -> float | None:
    """Segundos que a API pede para esperar (cabeçalho Retry-After ou 'retryDelay' no corpo do erro)."""
    ra = r.headers.get("retry-after")
    if ra and ra.replace(".", "", 1).isdigit():
        return float(ra)
    m = re.search(r'retryDelay"?\s*[:=]\s*"?(\d+(?:\.\d+)?)s', r.text)
    return float(m.group(1)) if m else None


class Embedder(Protocol):
    dim: int

    def embed_query(self, texto: str) -> list[float]: ...

    def embed_documents(self, itens: list[tuple[str, str]]) -> list[list[float]]:
        """itens = [(título, texto)]"""
        ...


def _normalizar(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class GeminiEmbedder:
    """gemini-embedding-2 (padrão) ou gemini-embedding-001, truncados para 768 dimensões e normalizados."""

    dim = DIM

    def __init__(self, api_key: str | None = None, modelo: str | None = None, client: httpx.Client | None = None):
        self.api_key = api_key or os.environ.get("GEMINI_API_KEY", "")
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY não configurada (EMBEDDING_PROVIDER=gemini).")
        self.modelo = modelo or os.environ.get("EMBEDDING_MODEL", "gemini-embedding-2")
        self._c = client or httpx.Client(timeout=60, headers={"x-goog-api-key": self.api_key})

    # gemini-embedding-2 usa instruções no texto; o 001 usa o campo taskType.
    def _item(self, texto: str, consulta: bool, titulo: str = "none") -> dict:
        corpo: dict = {"model": f"models/{self.modelo}", "outputDimensionality": self.dim}
        if self.modelo.endswith("-001"):
            corpo["content"] = {"parts": [{"text": texto}]}
            corpo["taskType"] = "RETRIEVAL_QUERY" if consulta else "RETRIEVAL_DOCUMENT"
            if not consulta and titulo != "none":
                corpo["title"] = titulo
        else:
            prefixo = f"task: search result | query: {texto}" if consulta else f"title: {titulo} | text: {texto}"
            corpo["content"] = {"parts": [{"text": prefixo}]}
        return corpo

    def _post(self, caminho: str, corpo: dict) -> dict:
        """POST com espera obediente ao limite de taxa: usa o tempo que a API manda (Retry-After / retryDelay)."""
        ultima = ""
        for tentativa in range(1, _TENTATIVAS + 1):
            try:
                r = self._c.post(f"{GEMINI_BASE}/models/{self.modelo}:{caminho}", json=corpo)
            except httpx.TransportError as e:  # timeout, conexao caiu, DNS...
                ultima = f"{type(e).__name__}: {e}"
                espera = min(2**tentativa, 30)
                print(f"    Falha de rede ({type(e).__name__}); nova tentativa em {espera}s ({tentativa}/{_TENTATIVAS})...", flush=True)
                time.sleep(espera)
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                ultima = f"HTTP {r.status_code}: {' '.join(r.text.split())[:1500]}"
                cotas = sorted(set(re.findall(r'"quotaId":\s*"([^"]+)"', r.text)))
                if r.status_code == 429 and any("PerDay" in c for c in cotas) and not any("PerMinute" in c for c in cotas):
                    raise RuntimeError(f"Gemini embeddings: cota DIARIA esgotada ({', '.join(cotas)}). Tente amanha ou use outra chave/plano. " + ultima)
                espera = _espera_sugerida(r) or min(2**tentativa, 30)
                espera = min(espera + 1, _ESPERA_MAX)
                print(f"    Gemini limitou o ritmo ({r.status_code}); aguardando {espera:.0f}s (tentativa {tentativa}/{_TENTATIVAS})...", flush=True)
                time.sleep(espera)
                continue
            if r.status_code >= 400:
                raise RuntimeError(f"Gemini embeddings {r.status_code}: {r.text[:300]}")
            return r.json()
        raise RuntimeError(f"Gemini embeddings: desisti após {_TENTATIVAS} tentativas. Último erro: {ultima}")

    def embed_query(self, texto: str) -> list[float]:
        item = self._item(texto, consulta=True)
        data = self._post("embedContent", item)
        return _normalizar(data["embedding"]["values"])

    def embed_documents(self, itens: list[tuple[str, str]]) -> list[list[float]]:
        saida: list[list[float]] = []
        for i in range(0, len(itens), _LOTE):
            lote = itens[i : i + _LOTE]
            corpo = {"requests": [self._item(t, consulta=False, titulo=ti or "none") for ti, t in lote]}
            data = self._post("batchEmbedContents", corpo)
            saida.extend(_normalizar(e["values"]) for e in data["embeddings"])
            if i + _LOTE < len(itens):
                time.sleep(_PAUSA_ENTRE_LOTES)
        return saida


class E5Embedder:
    """Modelo local multilíngue (sem custo de API). Dependência opcional: sentence-transformers."""

    dim = DIM

    def __init__(self, modelo: str = "intfloat/multilingual-e5-base"):
        from sentence_transformers import SentenceTransformer

        self._m = SentenceTransformer(modelo)

    def embed_query(self, texto: str) -> list[float]:
        return self._m.encode(f"query: {texto}", normalize_embeddings=True).tolist()

    def embed_documents(self, itens: list[tuple[str, str]]) -> list[list[float]]:
        return self._m.encode([f"passage: {t}" for _, t in itens], normalize_embeddings=True, batch_size=16).tolist()


def criar_embedder(provedor: str | None = None, api_key: str | None = None, modelo: str | None = None) -> Embedder:
    """Valores explícitos têm prioridade (vêm de Settings/.env); senão usa variáveis de ambiente (ingestão no CI)."""
    p = (provedor or os.environ.get("EMBEDDING_PROVIDER", "gemini")).lower()
    if p == "gemini":
        return GeminiEmbedder(api_key=api_key, modelo=modelo)
    if p == "e5":
        return E5Embedder()
    raise ValueError(f"EMBEDDING_PROVIDER inválido: {p!r} (use gemini ou e5)")
