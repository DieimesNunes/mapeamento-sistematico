#!/usr/bin/env python3
"""Consolida buscas exploratórias do MSL sem deduplicar ou triar.

Uso, a partir da raiz do projeto:
    python scripts/01_consolidar.py
    python scripts/01_consolidar.py --entrada dados/Chatbots.xlsx
"""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

VERSAO = "1.0.0"
RAIZ = Path(__file__).resolve().parent.parent

# Campo padronizado -> cabeçalho exato de cada aba de origem.
ABAS = {
    "SOL_Exploratoria_183": ("SOL", "Exploratoria", {
        "id_original": "id", "titulo": "title", "autores": "author",
        "ano": "year", "publicacao": "booktitle", "doi": "doi", "url": "url",
    }),
    "SOL_T1_48": ("SOL", "T1", {
        "id_original": "ID", "titulo": "Titulo", "autores": "Autores",
        "ano": "Ano", "publicacao": "Publicacao", "doi": "DOI",
        "url": "URL_artigo", "resumo": "Resumo", "palavras_chave": "Palavras_chave",
        "url_pdf": "URL_PDF", "status_resumo_original": "Status_resumo",
    }),
    "CAPES_S4_718": ("CAPES", "S4", {
        "id_original": "ID", "titulo": "Título", "autores": "Autores", "ano": "Ano",
        "publicacao": "Periódico / Evento", "tipo_publicacao": "Tipo de publicação",
        "doi": "DOI", "url": "URL do DOI",
    }),
    "IEEE_S6_491": ("IEEE Xplore", "S6", {
        "titulo": "Document Title", "autores": "Authors", "ano": "Publication Year",
        "publicacao": "Publication Title", "doi": "DOI", "resumo": "Abstract",
        "url_pdf": "PDF Link", "palavras_chave": "Author Keywords",
        "termos_indexacao": "IEEE Terms", "editora": "Publisher",
    }),
    "ACM_S6_33": ("ACM Digital Library", "S6", {
        "id_original": "ID", "titulo": "Título", "autores": "Autores", "ano": "Ano",
        "publicacao": "Publicação", "tipo_publicacao": "Tipo de publicação",
        "doi": "DOI", "url": "URL", "resumo": "Resumo",
        "palavras_chave": "Palavras-chave", "editora": "Editora",
        "colecao": "Coleção pesquisada", "campo_pesquisado": "Campo pesquisado",
        "expressao_busca": "String de busca",
    }),
}
CAMPOS = ["id_registro", "fonte", "busca", "aba_origem", "linha_origem", "id_original",
          "titulo", "autores", "ano", "publicacao", "tipo_publicacao", "doi", "url",
          "url_pdf", "resumo", "status_resumo", "status_resumo_original", "palavras_chave",
          "termos_indexacao", "editora", "colecao", "campo_pesquisado", "expressao_busca"]


def texto(valor):
    """Converte células vazias em texto vazio, sem inferir informações."""
    return "" if valor is None else str(valor).strip()


def classificar_resumo(resumo):
    """Distingue vazio de mensagens conhecidas de ausência de resumo."""
    if not resumo:
        return "AUSENTE"
    if resumo.casefold().rstrip(".").strip() in {
        "este artigo não possui um resumo", "este artigo não possui resumo",
        "no abstract available", "no abstract", "sem resumo",
    }:
        return "MENSAGEM_DE_AUSENCIA"
    return "DISPONIVEL_NAO_VALIDADO"


