"""Enriquece a base Crossref com resumos do OpenAlex, sem substituir campos originais."""
import argparse
import csv
import getpass
import hashlib
import html
import json
import os
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

VERSAO = '1.0.0'
RAIZ = Path(__file__).resolve().parents[1]
EXTRAS = ['resumo_openalex', 'status_openalex', 'id_openalex', 'doi_openalex',
          'titulo_openalex', 'data_openalex_utc', 'resumo_para_triagem', 'fonte_resumo_triagem']
AUSENCIAS = {'abstract', 'resumo', 'no abstract available', 'abstract not available',
             'este artigo não possui um resumo', 'no abstract', 'not available'}


def agora():
    return datetime.now(timezone.utc).isoformat()


def normalizar(s):
    s = html.unescape(s or '')
    s = re.sub(r'</?[A-Za-z][\w:.-]*(?:\s[^<>]*)?\s*/?>', '', s)
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', s).casefold()))


def doi_normalizado(s):
    return re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', (s or '').strip(), flags=re.I).casefold()


def reconstruir(indice):
    """Reordena os tokens pelas posições. Não preenche lacunas nem inventa palavras."""
    if indice is None or indice == {}:
        return ''
    if not isinstance(indice, dict):
        raise ValueError('Índice inválido')
    posicoes = {}
    for palavra, indices in indice.items():
        if not isinstance(palavra, str) or not isinstance(indices, list):
            raise ValueError('Índice inválido')
        for pos in indices:
            if type(pos) is not int or pos < 0 or pos in posicoes:
                raise ValueError('Posição inválida ou repetida')
            posicoes[pos] = palavra
    if sorted(posicoes) != list(range(len(posicoes))):
        raise ValueError('Índice com lacunas')
    return ' '.join(' '.join(posicoes[i] for i in range(len(posicoes))).split())


def consultar(doi, chave, timeout):
    params = {'select': 'id,doi,title,abstract_inverted_index'}
    if chave:
        params['api_key'] = chave
    url = 'https://api.openalex.org/works/doi:' + quote(doi, safe='/') + '?' + urlencode(params)
    req = Request(url, headers={'Accept': 'application/json', 'User-Agent': 'MSL-OpenAlex/1.0.0'})
    try:
        with urlopen(req, timeout=timeout) as resposta:
            objeto = json.load(resposta)
            return ('OK', objeto) if isinstance(objeto, dict) else ('RESPOSTA_INVALIDA', {})
    except HTTPError as e:
        return f'HTTP_{e.code}', {}
    except (URLError, TimeoutError, OSError):
        return 'ERRO_REDE', {}
    except (ValueError, TypeError):
        return 'RESPOSTA_INVALIDA', {}


