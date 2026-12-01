#!/usr/bin/env python3
"""Deduplicação exploratória conservadora de registros bibliográficos.

Uso: python scripts/02_deduplicar.py
Opcional: --entrada resultados/registros_consolidados.csv --saida resultados
Não modifica o CSV original e não realiza triagem científica.
"""
import argparse
import csv
import hashlib
import json
import re
import unicodedata
from collections import defaultdict, Counter
from datetime import datetime, timezone
from pathlib import Path

VERSAO = '1.0.0'
RAIZ = Path(__file__).resolve().parent.parent
DISPONIVEL = 'DISPONIVEL_NAO_VALIDADO'
# Campos bibliográficos que podem ser completados a partir de outra origem.
COMPLEMENTAR = ('autores', 'ano', 'publicacao', 'tipo_publicacao', 'url',
                'url_pdf', 'palavras_chave', 'termos_indexacao', 'editora')


def normalizar_doi(valor):
    valor = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '',
                   valor.strip(), flags=re.I).casefold()
    return valor if re.fullmatch(r'10\.\d{4,9}/\S+', valor) else ''


def normalizar_titulo(valor):
    valor = unicodedata.normalize('NFKC', valor).casefold()
    return ' '.join(re.findall(r'\w+', valor))


def ler_csv(entrada):
    with entrada.open(encoding='utf-8-sig', newline='') as f:
        leitor = csv.DictReader(f, strict=True)
        campos = leitor.fieldnames or []
        obrigatorios = {'id_registro', 'fonte', 'busca', 'aba_origem', 'linha_origem',
                        'titulo', 'doi', 'resumo', 'status_resumo', *COMPLEMENTAR}
        if not obrigatorios <= set(campos) or len(campos) != len(set(campos)):
            raise ValueError('Cabeçalho inválido: ' + str(obrigatorios - set(campos)))
        registros = list(leitor)
    if not registros:
        raise ValueError('CSV sem registros.')
    if any(None in r or None in r.values() for r in registros):
        raise ValueError('CSV contém linhas com número de campos incorreto.')
    ids = [r['id_registro'] for r in registros]
    if not all(ids) or len(ids) != len(set(ids)):
        raise ValueError('IDs de origem vazios ou repetidos.')
    return campos, registros


def gravar_csv(caminho, campos, registros):
    with caminho.open('w', encoding='utf-8-sig', newline='') as f:
        escritor = csv.DictWriter(f, fieldnames=campos)
        escritor.writeheader()
        escritor.writerows(registros)


def agrupar(registros):
    """Só une automaticamente DOI válido idêntico e título normalizado igual."""
    por_doi = defaultdict(list)
    for r in registros:
        d = normalizar_doi(r['doi'])
        if d:
            por_doi[d].append(r)
    conflitos = {d for d, grupo in por_doi.items() if len(grupo) > 1 and
                 (len({normalizar_titulo(r['titulo']) for r in grupo}) != 1 or
                  not normalizar_titulo(grupo[0]['titulo']))}
    grupos = {}
    for r in registros:
        d = normalizar_doi(r['doi'])
        chave = ('doi', d) if d and d not in conflitos else ('id', r['id_registro'])
        grupos.setdefault(chave, []).append(r)
    return grupos, conflitos


def qualidade(r):
    # Prioriza resumo disponível, depois quantidade de campos bibliográficos preenchidos.
    return (r['status_resumo'] == DISPONIVEL and bool(r['resumo'].strip()),
            sum(bool(r[c].strip()) for c in COMPLEMENTAR))


