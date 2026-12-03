"""Validação e consolidação local da triagem V4 a partir da raiz do projeto.

    python3 scripts/v4_consolidar.py
    python3 scripts/v4_consolidar.py --finalizar
    python3 scripts/v4_consolidar.py --exportar /tmp/triagem_reproduzida.csv

O modo padrão confere os resultados em disco. --finalizar exige cobertura integral,
preserva as linhas históricas e atualiza o consolidado, o relatório e o manifesto.
"""
import argparse
import csv
import io
import json
from collections import Counter, defaultdict
from pathlib import Path

from v4_avaliacoes import (
    AUDIT, FIELDS, FORMAT, KEYS, ROOT, blob, digest, index, judged, lines, lock,
    read_json, require, sha, store,
)

CSV = ROOT / "triagem_v4.csv"
REPORT = ROOT / "relatorio_triagem.json"
MANIFEST = ROOT / "manifesto.json"
NOTES = ROOT / "observacoes_metadados.json"
IDENTITY = ("id_publicacao", "doi", "titulo")
COLUMNS = (*IDENTITY, *KEYS, *("justificativa_" + k for k in KEYS),
           "criterios_insuficientes", "decisao", "justificativa_decisao", "status")


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return index(csv.DictReader(stream))


def render(result):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=COLUMNS)
    writer.writeheader()
    writer.writerows(result)
    return stream.getvalue().encode()


def audit():
    replies, accepted, closed = {}, {}, set()
    rejected = 0
    for event in lines(AUDIT):
        uid = event["tentativa"]
        key = event["id_publicacao"]
        kind = event["evento"]
        if kind == "RESPOSTA_RECEBIDA":
            require(uid not in replies and key == event["resposta_original"]["id_publicacao"], key)
            require(event["ordem"] == list(KEYS) and event["formato_criterios"] == FORMAT, key)
            replies[uid] = event
            continue
        require(uid in replies and uid not in closed, f"Tentativa sem resposta ou repetida: {uid}")
        require(all(event[k] == replies[uid][k] for k in ("id_publicacao", "lote")), uid)
        closed.add(uid)
        if kind == "ERRO_VALIDACAO":
            rejected += 1
        else:
            require(kind == "VALIDADO" and key not in accepted, key)
            accepted[key] = event
    require(closed == replies.keys(), "Há tentativa sem desfecho na auditoria")
    return replies, accepted, rejected


def checkpoints(manifest, source, eligible, replies, accepted):
    evaluations, order, batches = {}, [], []
    for spec in manifest["lotes"]:
        batch = spec["lote"]
        folder = ROOT / "lotes" / f"{batch:03}"
        path = folder / "entrada.jsonl"
        require(sha(path) == spec["sha256_entrada"], str(path))
        batch_input = index(lines(path))
        require(len(batch_input) == spec["quantidade"], str(path))
        order.extend(batch_input)
        for key, row in batch_input.items():
            require(row == {k: source[key][k] for k in ("id_publicacao", *FIELDS)}, key)
        files = list((folder / "avaliacoes").glob("*.json"))
        for file in files:
            key = file.stem
            event = accepted[key]
            uid = event["tentativa"]
            require(event["lote"] == batch and key not in evaluations, key)
            require(event["sha256_avaliacao"] == sha(file), str(file))
            evaluation = judged(batch_input[key], replies[uid]["resposta_original"], uid)
            require(evaluation == read_json(file), f"Avaliação diverge da resposta aceita: {key}")
            evaluations[key] = evaluation
        batches.append(dict(lote=batch, total=len(batch_input), avaliados=len(files)))
    require(order == eligible, "Ordem ou cobertura dos lotes diverge da entrada")
    require(evaluations.keys() == accepted.keys(), "Auditoria diverge dos arquivos individuais")
    require(len(list(ROOT.glob("lotes/*/avaliacoes/*.json"))) == len(evaluations),
            "Arquivo individual fora dos lotes declarados")
    return evaluations, batches


