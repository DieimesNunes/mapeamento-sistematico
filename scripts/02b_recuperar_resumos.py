"""Recuperação exploratória de resumos pela API Crossref, sem triagem científica."""
import argparse
import csv
import hashlib
import json
import re
import time
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

VERSAO = '1.0.1'
RAIZ = Path(__file__).resolve().parents[1]
DISPONIVEL = 'DISPONIVEL_NAO_VALIDADO'
API = 'https://api.crossref.org/works/'
EXTRAS = ['resumo_recuperado', 'fonte_resumo_recuperado', 'status_recuperacao',
          'data_recuperacao_utc', 'titulo_crossref', 'doi_crossref']


def agora():
    return datetime.now(timezone.utc).isoformat()


def normalizar(texto):
    return ' '.join(re.findall(r'\w+', unicodedata.normalize('NFKC', texto).casefold()))


class TextoHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.partes = []

    def handle_data(self, data):
        self.partes.append(data)

    def handle_starttag(self, tag, attrs):
        if tag.split(':')[-1] in ('p', 'title', 'sec', 'br'):
            self.partes.append(' ')

    def handle_endtag(self, tag):
        if tag.split(':')[-1] in ('p', 'title', 'sec'):
            self.partes.append(' ')


def limpar_resumo(valor):
    # Alguns depósitos contêm HTML escapado dentro de JATS/XML.
    # Limita a três passagens e só repete se restarem marcas de tags.
    texto = valor
    for _ in range(3):
        parser = TextoHTML()
        parser.feed(texto)
        parser.close()
        limpo = ' '.join(''.join(parser.partes).split())
        if limpo == texto or not re.search(r'</?[A-Za-z][\w:.-]*(?:\s[^<>]*)?\s*/?>', limpo):
            return limpo
        texto = limpo
    return texto


def consultar(doi, email, timeout):
    url = API + quote(doi, safe='/') + '?' + urlencode({'mailto': email})
    req = Request(url, headers={'User-Agent': f'MSL-Resumo/{VERSAO} (mailto:{email})',
                                'Accept': 'application/json'})
    try:
        with urlopen(req, timeout=timeout) as resposta:
            return 'OK', json.load(resposta)['message']
    except HTTPError as erro:
        return f'HTTP_{erro.code}', {}
    except (URLError, TimeoutError, OSError):
        return 'ERRO_REDE', {}
    except (ValueError, KeyError, TypeError):
        return 'RESPOSTA_INVALIDA', {}


