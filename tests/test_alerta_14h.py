"""Testes da trava do monitor: risco real exige evidência, relógio e unidades."""
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from tools.alerta_14h import CONFIG, sinais, validar, por_hora

TZ=ZoneInfo("America/Sao_Paulo")

class Alertas14h(unittest.TestCase):
    def test_plantao_comeca_com_alerta_informativo_sem_zero(self):
        from unittest.mock import patch
        from tools.alerta_14h_roteiro import batidas
        rel = {
            "data": "2026-11-20", "emitido_em": "2026-11-20T14:00:00-03:00",
            "local": "Paraná", "canal": "@previsaopr", "modo": "dois_modelos",
            "eventos": [{"tipo": "chuva", "local": "Curitiba",
                         "inicio": "2026-11-20T15:00:00-03:00",
                         "fim": "2026-11-20T18:00:00-03:00",
                         "valor": 30.0, "unidade": "mm em 3h"}],
            "avisos_oficiais_correspondentes": [],
        }
        with patch("tools.alerta_14h_roteiro.validar"):
            cenas = batidas(rel)
        self.assertEqual([c["tipo"] for c in cenas[:2]], ["alerta", "alerta"])
        self.assertNotIn("numero", cenas[0]["dados"])
        self.assertEqual(cenas[0]["dados"]["titulo"], "CHUVA INTENSA")
        self.assertEqual(cenas[0]["dados"]["detalhe"], "CURITIBA")
        self.assertIn("20/11 15h", cenas[0]["dados"]["janela"])
        self.assertEqual(cenas[1]["dados"]["detalhe"], "30 MM EM 3H")

    def test_plantao_nao_inventa_valor_de_granizo(self):
        from unittest.mock import patch
        from tools.alerta_14h_roteiro import batidas
        rel = {
            "data": "2026-11-20", "emitido_em": "2026-11-20T14:00:00-03:00",
            "local": "Paraná", "canal": "@previsaopr", "modo": "dois_modelos",
            "eventos": [{"tipo": "granizo", "local": "Londrina",
                         "inicio": "2026-11-20T16:00:00-03:00",
                         "fim": "2026-11-20T17:00:00-03:00"}],
            "avisos_oficiais_correspondentes": [],
        }
        with patch("tools.alerta_14h_roteiro.validar"):
            cenas = batidas(rel)
        self.assertEqual(cenas[0]["dados"]["titulo"], "RISCO DE GRANIZO")
        self.assertEqual(cenas[1]["dados"]["detalhe"], "DOIS MODELOS INDICAM RISCO")
        self.assertIn("ICON", cenas[0]["dados"]["selo"])

    def test_tentativa_adicional_quando_open_meteo_tem_timeout(self):
        from unittest.mock import patch, Mock
        import requests
        from tools.alerta_14h import fetch
        url = "https://api.open-meteo.com/v1/forecast"
        resposta = Mock(url=url)
        with patch("tools.alerta_14h.requests.get",
                   side_effect=[requests.Timeout(), resposta]) as chamada, \
             patch("tools.alerta_14h.time.sleep") as pausa:
            self.assertIs(fetch(url), resposta)
        self.assertEqual(chamada.call_count, 2)
        pausa.assert_called_once()

    def test_cobertura_regional(self):
        self.assertEqual(len(CONFIG["cidades"]),10)
        self.assertEqual(len({r[0] for r in CONFIG["cidades"]}),10)

    def test_chuva_e_rajadas(self):
        t=datetime(2026,11,20,15,tzinfo=TZ)
        linhas={t+timedelta(hours=i):{"precipitation":12 if i<3 else 0,
             "wind_gusts_10m":65 if i==0 else 10,
             "weather_code":3,"temperature_2m":26} for i in range(24)}
        eventos=sinais(linhas)
        self.assertTrue(any(e["tipo"]=="vento" for e in eventos))
        self.assertTrue(any(e["tipo"]=="chuva" and e["unidade"]=="mm em 3h" for e in eventos))
        self.assertFalse(any(e["tipo"]=="granizo" for e in eventos))

    def test_granizo_codigo_explicito(self):
        t=datetime(2026,11,20,15,tzinfo=TZ)
        base={"precipitation":0,"wind_gusts_10m":10,"weather_code":95,"temperature_2m":26}
        self.assertFalse(any(e["tipo"]=="granizo" for e in sinais({t:base})))
        self.assertTrue(any(e["tipo"]=="granizo" for e in sinais({t:dict(base,weather_code=96)})))

    def test_acumulado_24h_gerado_somente_com_janela_completa(self):
        t=datetime(2026,11,20,15,tzinfo=TZ)
        linhas={t+timedelta(hours=i):{"precipitation":3,"wind_gusts_10m":8,
            "weather_code":3,"temperature_2m":24} for i in range(24)}
        self.assertTrue(any(e["unidade"]=="mm em 24h" for e in sinais(linhas)))

    def test_previsao_incompleta_bloqueia(self):
        agora=datetime(2026,11,20,14,tzinfo=TZ)
        p={"hourly":{"time":[],"precipitation":[],"wind_gusts_10m":[],
                       "weather_code":[],"temperature_2m":[]},
           "hourly_units":{"precipitation":"mm","wind_gusts_10m":"km/h"}}
        with self.assertRaises(ValueError):por_hora(p,agora)

    def test_relatorio_vencido_bloqueia(self):
        agora=datetime(2026,11,20,18,tzinfo=TZ)
        r={"emitido_em":(agora-timedelta(hours=3)).isoformat(),"publicar":True,
           "oficiais":{"completa":True},
           "eventos":[{"fim":(agora+timedelta(hours=1)).isoformat()}]}
        with self.assertRaises(ValueError):validar(r,agora)

    def test_sem_risco_bloqueia(self):
        agora=datetime(2026,11,20,18,tzinfo=TZ)
        r={"emitido_em":agora.isoformat(),"publicar":False,
           "oficiais":{"completa":True},"eventos":[]}
        with self.assertRaises(ValueError):validar(r,agora)


    def test_aviso_inmet_valido_publica_mesmo_sem_sinal_dos_modelos(self):
        from unittest.mock import patch
        from tools.alerta_14h import verificar
        agora = datetime(2026, 11, 23, 11, tzinfo=TZ)
        cidade = CONFIG["cidades"][0][0]
        aviso = {"id": "123456", "tipo": "temporal", "evento": "Tempestade",
                 "severidade": "Severe", "cidades": [cidade],
                 "inicio": (agora-timedelta(hours=1)).isoformat(),
                 "fim": (agora+timedelta(hours=8)).isoformat()}
        fonte = {"fontes": {"inmet": {"status": "ok", "dados": [aviso]},
                            "defesa_civil": {"status": "indisponivel"}},
                 "completa": True}
        horas = {agora+timedelta(hours=i): {
            "temperature_2m": 24, "precipitation": 0,
            "wind_gusts_10m": 10, "weather_code": 3}
            for i in range(1, 25)}
        with patch("tools.alerta_14h.fontes", return_value=fonte), \
             patch("tools.alerta_14h.fetch") as buscar, \
             patch("tools.alerta_14h.por_hora", return_value=horas):
            buscar.return_value.json.return_value = [{} for _ in CONFIG["cidades"]]
            relatorio = verificar(agora)
        self.assertTrue(relatorio["publicar"])
        self.assertEqual(relatorio["modo"], "aviso_oficial_inmet")
        self.assertEqual(relatorio["eventos"][0]["aviso_id"], "123456")
        validar(relatorio, agora)

    def test_aviso_inmet_vencido_nunca_autoriza_publicacao(self):
        from tools.alerta_14h import aviso_oficial_prioritario
        agora = datetime(2026, 11, 23, 11, tzinfo=TZ)
        aviso = {"id": "antigo", "tipo": "temporal",
                 "cidades": [CONFIG["cidades"][0][0]], "severidade": "Severe",
                 "inicio": (agora-timedelta(hours=8)).isoformat(),
                 "fim": (agora-timedelta(minutes=1)).isoformat()}
        self.assertIsNone(aviso_oficial_prioritario([aviso], agora))


    def test_resumo_deduplica(self):
        from tools.alerta_14h_roteiro import resumir
        a={"tipo":"chuva","fonte":"INMET","inicio":"2026-11-30T09:00:00-03:00","fim":"2026-11-30T23:59:00-03:00","severidade":"Moderate","cidades":["Curitiba","Londrina"]}
        b=dict(a,fonte="Defesa Civil",severidade="Extreme",cidades=["Londrina","Cascavel"])
        grupos,nomes=resumir({"avisos_oficiais_correspondentes":[a,b]})
        self.assertEqual(len(grupos),2)
        self.assertEqual(nomes,["Londrina","Cascavel","Curitiba"])


    def test_listagem_sem_municipios_ainda_consulta_cap(self):
        from unittest.mock import patch, Mock
        from tools.alerta_14h import fontes, INMET, IBGE_PR
        agora=datetime(2026,12,1,12,tzinfo=TZ)
        def buscar(url, *args):
            if url==INMET: return Mock(json=lambda: {"hoje":[{"id":123}],"futuro":[]})
            if url==IBGE_PR: raise RuntimeError("IBGE indisponível")
            return Mock(content=b"cap")
        with patch("tools.alerta_14h.fetch",side_effect=buscar), patch("tools.alerta_14h.ler_cap",return_value=[{"id":"123","tipo":"chuva","inicio":"hoje"}]) as cap:
            rel=fontes(agora)
        cap.assert_called_once()
        self.assertEqual(len(rel["fontes"]["inmet"]["dados"]),1)

    def test_idap_formato_desconhecido_nao_e_ausencia(self):
        from tools.alerta_14h import ler_idap
        with self.assertRaises(ValueError):
            ler_idap(b"<html/>",datetime(2026,12,1,12,tzinfo=TZ),{})

    def test_fonte_falhou_sem_aviso_nao_consulta_modelos(self):
        from unittest.mock import patch
        from tools.alerta_14h import verificar
        fonte={"fontes":{"inmet":{"status":"ok","dados":[]},"defesa_civil":{"status":"indisponivel","dados":[]}}}
        with patch("tools.alerta_14h.fontes",return_value=fonte), patch("tools.alerta_14h.fetch") as buscar:
            with self.assertRaises(RuntimeError):
                verificar(datetime(2026,12,1,12,tzinfo=TZ))
        buscar.assert_not_called()


    def test_urgente_apos_resumo_sem_duplicar(self):
        from tools.alerta_14h import urgentes_oficiais
        from tools.decisao_alertas import decidir, assinatura
        agora=datetime(2026,12,31,19,30,tzinfo=TZ)
        a={"id":"206775","tipo":"temporal","evento":"Tempestade local/convectiva",
           "fonte":"Defesa Civil (IDAP)","severidade":"Severe","cidades":["Lapa"],
           "inicio":agora.isoformat(),"emitido_em":agora.isoformat(),"fim":(agora+timedelta(hours=3)).isoformat()}
        self.assertEqual(urgentes_oficiais([a],agora),[a])
        self.assertFalse(urgentes_oficiais([dict(a,severidade="Moderate")],agora))
        self.assertFalse(urgentes_oficiais([dict(a,fim=(agora-timedelta(minutes=1)).isoformat())],agora))
        self.assertFalse(urgentes_oficiais([dict(a,fim=(agora+timedelta(hours=14)).isoformat())],agora))
        def rel(avisos):
            return {"data":agora.date().isoformat(),"local":"Paraná","publicar":True,
                    "modo":"aviso_oficial_defesa_civil","avisos_oficiais_correspondentes":avisos}
        estado={agora.date().isoformat():{"REELS":"recibo","STORIES":"recibo"}}
        r=rel([a])
        ok,chave,_=decidir(r,estado,agora)
        self.assertTrue(ok)
        estado[chave]={"REELS":"recibo","STORIES":"recibo","avisos_fingerprints":[assinatura(a)]}
        self.assertFalse(decidir(rel([a]),estado,agora)[0])
        novo=dict(a,id="novo",cidades=["Curitiba"])
        r=rel([a,novo])
        self.assertTrue(decidir(r,estado,agora)[0])
        self.assertEqual(r["avisos_oficiais_correspondentes"],[novo])
        self.assertFalse(decidir(rel([novo]),estado,agora,push=True)[0])

    def test_idap_poligono_e_area_indeterminada(self):
        from tools.alerta_14h import ler_idap,NS
        agora=datetime(2026,12,31,19,30,tzinfo=TZ)
        def cap(area):
            return (f'<alert xmlns="{NS["c"]}"><identifier>teste</identifier><sender>dc</sender>'
                    f'<sent>{agora.isoformat()}</sent><status>Actual</status><scope>Public</scope><msgType>Alert</msgType>'
                    f'<info><senderName>Defesa Civil Paraná</senderName><event>Tempestade local/convectiva</event>'
                    f'<severity>Severe</severity><expires>{(agora+timedelta(hours=3)).isoformat()}</expires>'
                    f'<area><areaDesc>Paraná/PR</areaDesc>{area}</area></info></alert>').encode()
        cidades={"4113205":"Lapa","4106902":"Curitiba"}
        sedes={"4113205":(-25.77,-49.72),"4106902":(-25.43,-49.27)}
        p=[]
        self.assertEqual(ler_idap(cap('<polygon>-25.8,-49.8 -25.8,-49.6 -25.7,-49.6 -25.7,-49.8 -25.8,-49.8</polygon>'),agora,cidades,sedes,p)[0]["cidades"],["Lapa"])
        self.assertFalse(p)
        self.assertFalse(ler_idap(cap(""),agora,cidades,sedes,p))
        self.assertEqual(len(p),1)

if __name__=="__main__": unittest.main()
