"""Publicador de plantão com recibos independentes de Reel e Story.
Para canais privados usa upload resumível, sem exposição do vídeo no GitHub.
"""
import argparse, json, os, re, time, subprocess, hashlib
from pathlib import Path
from urllib.parse import urlparse
import localizacao_capital
import requests
from tools.alerta_14h import validar

EXPECTED="previsaopr"
STATE=Path("data/alertas_14h_publicados.json")

def _create_with_retry(url, **kwargs):
    """Retry container creation only; never retry media_publish blindly."""
    for attempt in range(5):
        response = requests.post(url, **kwargs)
        try:
            error = response.json().get("error", {})
        except (ValueError, AttributeError):
            error = {}
        code = error.get("code")
        auth = response.status_code in (401, 403) or code in (10, 102, 190, 200, 3)
        transient = response.status_code in (429, 500, 502, 503, 504) or code in (1, 2, 4, 17, 32, 613)
        if auth or not transient or attempt == 4:
            return response
        time.sleep((5, 15, 30, 60)[attempt])

def hosted_video(path):
    """Public repositories can provide a stable URL for Meta to fetch."""
    repo=os.environ["GITHUB_REPOSITORY"]
    metadata=json.loads(subprocess.check_output(["gh","api",f"repos/{repo}"]))
    if metadata.get("private") is not False:
        return None
    digest=hashlib.sha256(Path(path).read_bytes()).hexdigest()[:20]
    tag="alerta-video-"+digest
    exists=subprocess.run(["gh","release","view",tag,"--repo",repo],capture_output=True)
    if exists.returncode:
        subprocess.run(["gh","release","create",tag,"--repo",repo,"--title","Vídeo de alerta meteorológico","--notes","Arquivo para publicação do alerta oficial.","--latest=false"],check=True)
    subprocess.run(["gh","release","upload",tag,str(path),"--repo",repo,"--clobber"],check=True)
    return f"https://github.com/{repo}/releases/download/{tag}/{Path(path).name}"

def recover_container(rec, tipo, status):
    """Never replace a published or publication-ambiguous container."""
    if status == "PUBLISHED":
        rec[tipo]={"container_publicado":rec[tipo+"_container"]}
    elif status in ("ERROR", "EXPIRED") or (
        status == "IN_PROGRESS" and not rec.get(tipo+"_upload_ok")
        and not rec.get(tipo+"_publish_attempted") and not rec.get(tipo+"_url")):
        for suffix in ("_container","_upload_ok","_uri","_url","_publish_attempted"):
            rec.pop(tipo+suffix,None)

