"""Decisão única entre consulta diária e plantão urgente (sem duplicar Reels/Stories)."""
import hashlib
import json
from datetime import datetime

def fingerprint(avisos):
    # Compatível com recibos anteriores à migração.
    conjunto=sorted([a.get('fonte','INMET'),a['tipo'],sorted(a['cidades']),a['inicio'],a['fim'],a.get('severidade') or ''] for a in avisos)
    return hashlib.sha256(json.dumps(conjunto,ensure_ascii=False).encode()).hexdigest()[:24]

def assinatura(a):
    return fingerprint([a])

def decidir(r, estado, agora, push=False):
    dia=r['data']
    chave=dia
    publicar=r['publicar']
    motivo='consulta sem evento elegível'
    if publicar and r['modo'].startswith('aviso_oficial_'):
        avisos=r['avisos_oficiais_correspondentes']
        original=fingerprint(avisos)
        mesmas=[k for k,v in estado.items() if k.endswith('-extra-'+original)]
        pendentes=[k for k in mesmas if not (estado[k].get('REELS') and estado[k].get('STORIES'))]
        if any(estado[k].get('REELS') and estado[k].get('STORIES') for k in mesmas):
            publicar=False
            motivo='mesmo conjunto oficial já publicado'
        elif pendentes:
            chave=pendentes[0]
            motivo='recuperar contêineres/recibos do mesmo alerta'
        else:
            disponiveis={assinatura(a):a for a in avisos}
            recuperavel=next(((k,v) for k,v in estado.items()
                if v.get('avisos_fingerprints') and not (v.get('REELS') and v.get('STORIES'))
                and set(v['avisos_fingerprints'])<=disponiveis.keys()),None)
            if recuperavel:
                chave,rec=recuperavel
                avisos=[a for a in avisos if assinatura(a) in rec['avisos_fingerprints']]
                motivo='recuperar composição pendente antes de novos avisos'
                r['avisos_oficiais_correspondentes']=avisos
                r['eventos']=[{'tipo':a['tipo'],'local':r['local'],'inicio':a['inicio'],'fim':a['fim'],'aviso_id':a['id']} for a in avisos]
                r['modo']='aviso_oficial_inmet' if avisos[0].get('fonte','INMET')=='INMET' else 'aviso_oficial_defesa_civil'
                r['avisos_fingerprints']=[assinatura(a) for a in avisos]
                publicar=not push
                motivo=motivo if publicar else 'push sem autorização de publicação (teste)'
                r['decisao_publicacao']={'publicar':publicar,'motivo':motivo,'chave':chave}
                return publicar,chave,motivo
            feitas=set()
            em_andamento=set()
            for k,rec in estado.items():
                ss=set(rec.get('avisos_fingerprints',[]))
                # Recibo antigo de aviso individual: chave já contém a assinatura.
                if '-extra-' in k:
                    ss.add(k.rsplit('-extra-',1)[1])
                if rec.get('REELS') and rec.get('STORIES'):
                    feitas.update(ss)
                elif rec.get('REELS') or rec.get('STORIES') or rec.get('REELS_container') or rec.get('STORIES_container'):
                    # Não duplicar publicação parcialmente confirmada. Recuperar
                    # a composição original, ou deixar o recibo pendente para revisão.
                    em_andamento.update(ss)
            novos=[a for a in avisos if assinatura(a) not in feitas|em_andamento]
            if not novos:
                publicar=False
                motivo='avisos já publicados ou com recibo pendente'
            else:
                avisos=novos
                chave=dia+'-extra-'+fingerprint(avisos)
                motivo='novo aviso oficial elegível'
        if publicar:
            r['avisos_oficiais_correspondentes']=avisos
            r['eventos']=[{'tipo':a['tipo'],'local':r['local'],'inicio':a['inicio'],'fim':a['fim'],'aviso_id':a['id']} for a in avisos]
            r['modo']='aviso_oficial_inmet' if avisos[0].get('fonte','INMET')=='INMET' else 'aviso_oficial_defesa_civil'
            r['avisos_fingerprints']=[assinatura(a) for a in avisos]
    elif publicar:
        if not (13*60+30 <= agora.hour*60+agora.minute < 15*60):
            publicar=False
            motivo='fora da janela de 14h BRT para resumo por modelos'
        elif any(k.startswith(dia) and v.get('REELS') for k,v in estado.items()):
            publicar=False
            motivo='resumo do dia já publicado'
        else:
            motivo='resumo por modelos dentro da janela'
    if push:
        publicar=False
        motivo='push sem autorização de publicação (teste)'
    r['decisao_publicacao']={'publicar':publicar,'motivo':motivo,'chave':chave}
    return publicar,chave,motivo
