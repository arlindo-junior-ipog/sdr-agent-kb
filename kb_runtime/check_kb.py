"""Validação da base de conhecimento — roda no CI em todo PR e bloqueia o merge se falhar.

Checa:
  1. frontmatter obrigatório e válido nos arquivos de kb/produtos/
  2. nenhum conteúdo comercial proibido (preço, %, parcela, desconto, bolsa, campanha...)
  3. nenhum placeholder PREENCHER
  4. ficha desatualizada (> 90 dias) gera aviso, não erro

Uso: python kb/scripts/check_kb.py [pasta_kb]
"""

from __future__ import annotations

import re
import sys
import unicodedata
from datetime import date, datetime
from pathlib import Path

import yaml

OBRIGATORIOS = {"id_crm", "nivel", "nome", "modalidades", "atualizado_em", "dono"}
MODALIDADES = {"Presencial", "Ao vivo online", "EAD", "Híbrido"}

PROIBIDO = [
    (re.compile(r"r\$\s*\d", re.I), "valor em reais"),
    (re.compile(r"\b(?!100\s*(%|por cento))\d+\s*(%|por cento)"), "percentual (exceto 100%)"),
    (re.compile(r"\b\d{1,2}\s*x\s*(de\s*)?(r\$)?\s*\d", re.I), "parcelamento"),
    (re.compile(r"\b(preco|precos|valor do curso|valores do curso|mensalidade|mensalidades|parcela|parcelas|parcelamento"
                r"|desconto|descontos|bolsa de estudo|bolsas|promocao|promocoes|cupom|campanha|black ?friday"
                r"|condicao especial|condicoes especiais|matricula gratis|isencao)\b"), "termo comercial"),
]
_COMENTARIO = re.compile(r"<!--.*?-->", re.S)

# Conteúdo programático legítimo que contém palavras do vocabulário proibido (já normalizadas, sem acento).
# Ex.: disciplina "Formação de Preço e Compliance Comercial", "promoção da saúde mental".
PERMITIDO = re.compile(
    r"\b(formacao (de|do|dos) precos?|precificacao|registro de precos|controle (economico )?de precos|cotacao de precos"
    r"|analise de precos|precos de transferencia|promocao (da|de|para a|do) (a )?saude( mental)?|promocao e protecao|protecao e promocao)\b"
)


def mascarar_permitidos(tn: str) -> str:
    """tn já normalizado (minúsculas, sem acento). Troca as frases permitidas por espaços do mesmo tamanho."""
    return PERMITIDO.sub(lambda m: " " * len(m.group(0)), tn)


def _norm(t: str) -> str:
    t = unicodedata.normalize("NFKD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def ler(arq: Path) -> tuple[dict, str]:
    txt = arq.read_text(encoding="utf-8")
    if not txt.startswith("---"):
        return {}, txt
    _, fm, corpo = txt.split("---", 2)
    return yaml.safe_load(fm) or {}, corpo


def checar(raiz: Path) -> tuple[list[str], list[str]]:
    erros, avisos = [], []
    ids: dict[str, Path] = {}
    for arq in sorted(raiz.rglob("*.md")):
        if "_exemplos" in arq.parts or "scripts" in arq.parts:
            continue
        rel = arq.relative_to(raiz)
        try:
            fm, corpo = ler(arq)
        except Exception as e:  # noqa: BLE001
            erros.append(f"{rel}: frontmatter inválido ({e})")
            continue
        texto = _COMENTARIO.sub("", arq.read_text(encoding="utf-8"))
        if "PREENCHER" in texto:
            erros.append(f"{rel}: contém PREENCHER")
        tn = mascarar_permitidos(_norm(texto))
        for rx, nome in PROIBIDO:
            m = rx.search(tn)
            if m:
                linha = tn[: m.start()].count("\n") + 1
                erros.append(f"{rel}:{linha}: conteúdo comercial proibido ({nome}): '{m.group(0)}'")
        if "produtos" in arq.parts:
            faltam = OBRIGATORIOS - fm.keys()
            if faltam:
                erros.append(f"{rel}: frontmatter sem {sorted(faltam)}")
                continue
            idc = str(fm["id_crm"])
            if idc in ids:
                erros.append(f"{rel}: id_crm {idc} duplicado com {ids[idc]}")
            ids[idc] = rel
            if fm["nivel"] not in ("Pos", "CEU"):
                erros.append(f"{rel}: nivel deve ser Pos ou CEU")
            invalidas = set(fm["modalidades"]) - MODALIDADES
            if invalidas:
                erros.append(f"{rel}: modalidades inválidas {sorted(invalidas)}")
            atual = fm["atualizado_em"]
            atual = atual if isinstance(atual, date) else datetime.strptime(str(atual), "%Y-%m-%d").date()
            if (date.today() - atual).days > 90:
                avisos.append(f"{rel}: ficha com mais de 90 dias (atualizado_em {atual})")
            if len(corpo.strip()) < 200:
                avisos.append(f"{rel}: corpo muito curto")
    return erros, avisos


def main() -> int:
    raiz = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    erros, avisos = checar(raiz)
    for a in avisos:
        print(f"AVISO  {a}")
    for e in erros:
        print(f"ERRO   {e}")
    print(f"\n{len(erros)} erro(s), {len(avisos)} aviso(s)")
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
