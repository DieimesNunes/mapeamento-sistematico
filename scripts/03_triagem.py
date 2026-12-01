#!/usr/bin/env python3
"""Triagem exploratória assistida por LLM; nenhuma exclusão automática.
A LLM avalia quatro CIs; o Python calcula a classificação preliminar.
Respostas individuais inválidas são registradas e o processamento continua.

Sem --executar: prepara uma amostra e os arquivos locais, sem chamar API.
Com --executar --autorizar-envio: processa apenas registros previamente
avaliados pelo pesquisador e com resumo conferido. Suporta Gemini, Groq e OpenAI.
--piloto-tecnico permite teste exploratório sem avaliação humana prévia,
em uma saída separada. Não constitui validação científica.
--triagem-completa prepara todos os registros; somente os que têm título e
resumo utilizável são enviados. Os demais ficam para revisão humana.
A triagem completa assistida não exclui automaticamente nenhum estudo.
"""
import argparse
import csv
import fcntl
import hashlib
import math
import json
import os
import random
import sys
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path

VERSAO = '1.4.0'
ESQUEMA = 'CI_V3'
MARCADOR_PROMPT = 'PROMPT DE TRIAGEM V3 — AVALIAÇÃO DE CRITÉRIOS DE INCLUSÃO'
RAIZ = Path(__file__).resolve().parents[1]
MODELO = 'gemini-3.5-flash-lite'
MODELOS = {'gemini': MODELO, 'groq': 'openai/gpt-oss-120b', 'openai': 'gpt-6-luna'}
SDKS = {'gemini': 'google-genai', 'groq': 'groq', 'openai': 'openai'}
CLASSES = {'POTENCIALMENTE_ELEGIVEL', 'INCONCLUSIVO', 'NAO_ELEGIVEL'}
VALORES = {'ATENDE', 'NAO_ATENDE', 'INSUFICIENTE'}
CIS = ['CI1', 'CI2', 'CI3', 'CI4']
CAMPOS_LLM = [*CIS, 'justificativa', 'evidencias', 'informacoes_insuficientes']
CONFIG = {'response_mime_type': 'application/json', 'temperature': 0.0,
          'max_output_tokens': 2048}
CONFIG_GROQ = {'response_format': {'type': 'json_object'}, 'temperature': 0.0,
               'max_completion_tokens': 2048, 'reasoning_effort': 'medium'}
PROPRIEDADES = {k: {'type': 'string', 'enum': sorted(VALORES)} for k in CIS}
PROPRIEDADES.update(justificativa={'type': 'string'},
                    evidencias={'type': 'array', 'items': {'type': 'string'}},
                    informacoes_insuficientes={'type': 'array', 'items': {'type': 'string'}})
CONFIG_OPENAI = {'reasoning': {'effort': 'medium'}, 'max_output_tokens': 2048,
                 'store': False, 'service_tier': 'default',
                 'text': {'format': {'type': 'json_schema', 'name': 'triagem_msl',
                          'strict': True, 'schema': {'type': 'object',
                          'properties': PROPRIEDADES, 'required': CAMPOS_LLM,
                          'additionalProperties': False}}}}
CONFIGS = {'gemini': CONFIG, 'groq': CONFIG_GROQ, 'openai': CONFIG_OPENAI}
# Tarifas padrão USD por milhão de tokens, consultadas em 2026-12-01.
# Desconsidera descontos de cache; custo é estimado, não uma fatura.
TARIFAS_OPENAI = {'entrada': 0.10, 'saida': 0.50, 'data': '2026-12-01'}


def custo_openai(entrada, saida):
    if entrada is None or saida is None:
        return None
    return round((entrada * TARIFAS_OPENAI['entrada'] + saida * TARIFAS_OPENAI['saida']) / 1_000_000, 10)


def reserva_openai(texto):
    # Margem conservadora: bytes UTF-8 do texto/configuração e 2048 tokens extras.
    # Não é uma garantia de tokenização nem de limite financeiro do provedor.
    entrada = len(texto.encode('utf-8')) + len(json.dumps(CONFIG_OPENAI).encode('utf-8')) + 2048
    return custo_openai(entrada, CONFIG_OPENAI['max_output_tokens'])