def processar(registros):
    grupos, conflitos = agrupar(registros)
    unicos, mapa, auditoria = [], [], []
    for i, (chave, grupo) in enumerate(grupos.items(), 1):
        representante = max(grupo, key=qualidade)
        r = representante.copy()
        pid = f'PUB{i:05d}'
        complementos = {}
        for campo in COMPLEMENTAR:
            if not r[campo].strip():
                alternativas = {x[campo].strip() for x in grupo if x[campo].strip()}
                # Não escolher automaticamente entre valores conflitantes.
                if len(alternativas) == 1:
                    origem = next(x for x in grupo if x[campo].strip() in alternativas)
                    r[campo] = origem[campo]
                    complementos[campo] = origem['id_registro']
        r.update(id_publicacao=pid,
                 doi_normalizado=normalizar_doi(r['doi']),
                 titulo_normalizado=normalizar_titulo(r['titulo']),
                 quantidade_origens=len(grupo),
                 fontes=' | '.join(dict.fromkeys(x['fonte'] for x in grupo)),
                 abas_origem=' | '.join(dict.fromkeys(x['aba_origem'] for x in grupo)),
                 ids_origem=' | '.join(x['id_registro'] for x in grupo),
                 complementos_json=json.dumps(complementos, ensure_ascii=False))
        unicos.append(r)
        for x in grupo:
            vinculo = dict(id_publicacao=pid, id_registro=x['id_registro'],
                           fonte=x['fonte'], busca=x['busca'], aba_origem=x['aba_origem'],
                           linha_origem=x['linha_origem'], doi=x['doi'], titulo=x['titulo'],
                           status_resumo=x['status_resumo'],
                           decisao='REPRESENTANTE' if x is representante else 'DUPLICATA_POR_DOI_E_TITULO')
            mapa.append(vinculo)
        if len(grupo) > 1:
            auditoria.append(dict(id_publicacao=pid, doi=r['doi_normalizado'],
                                  titulo=r['titulo'], quantidade_origens=len(grupo),
                                  id_representante=representante['id_registro'],
                                  ids_origem=r['ids_origem'], fontes=r['fontes'],
                                  status_resumo=r['status_resumo']))
    # Títulos iguais com DOI diferentes/ausentes e DOI iguais com títulos conflitantes.
    por_titulo, por_doi = defaultdict(list), defaultdict(list)
    for r in unicos:
        if r['titulo_normalizado']:
            por_titulo[r['titulo_normalizado']].append(r)
        if r['doi_normalizado'] in conflitos:
            por_doi[r['doi_normalizado']].append(r)
    revisao = []
    for motivo, indice in [('TITULO_IGUAL_DOI_DIFERENTE_OU_AUSENTE', por_titulo),
                           ('DOI_IGUAL_TITULO_CONFLITANTE', por_doi)]:
        for chave, grupo in indice.items():
            if len(grupo) < 2:
                continue
            gid = f'REV{len(revisao)+1:04d}'
            for r in grupo:
                revisao.append(dict(grupo_revisao=gid, motivo=motivo,
                                    id_publicacao=r['id_publicacao'], titulo=r['titulo'],
                                    doi=r['doi'], autores=r['autores'], ano=r['ano'],
                                    publicacao=r['publicacao'], ids_origem=r['ids_origem'],
                                    decisao_pesquisador='', justificativa=''))
    return unicos, mapa, auditoria, revisao, conflitos


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--entrada', type=Path, default=RAIZ/'resultados'/'registros_consolidados.csv')
    parser.add_argument('--saida', type=Path, default=RAIZ/'resultados')
    args = parser.parse_args()
    campos, registros = ler_csv(args.entrada)
    unicos, mapa, auditoria, revisao, conflitos = processar(registros)
    assert len(mapa) == len(registros)
    assert sum(r['quantidade_origens'] for r in unicos) == len(registros)
    assert len(unicos) + sum(r['quantidade_origens']-1 for r in auditoria) == len(registros)
    assert len({r['id_registro'] for r in mapa}) == len(registros)
    args.saida.mkdir(parents=True, exist_ok=True)
    extras = ['id_publicacao','doi_normalizado','titulo_normalizado','quantidade_origens',
              'fontes','abas_origem','ids_origem','complementos_json']
    gravar_csv(args.saida/'registros_deduplicados.csv', ['id_publicacao']+campos+extras[1:], unicos)
    gravar_csv(args.saida/'mapa_origens.csv', ['id_publicacao','id_registro','fonte','busca','aba_origem',
              'linha_origem','doi','titulo','status_resumo','decisao'], mapa)
    gravar_csv(args.saida/'duplicatas_confirmadas.csv', ['id_publicacao','doi','titulo','quantidade_origens',
              'id_representante','ids_origem','fontes','status_resumo'], auditoria)
    gravar_csv(args.saida/'duplicatas_para_revisao.csv', ['grupo_revisao','motivo','id_publicacao','titulo',
              'doi','autores','ano','publicacao','ids_origem','decisao_pesquisador','justificativa'], revisao)
    relatorio = dict(versao_script=VERSAO, data_utc=datetime.now(timezone.utc).isoformat(),
                     arquivo_entrada=args.entrada.name, sha256_entrada=hashlib.sha256(args.entrada.read_bytes()).hexdigest(),
                     etapa='deduplicacao_exploratoria_sem_triagem',
                     regra_automatica='DOI sintaticamente valido e titulo normalizado identicos',
                     regra_representante='priorizar resumo disponivel, depois completude; empate: ordem original',
                     normalizacao_titulo='NFKC, casefold, tokenizacao por caracteres de palavra',
                     registros_entrada=len(registros), grupos_duplicados=len(auditoria),
                     registros_redundantes=len(registros)-len(unicos), registros_saida=len(unicos),
                     grupos_revisao=len({r['grupo_revisao'] for r in revisao}),
                     registros_em_revisao=len({r['id_publicacao'] for r in revisao}),
                     conflitos_doi=sorted(conflitos),
                     status_resumo_entrada=dict(Counter(r['status_resumo'] for r in registros)),
                     status_resumo_saida=dict(Counter(r['status_resumo'] for r in unicos)),
                     observacao='Sem busca aproximada de titulos, verificacao externa de DOI ou exclusao cientifica. IDs locais dependem da ordem de entrada.')
    (args.saida/'relatorio_deduplicacao.json').write_text(json.dumps(relatorio, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(f"Registros de entrada: {len(registros)}")
    print(f"Grupos de duplicatas automaticas: {len(auditoria)}")
    print(f"Registros redundantes: {len(registros)-len(unicos)}")
    print(f"Registros apos deduplicacao: {len(unicos)}")
    print(f"Grupos para revisao: {relatorio['grupos_revisao']}")
    print(f"Com resumo disponivel (nao validado): {relatorio['status_resumo_saida'].get(DISPONIVEL, 0)}")
    print(f"Arquivos gerados em: {args.saida.resolve()}")


if __name__ == '__main__':
    main()