def consolidar_aba(nome, linhas):
    """Recebe linhas da aba, incluindo cabeçalho, e retorna registros e contagens."""
    fonte, busca, mapa = ABAS[nome]
    linhas = iter(linhas)
    cabecalhos = [texto(v) for v in next(linhas, [])]
    faltantes = [c for c in mapa.values() if c not in cabecalhos]
    ambiguos = [c for c in mapa.values() if cabecalhos.count(c) > 1]
    if faltantes or ambiguos:
        raise ValueError(f"{nome}: colunas ausentes {faltantes}; repetidas {ambiguos}")
    indices = {campo: cabecalhos.index(coluna) for campo, coluna in mapa.items()}
    registros = []
    vazias = 0
    for numero, linha in enumerate(linhas, start=2):
        valores = [texto(v) for v in linha]
        if not any(valores):
            vazias += 1
            continue
        registro = dict.fromkeys(CAMPOS, "")
        registro.update(id_registro=f"{nome}:{numero}", fonte=fonte, busca=busca,
                        aba_origem=nome, linha_origem=numero)
        for campo, indice in indices.items():
            registro[campo] = valores[indice] if indice < len(valores) else ""
        registro["status_resumo"] = classificar_resumo(registro["resumo"])
        registros.append(registro)
    resumo = {
        "registros": len(registros), "linhas_vazias_ignoradas": vazias,
        "com_titulo": sum(bool(r["titulo"]) for r in registros),
        "com_doi_preenchido": sum(bool(r["doi"]) for r in registros),
        "com_resumo_disponivel": sum(r["status_resumo"] == "DISPONIVEL_NAO_VALIDADO" for r in registros),
        "resumo_ausente": sum(r["status_resumo"] == "AUSENTE" for r in registros),
        "mensagem_de_ausencia": sum(r["status_resumo"] == "MENSAGEM_DE_AUSENCIA" for r in registros),
    }
    return registros, resumo


def salvar(registros, relatorio, pasta):
    pasta.mkdir(parents=True, exist_ok=True)
    with (pasta / "registros_consolidados.csv").open("w", encoding="utf-8-sig", newline="") as arq:
        escritor = csv.DictWriter(arq, fieldnames=CAMPOS)
        escritor.writeheader()
        escritor.writerows(registros)
    (pasta / "relatorio_consolidacao.json").write_text(
        json.dumps(relatorio, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    from openpyxl import load_workbook
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--entrada", type=Path, default=RAIZ / "dados" / "Chatbots.xlsx")
    parser.add_argument("--saida", type=Path, default=RAIZ / "resultados")
    args = parser.parse_args()
    entrada = args.entrada
    if not entrada.is_file():
        parser.error(f"Arquivo não encontrado: {entrada}")
    # Abre em modo somente leitura. O Excel original nunca é salvo pelo script.
    planilha = load_workbook(entrada, read_only=True, data_only=True)
    registros, por_aba = [], {}
    try:
        ausentes = [nome for nome in ABAS if nome not in planilha.sheetnames]
        if ausentes:
            raise ValueError(f"Abas esperadas não encontradas: {ausentes}")
        ignoradas = [nome for nome in planilha.sheetnames if nome not in ABAS]
        for nome in ABAS:
            dados, contagens = consolidar_aba(nome, planilha[nome].iter_rows(values_only=True))
            registros.extend(dados)
            por_aba[nome] = contagens
    finally:
        planilha.close()
    totais = {k: sum(v[k] for v in por_aba.values()) for k in next(iter(por_aba.values()))}
    relatorio = {
        "versao_script": VERSAO,
        "data_utc": datetime.now(timezone.utc).isoformat(),
        "arquivo_entrada": entrada.name,
        "sha256_entrada": hashlib.sha256(entrada.read_bytes()).hexdigest(),
        "etapa": "consolidacao_exploratoria_sem_deduplicacao_ou_triagem",
        "abas_processadas": por_aba, "abas_ignoradas": ignoradas,
        "mapeamento_colunas": {n: v[2] for n, v in ABAS.items()},
        "totais": totais,
    }
    salvar(registros, relatorio, args.saida)
    for nome, c in por_aba.items():
        print(f"{nome}: {c['registros']} registros")
    print(f"Total bruto: {len(registros)}")
    print(f"Com resumo disponível (não validado): {totais['com_resumo_disponivel']}")
    print(f"Abas ignoradas: {', '.join(ignoradas)}")
    print(f"Arquivos gerados em: {args.saida.resolve()}")


if __name__ == "__main__":
    main()
