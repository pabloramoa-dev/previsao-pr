"""Alerta regional diário, 11h BRT. ICON+GFS, INMET CAP, Defesa Civil; falha fechada.
Não confundir previsão de tempo severo com ocorrência confirmada.
"""
import json, math, os, re, time, unicodedata, xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import requests
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor
from politica_alertas import filtrar_oficiais as _pol_oficiais, filtrar_modelos as _pol_modelos

CONFIG = {"uf":"PR","label":"Paraná","handle":"@previsaopr","municipio":"Curitiba","defesa_civil":"https://www.defesacivil.pr.gov.br/","cidades":[["Curitiba",-25.4284,-49.2733],["Londrina",-23.3045,-51.1696],["Maringá",-23.4205,-51.9333],["Cascavel",-24.9555,-53.4552],["Ponta Grossa",-25.0946,-50.1633],["Foz do Iguaçu",-25.5163,-54.5854],["Paranaguá",-25.5201,-48.5095],["Guarapuava",-25.39,-51.46],["Umuarama",-23.7641,-53.325],["Toledo",-24.7246,-53.7416]]}
TZ = ZoneInfo("America/Sao_Paulo")
INMET = "https://apiprevmet3.inmet.gov.br/avisos/ativos"
FORECAST = "https://api.open-meteo.com/v1/forecast"
MODELOS = ("icon_seamless", "gfs_seamless")
HOURLY = ("precipitation", "wind_gusts_10m", "weather_code", "temperature_2m")
NS = {"c":"urn:oasis:names:tc:emergency:cap:1.2"}
PRIORIDADE = {"calor":3, "tornado":8, "inundacao":7, "alagamento":6, "ciclone":5, "granizo":4, "temporal":3, "chuva":2, "vento":1}
TIPOS = {"ONDA DE CALOR":"calor", "TEMPESTADE":"temporal", "CHUVAS INTENSAS":"chuva",
         "TORNADO":"tornado", "ACUMULADO DE CHUVA":"chuva", "VENDAVAL":"vento", "GRANIZO":"granizo", "CICLONE":"ciclone", "CICLONE EXTRATROPICAL":"ciclone", "CICLONE SUBTROPICAL":"ciclone", "CICLONE TROPICAL":"ciclone"}

def normal(s):
    return "".join(c for c in unicodedata.normalize("NFD", s)
                   if not unicodedata.combining(c)).upper().strip()

def fetch(url, params=None):
    """Tentar novamente somente falhas transitórias; não aceitar dados parciais."""
    for tentativa in range(3):
        try:
            r = requests.get(
                url, params=params, timeout=(15, 40),
                headers={"User-Agent": "PrevisaoTempoBrasil/2.0 (avisos meteorologicos publicos)"}
            )
        except (requests.Timeout, requests.ConnectionError):
            if tentativa == 2:
                raise
            time.sleep(2 ** tentativa)
            continue
        if r.status_code in (429, 500, 502, 503, 504) and tentativa < 2:
            time.sleep(2 ** tentativa)
            continue
        r.raise_for_status()
        if r.url.split("/")[2] != url.split("/")[2]:
            raise RuntimeError("Redirecionamento para domínio inesperado")
        return r
    raise RuntimeError("Fonte meteorológica indisponível")

