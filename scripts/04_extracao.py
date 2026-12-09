#!/usr/bin/env python3
"""Infraestrutura local de extração V1. Python >= 3.10 + Poppler (pdftotext).
Não acessa a internet, não chama LLMs e não aprova estudos. Execute da raiz.
O piloto original permanece separado; os novos JSONs são escritos pelo executor
científico (Codex/Astra) no diretório individuais da execução escolhida.
"""
import argparse
import csv
import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION = '1.1.0'
INSTRUMENTOS = ('protocolo_extracao_v1.md', 'prompts/extracao_v1.txt', 'prompts/triagem_v4.txt')
CRITERIOS = {'CI1', 'CI2', 'CI3', 'CI4'}
ESTADOS = {'REPORTADO', 'NAO_EXPLICITO', 'NAO_REPORTADO', 'NAO_APLICAVEL', 'INCERTO'}
ID = re.compile(r'PUB\d{5}\Z')
PILOTO = {'PUB00027', 'PUB00231', 'PUB00241', 'PUB00304', 'PUB00940'}
BASE = Path('resultados/triagem_codex_v4/triagem_v4.csv')
PILOTO_DIR = Path('resultados/piloto_extracao_v1')
ESCALA_DIR = Path('resultados/extracao_completa_v1')
CONFIRMACOES = Path('resultados/controle_extracao_v1/confirmacoes_bibliograficas.csv')
COL_CONF = ('id_publicacao','doi','titulo_pdf','pdf_sha256','url_referencia','avaliador','data_confirmacao','decisao','justificativa')


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(f.read()).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


def compact(s):
    return ' '.join(s.split())


def titulo_normalizado(s):
    # Somente equivalências tipográficas; não remove palavras nem espaços internos.
    tabela = str.maketrans({'“':'"', '”':'"', '‘':"'", '’':"'", '‐':'-', '‑':'-', '\u00ad':''})
    return compact(unicodedata.normalize('NFKC', s).translate(tabela)).casefold()


def ler_confirmacoes(p):
    if not p.exists():
        return {}
    with p.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        check(set(COL_CONF) <= set(reader.fieldnames or []), 'Colunas de confirmação bibliográfica ausentes')
        rows = list(reader)
    out = {}
    for r in rows:
        i = r['id_publicacao']
        check(bool(ID.fullmatch(i)) and i not in out, 'ID inválido/duplicado na confirmação bibliográfica')
        check(r['decisao'] in ('PENDENTE', 'CONFIRMADO'), 'Decisão bibliográfica inválida: '+i)
        out[i] = r
    return out


def confirmacao_valida(c, i, row, pdf, paginas):
    if not c or c['decisao'] != 'CONFIRMADO':
        return False
    check(all(c[k].strip() for k in COL_CONF), 'Confirmação bibliográfica incompleta: '+i)
    check(c['id_publicacao'] == i and c['pdf_sha256'] == sha(pdf), 'Confirmação não corresponde ao PDF atual: '+i)
    check(compact(c['doi']).casefold() == compact(row['doi']).casefold(), 'DOI da confirmação difere da triagem: '+i)
    check(c['url_referencia'].startswith(('https://','http://')), 'URL de confirmação inválida: '+i)
    datetime.strptime(c['data_confirmacao'], '%Y-%m-%d')
    check(any(titulo_normalizado(c['titulo_pdf']) in titulo_normalizado(pp[0]) for pp in paginas), 'Título confirmado não localizado no PDF: '+i)
    return True


def load(p):
    return json.loads(p.read_text(encoding='utf-8'))


def dumps(o):
    return json.dumps(o, ensure_ascii=False, indent=2) + '\n'