def row(source, evaluation=None):
    record = dict.fromkeys(COLUMNS, "")
    record.update({k: source[k] for k in IDENTITY})
    if evaluation is None:
        record["status"] = "SEM_RESUMO_UTILIZAVEL"
        return record
    for k, c in evaluation["criterios"].items():
        fields = ", ".join(c["campos_com_evidencia"])
        record[k] = str(c["nota"])
        record["justificativa_" + k] = (
            f'{c["justificativa"]} Evidência literal ({fields}): “{c["evidencia"]}”.'
        )
    record["criterios_insuficientes"] = ";".join(evaluation["criterios_insuficientes"])
    record.update({k: evaluation[k] for k in ("decisao", "justificativa_decisao", "status")})
    return record


def metadata(source):
    titles = defaultdict(list)
    dois = []
    for key, r in source.items():
        titles[r["titulo_normalizado"]].append(key)
        if r["doi_normalizado"]:
            dois.append(r["doi_normalizado"])
    require(len(dois) == len(set(dois)), "DOI normalizado duplicado")
    return dict(doi_normalizado_ausente=len(source)-len(dois), doi_normalizado_duplicado=0,
                pares_com_mesmo_titulo_normalizado=[ids for t, ids in titles.items() if t and len(ids) > 1])


def baseline(previous):
    # O hash identifica o prefixo exato da auditoria ao fim da etapa anterior.
    import hashlib
    hasher = hashlib.sha256()
    ids = set()
    with AUDIT.open("rb") as stream:
        for line in stream:
            hasher.update(line)
            event = json.loads(line)
            if event["evento"] == "VALIDADO":
                ids.add(event["id_publicacao"])
            if hasher.hexdigest() == previous["sha256_auditoria"]:
                require(len(ids) == previous["avaliados_total"], "Total histórico divergente")
                return ids
    raise ValueError("Prefixo histórico da auditoria alterado")