def ler_cap(content, agora, horizonte=timedelta(hours=24), tipos=None):
    root=ET.fromstring(content)
    def f(k): return root.findtext("c:"+k,"",NS)
    if root.tag != "{"+NS["c"]+"}alert":
        raise ValueError("Resposta INMET não contém CAP reconhecido")
    if f("status")!="Actual" or f("msgType") not in ("Alert","Update") or f("scope")!="Public":
        return []
    if not f("sender").lower().endswith("@inmet.gov.br"):
        return []
    sent=datetime.fromisoformat(f("sent"))
    if sent.tzinfo is None or sent>agora+timedelta(minutes=5):
        return []
    avisos=[]
    for info in root.findall("c:info",NS):
        def v(k): return info.findtext("c:"+k,"",NS)
        if v("language") not in ("pt-BR","pt"): continue
        inicio=datetime.fromisoformat(v("onset") or v("effective"))
        fim=datetime.fromisoformat(v("expires"))
        if inicio.tzinfo is None or fim.tzinfo is None or fim<=agora or inicio>=fim: continue
        if inicio>agora+horizonte: continue
        params={p.findtext("c:valueName","",NS):p.findtext("c:value","",NS)
                for p in info.findall("c:parameter",NS)}
        # Preservar todos os municípios oficiais da UF, não apenas a amostra de previsão.
        municipios_oficiais = next((valor for chave, valor in params.items()
                                     if normal(chave) == "MUNICIPIOS"), "")
        area_texto = ";".join(info.findall("c:area",NS)[i].findtext("c:areaDesc","",NS)
                              for i in range(len(info.findall("c:area",NS))))
        locais = re.findall(
            r"(?:^|[,;])\s*([^,;]+?)\s*[-/]\s*"+CONFIG["uf"]+r"\b(?:\s*\(\d{7}\))?",
            municipios_oficiais+";"+area_texto, re.I)
        tipo=(tipos or TIPOS).get(normal(v("event")))
        if not tipo: continue
        municipios = sorted({n.strip() for n in locais if n.strip()}, key=normal)
        if not municipios: continue
        url=v("web")
        if not url.startswith("https://avisos.inmet.gov.br/"): continue
        avisos.append({"id":f("identifier"),"fonte":"INMET","url":url,
                       "tipo":tipo,"evento":v("event"),"severidade":v("severity"),
                       "cidades":municipios,"inicio":inicio.isoformat(),
                       "fim":fim.isoformat(),"emitido_em":sent.isoformat(),
                       "descricao":v("description"),"instrucoes":v("instruction")})
    return avisos


IDAP = "https://idapfile.mdr.gov.br/idap/api/rss/cap"
IBGE_PR = "https://servicodados.ibge.gov.br/api/v1/localidades/estados/41/municipios"

def sedes_pr():
    """Sedes IBGE cadastradas no próprio pipeline; não confundir com limites municipais."""
    import yaml
    dados=yaml.safe_load((Path(__file__).resolve().parents[1]/"config/locais.yaml").read_text())
    pontos={}
    for lista in dados.values():
        if not isinstance(lista,list): continue
        for p in lista:
            if isinstance(p,dict) and str(p.get("ibge","")).startswith("41") and p.get("type")=="city":
                pontos[str(p["ibge"])]=(float(p["latitude"]),float(p["longitude"]))
    if len(pontos)!=399:
        raise ValueError("Cadastro de sedes do Paraná incompleto")
    return pontos

def dentro_poligono(lat, lon, pontos):
    dentro=False
    for (y1,x1),(y2,x2) in zip(pontos,pontos[1:]+pontos[:1]):
        # Inclui a fronteira (se a sede estiver exatamente no segmento).
        cruz=(lon-x1)*(y2-y1)-(lat-y1)*(x2-x1)
        if abs(cruz)<1e-9 and min(x1,x2)-1e-9<=lon<=max(x1,x2)+1e-9 and min(y1,y2)-1e-9<=lat<=max(y1,y2)+1e-9:
            return True
        if (y1>lat)!=(y2>lat) and lon<(x2-x1)*(lat-y1)/(y2-y1)+x1:
            dentro=not dentro
    return dentro