def avaliar(registro, mensagem):
    doi = str(mensagem.get('DOI') or '').strip().casefold()
    titulos = mensagem.get('title') or []
    titulo = str(titulos[0]) if isinstance(titulos, list) and titulos else ''
    bruto = mensagem.get('abstract')
    resumo = limpar_resumo(bruto) if isinstance(bruto, str) else ''
    if doi != registro['doi_normalizado'].strip().casefold():
        status = 'DIVERGENCIA_DOI'
    elif not titulo or normalizar(limpar_resumo(titulo)) != normalizar(limpar_resumo(registro['titulo'])):
        status = 'REVISAR_TITULO'
    elif not resumo:
        status = 'SEM_RESUMO_CROSSREF'
    elif normalizar(resumo) in {'abstract', 'resumo', 'no abstract available', 'abstract not available',
                               'este artigo não possui um resumo', 'no abstract', 'not available'}:
        status = 'MENSAGEM_DE_AUSENCIA_CROSSREF'
    else:
        status = 'RECUPERADO_NAO_VALIDADO'
    # Uma divergência nunca preenche automaticamente o campo de resumo recuperado.
    return status, doi, titulo, resumo if status == 'RECUPERADO_NAO_VALIDADO' else ''


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--entrada', type=Path, default=RAIZ/'resultados'/'registros_deduplicados.csv')
    p.add_argument('--saida', type=Path, default=RAIZ/'resultados'/'piloto_crossref')
    p.add_argument('--email', required=True, help='E-mail de contato enviado somente à Crossref.')
    p.add_argument('--limite', type=int, default=20, help='Máximo de consultas; 0 = todas as elegíveis.')
    p.add_argument('--fonte', help='Opcional: filtrar pela fonte do representante, ex.: CAPES.')
    p.add_argument('--pausa', type=float, default=1.0)
    p.add_argument('--timeout', type=float, default=25.0)
    args = p.parse_args()
    if '@' not in args.email or args.limite < 0 or args.pausa < 1 or args.timeout <= 0:
        p.error('Informe e-mail válido, limite >= 0, pausa >= 1 e timeout positivo.')
    with args.entrada.open(encoding='utf-8-sig', newline='') as f:
        leitor = csv.DictReader(f)
        campos = leitor.fieldnames or []
        registros = list(leitor)
    obrigatorios = {'id_publicacao', 'titulo', 'doi_normalizado', 'status_resumo', 'fonte'}
    if not obrigatorios.issubset(campos) or set(EXTRAS)&set(campos):
        p.error('Use o CSV original gerado pelo script 02, sem colunas de recuperação.')
    if len({r['id_publicacao'] for r in registros}) != len(registros):
        p.error('IDs de publicação repetidos na entrada.')
    args.saida.mkdir(parents=True, exist_ok=True)
    nomes = ['registros_com_resumos.csv', 'auditoria_crossref.jsonl', 'relatorio_recuperacao.json']
    if any((args.saida/n).exists() for n in nomes):
        p.error('A pasta já contém resultados. Escolha outra pasta com --saida.')
    inicio = agora()
    consultas = 0
    interrompido = ''
    with (args.saida/nomes[1]).open('w', encoding='utf-8') as auditoria:
        try:
            for r in registros:
                r.update(dict.fromkeys(EXTRAS, ''))
                if r['status_resumo'] == DISPONIVEL:
                    r['status_recuperacao'] = 'RESUMO_ORIGINAL_PRESERVADO'
                elif not r['doi_normalizado']:
                    r['status_recuperacao'] = 'SEM_DOI'
                elif args.fonte and r['fonte'].casefold() != args.fonte.casefold():
                    r['status_recuperacao'] = 'FORA_FILTRO_PILOTO'
                elif interrompido or (args.limite and consultas >= args.limite):
                    r['status_recuperacao'] = 'NAO_CONSULTADO'
                else:
                    consultas += 1
                    status, mensagem = consultar(r['doi_normalizado'], args.email, args.timeout)
                    data = agora()
                    doi = titulo = resumo = ''
                    if status == 'OK':
                        status, doi, titulo, resumo = avaliar(r, mensagem)
                    r.update(status_recuperacao=status, data_recuperacao_utc=data,
                             titulo_crossref=titulo, doi_crossref=doi,
                             resumo_recuperado=resumo,
                             fonte_resumo_recuperado='Crossref' if resumo else '')
                    auditoria.write(json.dumps({'id_publicacao': r['id_publicacao'],
                        'doi_consultado': r['doi_normalizado'], 'data_utc': data, 'status': status,
                        'doi_retornado': doi, 'titulo_retornado': titulo,
                        'resumo_bruto': mensagem.get('abstract')}, ensure_ascii=False)+'\n')
                    auditoria.flush()
                    print(f"{consultas}: {r['id_publicacao']} — {status}", flush=True)
                    if status in {'HTTP_429', 'HTTP_403', 'HTTP_401', 'HTTP_503'}:
                        interrompido = status
                    if not interrompido:
                        time.sleep(args.pausa)
        except KeyboardInterrupt:
            interrompido = 'INTERROMPIDO_PELO_USUARIO'
    for r in registros:
        for campo in EXTRAS:
            r.setdefault(campo, '')
        if not r['status_recuperacao']:
            r['status_recuperacao'] = 'NAO_CONSULTADO'
    with (args.saida/nomes[0]).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=campos+EXTRAS)
        w.writeheader()
        w.writerows(registros)
    contagens = dict(Counter(r['status_recuperacao'] for r in registros))
    relatorio = {'versao_script': VERSAO, 'inicio_utc': inicio, 'fim_utc': agora(),
                 'sha256_entrada': hashlib.sha256(args.entrada.read_bytes()).hexdigest(),
                 'arquivo_entrada': args.entrada.name, 'servico': 'Crossref REST API',
                 'registros': len(registros), 'limite': args.limite, 'filtro_fonte': args.fonte,
                 'pausa_segundos': args.pausa, 'consultas_iniciadas': consultas,
                 'interrupcao': interrompido, 'status': contagens,
                 'normalizacao_titulo': 'Remoção de marcação HTML/XML (até três passagens), NFKC, casefold e tokenização; DOI exato.',
                 'observacao': 'Resumos originais preservados; recuperados sujeitos a validação; sem exclusão científica.'}
    (args.saida/nomes[2]).write_text(json.dumps(relatorio, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(contagens, ensure_ascii=False, indent=2))
    print('Arquivos gerados em:', args.saida.resolve())


if __name__ == '__main__':
    main()