def avaliar(r, obj):
    if doi_normalizado(obj.get('doi')) != doi_normalizado(r['doi_normalizado']):
        return 'DIVERGENCIA_DOI', ''
    if not obj.get('title') or normalizar(obj['title']) != normalizar(r['titulo']):
        return 'REVISAR_TITULO', ''
    try:
        resumo = reconstruir(obj.get('abstract_inverted_index'))
    except (ValueError, TypeError):
        return 'INDICE_INVALIDO', ''
    if not resumo:
        return 'SEM_RESUMO_OPENALEX', ''
    if normalizar(resumo) in AUSENCIAS:
        return 'MENSAGEM_DE_AUSENCIA_OPENALEX', ''
    return 'RECUPERADO_NAO_VALIDADO', resumo


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--entrada', type=Path, default=RAIZ/'resultados'/'crossref_completo'/'registros_com_resumos.csv')
    p.add_argument('--saida', type=Path, default=RAIZ/'resultados'/'piloto_openalex')
    p.add_argument('--limite', type=int, default=20, help='0 = todos os DOI elegíveis')
    p.add_argument('--pausa', type=float, default=1.0)
    p.add_argument('--timeout', type=float, default=25.0)
    p.add_argument('--sem-chave', action='store_true', help='Consultar sem autenticação, sujeito aos limites públicos')
    args = p.parse_args()
    if args.limite < 0 or args.pausa < 1 or args.timeout <= 0:
        p.error('Limite >= 0, pausa >= 1 e timeout positivo.')
    with args.entrada.open(encoding='utf-8-sig', newline='') as f:
        leitor = csv.DictReader(f)
        campos = leitor.fieldnames or []
        registros = list(leitor)
    obrigatorios = {'id_publicacao', 'titulo', 'doi_normalizado', 'resumo', 'resumo_recuperado', 'status_recuperacao'}
    if not obrigatorios.issubset(campos) or set(EXTRAS)&set(campos):
        p.error('Use a saída da Crossref, ainda sem colunas OpenAlex.')
    if len({r['id_publicacao'] for r in registros}) != len(registros):
        p.error('IDs duplicados na entrada.')
    nomes = ['registros_com_resumos.csv', 'auditoria_openalex.jsonl', 'relatorio_recuperacao.json']
    if any((args.saida/n).exists() for n in nomes):
        p.error('Saída existente; escolha outra pasta para preservar a auditoria.')
    chave = '' if args.sem_chave else (os.environ.get('OPENALEX_API_KEY') or getpass.getpass('Chave OpenAlex (entrada oculta; Enter para consulta pública): ')).strip()
    args.saida.mkdir(parents=True, exist_ok=True)
    inicio, consultas, interrupcao = agora(), 0, ''
    for r in registros:
        r.update(dict.fromkeys(EXTRAS, ''))
        if r['status_recuperacao'] == 'RESUMO_ORIGINAL_PRESERVADO':
            r.update(status_openalex='RESUMO_JA_DISPONIVEL', resumo_para_triagem=r['resumo'], fonte_resumo_triagem='ORIGINAL')
        elif r['status_recuperacao'] == 'RECUPERADO_NAO_VALIDADO':
            r.update(status_openalex='RESUMO_JA_DISPONIVEL', resumo_para_triagem=r['resumo_recuperado'], fonte_resumo_triagem='CROSSREF')
        elif not r['doi_normalizado'].strip():
            r['status_openalex'] = 'SEM_DOI'
        else:
            r['status_openalex'] = 'NAO_CONSULTADO'
    with (args.saida/nomes[1]).open('w', encoding='utf-8') as log:
        try:
            for r in registros:
                if r['status_openalex'] != 'NAO_CONSULTADO':
                    continue
                if args.limite and consultas >= args.limite:
                    break
                consultas += 1
                data = agora()
                status, obj = consultar(r['doi_normalizado'], chave, args.timeout)
                resumo = ''
                if status == 'OK':
                    status, resumo = avaliar(r, obj)
                r.update(status_openalex=status, resumo_openalex=resumo, id_openalex=str(obj.get('id') or ''),
                         doi_openalex=str(obj.get('doi') or ''), titulo_openalex=str(obj.get('title') or ''), data_openalex_utc=data)
                if resumo:
                    r.update(resumo_para_triagem=resumo, fonte_resumo_triagem='OPENALEX')
                log.write(json.dumps({'id_publicacao': r['id_publicacao'], 'doi_consultado': r['doi_normalizado'], 'data_utc': data, 'status': status, 'resposta': obj}, ensure_ascii=False)+'\n')
                log.flush()
                print(f"{consultas}: {r['id_publicacao']} — {status}", flush=True)
                if status in {'HTTP_401','HTTP_403','HTTP_429','ERRO_REDE','RESPOSTA_INVALIDA'} or status.startswith('HTTP_5'):
                    interrupcao = status
                    break
                time.sleep(args.pausa)
        except KeyboardInterrupt:
            interrupcao = 'INTERROMPIDO_PELO_USUARIO'
    with (args.saida/nomes[0]).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=campos+EXTRAS)
        w.writeheader()
        w.writerows(registros)
    relatorio = {'versao_script': VERSAO, 'inicio_utc': inicio, 'fim_utc': agora(),
                 'arquivo_entrada': args.entrada.name, 'sha256_entrada': hashlib.sha256(args.entrada.read_bytes()).hexdigest(),
                 'servico': 'OpenAlex REST API', 'autenticado': bool(chave), 'limite': args.limite, 'pausa_segundos': args.pausa,
                 'registros': len(registros), 'consultas_iniciadas': consultas, 'interrupcao': interrupcao,
                 'status': dict(Counter(r['status_openalex'] for r in registros)),
                 'resumos_para_triagem_por_fonte': dict(Counter(r['fonte_resumo_triagem'] or 'INDISPONIVEL' for r in registros)),
                 'observacao': 'DOI e título normalizado devem corresponder; resumos não validados; nenhuma exclusão científica.'}
    (args.saida/nomes[2]).write_text(json.dumps(relatorio, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(relatorio['status'], ensure_ascii=False, indent=2))
    print('Arquivos gerados em:', args.saida.resolve())


if __name__ == '__main__':
    main()