def ler_idap(content, agora, municipios, sedes=None, pendencias=None):
    """CAP público: somente avisos vigentes com municípios do PR identificáveis."""
    root=ET.fromstring(content)
    avisos=[]
    cancelados=set()
    alerts=[root] if root.tag=="{"+NS["c"]+"}alert" else root.findall(".//c:alert",NS)
    if not alerts:
        if root.tag == "rss" and root.find("channel") is not None and not root.findall(".//item"):
            return []
        raise ValueError("IDAP sem CAP reconhecido; consulta inconclusiva")
    for alert in alerts:
        if alert.findtext("c:msgType","",NS) in ("Cancel","Update"):
            for ref in alert.findtext("c:references","",NS).split():
                partes=ref.split(",")
                if len(partes)>=2: cancelados.add(partes[1])
    for alert in alerts:
        def f(k): return alert.findtext("c:"+k,"",NS)
        if f("status")!="Actual" or f("scope")!="Public" or f("msgType") not in ("Alert","Update"):
            continue
        if not f("identifier") or f("identifier") in cancelados: continue
        try: sent=datetime.fromisoformat(f("sent"))
        except ValueError: continue
        if sent.tzinfo is None or sent>agora+timedelta(minutes=5): continue
        for info in alert.findall("c:info",NS):
            def v(k): return info.findtext("c:"+k,"",NS)
            try:
                inicio=datetime.fromisoformat(v("onset") or v("effective") or f("sent"))
                fim=datetime.fromisoformat(v("expires"))
            except ValueError: continue
            if inicio.tzinfo is None or fim.tzinfo is None or not inicio<=agora<fim: continue
            nome=normal(v("event"))
            tipo=next((t for chave,t in (("TORNADO","tornado"),("INUND","inundacao"),("ENXURRADA","inundacao"),("ALAG","alagamento"),("GRANIZO","granizo"),("TEMPEST","temporal"),("TEMPORAL","temporal"),("CHUVA","chuva"),("VENT","vento"),("CICLONE","ciclone")) if chave in nome),None)
            if not tipo: continue
            cidades=set()
            for area in info.findall("c:area",NS):
                for geo in area.findall("c:geocode",NS):
                    val=geo.findtext("c:value","",NS)
                    for codigo in re.split(r"[,;\s]+",val):
                        if codigo in municipios: cidades.add(municipios[codigo])
                # Polígono CAP: uma sede dentro da área comprova cobertura de
                # pelo menos parte do município. Não supor que a UF toda foi atingida.
                for poli in area.findall("c:polygon",NS):
                    try:
                        pontos=[tuple(map(float,p.split(","))) for p in (poli.text or "").split()]
                        if len(pontos)<3 or any(len(p)!=2 or not -90<=p[0]<=90 or not -180<=p[1]<=180 for p in pontos):
                            continue
                        cidades.update(municipios[c] for c,(lat,lon) in (sedes or {}).items()
                                       if c in municipios and dentro_poligono(lat,lon,pontos))
                    except (ValueError,TypeError): continue
                desc=area.findtext("c:areaDesc","",NS)
                # Aceitar nomes explicitamente qualificados pela UF; não inferir municípios do polígono.
                for item in re.split(r"[,;]",desc):
                    match=re.fullmatch(r"\s*(.+?)\s*[/\-]\s*PR\s*",item,re.I)
                    if match:
                        cidades.update(n for n in municipios.values() if normal(n)==normal(match.group(1)))
            if not cidades:
                # Um aviso estadual sem geocódigo não autoriza inventar cidades.
                # Registrar para revisão; não transformar falta de área em "sem alerta".
                areas=[area.findtext("c:areaDesc","",NS) for area in info.findall("c:area",NS)]
                orgao=normal(v("senderName")+" "+f("sender"))
                if pendencias is not None and ("PARANA" in orgao or any(re.search(r"\bPARANA\b|[/\-]\s*PR\b",normal(x)) for x in areas)):
                    pendencias.append({"id":f("identifier"),"evento":v("event"),"severidade":v("severity"),
                                       "areas":areas,"inicio":inicio.isoformat(),"fim":fim.isoformat(),
                                       "motivo":"área sem município ou sede verificável no CAP"})
                continue
            avisos.append({"id":f("identifier"),"fonte":"Defesa Civil (IDAP)","url":"https://idap.mdr.gov.br/","tipo":tipo,"evento":v("event"),"severidade":v("severity"),"cidades":sorted(cidades,key=normal),"inicio":inicio.isoformat(),"fim":fim.isoformat(),"emitido_em":sent.isoformat(),"descricao":v("description"),"instrucoes":v("instruction")})
    return avisos