def write_atomic(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='', dir=p.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(text)
    try:
        tmp.replace(p)
    finally:
        tmp.unlink(missing_ok=True)


def csv_out(p, rows, columns):
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    write_atomic(p, '\ufeff' + buf.getvalue())


def csv_in(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def pdf_pages(p, mode=()):
    raw = subprocess.check_output(['pdftotext', *mode, str(p), '-']).decode('utf-8')
    if raw.endswith('\f'):
        raw = raw[:-1]
    return raw.split('\f')


def catalog(base, extra_ids=()):
    rows = csv_in(base)
    by_id = {r['id_publicacao']: r for r in rows}
    check(len(rows) == len(by_id) and all(ID.fullmatch(i) for i in by_id), 'IDs da triagem inválidos/duplicados')
    check(set(extra_ids) <= by_id.keys(), 'ID adicional ausente da triagem')
    return {i: r for i, r in sorted(by_id.items()) if r['decisao'] == 'SELECIONADO' or i in extra_ids}


def pdf_index():
    files = {}
    for p in sorted(Path('artigos').rglob('*.pdf')):
        if not ID.fullmatch(p.stem):
            continue
        files.setdefault(p.stem, []).append(p)
    return files


def choose_pdf(paths):
    if not paths:
        return None
    check(len({sha(p) for p in paths}) == 1, 'PDFs com mesmo ID e conteúdo diferente: ' + ', '.join(map(str, paths)))
    return paths[0]


def instruments():
    return {s: sha(Path(s)) for s in INSTRUMENTOS}


def fields():
    text = Path(INSTRUMENTOS[1]).read_text(encoding='utf-8')
    out = {(q, c) for q, cs in re.findall(r'^(QP[1-5]) — (.+)\.$', text, re.M) for c in cs.split(', ')}
    check(len(out) == 38, 'Instrumento não corresponde aos 38 campos V1; revisar antes de executar')
    return out


def catalog_rows(cat, pdfs):
    for i, r in cat.items():
        paths = pdfs.get(i, [])
        yield dict(id_publicacao=i, titulo=r['titulo'], doi=r['doi'], url_doi='https://doi.org/'+r['doi'] if r['doi'] else '',
                   decisao_triagem=r['decisao'], piloto='SIM' if i in PILOTO else 'NAO',
                   pdf_local='; '.join(map(str, paths)), situacao_pdf='DISPONIVEL_NAO_VALIDADO' if paths else 'PENDENTE_OBTENCAO')


def verify(doc, p, pdf, row, hashes, expected_fields, confirmacao=None, auditoria=None):
    i = p.stem
    prov = doc['proveniencia']
    check(doc['id_publicacao'] == i and prov['pdf_sha256'] == sha(pdf), 'ID/hash PDF divergente')
    check(prov['instrumentos_sha256'] == hashes, 'Instrumentos divergentes; não misturar versões')
    check(bool(prov.get('modelo')) and bool(prov.get('esforco')) and bool(prov.get('data_utc')), 'Proveniência incompleta')
    check(doc['elegibilidade_humana'] == 'PENDENTE', 'Avaliação humana deve ficar em registro separado')
    b = doc['bibliografia']
    check(compact(b['doi']).casefold() == compact(row['doi']).casefold(), 'DOI difere da triagem; encaminhar revisão')
    check(compact(b['titulo']).casefold() == compact(row['titulo']).casefold(), 'Título difere da triagem; encaminhar revisão')
    modes = [(), ('-layout',), ('-raw',)]
    pages = [[compact(t) for t in pdf_pages(pdf)]]
    n = len(pages[0])
    check(bool(''.join(pages[0]).strip()), 'PDF sem texto extraível')
    # Procura DOI e título em três modos de extração sem alterar o texto de evidência.
    doi_ok = not b['doi'] or b['doi'].casefold() in ' '.join(pages[0]).casefold()
    titulo_ok = titulo_normalizado(b['titulo']) in titulo_normalizado(pages[0][0])
    for mode in modes[1:]:
        if doi_ok and titulo_ok:
            break
        pages.append([compact(t) for t in pdf_pages(pdf, mode)])
        check(len(pages[-1]) == n, 'Paginação divergente')
        doi_ok = doi_ok or b['doi'].casefold() in ' '.join(pages[-1]).casefold()
        titulo_ok = titulo_ok or titulo_normalizado(b['titulo']) in titulo_normalizado(pages[-1][0])
    if not (doi_ok and titulo_ok):
        motivo = '; '.join(x for ok, x in [(doi_ok, 'DOI não localizado no PDF'), (titulo_ok, 'Título não localizado na primeira página')] if not ok)
        check(confirmacao_valida(confirmacao, i, row, pdf, pages), motivo+'; revisão manual')
        if auditoria is not None:
            auditoria.append(dict(id_publicacao=i, motivo=motivo, confirmacao=confirmacao.copy()))
    count = 0
    def evidence(ev, loc):
        nonlocal count
        pg, quote = ev['pagina_pdf'], ev['trecho']
        check(type(pg) is int and 1 <= pg <= n and isinstance(quote, str) and quote.strip(), f'{loc}: página/trecho inválido')
        check(ev['pagina_impressa'] is None or isinstance(ev['pagina_impressa'], str), f'{loc}: página impressa inválida')
        check(ev['local'] is None or isinstance(ev['local'], str), f'{loc}: local inválido')
        for k, mode in enumerate(modes):
            if k == len(pages):
                pages.append([compact(t) for t in pdf_pages(pdf, mode)])
                check(len(pages[-1]) == n, 'Paginação divergente')
            if compact(quote) in pages[k][pg-1]:
                count += 1
                return
        raise ValueError(f'{loc}: trecho não localizado na página {pg}')
    elig = doc['elegibilidade_texto_completo']
    cis = elig['criterios']
    check(set(cis) == CRITERIOS, 'Critérios incompletos')
    for c, v in cis.items():
        check(type(v['nota']) is int and 1 <= v['nota'] <= 7 and v['justificativa'].strip(), c)
        check(v['nota'] == 4 or bool(v['evidencias']), f'{c}: evidência ausente')
        for ev in v['evidencias']:
            evidence(ev, c)
    notes = [v['nota'] for v in cis.values()]
    expected = 'ELEGIVEL_PRELIMINARMENTE' if min(notes) >= 6 else ('NAO_ELEGIVEL_PRELIMINARMENTE' if min(notes) <= 3 else 'ELEGIBILIDADE_INCERTA')
    check(elig['decisao'] == expected, 'Decisão preliminar incompatível com notas')
    if expected != 'ELEGIVEL_PRELIMINARMENTE':
        check(doc['status_extracao'] == 'AGUARDANDO_REVISAO_ELEGIBILIDADE' and not doc['achados'], 'Não extrair candidato incerto/não elegível antes da revisão')
        return n, count, []
    check(doc['status_extracao'] == 'EXTRAIDO_PARA_REVISAO', 'Estado da extração inválido')
    bots = {x['id_chatbot']: x['nome'] for x in doc['chatbots']}
    evals = {x['id_avaliacao']: x for x in doc['avaliacoes']}
    check(len(bots) == len(doc['chatbots']) and len(evals) == len(doc['avaliacoes']), 'IDs de chatbot/avaliação duplicados')
    for a in evals.values():
        check(a['ids_chatbots'] and set(a['ids_chatbots']) <= bots.keys(), 'Avaliação sem chatbot válido')
    ach = doc['achados']
    check(len({a['id_achado'] for a in ach}) == len(ach), 'IDs de achado duplicados')
    check({(a['qp'], a['campo']) for a in ach} == expected_fields, 'Campos V1 ausentes ou desconhecidos')
    result = []
    for a in ach:
        loc = a['id_achado']
        check(loc.startswith(i+'-') and a['id_publicacao'] == i and a['status'] in ESTADOS, loc)
        bot, av = a['id_chatbot'], a['id_avaliacao']
        check((bot is None or bot in bots) and (av is None or av in evals), loc)
        if bot and av:
            check(bot in evals[av]['ids_chatbots'], loc)
        if a['status'] in ('NAO_REPORTADO', 'NAO_APLICAVEL'):
            check(a['valor'] is None and not a['evidencias'] and a['observacao'].strip(), loc)
        else:
            check(a['valor'] is not None, loc)
            if a['status'] in ('REPORTADO', 'NAO_EXPLICITO'):
                check(bool(a['evidencias']), loc)
            if a['status'] == 'NAO_EXPLICITO':
                check(a['valor'] == 'não', loc)
        for ev in a['evidencias']:
            evidence(ev, loc)
        result.append(dict(id_publicacao=i, id_achado=loc, titulo=b['titulo'], doi=b['doi'],
                           modelo=prov['modelo'], esforco=prov['esforco'], qp=a['qp'], campo=a['campo'],
                           id_chatbot=bot, id_avaliacao=av, status=a['status'], valor=a['valor'],
                           paginas_pdf=', '.join(str(x) for x in dict.fromkeys(e['pagina_pdf'] for e in a['evidencias'])),
                           evidencias_json=json.dumps(a['evidencias'], ensure_ascii=False), observacao=a['observacao'],
                           elegibilidade_preliminar=elig['decisao'], elegibilidade_humana='PENDENTE', pdf_sha256=prov['pdf_sha256']))
    return n, count, result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('acao', choices=['listar', 'preparar', 'validar'])
    parser.add_argument('--base', type=Path, default=BASE)
    parser.add_argument('--piloto', action='store_true', help='Valida o piloto; não modifica seus JSONs/CSV originais')
    parser.add_argument('--incluir-id', action='append', default=[], help='Candidato adicional encaminhado pelo pesquisador')
    parser.add_argument('--confirmacoes-bibliograficas', type=Path, default=CONFIRMACOES, help='CSV de confirmações manuais vinculadas ao hash do PDF')
    parser.add_argument('--limite', type=int, help='Máximo de PDFs novos a preparar nesta execução')
    args = parser.parse_args()
    check(args.limite is None or args.limite >= 1, 'Limite inválido')
    cat = catalog(args.base, args.incluir_id)
    pdfs = pdf_index()
    if args.piloto:
        check(PILOTO <= cat.keys(), 'IDs do piloto ausentes da base')
        cat = {i:r for i,r in cat.items() if i in PILOTO}
    source = PILOTO_DIR if args.piloto else ESCALA_DIR
    # Auditoria independente: nunca sobrescrever resultados do piloto nem revisão humana.
    out = Path('resultados/controle_extracao_v1') / ('piloto' if args.piloto else 'escala')
    cols = ['id_publicacao','titulo','doi','url_doi','decisao_triagem','piloto','pdf_local','situacao_pdf']
    csv_out(out/'lista_aquisicao.csv', catalog_rows(cat, pdfs), cols)
    if args.acao == 'listar':
        print(f'{len(cat)} candidatos; {sum(bool(pdfs.get(i)) for i in cat)} com PDF local. {out}/lista_aquisicao.csv')
        return 0
    hashes = instruments()
    expected_fields = fields()
    source_ind = source/'individuais'
    if args.acao == 'preparar':
        check(not args.piloto, 'Preparação em escala é separada do piloto arquivado')
        source_ind.mkdir(parents=True, exist_ok=True)
    confirmacoes = ler_confirmacoes(args.confirmacoes_bibliograficas) if args.acao == 'validar' else {}
    auditoria_bib = []
    issues, records, consolidated = [], [], []
    prepared = 0
    for i, row in cat.items():
        rec = {'id_publicacao':i, 'doi':row['doi'], 'titulo':row['titulo'], 'situacao':'PENDENTE_OBTENCAO', 'paginas':0, 'evidencias':0, 'achados':0, 'modelo':'', 'observacao':''}
        records.append(rec)
        try:
            pdf = choose_pdf(pdfs.get(i, []))
            if not pdf:
                continue
            individual = source_ind/(i+'.json')
            if not args.piloto and i in PILOTO and (PILOTO_DIR/'individuais'/f'{i}.json').exists():
                check(not individual.exists(), 'Resultado do piloto também presente na escala; revisar duplicidade')
                rec['situacao'] = 'PILOTO_PRESERVADO_REVISAR_ANTES_DE_REUSAR'; continue
            if args.acao == 'preparar':
                if individual.exists():
                    rec['situacao'] = 'JSON_EXISTENTE_NAO_REPROCESSAR'; continue
                folder = out/'textos'/i
                meta_path = folder/'metadados.json'
                fingerprint = sha(pdf)
                if meta_path.exists() and (folder/'texto.txt').exists():
                    old = load(meta_path)
                    if old.get('pdf_sha256') == fingerprint and old.get('instrumentos_sha256') == hashes and old.get('texto_sha256') == sha(folder/'texto.txt'):
                        rec['situacao'] = 'PREPARADO'; rec['paginas'] = old['paginas']; continue
                    raise ValueError('Entrada mudou; preservar e revisar a preparação anterior')
                if args.limite is not None and prepared >= args.limite:
                    rec['situacao'] = 'AGUARDA_PREPARACAO'; continue
                pages = pdf_pages(pdf)
                check(bool(''.join(pages).strip()), 'PDF sem texto; inspeção manual necessária')
                # Não truncar nem enviar conteúdo a serviços externos.
                content = '\n'.join(f'=== PÁGINA PDF {j} ===\n{t}' for j,t in enumerate(pages,1))
                write_atomic(folder/'texto.txt', content)
                blank = [j for j,t in enumerate(pages,1) if not t.strip()]
                meta = dict(id_publicacao=i, doi=row['doi'], titulo=row['titulo'], pdf=str(pdf), pdf_sha256=fingerprint, paginas=len(pages), paginas_sem_texto=blank, instrumentos_sha256=hashes, texto_sha256=sha(folder/'texto.txt'), data_utc=utc(), versao_script=VERSION)
                write_atomic(meta_path, dumps(meta))
                rec['situacao'] = 'PREPARADO'; rec['paginas'] = len(pages); prepared += 1
                if blank:
                    rec['observacao'] = 'Páginas sem texto: '+str(blank)+'; inspeção visual necessária'
            else:
                if not individual.exists():
                    rec['situacao'] = 'PENDENTE_EXTRACAO'; continue
                doc = load(individual)
                if doc.get('status_extracao') == 'PENDENCIA_TEXTO':
                    rec['situacao'] = 'PENDENCIA_TEXTO_NAO_VALIDADA'; continue
                bib_doc = []
                n, evid, rows = verify(doc, individual, pdf, row, hashes, expected_fields, confirmacoes.get(i), bib_doc)
                auditoria_bib.extend(bib_doc)
                rec.update(situacao='VALIDADO_TECNICAMENTE' if rows else 'AGUARDA_REVISAO_ELEGIBILIDADE', paginas=n, evidencias=evid, achados=len(rows), modelo=doc['proveniencia']['modelo'])
                if bib_doc:
                    rec['observacao'] = 'Identidade bibliográfica confirmada manualmente; ver auditoria_bibliografica.json'
                consolidated.extend(rows)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.CalledProcessError) as e:
            rec['situacao']='PENDENCIA_TECNICA'; rec['observacao']=str(e); issues.append(i)
    csv_out(out/'controle.csv', records, list(records[0]) if records else ['id_publicacao'])
    if args.acao == 'validar':
        write_atomic(out/'auditoria_bibliografica.json', dumps(auditoria_bib))
        columns = ['id_publicacao','id_achado','titulo','doi','modelo','esforco','qp','campo','id_chatbot','id_avaliacao','status','valor','paginas_pdf','evidencias_json','observacao','elegibilidade_preliminar','elegibilidade_humana','pdf_sha256']
        csv_out(out/'consolidado_tecnico.csv', consolidated, columns)
        for qp in ('QP1','QP2','QP3','QP4','QP5'):
            csv_out(out/(qp+'.csv'), (r for r in consolidated if r['qp']==qp), columns)
    report = dict(versao=VERSION, acao=args.acao, data_utc=utc(), candidatos=len(cat), base_sha256=sha(args.base), instrumentos_sha256=hashes, situacoes=dict(Counter(r['situacao'] for r in records)), paginas=sum(r['paginas'] for r in records), evidencias=sum(r['evidencias'] for r in records), achados=len(consolidated), pendencias=issues, confirmacoes_bibliograficas_utilizadas=len(auditoria_bib), chamadas_llm=0)
    write_atomic(out/'relatorio_tecnico.json', dumps(report))
    print(dumps(report)); print('Saídas:',out)
    return 1 if issues else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (ValueError, KeyError, OSError) as e:
        print('Erro:', e, file=sys.stderr)
        sys.exit(1)
