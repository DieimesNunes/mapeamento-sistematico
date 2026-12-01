#!/usr/bin/env python3
"""Triagem exploratória assistida por LLM; nenhuma exclusão automática.

Sem --executar: prepara uma amostra e os arquivos locais, sem chamar API.
Com --executar --autorizar-envio: processa apenas registros previamente
avaliados pelo pesquisador e com resumo conferido. Usa Gemini Developer API.
"""
import argparse
import csv
import fcntl
import hashlib
import json
import os
import random
import sys
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

VERSAO = '1.0.0'
RAIZ = Path(__file__).resolve().parents[1]
MODELO = 'gemini-3.5-flash-lite'
CLASSES = {'POTENCIALMENTE_ELEGIVEL', 'INCONCLUSIVO', 'NAO_ELEGIVEL'}
VALORES = {'ATENDE', 'NAO_ATENDE', 'INSUFICIENTE'}
CIS = ['CI1', 'CI2', 'CI3']
CES = {'CE1', 'CE2', 'CE3', 'CE4'}
CAMPOS = ['classificacao', *CIS, 'criterios_exclusao', 'justificativa',
          'evidencias', 'informacoes_insuficientes']
CONFIG = {'response_mime_type': 'application/json', 'temperature': 0.0,
          'max_output_tokens': 2048}
METADADOS = ['id_publicacao', 'titulo', 'doi_normalizado', 'resumo_para_triagem',
             'fonte_resumo_triagem']
HUMANOS = ['resumo_conferido', 'classificacao_humana', 'justificativa_humana']
AUSENCIAS = {'abstract', 'resumo', 'no abstract available', 'abstract not available',
             'este artigo não possui um resumo', 'este artigo não possui resumo',
             'no abstract', 'not available', 'sem resumo'}


def agora():
    return datetime.now(timezone.utc).isoformat()


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def jdump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


def salvar_json(path, obj):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temp.replace(path)


def salvar_csv(path, campos, linhas):
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        w.writerows(linhas)
    temp.replace(path)


def ler_csv(path, obrigatorios):
    with path.open(encoding='utf-8-sig', newline='') as f:
        leitor = csv.DictReader(f)
        if not set(obrigatorios).issubset(leitor.fieldnames or []):
            raise ValueError(f'Colunas obrigatórias ausentes em {path.name}.')
        rows = list(leitor)
    ids = [r.get('id_publicacao', '') for r in rows]
    if any(not i for i in ids) or len(ids) != len(set(ids)):
        raise ValueError(f'IDs vazios ou duplicados em {path.name}.')
    return rows


def tem_resumo(r):
    s = r['resumo_para_triagem'].strip()
    return bool(s and s.casefold().rstrip('.').strip() not in AUSENCIAS)


def preparar_amostra(registros, quantidade, semente, ids):
    disponiveis = {r['id_publicacao']: r for r in registros if tem_resumo(r) and r['titulo'].strip()}
    if ids:
        if len(ids) != len(set(ids)) or any(i not in disponiveis for i in ids):
            raise ValueError('IDs repetidos, inexistentes ou sem título/resumo utilizável.')
        escolhidos = ids
    else:
        if quantidade > len(disponiveis):
            raise ValueError('Amostra maior que o conjunto com título e resumo.')
        escolhidos = random.Random(semente).sample(sorted(disponiveis), quantidade)
    return [{k: disponiveis[i][k] for k in METADADOS} for i in escolhidos]


def validar_resposta(texto, registro):
    obj = json.loads(texto)
    if not isinstance(obj, dict) or set(obj) != set(CAMPOS):
        raise ValueError('Campos JSON divergentes do prompt.')
    if not isinstance(obj['classificacao'], str) or obj['classificacao'] not in CLASSES:
        raise ValueError('Classificação inválida.')
    if any(not isinstance(obj[k], str) or obj[k] not in VALORES for k in CIS):
        raise ValueError('Valor CI inválido.')
    for k in ('criterios_exclusao', 'evidencias', 'informacoes_insuficientes'):
        if not isinstance(obj[k], list) or any(not isinstance(x, str) or not x.strip() for x in obj[k]):
            raise ValueError(f'Lista inválida: {k}.')
    if not set(obj['criterios_exclusao']).issubset(CES):
        raise ValueError('Critério de exclusão não aplicável à triagem.')
    if not isinstance(obj['justificativa'], str) or not obj['justificativa'].strip():
        raise ValueError('Justificativa ausente.')
    if not obj['evidencias']:
        raise ValueError('Evidências ausentes.')
    if any(e not in registro['titulo'] and e not in registro['resumo_para_triagem'] for e in obj['evidencias']):
        raise ValueError('Evidência não encontrada literalmente na entrada.')
    classe = obj['classificacao']
    exclusoes = set(obj['criterios_exclusao'])
    if classe == 'POTENCIALMENTE_ELEGIVEL' and (exclusoes or any(obj[k] != 'ATENDE' for k in CIS)):
        raise ValueError('Inconsistência entre classificação e critérios.')
    if classe == 'NAO_ELEGIVEL' and not exclusoes:
        raise ValueError('Não elegível sem critério de exclusão.')
    if classe == 'INCONCLUSIVO' and (exclusoes or 'INSUFICIENTE' not in [obj[k] for k in CIS]):
        raise ValueError('Classificação inconclusiva inconsistente.')
    for ci, ce in zip(CIS, ['CE1', 'CE2', 'CE3']):
        if (ce in exclusoes and obj[ci] != 'NAO_ATENDE') or (obj[ci] == 'NAO_ATENDE' and ce not in exclusoes and not (ci == 'CI1' and 'CE4' in exclusoes)):
            raise ValueError(f'Inconsistência {ci}/{ce}.')
    return obj