def fontes(agora):
    out={}
    try:
        j=fetch(INMET).json()
        if not isinstance(j.get("hoje"),list) or not isinstance(j.get("futuro"),list):
            raise ValueError("Resposta INMET incompleta")
        # A listagem pode omitir municípios: filtrar apenas no CAP completo.
        ids={str(a["id"]) for a in j["hoje"]+j["futuro"]}
        if any(not identifier.isdigit() for identifier in ids):
            raise ValueError("ID INMET invalido")
        def consultar(identifier):
            return ler_cap(fetch("https://apiprevmet3.inmet.gov.br/avisos/rss/"+identifier).content,agora)
        avisos=[]
        with ThreadPoolExecutor(max_workers=6) as executor:
            for resultado in executor.map(consultar, sorted(ids)):
                avisos.extend(resultado)
        # Elimina avisos CAP repetidos na mesma consulta.
        uniq={(a["id"],a["tipo"],a["inicio"]):a for a in avisos}
        out["inmet"]={"status":"ok","url":INMET,"dados":list(uniq.values())}
    except Exception as exc:
        out["inmet"]={"status":"indisponivel","url":INMET,"erro":str(exc)[:200],"dados":[]}
    try:
        municipios={str(x["id"]):x["nome"] for x in fetch(IBGE_PR).json()}
        if len(municipios)!=399: raise ValueError("Lista IBGE incompleta")
        content=fetch(IDAP).content
        root=ET.fromstring(content)
        pendencias=[]
        # O cadastro local evita depender de geocódigo em alertas poligonais.
        try: sedes=sedes_pr()
        except Exception as exc:
            print("Cadastro geográfico indisponível:",str(exc)[:150])
            sedes={}
        if root.tag == "rss" and root.findall(".//item") and not root.findall(".//c:alert",NS):
            agregados=ET.Element("feed")
            for item in root.findall(".//item"):
                link=(item.findtext("link") or "").strip()
                parsed=urlparse(link)
                if parsed.scheme != "https" or parsed.hostname not in ("idapfile.mdr.gov.br","idap.mdr.gov.br"):
                    raise ValueError("Link CAP IDAP não reconhecido")
                cap=ET.fromstring(fetch(link).content)
                if cap.tag!="{"+NS["c"]+"}alert":
                    raise ValueError("Link IDAP não contém CAP")
                agregados.append(cap)
            dados=ler_idap(ET.tostring(agregados),agora,municipios,sedes,pendencias)
        else:
            dados=ler_idap(content,agora,municipios,sedes,pendencias)
        out["defesa_civil"]={"status":"ok","url":IDAP,"dados":dados,"pendencias_geograficas":pendencias}
        for aviso in pendencias:
            print("ATENÇÃO: aviso IDAP requer revisão geográfica:",json.dumps(aviso,ensure_ascii=False))
    except Exception as exc:
        out["defesa_civil"]={"status":"indisponivel","url":IDAP,"erro":str(exc)[:200],"dados":[]}
    return {"fontes":out,"completa":any(x["status"]=="ok" for x in out.values()),
            "observacao":"INMET e Defesa Civil IDAP são fontes independentes; modelos exigem INMET disponível."}

def por_hora(payload,agora):
    h=payload["hourly"]
    u=payload["hourly_units"]
    if u["precipitation"]!="mm" or u["wind_gusts_10m"]!="km/h":
        raise ValueError("Unidades de previsao inesperadas")
    inicio=agora.replace(minute=0,second=0,microsecond=0)+timedelta(hours=1)
    arr={}
    for i,st in enumerate(h["time"]):
        t=datetime.fromisoformat(st).replace(tzinfo=TZ)
        if inicio<=t<inicio+timedelta(hours=24):
            row={k:h[k][i] for k in HOURLY}
            if any(v is None or not math.isfinite(float(v)) for v in row.values()):
                raise ValueError("Dados horarios incompletos")
            if any(float(row[k])<0 for k in HOURLY[:3]):
                raise ValueError("Dado meteorologico negativo")
            arr[t]=row
    if len(arr)!=24: raise ValueError("Previsao incompleta nas proximas 24h")
    return arr

