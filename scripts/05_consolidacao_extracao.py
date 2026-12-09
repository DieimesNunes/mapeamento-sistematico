#!/usr/bin/env python3
"""Consolidação preliminar local da extração V1 (Python >= 3.10).
Execute da raiz do projeto. Revalida piloto e escala com 04_extracao.py.
Não chama LLM, não aprova estudos, não modifica JSONs ou planilhas humanas.
"""
import csv
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

VERSION = '1.0.0'
ROOT = Path('resultados/controle_extracao_v1')
SOURCES = {'piloto': Path('resultados/piloto_extracao_v1/individuais'),
           'escala': Path('resultados/extracao_completa_v1/individuais')}
PILOT_FLAG = 'PILOTO_PRESERVADO_REVISAR_ANTES_DE_REUSAR'
VALID = {'VALIDADO_TECNICAMENTE', 'AGUARDA_REVISAO_ELEGIBILIDADE'}
CIS = ('CI1', 'CI2', 'CI3', 'CI4')


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def csv_read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def csv_write(path, rows, cols):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def unique(rows, key):
    result = {r[key]: r for r in rows}
    require(len(result) == len(rows), 'Duplicidade em '+key)
    return result


def norm(s):
    return ' '.join(s.split()).casefold()


def count_evidence(doc):
    return (sum(len(c['evidencias']) for c in doc['elegibilidade_texto_completo']['criterios'].values())
            + sum(len(a['evidencias']) for a in doc['achados']))