def comprometido(eventos):
    ultimas = {e['id_tentativa']: e for e in eventos if e.get('provedor') == 'openai'}
    return round(sum(e['custo_estimado_usd'] if e.get('custo_estimado_usd') is not None
                     else e.get('reserva_estimada_usd', 0) for e in ultimas.values()), 10)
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


def classificar(criterios):
    """Calcula a classificação preliminar a partir dos quatro CIs válidos."""
    if set(criterios) != set(CIS) or any(
            not isinstance(criterios[k], str) or criterios[k] not in VALORES for k in CIS):
        raise ValueError('Critérios ausentes ou inválidos.')
    valores = [criterios[k] for k in CIS]
    if 'NAO_ATENDE' in valores:
        return 'NAO_ELEGIVEL'
    if all(v == 'ATENDE' for v in valores):
        return 'POTENCIALMENTE_ELEGIVEL'
    return 'INCONCLUSIVO'


def sem_chaves_duplicadas(pares):
    obj = {}
    for chave, valor in pares:
        if chave in obj:
            raise ValueError('Chave JSON duplicada.')
        obj[chave] = valor
    return obj


def validar_resposta(texto, registro):
    obj = json.loads(texto, object_pairs_hook=sem_chaves_duplicadas)
    if not isinstance(obj, dict) or set(obj) != set(CAMPOS_LLM):
        raise ValueError('Campos JSON divergentes do prompt V3.')
    criterios = {k: obj[k] for k in CIS}
    classe = classificar(criterios)
    for k in ('evidencias', 'informacoes_insuficientes'):
        if not isinstance(obj[k], list) or any(not isinstance(x, str) or not x.strip() for x in obj[k]):
            raise ValueError(f'Lista inválida: {k}.')
    if not isinstance(obj['justificativa'], str) or not obj['justificativa'].strip():
        raise ValueError('Justificativa ausente.')
    if any(v != 'INSUFICIENTE' for v in criterios.values()) and not obj['evidencias']:
        raise ValueError('Evidências ausentes para critérios conclusivos.')
    if any(e not in registro['titulo'] and e not in registro['resumo_para_triagem'] for e in obj['evidencias']):
        raise ValueError('Evidência não encontrada literalmente na entrada.')
    if ('INSUFICIENTE' in criterios.values()) != bool(obj['informacoes_insuficientes']):
        raise ValueError('Lista de informações insuficientes incompatível com os CIs.')
    # A classificação é calculada localmente; nunca recebida da LLM.
    return dict(obj, classificacao=classe)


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


class GroqAPI:
    """Adaptador Groq; mesma interface de saída usada pelo Gemini."""
    def __init__(self, modelo):
        from groq import Groq
        chave = os.environ.get('GROQ_API_KEY', '').strip()
        if not chave:
            raise ValueError('GROQ_API_KEY não configurada neste terminal.')
        self.modelo = modelo
        self.client = Groq(api_key=chave, base_url='https://api.groq.com',
                   max_retries=0, timeout=90.0)

    def gerar(self, entrada):
        r = self.client.chat.completions.create(
            model=self.modelo, messages=[{'role': 'user', 'content': entrada}],
            **CONFIG_GROQ)
        usage = r.usage
        detalhe = getattr(usage, 'completion_tokens_details', None)
        return {'modelo_retornado': r.model,
                'texto': (r.choices[0].message.content or '') if r.choices else '',
                'resposta_sdk': r.model_dump(mode='json'),
                'tokens_entrada': getattr(usage, 'prompt_tokens', None),
                'tokens_saida': getattr(usage, 'completion_tokens', None),
                'tokens_raciocinio': getattr(detalhe, 'reasoning_tokens', None),
                'tokens_total': getattr(usage, 'total_tokens', None),
                'motivo_finalizacao': r.choices[0].finish_reason if r.choices else None}


class OpenAIAPI:
    def __init__(self, modelo):
        from openai import OpenAI
        chave = os.environ.get('OPENAI_API_KEY', '').strip()
        if not chave:
            raise ValueError('OPENAI_API_KEY não configurada neste terminal.')
        self.modelo = modelo
        self.client = OpenAI(api_key=chave, base_url='https://api.openai.com/v1',
                             max_retries=0, timeout=90.0)

    def gerar(self, entrada):
        r = self.client.responses.create(model=self.modelo, input=entrada, **CONFIG_OPENAI)
        usage = r.usage
        ti = getattr(usage, 'input_tokens', None)
        to = getattr(usage, 'output_tokens', None)
        detalhe = getattr(usage, 'output_tokens_details', None)
        return {'modelo_retornado': r.model, 'texto': r.output_text or '',
                'resposta_sdk': r.model_dump(mode='json'),
                'status_provedor': r.status,
                'tokens_entrada': ti, 'tokens_saida': to,
                'tokens_raciocinio': getattr(detalhe, 'reasoning_tokens', None),
                'tokens_total': getattr(usage, 'total_tokens', None),
                'custo_estimado_usd': custo_openai(ti, to)}