def sinais(linhas):
    ev=[]
    for t, row in sorted(linhas.items()):
        def add(tipo,valor,unidade,horas=1):
            ev.append({"tipo":tipo,"inicio":t.isoformat(),
                       "fim":(t+timedelta(hours=horas)).isoformat(),
                       "valor":round(float(valor),1),"unidade":unidade,
                       "temperatura_c":round(float(row["temperature_2m"]),1)})
        code=int(row["weather_code"])
        if code in (95,96,99): add("temporal",code,"WMO")
        if code in (96,99): add("granizo",code,"WMO")
        if row["wind_gusts_10m"]>=60: add("vento",row["wind_gusts_10m"],"km/h")
        if row["precipitation"]>=20: add("chuva",row["precipitation"],"mm em 1h")
        for n,lim in ((3,30),(24,50)):
            win=[linhas.get(t+timedelta(hours=j)) for j in range(n)]
            if all(win) and sum(float(x["precipitation"]) for x in win)>=lim:
                add("chuva",sum(float(x["precipitation"]) for x in win),f"mm em {n}h",n)
    return ev

def avisos_oficiais_validos(avisos, agora):
    """Escolhe CAP vigente de uma fonte oficial para cidades atendidas pelo canal."""
    candidatos = [
        a for a in avisos
        if a.get("tipo") in PRIORIDADE and a.get("cidades")
        and a.get("id") and a.get("inicio") and a.get("fim")
        and datetime.fromisoformat(a["fim"]) > agora
        and datetime.fromisoformat(a["inicio"]) <= agora + timedelta(hours=24)
    ]
    niveis = {"Extreme": 3, "Severe": 2, "Moderate": 1}
    candidatos.sort(key=lambda a: (
        -niveis.get(a.get("severidade"), 0),
        -PRIORIDADE[a["tipo"]], a["inicio"]))
    return candidatos


def aviso_oficial_prioritario(avisos, agora):
    candidatos=avisos_oficiais_validos(avisos, agora)
    return candidatos[0] if candidatos else None


def anexar_pico(avisos, agora):
    """Horário provável do pico (ICON e GFS concordando). É opcional: sem ele, o alerta sai igual."""
    import alerta_completo as ac
    try:
        por_modelo=[]
        for model in MODELOS:
            params={"latitude":",".join(str(c[1]) for c in CONFIG["cidades"]),
                    "longitude":",".join(str(c[2]) for c in CONFIG["cidades"]),
                    "hourly":",".join(HOURLY),"models":model,"timezone":"America/Sao_Paulo",
                    "forecast_days":3,"wind_speed_unit":"kmh","precipitation_unit":"mm"}
            j=fetch(FORECAST,params).json()
            por_modelo.append({c[0]:{t:float(v["precipitation"]) for t,v in por_hora(j[i],agora).items()}
                               for i,c in enumerate(CONFIG["cidades"])})
        for a in avisos:
            nomes=[c[0] for c in CONFIG["cidades"] if c[0] in a["cidades"]]
            ini=max(datetime.fromisoformat(a["inicio"]),agora); fim=datetime.fromisoformat(a["fim"])
            p,q=[ac.pico([m[n] for n in nomes],ini,fim) if len(nomes)>=2 else None for m in por_modelo]
            if p and q and abs(p[0]-q[0])<=timedelta(hours=2):
                a["pico"]={"inicio":min(p[0],q[0]).isoformat(),"fim":max(p[1],q[1]).isoformat()}
    except Exception as exc:
        print("[pico] não estimado:",type(exc).__name__,str(exc)[:160])


