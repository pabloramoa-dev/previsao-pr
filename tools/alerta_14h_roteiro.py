"""Roteiro do plantão com fonte e janela verificadas; jamais afirma ocorrência certa."""
from datetime import datetime
from pathlib import Path
from tools.alerta_14h import validar, TZ

ROTULOS = {"calor":"onda de calor", "tornado":"risco de tornado", "inundacao":"risco de inundação", "alagamento":"risco de alagamento", "granizo":"possibilidade de granizo", "temporal":"risco de temporal",
           "chuva":"chuva intensa", "vento":"ventos fortes", "ciclone":"risco associado a ciclone"}

def montar(rel):
    if rel.get("modo","").startswith("aviso_oficial_"):
        cenas, legenda = consolidar(rel)
        return [c["fala"] for c in cenas], legenda
    validar(rel)
    e=rel["eventos"][0]
    inicio,fim=datetime.fromisoformat(e["inicio"]),datetime.fromisoformat(e["fim"])
    data_alvo=inicio.astimezone(TZ).date()
    quando="hoje" if data_alvo.isoformat()==rel["data"] else "amanhã" if (
        data_alvo-rel_date(rel)).days==1 else data_alvo.strftime("%d/%m")
    local=e["local"]
    tipo=ROTULOS[e["tipo"]]
    oficiais=rel.get("avisos_oficiais_correspondentes") or []
    if rel["modo"] in ("aviso_oficial_inmet","aviso_oficial_defesa_civil"):
        aviso=next((a for a in oficiais if a["id"]==e.get("aviso_id")),None)
        if aviso is None: raise ValueError("Aviso oficial não corresponde ao relatório")
        nivel={"Moderate":"amarelo", "Severe":"laranja", "Extreme":"vermelho"}.get(
            aviso.get("severidade"),"não especificado")
        abertura=(f"Atenção, {local}! {aviso['fonte']} emitiu aviso de nível {nivel} para "
                  f"{aviso['evento'].lower()} válido até {fim:%Hh%M} de {fim:%d/%m}.")
        detalhe=(("O aviso oficial menciona um ciclone. Consulte a trajetória e as orientações do órgão emissor. "
                  "A intensidade dos efeitos varia conforme a região.") if e["tipo"]=="ciclone" else
                 ("O aviso indica risco potencial de chuva forte, rajadas de vento e, "
                  "dependendo da área, possibilidade de granizo. "
                  "Isso não significa que a tempestade ocorrerá em todas as cidades."))
        cidades = aviso.get("cidades") or []
        if not cidades:
            raise ValueError("Aviso sem localidades confirmadas")
        exemplos = ", ".join(cidades[:4])
        if aviso["fonte"] != "INMET":
            detalhe = "O aviso indica risco, não confirmação de ocorrência. " + aviso.get("instrucoes","")[:350]
        detalhe = f"Áreas sob aviso: {exemplos}" + (f", entre outros {len(cidades)-4} municípios." if len(cidades)>4 else ".") + " " + detalhe
        atrib=f"Fonte: aviso oficial de {aviso['fonte']}."
    else:
        abertura=(f"Atenção, {rel['local']}! A previsão indica {tipo} "
                  f"{quando}, com início previsto por volta das {inicio:%Hh}. "
                  f"Destaque para {local}.")
        if e["tipo"]=="vento":
            detalhe=f"Podem ocorrer rajadas de pelo menos {e['valor']:g} quilômetros por hora."
        elif e["tipo"]=="chuva":
            detalhe=f"Pode chover pelo menos {e['valor']:g} {e['unidade'].replace('mm em 1h','milímetros em uma hora').replace('mm em 3h','milímetros em três horas').replace('mm em 24h','milímetros em vinte e quatro horas')}."
        else:
            detalhe="É uma possibilidade, não uma certeza."
        from fontes_reserva import rotulo_modelos
        atrib=rotulo_modelos("Fontes: ICON e GFS via Open-Meteo", "; reserva: MET Norway")+"."
    oficial=""
    if oficiais and rel["modo"] not in ("aviso_oficial_inmet","aviso_oficial_defesa_civil"):
        a=oficiais[0]
        oficial=f" O INMET também possui aviso de {a['evento'].lower()} para " + ", ".join(a.get("cidades", [])[:4]) + ". "
    orientacao=("É previsão, não certeza. Evite ficar debaixo de árvores durante a chuva forte.")
    encerrar=f"Compartilhe com quem mora em {rel['local']}."
    textos=[abertura,detalhe+oficial,orientacao,encerrar]
    cabecalho=f"PLANTÃO DO TEMPO — {rel['local'].upper()} | {rel['data']}"
    legenda=(cabecalho+"\n\n"+"\n\n".join(textos)+
             "\n\n"+atrib+" Consulta: "+rel["emitido_em"]+
             "\nINMET: https://avisos.inmet.gov.br/ "
             "\nDefesa Civil: 199 | Bombeiros: 193 "
             "\n"+rel["canal"]+" #AlertaDoTempo #Tempestade")
    if oficiais:
        a = aviso if rel["modo"] in ("aviso_oficial_inmet","aviso_oficial_defesa_civil") else oficiais[0]
        lista = ", ".join(a.get("cidades") or [])
        url = a.get("url") or "https://avisos.inmet.gov.br/"
        bloco = "\n\nMunicípios sob aviso: " + lista + "\nLista oficial: " + url
        if len(legenda + bloco) > 2200:
            bloco = "\n\nConsulte a lista completa de municípios no aviso oficial: " + url
        legenda += bloco
    return textos, legenda