class Gemini:
    """Adaptador isolado: outros provedores poderão implementar gerar()."""
    def __init__(self, modelo):
        from google import genai
        from google.genai import types
        chave = os.environ.get('GEMINI_API_KEY', '').strip()
        if not chave:
            raise ValueError('GEMINI_API_KEY não configurada neste terminal.')
        self.modelo = modelo
        self.client = genai.Client(api_key=chave, vertexai=False,
            http_options=types.HttpOptions(timeout=90000,
                retry_options=types.HttpRetryOptions(attempts=1)))

    def gerar(self, entrada):
        r = self.client.models.generate_content(model=self.modelo, contents=entrada, config=CONFIG)
        # Não registrar cabeçalhos HTTP nem credenciais.
        raw = r.model_dump(mode='json', exclude={'sdk_http_response'})
        usage = r.usage_metadata
        return {'modelo_retornado': r.model_version, 'texto': r.text or '',
                'resposta_sdk': raw,
                'tokens_entrada': getattr(usage, 'prompt_token_count', None),
                'tokens_saida': getattr(usage, 'candidates_token_count', None),
                'tokens_raciocinio': getattr(usage, 'thoughts_token_count', None),
                'tokens_total': getattr(usage, 'total_token_count', None)}


def anexar(path, evento):
    with path.open('a', encoding='utf-8') as f:
        f.write(jdump(evento) + '\n')
        f.flush()
        os.fsync(f.fileno())


def ler_log(path):
    if not path.exists():
        return []
    with path.open(encoding='utf-8') as f:
        return [json.loads(linha) for linha in f if linha.strip()]


def resumir(saida, amostra, eventos, humanos, interrupcao):
    ultimos = {e['id_publicacao']: e for e in eventos}
    saidas = []
    for r in amostra:
        i = r['id_publicacao']
        e = ultimos.get(i, {})
        status = e.get('status', 'PENDENTE')
        obj = e.get('classificacao_llm', {}) if status == 'OK' else {}
        linha = {k: r[k] for k in METADADOS if k != 'resumo_para_triagem'}
        linha.update(status_triagem=status, modelo_retornado=e.get('modelo_retornado'),
                     data_utc=e.get('data_utc'), tokens_entrada=e.get('tokens_entrada'),
                     tokens_saida=e.get('tokens_saida'), tokens_raciocinio=e.get('tokens_raciocinio'),
                     tokens_total=e.get('tokens_total'), tempo_segundos=e.get('tempo_segundos'),
                     motivo_revisao=e.get('motivo_revisao', ''))
        for k in CAMPOS:
            v = obj.get(k, '')
            linha['llm_' + k] = jdump(v) if isinstance(v, list) else v
        # A decisão humana permanece somente no arquivo separado.
        saidas.append(linha)
    salvar_csv(saida/'triagem_llm.csv', list(saidas[0]), saidas)
    resultados = [e for e in eventos if e['status'] != 'INICIADA']
    rel = {'versao_script': VERSAO, 'data_utc': agora(), 'amostra': len(amostra),
           'status': dict(Counter(r['status_triagem'] for r in saidas)),
           'classificacoes_llm_validas': dict(Counter(r['llm_classificacao'] for r in saidas if r['status_triagem']=='OK')),
           'tentativas_registradas': sum(e['status']=='INICIADA' for e in eventos),
           'tokens_total_conhecido': sum(e.get('tokens_total') or 0 for e in resultados),
           'respostas_sem_contagem': sum(e.get('tokens_total') is None for e in resultados),
           'tentativas_sem_resultado': sum(e['status']=='INICIADA' for e in ultimos.values()),
           'referencias_humanas_prontas': len(humanos), 'interrupcao': interrupcao,
           'observacao': 'Resultados exploratórios; não excluem estudos. Tokens de falhas/interrupções podem não estar disponíveis.'}
    salvar_json(saida/'relatorio_triagem.json', rel)
    print(json.dumps(rel, ensure_ascii=False, indent=2))