def urgentes_oficiais(avisos, agora):
    """Plantão fora de horário somente para CAP oficial grave, iminente e vigente."""
    tipos={"tornado","temporal","granizo","vento","chuva","inundacao","alagamento","ciclone"}
    out=[]
    for a in avisos_oficiais_validos(avisos,agora):
        if a.get("tipo") not in tipos or a.get("fonte") not in ("INMET","Defesa Civil (IDAP)"):
            continue
        ini=datetime.fromisoformat(a["inicio"])
        fim=datetime.fromisoformat(a["fim"])
        sent=datetime.fromisoformat(a.get("emitido_em") or a["inicio"])
        if ini>agora+timedelta(hours=2) or sent>agora+timedelta(minutes=5):
            continue
        if a.get("severidade")=="Extreme" or (
            a.get("severidade")=="Severe" and agora-sent<=timedelta(hours=6)
            and (a["tipo"]=="tornado" or fim-ini<=timedelta(hours=6))):
            out.append(a)
    return out

def verificar(agora=None, somente_urgentes=False):
    agora=agora or datetime.now(TZ)
    oficial=fontes(agora)
    avisos = avisos_oficiais_validos([a for f in oficial["fontes"].values() if f.get("status")=="ok" for a in f.get("dados",[])], agora)
    if somente_urgentes:
        avisos=urgentes_oficiais(avisos,agora)
    else:
        avisos,_motivo_politica=_pol_oficiais(avisos,agora)
    if avisos:
        aviso = avisos[0]
        if not somente_urgentes: anexar_pico(avisos,agora)
        return {"data":agora.date().isoformat(),"emitido_em":agora.isoformat(),
                "local":CONFIG["label"],"canal":CONFIG["handle"],"uf":CONFIG["uf"],
                "modelos":[],"url_modelos":FORECAST,"eventos":[{"tipo":item["tipo"],"local":CONFIG["label"],"inicio":item["inicio"],"fim":item["fim"],"aviso_id":item["id"]} for item in avisos],
                "modo":"aviso_oficial_inmet" if aviso.get("fonte","INMET")=="INMET" else "aviso_oficial_defesa_civil",
                "publicar":True,"temperaturas_reais":{},"avisos_oficiais_correspondentes":avisos,
                "oficiais":oficial,"cidades_consultadas":0}
    if somente_urgentes:
        if any(f.get("status")!="ok" for f in oficial["fontes"].values()):
            raise RuntimeError("Consulta urgente incompleta; não declarar ausência de alertas")
        return {"data":agora.date().isoformat(),"emitido_em":agora.isoformat(),
                "local":CONFIG["label"],"canal":CONFIG["handle"],"uf":CONFIG["uf"],
                "modelos":[],"eventos":[],"modo":"somente_urgentes","publicar":False,
                "avisos_oficiais_correspondentes":[],"oficiais":oficial,"cidades_consultadas":0}
    if any(f.get("status") != "ok" for f in oficial["fontes"].values()):
        raise RuntimeError("Consulta oficial incompleta; não declarar ausência de avisos: "+
                           json.dumps(oficial,ensure_ascii=False))
    respostas=[]
    for model in MODELOS:
        params={"latitude":",".join(str(c[1]) for c in CONFIG["cidades"]),
                "longitude":",".join(str(c[2]) for c in CONFIG["cidades"]),
                "hourly":",".join(HOURLY),"models":model,
                "timezone":"America/Sao_Paulo","forecast_days":3,
                "wind_speed_unit":"kmh","precipitation_unit":"mm"}
        j=fetch(FORECAST,params).json()
        if not isinstance(j,list) or len(j)!=len(CONFIG["cidades"]):
            raise ValueError("Cobertura regional incompleta em "+model)
        respostas.append(j)
    eventos=[]
    base_temperaturas={}
    for i,(nome,lat,lon) in enumerate(CONFIG["cidades"]):
        a,b=[por_hora(respostas[k][i],agora) for k in (0,1)]
        hoje=[float(v["temperature_2m"]) for t,v in a.items() if t.date()==agora.date()]
        if not hoje: hoje=[float(v["temperature_2m"]) for v in a.values()]
        chuva_hoje=sum(float(v["precipitation"]) for t,v in a.items() if t.date()==agora.date())
        base_temperaturas[nome]={"min":round(min(hoje)),"max":round(max(hoje)),
                               "chuva_mm":round(chuva_hoje,1),
                               "amostra_horaria_c":round(hoje[0],1)}
        aa,bb=sinais(a),sinais(b)
        for e in aa:
            pares=[f for f in bb if f["tipo"]==e["tipo"] and f["unidade"]==e["unidade"]
                   and max(e["inicio"],f["inicio"])<min(e["fim"],f["fim"])]
            if pares:
                f=max(pares,key=lambda x:x["valor"])
                eventos.append(dict(e,local=nome,modelos=list(MODELOS),
                                    valor=min(e["valor"],f["valor"]),evidencias=[e,f]))
    eventos.sort(key=lambda x:(-PRIORIDADE[x["tipo"]],-x["valor"],x["inicio"]))
    eventos=_pol_modelos(eventos,agora)
    modo="dois_modelos"
    avisos,_=_pol_oficiais(oficial["fontes"]["inmet"]["dados"] + oficial["fontes"].get("defesa_civil",{}).get("dados",[]),agora)
    correspondentes=[a for a in avisos if any(e["local"] in a["cidades"] and e["tipo"]==a["tipo"]
                  and max(e["inicio"],a["inicio"]) < min(e["fim"],a["fim"])
                  for e in eventos)]
    aviso = aviso_oficial_prioritario(avisos, agora)
    if aviso:
        # CAP oficial valida o risco por si: ICON/GFS nao precisam concordar.
        # Nao inventar milimetros nem rajadas do boletim meteorologico.
        eventos.insert(0, {
            "tipo": aviso["tipo"], "local": aviso["cidades"][0],
            "inicio": aviso["inicio"], "fim": aviso["fim"],
            "aviso_id": aviso["id"]})
        correspondentes = [aviso] + [a for a in correspondentes if a["id"] != aviso["id"]]
        modo = "aviso_oficial_inmet" if aviso.get("fonte","INMET") == "INMET" else "aviso_oficial_defesa_civil"
    return {"data":agora.date().isoformat(),"emitido_em":agora.isoformat(),
            "local":CONFIG["label"],"canal":CONFIG["handle"],"uf":CONFIG["uf"],
            "modelos":list(MODELOS),"url_modelos":FORECAST,"eventos":eventos,
            "modo":modo,"publicar":bool(eventos) and (bool(aviso) or oficial["fontes"]["inmet"]["status"]=="ok"),
            "temperaturas_reais":base_temperaturas,
            "avisos_oficiais_correspondentes":correspondentes,
            "oficiais":oficial,"cidades_consultadas":len(CONFIG["cidades"])}