def assemble(root=ROOT, sources=SOURCES, output_parent=Path('resultados/consolidacao_extracao_v1')):
    reports, controls, findings, cols, input_hashes = {}, {}, {}, {}, {}
    for origin in ('piloto', 'escala'):
        folder = root/origin
        files = [folder/n for n in ('controle.csv', 'consolidado_tecnico.csv', 'relatorio_tecnico.json')]
        input_hashes.update({str(f): sha(f) for f in files})
        cc, cr = csv_read(files[0]); ac, ar = csv_read(files[1]); report = load(files[2])
        require(report['acao'] == 'validar' and not report['pendencias'], f'{origin}: validação ausente ou com pendências')
        require(report['candidatos'] == len(cr), f'{origin}: número de candidatos divergente')
        require(report['situacoes'] == dict(Counter(r['situacao'] for r in cr)), f'{origin}: situações divergentes')
        for k in ('paginas', 'evidencias', 'achados'):
            require(sum(int(r[k]) for r in cr) == report[k], f'{origin}: total divergente de {k}')
        require(report['achados'] == len(ar), f'{origin}: total de registros divergente')
        reports[origin] = report; controls[origin] = unique(cr, 'id_publicacao')
        findings[origin] = ar; cols[origin] = (cc, ac)
    p, e = reports['piloto'], reports['escala']
    require(p['instrumentos_sha256'] == e['instrumentos_sha256'] and p['base_sha256'] == e['base_sha256'], 'Bases ou instrumentos incompatíveis')
    require(cols['piloto'] == cols['escala'], 'Esquemas de CSV incompatíveis')
    pc, ec = controls['piloto'], controls['escala']
    require(set(pc) == {i for i,r in ec.items() if r['situacao'] == PILOT_FLAG}, 'Piloto incompatível com o controle em escala')
    require(all(r['situacao'] in VALID for r in pc.values()), 'Piloto não integralmente validado')
    eligibility, all_control, all_findings = [], [], []
    for origin in ('piloto','escala'):
        per_id = {}
        for row in findings[origin]:
            per_id.setdefault(row['id_publicacao'], []).append(row)
        for i, row in controls[origin].items():
            if origin == 'escala' and i in pc:
                require(i not in per_id, f'{i}: achados duplicados entre piloto e escala')
                continue
            reviewed = row['situacao'] in VALID
            flag = 'REVISAR_REUSO_PILOTO' if origin == 'piloto' else 'EXTRACAO_EM_ESCALA'
            all_control.append(dict(row, origem=origin, condicao_reuso=flag, decisao_humana='PENDENTE'))
            rows = per_id.pop(i, [])
            require(len(rows) == int(row['achados']), f'{i}: contagem de achados divergente')
            if not reviewed:
                require(not rows, f'{i}: registros sem validação')
                continue
            path = sources[origin]/f'{i}.json'; doc = load(path)
            input_hashes[str(path)] = sha(path)
            prov = doc['proveniencia']; b = doc['bibliografia']; elig = doc['elegibilidade_texto_completo']
            require(doc['id_publicacao'] == i and norm(b['doi']) == norm(row['doi']) and norm(b['titulo']) == norm(row['titulo']), f'{i}: identidade divergente')
            require(prov['instrumentos_sha256'] == e['instrumentos_sha256'], f'{i}: instrumentos divergentes')
            require(doc['elegibilidade_humana'] == 'PENDENTE', f'{i}: resultado original contém avaliação humana')
            require(count_evidence(doc) == int(row['evidencias']), f'{i}: evidências divergentes')
            require(set(elig['criterios']) == set(CIS), f'{i}: critérios incompletos')
            by = unique(rows,'id_achado'); da = unique(doc['achados'],'id_achado')
            require(by.keys() == da.keys(), f'{i}: IDs de achados divergentes')
            for aid, a in da.items():
                r = by[aid]
                for k in ('qp','campo','id_chatbot','id_avaliacao','status','valor','observacao'):
                    require(r[k] == ('' if a[k] is None else str(a[k])), f'{aid}: {k} divergente')
                require(json.loads(r['evidencias_json']) == a['evidencias'], f'{aid}: evidências divergentes')
                require(r['pdf_sha256'] == prov['pdf_sha256'] and r['modelo'] == prov['modelo'] and r['esforco'] == prov['esforco'], f'{aid}: proveniência divergente')
                require(r['elegibilidade_preliminar'] == elig['decisao'] and r['elegibilidade_humana'] == 'PENDENTE', f'{aid}: elegibilidade divergente')
                all_findings.append(dict(r, origem=origin, condicao_reuso=flag))
            for ci in CIS:
                c = elig['criterios'][ci]
                eligibility.append(dict(id_publicacao=i, titulo=b['titulo'], doi=b['doi'], origem=origin,
                    condicao_reuso=flag, criterio=ci, nota_ia=c['nota'], justificativa_ia=c['justificativa'],
                    evidencias_json=json.dumps(c['evidencias'],ensure_ascii=False), decisao_preliminar=elig['decisao'], decisao_humana='PENDENTE'))
        require(not per_id, f'{origin}: registros fora do controle')
    require(len(unique(all_control,'id_publicacao')) == len(ec), 'Total de candidatos consolidado divergente')
    unique(all_findings,'id_achado')
    require(len(all_findings) == p['achados'] + e['achados'], 'Total de achados consolidado divergente')
    all_control.sort(key=lambda r:r['id_publicacao']); all_findings.sort(key=lambda r:(r['id_publicacao'],r['id_achado'])); eligibility.sort(key=lambda r:(r['id_publicacao'],r['criterio']))
    stamp = datetime.now(timezone.utc)
    output = output_parent/stamp.strftime('%Y%m%dT%H%M%S%fZ')
    output.mkdir(parents=True, exist_ok=False)
    cc, ac = cols['escala']; ac = ac+['origem','condicao_reuso']
    ec_cols = ['id_publicacao','titulo','doi','origem','condicao_reuso','criterio','nota_ia','justificativa_ia','evidencias_json','decisao_preliminar','decisao_humana']
    csv_write(output/'controle_consolidado.csv',all_control,cc+['origem','condicao_reuso','decisao_humana'])
    csv_write(output/'elegibilidade_preliminar.csv',eligibility,ec_cols)
    csv_write(output/'consolidado_preliminar.csv',all_findings,ac)
    for qp in ('QP1','QP2','QP3','QP4','QP5'):
        csv_write(output/f'{qp}.csv',[r for r in all_findings if r['qp']==qp],ac)
    summary = dict(versao=VERSION, data_utc=stamp.isoformat(), natureza='PRELIMINAR; NAO REPRESENTA INCLUSAO DEFINITIVA',
        candidatos=len(all_control), analisados=len(eligibility)//4, piloto_revisar_reuso=len(pc),
        situacoes=dict(Counter(r['situacao'] for r in all_control)), paginas=sum(int(r['paginas']) for r in all_control),
        evidencias=sum(int(r['evidencias']) for r in all_control), registros_extracao=len(all_findings),
        registros_por_qp=dict(Counter(r['qp'] for r in all_findings)), registros_por_status=dict(Counter(r['status'] for r in all_findings)),
        instrumentos_sha256=e['instrumentos_sha256'], base_sha256=e['base_sha256'], entradas_sha256=input_hashes, chamadas_llm=0)
    (output/'relatorio_consolidacao.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return output, summary


def main():
    for args in (['validar','--piloto'], ['validar']):
        subprocess.run([sys.executable,'scripts/04_extracao.py',*args],check=True)
    output, s = assemble()
    print(f"Consolidado preliminar: {s['analisados']}/{s['candidatos']} analisados, {s['registros_extracao']} registros, {s['evidencias']} evidências")
    print('Saídas:',output)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, TypeError, subprocess.CalledProcessError) as exc:
        print('Consolidação interrompida:',exc,file=sys.stderr)
        sys.exit(1)