def rel_date(rel):
    from datetime import date
    return date.fromisoformat(rel["data"])

TITULOS_ALERTA = {
    "calor": "ONDA DE CALOR",
    "tornado":"RISCO DE TORNADO", "inundacao":"RISCO DE INUNDAÇÃO", "alagamento":"RISCO DE ALAGAMENTO",
    "granizo": "RISCO DE GRANIZO",
    "temporal": "RISCO DE TEMPORAL",
    "chuva": "CHUVA INTENSA",
    "vento": "VENTOS FORTES",
    "ciclone": "AVISO DE CICLONE",
}


def dados_do_alerta(rel):
    """Painéis informativos com tipo, local, horário e origem REAIS do relatório."""
    e = rel["eventos"][0]
    inicio = datetime.fromisoformat(e["inicio"]).astimezone(TZ)
    fim = datetime.fromisoformat(e["fim"]).astimezone(TZ)
    oficial = rel["modo"] in ("aviso_oficial_inmet","aviso_oficial_defesa_civil")
    titulo = TITULOS_ALERTA[e["tipo"]]
    janela = f"DE {inicio:%d/%m %Hh} ATÉ {fim:%d/%m %Hh}"
    from fontes_reserva import rotulo_modelos
    selo = ("AVISO OFICIAL DEFESA CIVIL" if rel["modo"] == "aviso_oficial_defesa_civil" else "AVISO OFICIAL INMET") if oficial else ("PREVISÃO • 2 MODELOS" if rotulo_modelos("") else "PREVISÃO • ICON + GFS")

    # Não inventar milímetros, velocidade ou severidade nos eventos de código
    # meteorológico (temporal/granizo) nem nos avisos oficiais do INMET.
    if oficial:
        detalhe = "AVISO OFICIAL VIGENTE"
    elif e["tipo"] in ("chuva", "vento"):
        valor = f"{e['valor']:g}"
        detalhe = f"{valor} {e['unidade']}".upper()
    else:
        detalhe = "DOIS MODELOS INDICAM RISCO"
    return (
        {"titulo": titulo, "detalhe": e["local"].upper(),
         "janela": janela, "selo": selo},
        {"titulo": "PREVISÃO DE RISCO",
         "detalhe": detalhe, "janela": janela, "selo": selo},
    )


def painel_oficial(rel):
    from padrao_alertas import montar as padrao
    validar(rel)
    avisos=rel.get("avisos_oficiais_correspondentes") or []
    return padrao(avisos,rel["local"],rel["canal"],datetime.fromisoformat(rel["emitido_em"]),TZ)

def batidas(rel):
    from fala_final import encerrar   # todo vídeo termina com a mesma fala
    return encerrar(_batidas(rel), manter_texto=True)


def _batidas(rel):
    if rel.get('modo','').startswith('aviso_oficial_') and rel.get('avisos_oficiais_correspondentes'):
        return painel_oficial(rel)[0]
    if rel.get("modo","").startswith("aviso_oficial_"):
        return consolidar(rel)[0]
    textos, _ = montar(rel)
    painel_abertura, painel_detalhe = dados_do_alerta(rel)
    # O antigo gancho enviava "!" para um contador de números, que virava "0!".
    # Alertas começam já com aviso legível, também adequado à capa do Reel.
    return [
      {"tipo": "alerta", "fala": textos[0], "legenda": textos[0],
       "dados": painel_abertura},
      {"tipo": "alerta", "fala": textos[1], "legenda": textos[1],
       "dados": painel_detalhe},
      {"tipo": "frase", "fala": textos[2], "legenda": textos[2], "dados": {}},
      {"tipo": "cta", "fala": "Comente sua cidade que a gente responde.", "legenda": "Comente sua cidade que a gente responde.",
       "dados": {"chamada": "COMPARTILHE", "sub": rel["canal"]}},
    ]