def consolidate(finalize=False, export=None):
    man = read_json(MANIFEST)
    last = man["ultima_retomada"]
    finished = last["estado"] == "CONCLUIDA"
    previous = man["historico_retomadas"][-1] if finished else last
    prior_ids = baseline(previous)
    require(sha(Path(man["entrada"])) == man["sha256_entrada"], "Base alterada")
    require(sha(Path(man["prompt"])) == sha(ROOT / "prompt_utilizado.txt") == man["sha256_prompt"],
            "Prompt alterado")
    src = read_csv(Path(man["entrada"]))
    absent = set(man["selecao_resumo"]["marcadores_ausencia"])
    eligible = [k for k, r in src.items() if (s := r["resumo_para_triagem"].strip())
                and s.casefold().rstrip(".").strip() not in absent]
    no_abstract = src.keys() - set(eligible)
    require((len(src), len(eligible), len(no_abstract)) == (1454, 1267, 187), "Universo divergente")

    replies, accepted, rejected = audit()
    done, batches = checkpoints(man, src, eligible, replies, accepted)
    ids = [k for k in eligible if k in done]
    pending = [k for k in eligible if k not in done]
    require(prior_ids <= done.keys(), "Avaliação histórica ausente")
    scored = {k: row(src[k], done[k]) for k in ids}
    no_rows = [row(r) for k, r in src.items() if k in no_abstract]
    expected = [*scored.values(), *no_rows]
    csv_bytes = render(expected)
    # Reconstrução do CSV parcial com os arquivos atuais prova a preservação das linhas antigas.
    old_bytes = render([*(scored[k] for k in ids if k in prior_ids), *no_rows])
    require(digest(old_bytes) == previous["sha256_consolidado"], "Linhas históricas alteradas")

    decisions = dict(Counter(a["decisao"] for a in done.values()))
    print(json.dumps(dict(avaliados=len(done), pendentes=pending, sem_resumo=len(no_rows),
                          decisoes=decisions), ensure_ascii=False))
    if pending:
        require(not (finished or finalize or export), "Ainda há avaliações pendentes")
        return
    require(len(index(expected)) == len(src), "Cobertura do consolidado")
    if export:
        store(export, csv_bytes, create=True)
    report = read_json(REPORT)
    notes = read_json(NOTES)
    require(notes.keys() <= src.keys(), "ID desconhecido nas observações")
    stamp = max(e["data_utc"] for e in accepted.values())
    scores = {k: Counter(a["criterios"][k]["nota"] for a in done.values()) for k in KEYS}
    report.update(
        estado="CONCLUIDA", avaliados=len(done), ids_concluidos=ids, com_resumo_pendentes=0,
        contagem_decisoes=decisions, notas_por_criterio={
            k: {str(i): scores[k][i] for i in range(1, 8)} for k in KEYS},
        registros_com_insuficiencia=sum(bool(a["criterios_insuficientes"]) for a in done.values()),
        registros_com_palavras_chave=sum(bool(src[k]["palavras_chave"].strip()) for k in ids),
        fontes_representantes=dict(Counter(src[k]["fonte"] for k in ids)),
        origens_resumos=dict(Counter(src[k]["fonte_resumo_triagem"] for k in ids)),
        evidencias_literais_validadas=4*len(done), erros_validacao=0,
        tentativas_rejeitadas_auditoria=rejected, sha256_csv_consolidado=digest(csv_bytes),
        atualizacao_utc=stamp, lotes=batches, observacoes_sobre_metadados_na_retomada=notes,
        integridade_metadados=metadata(src),
        verificacao=dict(ids_duplicados=0, avaliacoes_anteriores_preservadas=len(prior_ids),
                         linhas_csv_sem_resumo=len(no_rows), linhas_csv_total=len(expected),
                         divergencias_entre_notas_e_decisao=0, evidencias_nao_literais=0,
                         checkpoints_conferidos_com_auditoria=len(done)))
    report_bytes = blob(report)
    require(sha(CSV) in {previous["sha256_consolidado"], digest(csv_bytes)}, "CSV em disco divergente")
    require(sha(REPORT) in {previous["sha256_relatorio"], digest(report_bytes)}, "Relatório divergente")
    if finished:
        require(sha(AUDIT) == last["sha256_auditoria"] and sha(CSV) == last["sha256_consolidado"]
                == digest(csv_bytes) and sha(REPORT) == last["sha256_relatorio"] == digest(report_bytes),
                "Fechamento diverge dos artefatos")
    if not finalize or finished:
        if not finished:
            print("Validação dos individuais concluída. Consolidação em disco pendente.")
        return
    man.setdefault("historico_retomadas", []).append(previous)
    man["ultima_retomada"] = dict(
        estado="CONCLUIDA", atualizacao_utc=stamp, modelo="gpt-6.2-astra", esforco="high",
        executor="Sessão interativa do Codex", verificacao_modelo_esforco="turn_context da sessão",
        api_programatica=False, prompt_sha256=man["sha256_prompt"], avaliados_antes=len(prior_ids),
        avaliados_nesta_retomada=len(done)-len(prior_ids), ids_nesta_retomada=[k for k in ids if k not in prior_ids],
        avaliados_total=len(done), pendentes=0, sem_resumo=len(no_rows), sha256_consolidado=digest(csv_bytes),
        sha256_auditoria=sha(AUDIT), sha256_relatorio=digest(report_bytes))
    store(CSV, csv_bytes)
    require(list(read_csv(CSV).values()) == expected, "Falha na releitura do consolidado")
    store(REPORT, report_bytes)
    store(MANIFEST, blob(man))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--finalizar", action="store_true")
    parser.add_argument("--exportar", type=Path, help="Reconstruir o CSV em caminho novo")
    args = parser.parse_args()
    with lock():
        consolidate(args.finalizar, args.exportar)