def humanos_prontos(path, amostra):
    rows = ler_csv(path, METADADOS + HUMANOS)
    origem = {r['id_publicacao']: r for r in amostra}
    if set(origem) != {r['id_publicacao'] for r in rows}:
        raise ValueError('IDs da referência humana não correspondem à amostra.')
    prontos = {}
    for r in rows:
        i = r['id_publicacao']
        if any(r[k] != origem[i][k] for k in METADADOS):
            raise ValueError(f'Metadados alterados na referência humana: {i}.')
        if (r['resumo_conferido'].strip().upper() == 'SIM' and
            r['classificacao_humana'].strip() in CLASSES and r['justificativa_humana'].strip()):
            prontos[i] = r
    return prontos


def executar(args):
    registros = ler_csv(args.entrada, METADADOS)
    prompt = args.prompt.read_text(encoding='utf-8').strip()
    if not prompt:
        raise ValueError('O prompt está vazio.')
    amostra = preparar_amostra(registros, args.amostra, args.semente, args.ids)
    manifesto = {'versao_script': VERSAO, 'sha256_script': sha(Path(__file__)),
                 'sha256_entrada': sha(args.entrada), 'sha256_prompt': sha(args.prompt),
                 'provedor': 'gemini', 'modelo_solicitado': args.modelo, 'config': CONFIG,
                 'sdk': 'google-genai', 'versao_sdk': version('google-genai'),
                 'amostragem': 'IDs indicados' if args.ids else 'aleatória exploratória com semente',
                 'semente': args.semente, 'ids': [r['id_publicacao'] for r in amostra],
                 'registros_entrada': len(registros), 'sem_resumo_utilizavel': sum(not tem_resumo(r) for r in registros),
                 'politica': 'Sem busca externa, sem PDF, sem exclusão automática; decisão humana separada.'}
    pasta = args.saida
    mpath = pasta/'manifesto.json'
    log = pasta/'auditoria_triagem.jsonl'
    ref = pasta/'avaliacao_humana.csv'
    if mpath.exists():
        if json.loads(mpath.read_text(encoding='utf-8')) != manifesto:
            raise ValueError('Entrada, prompt, código, SDK, modelo ou amostra mudou. Use outra pasta --saida.')
        if not ref.exists() or not (pasta/'prompt_utilizado.txt').exists():
            raise ValueError('Execução incompleta: arquivos de referência ausentes. Preserve a pasta e use outra saída.')
        if (pasta/'prompt_utilizado.txt').read_bytes() != args.prompt.read_bytes():
            raise ValueError('Cópia do prompt alterada.')
    else:
        if any(p.exists() for p in (log, ref, pasta/'triagem_llm.csv', pasta/'prompt_utilizado.txt', pasta/'relatorio_triagem.json')):
            raise ValueError('Pasta contém resultados sem manifesto. Use outra saída.')
        salvar_csv(ref, METADADOS+HUMANOS, [dict(r, **dict.fromkeys(HUMANOS, '')) for r in amostra])
        (pasta/'prompt_utilizado.txt').write_bytes(args.prompt.read_bytes())
        salvar_json(mpath, manifesto)
    eventos = ler_log(log)
    humanos = humanos_prontos(ref, amostra)
    interrupcao = ''
    if not args.executar:
        resumir(pasta, amostra, eventos, humanos, 'PREPARACAO_LOCAL_SEM_API')
        print('Amostra preparada. Nenhuma chamada à LLM nesta execução.')
        print('Preencha a avaliação humana e confira os resumos antes do envio.')
        return
    if not args.autorizar_envio:
        raise ValueError('Confirme permissão de envio dos textos à API com --autorizar-envio.')
    # Preserva a referência prévia para evitar mudar a resposta humana após ver a LLM.
    for e in eventos:
        i = e['id_publicacao']
        if e['status'] == 'INICIADA' and e.get('referencia_humana_local') != {k: humanos.get(i, {}).get(k) for k in HUMANOS}:
            raise ValueError(f'Referência humana alterada após consulta: {i}. Preserve a original ou use outra saída.')
    ultimos = {e['id_publicacao']: e for e in eventos}
    pendentes = [r for r in amostra if r['id_publicacao'] in humanos and r['id_publicacao'] not in ultimos]
    falhos = [r for r in amostra if r['id_publicacao'] in humanos and r['id_publicacao'] in ultimos and ultimos[r['id_publicacao']]['status'] != 'OK']
    if args.repetir_falhas:
        pendentes = falhos + pendentes
    if not pendentes:
        resumir(pasta, amostra, eventos, humanos, 'SEM_REGISTROS_PRONTOS_OU_PENDENTES')
        if falhos:
            print('Existem falhas; examine a auditoria antes de usar --repetir-falhas.')
        return
    cliente = Gemini(args.modelo)
    for r in pendentes[:args.limite]:
        i = r['id_publicacao']
        # Nunca enviar a classificação humana, DOI, autores ou chave de API.
        entrada = prompt + '\n\nREGISTRO BIBLIOGRAFICO:\n' + jdump({'titulo': r['titulo'], 'resumo': r['resumo_para_triagem']})
        evento = {'id_publicacao': i, 'id_tentativa': str(uuid.uuid4()), 'status': 'INICIADA',
                  'data_utc': agora(), 'entrada_enviada': entrada,
                  'modelo_solicitado': args.modelo,
                  'referencia_humana_local': {k: humanos[i][k] for k in HUMANOS},
                  'referencia_humana_sha256': hashlib.sha256(jdump({k: humanos[i][k] for k in HUMANOS}).encode()).hexdigest()}
        anexar(log, evento)
        eventos.append(evento)
        inicio = time.monotonic()
        final = dict(evento, data_utc=agora())
        try:
            final.update(cliente.gerar(entrada))
            try:
                final['classificacao_llm'] = validar_resposta(final['texto'], r)
                final['status'] = 'OK'
            except (ValueError, TypeError, KeyError) as exc:
                final.update(status='REVISAR_RESPOSTA', motivo_revisao=str(exc) if not isinstance(exc, json.JSONDecodeError) else 'JSON inválido')
        except KeyboardInterrupt:
            final.update(status='INTERROMPIDA', motivo_revisao='Consulta interrompida; consumo desconhecido.')
        except Exception as exc:
            codigo = getattr(exc, 'code', None)
            # Não imprimir a exceção bruta: ela pode conter informações sensíveis.
            final.update(status='ERRO_API', motivo_revisao=f'{type(exc).__name__}; código {codigo if isinstance(codigo, int) else "indisponível"}')
        final.update(data_utc=agora(), tempo_segundos=round(time.monotonic()-inicio, 3))
        anexar(log, final)
        eventos.append(final)
        print(f"{i}: {final['status']} — {final.get('classificacao_llm', {}).get('classificacao', '')} — tokens: {final.get('tokens_total')}", flush=True)
        if final['status'] != 'OK':
            interrupcao = final['status']
            break
        time.sleep(args.pausa)
    resumir(pasta, amostra, eventos, humanos, interrupcao)
    print('Resultados em:', pasta.resolve())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--entrada', type=Path, default=RAIZ/'resultados'/'openalex_completo'/'registros_com_resumos.csv')
    p.add_argument('--prompt', type=Path, default=RAIZ/'prompts'/'triagem_v1.txt')
    p.add_argument('--saida', type=Path, default=RAIZ/'resultados'/'piloto_triagem_v1')
    p.add_argument('--provedor', choices=['gemini'], default='gemini')
    p.add_argument('--modelo', default=MODELO)
    p.add_argument('--amostra', type=int, default=20)
    p.add_argument('--semente', type=int, default=42)
    p.add_argument('--ids', nargs='+', help='IDs explícitos em vez da amostra aleatória.')
    p.add_argument('--limite', type=int, default=5, help='Máximo de consultas por execução (1 a 20).')
    p.add_argument('--pausa', type=float, default=5.0, help='Segundos entre consultas, mínimo 5.')
    p.add_argument('--executar', action='store_true', help='Faz chamadas à API; sem esta opção, só prepara.')
    p.add_argument('--autorizar-envio', action='store_true', help='Confirma permissão para envio de títulos e resumos à API externa.')
    p.add_argument('--repetir-falhas', action='store_true', help='Repete tentativas falhas após revisão; pode consumir nova cota.')
    args = p.parse_args()
    if not 1 <= args.amostra <= 100 or not 1 <= args.limite <= 20 or not 5 <= args.pausa <= 3600:
        p.error('Amostra 1–100, limite 1–20, pausa 5–3600 segundos.')
    if args.ids and len(args.ids) > 100:
        p.error('Máximo de 100 IDs nesta versão piloto.')
    if args.executar and args.modelo != MODELO:
        p.error('Esta versão executa apenas o modelo já testado; outros modelos exigem revisão das configurações e cotas.')
    args.saida.mkdir(parents=True, exist_ok=True)
    try:
        with (args.saida/'.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            executar(args)
    except KeyboardInterrupt:
        print('\nInterrompido. Consulte a auditoria antes de retomar.', file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        print(f'Erro: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
