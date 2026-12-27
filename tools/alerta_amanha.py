"""Avisos do INMET válidos para amanhã, para o Reel das 18h.

    python fontes_reserva.py -- tools.alerta_amanha output/snapshot.json

Grava snapshot["alerta_amanha"]. Se a consulta falhar, o Reel da noite sai como
sempre, sem o bloco de alerta, e o erro fica no log: este passo nunca derruba o
pipeline e nunca publica nada.
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import alerta_completo as ac
from tools import alerta_14h as base

# Além dos tipos do plantão, o que também interessa saber na véspera.
TIPOS = dict(base.TIPOS, **{"ONDA DE CALOR": "calor", "INUNDACAO": "inundacao", "ALAGAMENTO": "alagamento",
                           "TORNADO": "tornado", "CHUVA INTENSA": "chuva"})


def consultar(agora):
    """(avisos do estado até o fim de amanhã, ids cujo detalhe falhou)."""
    j = base.fetch(base.INMET).json()
    if not isinstance(j.get("hoje"), list) or not isinstance(j.get("futuro"), list):
        raise ValueError("Resposta INMET incompleta")
    fim = (agora + timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
    avisos, falhas = {}, []
    for ident in sorted({str(a["id"]) for a in j["hoje"] + j["futuro"]}):
        if not ident.isdigit():
            raise ValueError("ID INMET inválido")
        try:
            cap = base.fetch("https://apiprevmet3.inmet.gov.br/avisos/rss/" + ident).content
            for a in base.ler_cap(cap, agora, horizonte=fim - agora, tipos=TIPOS):
                avisos[(a["id"], a["tipo"], a["inicio"])] = a
        except Exception as exc:  # um aviso com defeito não esconde os outros
            falhas.append(ident)
            print(f"::warning::Aviso INMET {ident} não lido: {type(exc).__name__}: {str(exc)[:160]}")
    return list(avisos.values()), falhas


def anexar_pico(dados, snapshot):
    """Pico pela chuva hora a hora já coletada, só nas cidades do aviso."""
    dia = datetime.fromisoformat(dados["data"]).replace(tzinfo=base.TZ)
    locais = ((snapshot.get("forecast") or {}).get("tomorrow") or {}).get("locations") or []
    for a in dados["graves"]:
        if a["tipo"] == "calor":
            continue
        cid = {ac.norm(c) for c in a["cidades"]}
        series = []
        for l in locais:
            if ac.norm(l.get("name")) in cid:
                series.append({datetime.fromisoformat(r["time"]): r.get("precipitation") for r in l.get("hourly") or []})
        ini = max(datetime.fromisoformat(a["inicio"]), dia)
        fim = min(datetime.fromisoformat(a["fim"]), dia + timedelta(days=1))
        p = ac.pico(series, ini, fim) if len(series) >= 3 else None
        if p:
            a["pico"] = {"inicio": p[0].isoformat(), "fim": p[1].isoformat()}


def aplicar(caminho, agora=None):
    caminho = Path(caminho)
    snapshot = json.loads(caminho.read_text(encoding="utf-8"))
    agora = agora or datetime.now(base.TZ)
    try:
        avisos, falhas = consultar(agora)
        dados = ac.preparar_noite(avisos, agora, base.TZ)
        dados["falhas"] = falhas
        try:
            anexar_pico(dados, snapshot)
        except Exception as exc:
            print(f"::warning::Pico não estimado: {type(exc).__name__}: {str(exc)[:160]}")
        print(f"[alerta_amanha] {dados['data']}: {len(dados['graves'])} laranja/vermelho, "
              f"{len(dados['amarelos'])} amarelo citado, {len(falhas)} sem leitura")
        for x in ac.agrupar(dados["graves"] + dados["amarelos"]):
            print(ac.bloco(x), "\n")
    except Exception as exc:
        dados = {"erro": f"{type(exc).__name__}: {str(exc)[:200]}"}
        print("::warning::INMET indisponível; Reel da noite segue sem o bloco de alerta. " + dados["erro"])
    snapshot["alerta_amanha"] = dados
    caminho.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
    return dados


if __name__ == "__main__":
    aplicar(sys.argv[1] if len(sys.argv) > 1 else "output/snapshot.json")
