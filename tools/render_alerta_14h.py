"""Plantão Paraná: usa estúdio HyperFrames Bia com pauta de alerta verificada."""
import json, os, subprocess, sys
from pathlib import Path
from tools.alerta_14h import validar
from tools.alerta_14h_roteiro import batidas, texto_para_arquivo

def main():
    rel=validar(json.loads(Path("output/alertas/consulta.json").read_text()))
    out=Path("output/alertas/ALERTA.mp4")
    out.parent.mkdir(parents=True,exist_ok=True)
    # Os seis pontos têm previsão horária REAL do ICON, preservando o
    # quadro obrigatório do canal sem simular bairros ou temperaturas.
    ancoras=[
      ("curitiba","Curitiba","z_curitiba"),
      ("paranagua","Paranaguá","z_litoral"),
      ("ponta_grossa","Ponta Grossa","z_campos_gerais"),
      ("londrina","Londrina","z_norte"),
      ("maringa","Maringá","z_noroeste"),
      ("cascavel","Cascavel","z_oeste"),
    ]
    locais=[]
    for ident,nome,zona in ancoras:
        t=rel["temperaturas_reais"].get(nome)
        if t is None: continue
        locais.append({"id":ident,"name":nome,"zone":zona,
           "min_c":t["min"],"max_c":t["max"],"rain_mm":t["chuva_mm"]})
    bloco={"date":rel["data"],"locations":locais}
    snap={"forecast":{"today":bloco,"tomorrow":bloco},"alerta_14h":rel}
    Path("output/alertas/snapshot.json").write_text(json.dumps(snap,ensure_ascii=False))
    original=Path("hyperframes/gerar_hf.py").read_text()
    antigo="batidas = prepare(snapshot, formato, topic=topico)['beats']"
    novo="from tools.alerta_14h_roteiro import batidas as gerar_alerta; batidas = gerar_alerta(snapshot['alerta_14h'])"
    if antigo not in original:
        raise RuntimeError("A entrada do estúdio Paraná mudou; revisar antes de publicar")
    texto=original.replace(antigo,novo)
    texto=texto.replace("if estado.carregar().get('rodizio_municipios'):", "if not snapshot.get('alerta_14h') and estado.carregar().get('rodizio_municipios'):")
    texto=texto.replace("if not demo:\n        from src.previsao.editorial.duracao", "if not demo and not snapshot.get('alerta_14h'):\n        from src.previsao.editorial.duracao")
    texto=texto.replace("batidas = gerar_alerta(snapshot['alerta_14h'])", "batidas = gerar_alerta(snapshot['alerta_14h']); batidas = batidas[int(os.environ.get('ALERTA_INICIO',0)):int(os.environ.get('ALERTA_FIM',len(batidas)))]")
    texto=texto.replace("run([sys.executable, 'scripts/qa_video.py', out], cwd=RAIZ)", "pass # QA do plantao no workflow")
    arquivo=Path("hyperframes/gerar_alerta_14h.py")
    arquivo.write_text(texto,encoding="utf-8")
    legenda=texto_para_arquivo(rel,"output/alertas/LEGENDA.txt")
    env=dict(os.environ,PREVISAO_HORA_ALVO="11")
    import shutil
    cenas=batidas(rel)
    corte=max(1,len(cenas)//2)
    partes=[]
    for idx,(ini,fim,personagem) in enumerate(((0,corte,"bia"),(corte,len(cenas),"bira"))):
        pasta=out.parent/f"parte_{idx}"
        pasta.mkdir(exist_ok=True)
        parte=pasta/"ALERTA.mp4"
        subprocess.run([sys.executable,str(arquivo),"--snapshot","output/alertas/snapshot.json","--personagem",personagem,"--format","antes_de_sair","--out",str(parte)],check=True,env=dict(env,ALERTA_INICIO=str(ini),ALERTA_FIM=str(fim)))
        partes.append(parte.resolve())
        if idx==0:
            for nome in ("CAPA.jpg","capa_ms.txt"): shutil.copy2(pasta/nome,out.parent/nome)
    subprocess.run(["ffmpeg","-y","-v","error","-i",str(partes[0]),"-i",str(partes[1]),"-filter_complex","[0:v][0:a][1:v][1:a]concat=n=2:v=1:a=1[v][a]","-map","[v]","-map","[a]","-c:v","libx264","-pix_fmt","yuv420p","-c:a","aac","-movflags","+faststart",str(out)],check=True)
    if not out.exists() or out.stat().st_size<100000:
        raise RuntimeError("MP4 de alerta do Paraná incompleto")
    capa = out.parent / "CAPA.jpg"
    offset = out.parent / "capa_ms.txt"
    if not capa.is_file() or capa.stat().st_size < 10000 or not offset.is_file():
        raise RuntimeError("Capa do plantão não foi gerada: publicação bloqueada")
    valor = offset.read_text(encoding="utf-8").strip()
    if not valor.isdecimal():
        raise RuntimeError("Tempo da capa do plantão inválido")
    # O primeiro quadro pode começar antes dos 600 ms aceitos pelo publicador.
    # Extrair novamente a capa do vídeo final com o mesmo offset enviado à Meta.
    ms = max(1500, int(valor))
    duracao = float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",str(out)],text=True))
    if not 600 <= ms <= 180000 or ms >= duracao * 1000:
        raise RuntimeError("Offset da capa fora do vídeo final")
    subprocess.run(["ffmpeg","-y","-v","error","-ss",str(ms/1000),"-i",str(out),"-frames:v","1","-q:v","2",str(capa)],check=True)
    if capa.stat().st_size < 10000:
        raise RuntimeError("Capa final inválida")
    offset.write_text(str(ms),encoding="utf-8")
    print("ALERTA PR:",out,out.stat().st_size,"CAPA:",capa)

if __name__=="__main__": main()
