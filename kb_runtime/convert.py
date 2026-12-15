"""Converte o repositório sdr-agent-kb (produtos/*.md) para o formato de kb/produtos deste projeto.

Origem: frontmatter {curso_id, curso, categoria, aprovado_por, atualizado_em} + ficha técnica no corpo.
Destino: frontmatter {id_crm, nivel, nome, modalidades, carga_horaria, cidades, atualizado_em, dono, fonte_arquivo}.

- Arquivos sem curso_id ou com modalidade desconhecida NÃO são convertidos (ficam no relatório).
- Itens (bullet, item numerado ou parágrafo) com preço, %, desconto, bolsa, promoção comercial ou campanha são REMOVIDOS
  e listados no relatório. O conversor nunca reescreve nem acrescenta texto.
- Frases de conteúdo programático (ex.: "Formação de Preço", "promoção da saúde") são permitidas (ver check_kb.PERMITIDO).
- objecoes/ e politicas/ não são importadas (a SDR não fala de valores).

Uso: python kb/scripts/importar_kb_repo.py <pasta_do_repo_sdr-agent-kb> [pasta_saida=kb/produtos]
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent))
from kb_runtime.check_kb import MODALIDADES, PROIBIDO, _norm, mascarar_permitidos  # noqa: E402

PREFIXO_NOME = re.compile(r"^(curso de extens[aã]o universit[aá]ria( ead)?\s*[:—–-]\s*)", re.I)
INICIO_ITEM = re.compile(r"^\s*([-*]|\d+[.)])\s+|^#{1,6}\s")


def modalidades(corpo: str) -> list[str]:
    m = re.search(r"\*\*Modalidade:\*\*\s*(.+)", corpo)
    if not m:
        return []
    saida = []
    for token in m.group(1).split("|"):
        t = _norm(token)
        if "hibrid" in t or "blended" in t:
            encontrados = ["Híbrido"]
        else:
            encontrados = []
            if "presencial" in t:
                encontrados.append("Presencial")
            if "ao vivo" in t or "on-line" in t or "online" in t or t.strip().startswith("remot"):
                encontrados.append("Ao vivo online")
            if "ead" in t:
                encontrados.append("EAD")
        for valor in encontrados:
            if valor not in saida:
                saida.append(valor)
    return saida


def carga(corpo: str) -> str | None:
    m = re.search(r"(?m)^- \*\*Carga hor[áa]ria:\*\*\s*(.+)$", corpo)
    if not m:
        return None
    valores = list(dict.fromkeys(re.findall(r"(\d+)\s*(?:horas?|h\b)", m.group(1))))
    return " | ".join(f"{valor} h" for valor in valores) or None


def proibido(trecho: str) -> list[str]:
    tn = mascarar_permitidos(_norm(trecho))
    return [f"{nome}: '{m.group(0)}'" for rx, nome in PROIBIDO if (m := rx.search(tn))]


def redigir(corpo: str) -> tuple[str, list[str]]:
    """Remove itens inteiros que contenham conteúdo comercial proibido. Devolve (corpo limpo, log das remoções)."""
    unidades: list[list[str]] = []
    for linha in corpo.split("\n"):
        if not unidades or not linha.strip() or INICIO_ITEM.match(linha) or not unidades[-1][-1].strip():
            unidades.append([linha])
        else:
            unidades[-1].append(linha)
    mantidas, log = [], []
    for u in unidades:
        texto = "\n".join(u)
        motivos = proibido(texto)
        if motivos:
            log.append(f"{' '.join(texto.split())[:110]}  [{'; '.join(motivos)}]")
        else:
            mantidas.append(texto)
    return "\n".join(mantidas), log


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    origem = Path(sys.argv[1]) / "produtos"
    saida = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parents[1] / "produtos"
    saida.mkdir(parents=True, exist_ok=True)

    pulados, redigidos = [], {}
    pendentes: dict[str, list[tuple[str, str]]] = {}  # id_crm -> [(arquivo origem, conteúdo)]
    for arq in sorted(origem.glob("*.md")):
        txt = arq.read_text(encoding="utf-8")
        if not txt.startswith("---"):
            pulados.append((arq.name, "sem frontmatter"))
            continue
        _, fm_txt, corpo = txt.split("---", 2)
        fm = yaml.safe_load(fm_txt) or {}
        if fm.get("curso_id") is None:
            pulados.append((arq.name, "sem curso_id"))
            continue
        corpo, removidos = redigir(corpo)
        if removidos:
            redigidos[arq.name] = removidos
        h1 = re.search(r"(?m)^#\s+(.+)", corpo)
        nome = PREFIXO_NOME.sub("", h1.group(1).strip()) if h1 else str(fm.get("curso"))
        mods = modalidades(corpo)
        if not mods or any(m not in MODALIDADES for m in mods):
            pulados.append((arq.name, f"modalidade não reconhecida: {mods}"))
            continue
        novo = {
            "id_crm": str(fm["curso_id"]),
            "nivel": "CEU" if arq.name.startswith("extensao-") else "Pos",
            "nome": nome,
            "modalidades": mods,
            "carga_horaria": carga(corpo),
            "cidades": [],
            "atualizado_em": str(fm.get("atualizado_em")),
            "dono": str(fm.get("aprovado_por") or "comercial"),
            "fonte_arquivo": f"sdr-agent-kb/produtos/{arq.name}",
        }
        cabecalho = yaml.safe_dump(novo, allow_unicode=True, sort_keys=False)
        conteudo = f"---\n{cabecalho}---\n{corpo}"
        pendentes.setdefault(novo["id_crm"], []).append((arq.name, conteudo))

    convertidos = 0
    for id_crm, itens in pendentes.items():
        if len(itens) > 1:
            for nome, _ in itens:
                pulados.append((nome, f"id_crm {id_crm} duplicado entre {len(itens)} cursos (corrigir curso_id na origem)"))
            continue
        nome, conteudo = itens[0]
        (saida / f"{id_crm}-{Path(nome).stem}.md").write_text(conteudo, encoding="utf-8")
        convertidos += 1

    print(f"convertidos: {convertidos}  |  não convertidos: {len(pulados)}")
    for nome, motivo in pulados:
        print(f"  - {nome}: {motivo}")
    total = sum(map(len, redigidos.values()))
    print(f"\nitens removidos por conteúdo comercial proibido (revisar com o responsável): {total} em {len(redigidos)} arquivos")
    for nome, itens in redigidos.items():
        print(f"  {nome}")
        for i in itens:
            print(f"      - {i}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