def validar(r,agora=None):
    agora=agora or datetime.now(TZ)
    emitido=datetime.fromisoformat(r["emitido_em"])
    if not timedelta(0)<=agora-emitido<=timedelta(hours=2):
        raise ValueError("Consulta vencida")
    if not r["oficiais"]["completa"] or not r["publicar"] or not r["eventos"]:
        raise ValueError("Sem condicao segura de publicacao")
    if datetime.fromisoformat(r["eventos"][0]["fim"])<=agora:
        raise ValueError("Evento venceu")
    return r

def main():
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--saida",default="output/alertas/consulta.json")
    p.add_argument("--somente-urgentes",action="store_true")
    args=p.parse_args()
    saida=Path(args.saida)
    saida.parent.mkdir(parents=True,exist_ok=True)
    rel=verificar(somente_urgentes=args.somente_urgentes)
    saida.write_text(json.dumps(rel,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"publicar":rel["publicar"],"modo":rel["modo"],
                      "eventos":len(rel["eventos"]),
                      "avisos_inmet":len(rel["oficiais"]["fontes"]["inmet"]["dados"]),
                      "oficiais":{k:v["status"] for k,v in rel["oficiais"]["fontes"].items()}}))
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"],"a") as f:
            f.write("publicar="+str(rel["publicar"]).lower()+"\n")
if __name__=="__main__": main()