def main():
    parser=argparse.ArgumentParser()
    m=parser.add_mutually_exclusive_group(required=True)
    m.add_argument("--video-url")
    m.add_argument("--video-file")
    parser.add_argument("--consulta",default="output/alertas/consulta.json")
    parser.add_argument("--legenda",default="output/alertas/LEGENDA.txt")
    args=parser.parse_args()
    rel=validar(json.loads(Path(args.consulta).read_text()))
    caption=Path(args.legenda).read_text().strip()
    if rel["canal"].lower() not in caption.lower(): raise ValueError("Canal não está na legenda")
    if not caption or len(caption)>2200: raise ValueError("Legenda ausente ou extensa")
    uid=os.environ.get("IG_USER_ID","").strip()
    token=os.environ.get("IG_ACCESS_TOKEN","").strip()
    if not uid.isdecimal() or not token: raise ValueError("Meta: credenciais não disponíveis")
    version=os.environ.get("META_GRAPH_VERSION","v26.0")
    if not re.fullmatch(r"v\d+\.\d+",version): raise ValueError("Versão Graph API inválida")
    host="graph.facebook.com" if token.startswith("EAA") else "graph.instagram.com"
    base=f"https://{host}/{version}"
    header={"Authorization":"Bearer "+token}
    if args.video_url:
        u=urlparse(args.video_url)
        if u.scheme!="https" or u.netloc!="github.com" or not u.path.startswith(
            "/"+os.environ["GITHUB_REPOSITORY"]+"/releases/download/"):
            raise ValueError("URL deve ser release temporário do próprio canal")
    if args.video_file:
        f=Path(args.video_file)
        if not f.is_file() or f.stat().st_size<100000: raise ValueError("MP4 ausente ou pequeno")

    # O frame 0 do HyperFrames é apenas cenário, sem painel. A capa da grade
    # precisa ser escolhida depois de a animação mostrar o aviso por inteiro.
    capa_ms = Path("output/alertas/capa_ms.txt")
    if not capa_ms.is_file():
        raise RuntimeError("Falta capa_ms.txt: não publicar Reel com capa vazia")
    valor_capa = capa_ms.read_text(encoding="utf-8").strip()
    if not valor_capa.isdecimal() or not (600 <= int(valor_capa) <= 180000):
        raise ValueError("Offset da capa inválido")
    def obj(resp):
        try: d=resp.json()
        except ValueError: raise RuntimeError("Meta não retornou JSON")
        if not resp.ok or "error" in d:
            detail=d.get("error",d)
            safe=json.dumps(detail,ensure_ascii=False).replace(token,"[REDACTED]")
            raise RuntimeError(f"Meta HTTP {resp.status_code}: "+safe[:1000])
        return d
    def post(path,params):
        send = _create_with_retry if path.endswith("/media") else requests.post
        return obj(send(f"{base}/{path}",data=params,headers=header,timeout=90))
    def get(path,fields):
        return obj(requests.get(f"{base}/{path}",params={"fields":fields},headers=header,timeout=35))
    conta=get(uid,"id,username")
    if str(conta.get("id"))!=uid or conta.get("username","").lower()!=EXPECTED:
        raise ValueError("Conta de Instagram inesperada: publicação BLOQUEADA")
    estado=json.loads(STATE.read_text()) if STATE.exists() else {}
    chave = os.environ.get("ALERTA_PUBLICATION_KEY", rel["data"])
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:-extra-[a-f0-9]{24})?", chave):
        raise ValueError("Chave de publicação inválida")
    rec=estado.setdefault(chave,{})
    def salvar():
        STATE.parent.mkdir(parents=True,exist_ok=True)
        tmp=STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(estado,ensure_ascii=False,indent=2))
        tmp.replace(STATE)
    assinaturas=sorted(rel.get("avisos_fingerprints") or [])
    if assinaturas:
        anteriores=sorted(rec.get("avisos_fingerprints") or [])
        if anteriores and anteriores!=assinaturas:
            raise ValueError("Recibo pertence a uma composição de avisos diferente")
        rec["avisos_fingerprints"]=assinaturas
        salvar()
    video_url=args.video_url
    if args.video_file:
        video_url=hosted_video(args.video_file)
    for tipo in ("REELS","STORIES"):
        if rec.get(tipo):
            print(tipo,"já registrado:",rec[tipo]);continue
        key=tipo+"_container"
        if rec.get(key):
            recover_container(rec,tipo,get(rec[key],"status_code").get("status_code"))
            salvar()
            if rec.get(tipo): continue
        if not rec.get(key):
            pedido={"media_type":tipo}
            if tipo=="REELS":
                pedido.update(caption=caption,share_to_feed="true",is_ai_generated="true",thumb_offset=valor_capa)
            if video_url: pedido["video_url"]=video_url
            else: pedido["upload_type"]="resumable"
            created=localizacao_capital.criar(lambda c: post(uid+"/media",c),pedido)
            container=str(created["id"])
            if not container.isdecimal():raise ValueError("Container inválido")
            rec[key]=container
            if video_url: rec[tipo+"_url"]=video_url
            else: rec[tipo+"_uri"]=created.get("uri","")
            salvar()
            if args.video_file and not video_url:
                uri=rec[tipo+"_uri"]
                u=urlparse(uri)
                if u.scheme != "https" or u.hostname != "rupload.facebook.com":
                    raise ValueError("Meta não retornou URI de upload confiável")
                with Path(args.video_file).open("rb") as arquivo:
                    up=requests.post(uri,
                        headers={"Authorization":"OAuth "+token,"offset":"0",
                                 "file_size":str(Path(args.video_file).stat().st_size)},
                        data=arquivo,timeout=(10,180))
                if obj(up).get("success") is not True:
                    raise RuntimeError("Meta não confirmou upload resumível")
                rec[tipo+"_upload_ok"]=True
                salvar()
        container=rec[key]
        for _ in range(70):
            code=get(container,"status_code").get("status_code")
            if code=="FINISHED":break
            if code=="PUBLISHED":
                rec[tipo]={"container_publicado":container}
                salvar()
                print(tipo,"container já publicado",container)
                break
            if code in ("ERROR","EXPIRED"):
                raise RuntimeError(tipo+": estado "+str(code))
            time.sleep(5)
        else: raise TimeoutError(tipo+": vídeo não processado na Meta")
        if rec.get(tipo): continue
        validar(rel)
        rec[tipo+"_publish_attempted"]=True
        salvar()
        item=post(uid+"/media_publish",{"creation_id":container})
        if not item.get("id"): raise RuntimeError("Meta não confirmou publicação")
        rec[tipo]=str(item["id"])
        salvar()
        print(tipo,"publicado com ID",rec[tipo])
    print("RECIBOS",json.dumps(rec,ensure_ascii=False))

if __name__=="__main__": main()