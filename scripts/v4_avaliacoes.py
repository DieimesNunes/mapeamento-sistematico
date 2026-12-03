"""Persistência local das respostas V4. Execute a partir da raiz do projeto.

    python3 scripts/v4_avaliacoes.py 8 respostas.jsonl

Cada linha segue o formato de resposta_original em auditoria_triagem.jsonl.
Repita o comando após interrupção. Um arquivo individual válido nunca é sobrescrito.
"""
import argparse
import fcntl
import hashlib
import json
import os
import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("resultados/triagem_codex_v4")
AUDIT = ROOT / "auditoria_triagem.jsonl"
FIELDS = ("titulo", "resumo_para_triagem", "palavras_chave")
KEYS = ("CI1", "CI2", "CI3", "CI4")
FORMAT = ["nota", "trecho_literal", "justificativa"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(path.read_bytes())


def lines(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def index(rows):
    by_id = {}
    for row in rows:
        key = row["id_publicacao"]
        require(key and key not in by_id, f"ID ausente ou duplicado: {key}")
        by_id[key] = row
    return by_id


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    return digest(path.read_bytes())


def blob(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode()


def store(path, data, *, create=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            if create:
                os.link(tmp, path)
            else:
                os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


@contextmanager
def lock():
    fd = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def judged(source, raw, attempt):
    key = source["id_publicacao"]
    require(key == raw["id_publicacao"] and len(raw["criterios"]) == 4, key)
    criteria = {}
    for name, (score, quote, reason) in zip(KEYS, raw["criterios"]):
        require(type(score) is int and 1 <= score <= 7, f"{key} {name}: nota")
        require(isinstance(reason, str) and reason.strip(), f"{key} {name}: justificativa")
        require(isinstance(quote, str) and quote.strip(), f"{key} {name}: evidência")
        fields = [field for field in FIELDS if quote in source[field]]
        require(fields, f"{key} {name}: evidência não literal: {quote!r}")
        criteria[name] = dict(nota=score, justificativa=reason, evidencia=quote,
                              campos_com_evidencia=fields)
    lowest = min(c["nota"] for c in criteria.values())
    decision = "PROVAVELMENTE_EXCLUIDO"
    if lowest >= 6:
        decision = "SELECIONADO"
    elif lowest <= 3:
        decision = "EXCLUIDO"
    require(raw["decisao"] == decision, f"{key}: decisão incompatível com as notas")
    require(raw["justificativa_decisao"].strip(), f"{key}: justificativa da decisão")
    return dict(id_publicacao=key, tentativa=attempt, criterios=criteria,
                criterios_insuficientes=[k for k, c in criteria.items() if c["nota"] == 4],
                decisao=decision, justificativa_decisao=raw["justificativa_decisao"],
                status="AVALIADO")


def log(event, batch, key, attempt, **extra):
    stamp = datetime.now(timezone.utc).isoformat()
    row = dict(evento=event, lote=batch, data_utc=stamp, id_publicacao=key,
               tentativa=attempt, **extra)
    with AUDIT.open("ab") as stream:
        stream.write((json.dumps(row, ensure_ascii=False) + "\n").encode())
        stream.flush()
        os.fsync(stream.fileno())


def save(batch, path):
    manifest = read_json(ROOT / "manifesto.json")
    folder = ROOT / "lotes" / f"{batch:03}"
    source_path = folder / "entrada.jsonl"
    spec = next(b for b in manifest["lotes"] if b["lote"] == batch)
    require(sha(source_path) == spec["sha256_entrada"], "Entrada do lote alterada")
    require(sha(ROOT / "prompt_utilizado.txt") == sha(Path(manifest["prompt"]))
            == manifest["sha256_prompt"], "Prompt alterado")
    sources = index(lines(source_path))
    responses = index(lines(path))
    events = lines(AUDIT)
    valid = index(e for e in events if e["evento"] == "VALIDADO")
    closed = {e["tentativa"] for e in events if e["evento"] != "RESPOSTA_RECEBIDA"}
    opened = index(e for e in events if e["tentativa"] not in closed)
    for key, raw in responses.items():
        target = folder / "avaliacoes" / f"{key}.json"
        source = sources[key]
        if key in valid:
            require(valid[key]["lote"] == batch and sha(target) == valid[key]["sha256_avaliacao"], key)
            continue
        if key in opened:
            old = opened[key]
            require(old["lote"] == batch and raw == old["resposta_original"], key)
            attempt = old["tentativa"]
        else:
            require(not target.exists(), f"Arquivo individual sem evento: {key}")
            attempt = str(uuid.uuid4())
            log("RESPOSTA_RECEBIDA", batch, key, attempt, resposta_original=raw,
                formato_criterios=FORMAT, ordem=KEYS)
        try:
            result = judged(source, raw, attempt)
        except (TypeError, ValueError, KeyError) as error:
            log("ERRO_VALIDACAO", batch, key, attempt, erro=str(error))
            raise
        if target.exists():
            require(read_json(target) == result, key)
        else:
            store(target, blob(result), create=True)
        log("VALIDADO", batch, key, attempt, sha256_avaliacao=sha(target))
        print(key)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lote", type=int)
    parser.add_argument("respostas", type=Path)
    args = parser.parse_args()
    with lock():
        save(args.lote, args.respostas)