def texto_para_arquivo(rel, path):
    if rel.get('modo','').startswith('aviso_oficial_') and rel.get('avisos_oficiais_correspondentes'):
        _, legenda, lista=painel_oficial(rel)
        Path(path).parent.mkdir(parents=True,exist_ok=True)
        Path(path).with_name('LISTA_COMPLETA.txt').write_text(lista,encoding='utf-8')
    else:
        _, legenda=montar(rel)
    p=Path(path)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(legenda,encoding="utf-8")
    return legenda

GRAVIDADE = {"Extreme":3,"Severe":2,"Moderate":1}
NIVEIS = {"Extreme":"vermelho","Severe":"laranja","Moderate":"amarelo"}
POLOS = ["Curitiba","Londrina","Maringá","Ponta Grossa","Cascavel","Foz do Iguaçu","Guarapuava","Paranaguá","Umuarama","Toledo","Campo Mourão","Francisco Beltrão","Pato Branco","Cianorte"]
def pct(n):
    return f"{100*n/399:.1f}".replace(".",",")

def resumir(rel):
    from tools.alerta_14h import normal
    grupos, cidades, ranking = {}, {}, {}
    for a in rel["avisos_oficiais_correspondentes"]:
        riscos = ROTULOS[a["tipo"]]
        if a["tipo"]=="temporal":
            desc=normal(a.get("descricao",""))
            riscos="tempestades"
            for termo,rotulo in (("GRANIZO","granizo"),("VENT","ventos fortes"),("ALAGAMENTO","risco de alagamento")):
                if termo in desc: riscos+=", "+rotulo
        chave=(riscos,a.get("severidade"),a["inicio"],a["fim"],a["fonte"])
        g=grupos.setdefault(chave,{})
        for nome in a["cidades"]:
            k=normal(nome)
            g[k]=nome
            cidades[k]=nome
            ranking[k]=max(ranking.get(k,0),GRAVIDADE.get(a.get("severidade"),0))
    polos={normal(n):i for i,n in enumerate(POLOS)}
    ordem=sorted(cidades,key=lambda k:(-ranking[k],polos.get(k,999),k))
    if not ordem or len(ordem)>399: raise ValueError("Cobertura oficial inconsistente")
    return grupos,[cidades[k] for k in ordem]

def consolidar(rel):
    validar(rel)
    grupos, nomes=resumir(rel)
    n=len(nomes)
    cenas=[]
    def beat(fala,titulo,detalhe,janela="",selo="AVISO OFICIAL"):
        cenas.append({"tipo":"alerta","fala":fala,"legenda":fala,"dados":{"titulo":titulo,"detalhe":detalhe,"janela":janela,"selo":selo}})
    def area(ns):
        return ', '.join(ns) if len(ns)<=10 else f'{len(ns)} municípios'
    beat("Atenção, Paraná! Avisos oficiais de tempo severo.", "ALERTA PARANÁ", area(nomes))
    legenda=["ALERTA PARANÁ",area(nomes)]
    for (riscos,sev,ini,fim,fonte),g in sorted(grupos.items(),key=lambda item:-GRAVIDADE.get(item[0][1],0)):
        i=datetime.fromisoformat(ini).astimezone(TZ)
        f=datetime.fromisoformat(fim).astimezone(TZ)
        janela=f"Até dia {f.day} do {f.month}"
        nivel=NIVEIS.get(sev,"não informado") if fonte=="INMET" else {"Extreme":"extremo","Severe":"severo","Moderate":"moderado"}.get(sev,"não informado")
        ns=list(g.values())
        fala=f"{fonte}: {riscos}, nível {nivel}, para {area(ns)}. {janela}."
        beat(fala,riscos.split(",")[0].upper(),area(ns),janela,f"{fonte} • {nivel}".upper())
        legenda.append(f"{fonte} | {riscos} | {nivel} | {area(ns)} | {janela}")
    cenas.append({"tipo":"frase","fala":"Não atravesse áreas alagadas. Em emergência, ligue 199 ou 193.","legenda":"Não atravesse áreas alagadas. Em emergência, ligue 199 ou 193.","dados":{}})
    cenas.append({"tipo":"cta","fala":"Comente sua cidade que a gente responde.","legenda":"Comente sua cidade que a gente responde.","dados":{"chamada":"COMPARTILHE","sub":rel["canal"]}})
    urls=list(dict.fromkeys(a.get("url") or "https://avisos.inmet.gov.br/" for a in rel["avisos_oficiais_correspondentes"]))
    legenda.append("Listas oficiais: "+" ".join(urls))
    legenda.append("Defesa Civil: 199 | Bombeiros: 193")
    texto="\n\n".join(legenda)
    return cenas,texto