ADAPTADORES = {'gemini': Gemini, 'groq': GroqAPI, 'openai': OpenAIAPI}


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


def resumir(saida, amostra, eventos, humanos, interrupcao, piloto_tecnico=False, completa=False):
    ultimos = {e['id_publicacao']: e for e in eventos}
    saidas = []
    for r in amostra:
        i = r['id_publicacao']
        e = ultimos.get(i, {})
        status = e.get('status', 'PENDENTE')
        if completa and not r['titulo'].strip():
            status = 'SEM_TITULO_UTILIZAVEL'
        elif completa and not tem_resumo(r):
            status = 'SEM_RESUMO_UTILIZAVEL'
        obj = e.get('avaliacao_validada', {}) if status == 'OK' else {}
        linha = {k: r[k] for k in METADADOS if k != 'resumo_para_triagem'}
        linha.update(status_triagem=status, modelo_retornado=e.get('modelo_retornado'),
                     data_utc=e.get('data_utc'), tokens_entrada=e.get('tokens_entrada'),
                     tokens_saida=e.get('tokens_saida'), tokens_raciocinio=e.get('tokens_raciocinio'),
                     tokens_total=e.get('tokens_total'), tempo_segundos=e.get('tempo_segundos'),
                     motivo_revisao=e.get('motivo_revisao', '') if status not in ('SEM_RESUMO_UTILIZAVEL', 'SEM_TITULO_UTILIZAVEL') else 'Revisão humana necessária; não enviado à API.',
                     custo_estimado_usd=e.get('custo_estimado_usd'))
        linha['classificacao_preliminar'] = obj.get('classificacao', '')
        for k in CAMPOS_LLM:
            v = obj.get(k, '')
            linha['llm_' + k] = jdump(v) if isinstance(v, list) else v
        # A decisão humana permanece somente no arquivo separado.
        saidas.append(linha)
    salvar_csv(saida/'triagem_llm.csv', list(saidas[0]), saidas)
    resultados = [e for e in eventos if e['status'] != 'INICIADA']
    rel = {'versao_script': VERSAO, 'data_utc': agora(), 'amostra': len(amostra),
           'status': dict(Counter(r['status_triagem'] for r in saidas)),
           'classificacoes_preliminares_validas': dict(Counter(r['classificacao_preliminar'] for r in saidas if r['status_triagem']=='OK')),
           'origem_classificacao': 'PYTHON',
           'motivos_revisao': dict(Counter(r['motivo_revisao'] for r in saidas if r['status_triagem']=='REVISAR_RESPOSTA')),
           'tentativas_registradas': sum(e['status']=='INICIADA' for e in eventos),
           'tokens_total_conhecido': sum(e.get('tokens_total') or 0 for e in resultados),
           'respostas_sem_contagem': sum(e.get('tokens_total') is None for e in resultados),
           'tentativas_sem_resultado': sum(e['status']=='INICIADA' for e in ultimos.values()),
           'referencias_humanas_prontas': len(humanos), 'interrupcao': interrupcao,
           'modo': 'TRIAGEM_COMPLETA_ASSISTIDA' if completa else ('PILOTO_TECNICO_SEM_REFERENCIA_HUMANA' if piloto_tecnico else 'PILOTO_COM_REFERENCIA_HUMANA'),
           'observacao': 'Resultados exploratórios; não excluem estudos. Tokens de falhas/interrupções podem não estar disponíveis.'}
    if any(e.get('provedor') == 'openai' for e in eventos):
        rel.update(custo_estimado_usd=round(sum(e.get('custo_estimado_usd') or 0 for e in resultados), 10),
                   custo_comprometido_estimado_usd=comprometido(eventos),
                   tentativas_openai_sem_custo_conhecido=sum(e.get('custo_estimado_usd') is None
                       for e in {e['id_tentativa']: e for e in eventos if e.get('provedor') == 'openai'}.values()),
                   tarifas_openai=TARIFAS_OPENAI)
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
    if not prompt.startswith(MARCADOR_PROMPT + '\n'):
        raise ValueError('Use o prompt V3 compatível com os quatro CIs.')
    if not registros:
        raise ValueError('Arquivo de entrada sem registros.')
    amostra = ([{k: r[k] for k in METADADOS} for r in registros] if args.triagem_completa
               else preparar_amostra(registros, args.amostra, args.semente, args.ids))
    sem_referencia = args.piloto_tecnico or args.triagem_completa
    manifesto = {'versao_script': VERSAO, 'esquema_resposta': ESQUEMA,
                 'origem_classificacao': 'PYTHON', 'criterios_inclusao': CIS, 'sha256_script': sha(Path(__file__)),
                 'sha256_entrada': sha(args.entrada), 'sha256_prompt': sha(args.prompt),
                 'provedor': args.provedor, 'modelo_solicitado': args.modelo, 'config': CONFIGS[args.provedor],
                 'sdk': SDKS[args.provedor], 'versao_sdk': version(SDKS[args.provedor]),
                 'pausa_segundos': args.pausa, 'paralelo': args.paralelo,
                 'orcamento_estimado_usd': args.orcamento_usd if args.provedor == 'openai' else None,
                 'tarifas_openai': TARIFAS_OPENAI if args.provedor == 'openai' else None,
                 'amostragem': 'CENSO_DOS_REGISTROS' if args.triagem_completa else ('IDs indicados' if args.ids else 'aleatória exploratória com semente'),
                 'semente': args.semente, 'ids': [r['id_publicacao'] for r in amostra],
                 'registros_entrada': len(registros), 'sem_resumo_utilizavel': sum(not tem_resumo(r) for r in registros),
                 'modo': 'TRIAGEM_COMPLETA_ASSISTIDA' if args.triagem_completa else ('PILOTO_TECNICO_SEM_REFERENCIA_HUMANA' if args.piloto_tecnico else 'PILOTO_COM_REFERENCIA_HUMANA'),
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
    humanos = {} if sem_referencia else humanos_prontos(ref, amostra)
    aptos = ({r['id_publicacao'] for r in amostra if tem_resumo(r) and r['titulo'].strip()}
             if sem_referencia else set(humanos))
    if args.triagem_completa:
        print(f'Registros totais: {len(amostra)}; aptos para API: {len(aptos)}; revisão sem API: {len(amostra)-len(aptos)}.', flush=True)
    interrupcao = ''
    if not args.executar:
        resumir(pasta, amostra, eventos, humanos, 'PREPARACAO_LOCAL_SEM_API', args.piloto_tecnico, args.triagem_completa)
        print('Amostra preparada. Nenhuma chamada à LLM nesta execução.')
        print('Triagem completa preparada; revise o plano antes de autorizar o envio.' if args.triagem_completa else ('Piloto técnico: não produz referência humana independente.' if args.piloto_tecnico else 'Preencha a avaliação humana e confira os resumos antes do envio.'))
        return
    if not args.autorizar_envio:
        raise ValueError('Confirme permissão de envio dos textos à API com --autorizar-envio.')
    # Preserva a referência prévia para evitar mudar a resposta humana após ver a LLM.
    for e in eventos if not sem_referencia else []:
        i = e['id_publicacao']
        if e['status'] == 'INICIADA' and e.get('referencia_humana_local') != {k: humanos.get(i, {}).get(k) for k in HUMANOS}:
            raise ValueError(f'Referência humana alterada após consulta: {i}. Preserve a original ou use outra saída.')
    ultimos = {e['id_publicacao']: e for e in eventos}
    pendentes = [r for r in amostra if r['id_publicacao'] in aptos and r['id_publicacao'] not in ultimos]
    falhos = [r for r in amostra if r['id_publicacao'] in aptos and r['id_publicacao'] in ultimos and ultimos[r['id_publicacao']]['status'] != 'OK']
    if args.repetir_falhas:
        pendentes = falhos + pendentes
    if not pendentes:
        resumir(pasta, amostra, eventos, humanos, 'SEM_REGISTROS_PRONTOS_OU_PENDENTES', args.piloto_tecnico, args.triagem_completa)
        if falhos:
            print('Existem falhas; examine a auditoria antes de usar --repetir-falhas.')
        return
    cliente = ADAPTADORES[args.provedor](args.modelo)
    lote = pendentes[:args.limite]
    inicio_lote = time.monotonic()
    concluidos = 0

    def preparar(r):
        i = r['id_publicacao']
        entrada = prompt + '\n\nREGISTRO BIBLIOGRAFICO:\n' + jdump({'titulo': r['titulo'], 'resumo': r['resumo_para_triagem']})
        ref_h = None if sem_referencia else {k: humanos[i][k] for k in HUMANOS}
        evento = {'id_publicacao': i, 'id_tentativa': str(uuid.uuid4()), 'status': 'INICIADA',
                  'data_utc': agora(), 'entrada_enviada': entrada,
                  'modelo_solicitado': args.modelo, 'provedor': args.provedor,
                  'referencia_humana_local': ref_h,
                  'referencia_humana_sha256': None if ref_h is None else hashlib.sha256(jdump(ref_h).encode()).hexdigest()}
        if args.provedor == 'openai':
            evento['reserva_estimada_usd'] = reserva_openai(entrada)
        return evento

    def consultar(r, evento):
        inicio = time.monotonic()
        final = dict(evento)
        try:
            final.update(cliente.gerar(evento['entrada_enviada']))
            try:
                if args.provedor == 'openai' and final.get('status_provedor') != 'completed':
                    raise ValueError('Resposta OpenAI não concluída.')
                final['avaliacao_validada'] = validar_resposta(final['texto'], r)
                final['status'] = 'OK'
            except (ValueError, TypeError, KeyError) as exc:
                final.update(status='REVISAR_RESPOSTA', motivo_revisao=str(exc) if not isinstance(exc, json.JSONDecodeError) else 'JSON inválido')
        except KeyboardInterrupt:
            final.update(status='INTERROMPIDA', motivo_revisao='Consulta interrompida; consumo desconhecido.')
        except Exception as exc:
            codigo = getattr(exc, 'status_code', None) or getattr(exc, 'code', None)
            final.update(status='ERRO_API', motivo_revisao=f'{type(exc).__name__}; código {codigo if isinstance(codigo, int) else "indisponível"}')
        final.update(data_utc=agora(), tempo_segundos=round(time.monotonic()-inicio, 3))
        return final

    def registrar(final):
        nonlocal concluidos, interrupcao
        anexar(log, final)
        eventos.append(final)
        concluidos += 1
        decorrido = time.monotonic() - inicio_lote
        eta = round(decorrido / concluidos * (len(lote)-concluidos))
        gasto = f" — comprometido est. US$ {comprometido(eventos):.6f}" if args.provedor == 'openai' else ''
        print(f"[{concluidos}/{len(lote)}] {final['id_publicacao']}: {final['status']} — {final.get('avaliacao_validada', {}).get('classificacao', '')} — tokens: {final.get('tokens_total')} — restante est.: {eta}s{gasto}", flush=True)
        if final['status'] not in ('OK', 'REVISAR_RESPOSTA'):
            interrupcao = final['status']
        if args.provedor == 'openai' and final.get('custo_estimado_usd') is None and not interrupcao:
            interrupcao = 'CUSTO_DESCONHECIDO'

    # Lotes pequenos limitam requisições em voo. Apenas a thread principal escreve auditoria.
    # Sem novas tentativas automáticas: erros da API interrompem após o lote em voo.
    for pos in range(0, len(lote), args.paralelo):
        preparados = []
        for r in lote[pos:pos+args.paralelo]:
            evento = preparar(r)
            if args.provedor == 'openai' and comprometido(eventos) + evento['reserva_estimada_usd'] > args.orcamento_usd:
                interrupcao = 'ORCAMENTO_ESTIMADO_ATINGIDO'
                break
            anexar(log, evento)
            eventos.append(evento)
            preparados.append((r, evento))
        if args.paralelo == 1:
            for r, evento in preparados:
                registrar(consultar(r, evento))
        else:
            with ThreadPoolExecutor(max_workers=args.paralelo) as pool:
                futuros = [pool.submit(consultar, r, evento) for r, evento in preparados]
                try:
                    for futuro in as_completed(futuros):
                        registrar(futuro.result())
                except KeyboardInterrupt:
                    for futuro in futuros:
                        futuro.cancel()
                    # Iniciadas sem resultado continuam na auditoria, com reserva de custo.
                    raise
        if interrupcao:
            break
        if pos + args.paralelo < len(lote) and args.pausa:
            time.sleep(args.pausa)
    resumir(pasta, amostra, eventos, humanos, interrupcao, args.piloto_tecnico, args.triagem_completa)
    print('Resultados em:', pasta.resolve())


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--entrada', type=Path, default=RAIZ/'resultados'/'openalex_completo'/'registros_com_resumos.csv')
    p.add_argument('--prompt', type=Path, default=RAIZ/'prompts'/'triagem_v3.txt')
    p.add_argument('--saida', type=Path, default=RAIZ/'resultados'/'piloto_triagem_ci_v3')
    p.add_argument('--provedor', choices=sorted(MODELOS), default='gemini')
    p.add_argument('--modelo', help='Padrão: modelo testado do provedor escolhido.')
    p.add_argument('--amostra', type=int, default=20)
    p.add_argument('--semente', type=int, default=42)
    p.add_argument('--ids', nargs='+', help='IDs explícitos em vez da amostra aleatória.')
    p.add_argument('--limite', type=int, default=5, help='Máximo de consultas por execução (1–20 piloto; até 10000 completa).')
    p.add_argument('--pausa', type=float, help='Segundos entre lotes: mínimo 0 OpenAI / 5 Gemini / 30 Groq.')
    p.add_argument('--paralelo', type=int, help='Consultas simultâneas: 1–5 OpenAI; 1 demais.')
    p.add_argument('--orcamento-usd', type=float, default=0.10, help='Teto estimado acumulado por pasta OpenAI (não é trava de faturamento).')
    modo = p.add_mutually_exclusive_group()
    modo.add_argument('--piloto-tecnico', action='store_true', help='Teste sem classificação humana prévia; não é validação científica. Use pasta de saída separada.')
    modo.add_argument('--triagem-completa', action='store_true', help='Todos os registros, sem exclusão automática; requer saída separada e OpenAI.')
    p.add_argument('--executar', action='store_true', help='Faz chamadas à API; sem esta opção, só prepara.')
    p.add_argument('--autorizar-envio', action='store_true', help='Confirma permissão para envio de títulos e resumos à API externa.')
    p.add_argument('--repetir-falhas', action='store_true', help='Repete tentativas falhas após revisão; pode consumir nova cota.')
    args = p.parse_args()
    args.modelo = args.modelo or MODELOS[args.provedor]
    pausa_minima = {'groq': 30, 'gemini': 5, 'openai': 0}[args.provedor]
    args.paralelo = args.paralelo if args.paralelo is not None else (5 if args.provedor == 'openai' else 1)
    if not 1 <= args.paralelo <= (5 if args.provedor == 'openai' else 1):
        p.error('Paralelo: 1–5 OpenAI; 1 demais provedores.')
    if not math.isfinite(args.orcamento_usd) or not 0 < args.orcamento_usd <= 5:
        p.error('Orçamento estimado deve ser maior que zero e no máximo US$ 5.')
    args.pausa = float(pausa_minima) if args.pausa is None else args.pausa
    if args.piloto_tecnico and args.saida.resolve() == (RAIZ/'resultados'/'piloto_triagem_ci_v3').resolve():
        p.error('No piloto técnico, indique uma pasta de saída separada com --saida.')
    if args.triagem_completa:
        if args.provedor != 'openai' or args.ids or args.saida.resolve() == (RAIZ/'resultados'/'piloto_triagem_ci_v3').resolve():
            p.error('Triagem completa: use OpenAI, sem --ids, e uma pasta de saída exclusiva.')
    limite_max = 10000 if args.triagem_completa else 20
    if not 1 <= args.amostra <= 100 or not 1 <= args.limite <= limite_max or not pausa_minima <= args.pausa <= 3600:
        p.error(f'Amostra 1–100 (pilotos), limite 1–{limite_max}, pausa {pausa_minima}–3600 segundos.')
    if args.ids and len(args.ids) > 100:
        p.error('Máximo de 100 IDs nesta versão piloto.')
    if args.modelo != MODELOS[args.provedor]:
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
