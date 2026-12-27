"""Alerta completo e abertura do Reel das 18h com o aviso do INMET para amanhã.

Avisos fictícios, com os textos-padrão que o INMET usa em cada cor. Nada publica.
"""
import json
import types
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

import alerta_completo as ac
from tools import alerta_14h as base
from tools import alerta_amanha as am

TZ = base.TZ
AGORA = datetime(2026, 12, 27, 17, 40, tzinfo=TZ)
LARANJA = ("Chuva entre 30 e 60 mm/h ou 50 e 100 mm/dia, ventos intensos (60-100 km/h), e queda de granizo. "
           "Risco de corte de energia elétrica.")
AMARELO = "Chuva entre 20 e 30 mm/h ou até 50 mm/dia, ventos intensos (40-60 km/h), e queda de granizo."
CFG = ac.config()
MUITAS = CFG["cidades"] + [f"Cidade {i:03d}" for i in range(243)]


def aviso(texto=LARANJA, sev="Severe", evento="Tempestade", tipo="temporal", cidades=None,
          ini="2026-12-28T10:00:00-03:00", fim="2026-12-28T23:59:00-03:00", **extra):
    return dict(id="teste", fonte="INMET", url="https://avisos.inmet.gov.br/1", tipo=tipo, evento=evento,
                severidade=sev, cidades=cidades or MUITAS, inicio=ini, fim=fim, descricao=texto, **extra)


def snap(avisos, data="2026-12-28"):
    return {"forecast": {"tomorrow": {"date": data}}, "alerta_amanha": ac.preparar_noite(avisos, AGORA, TZ)}


class Numeros(unittest.TestCase):
    def test_textos_padrao_das_tres_cores(self):
        n = ac.numeros(LARANJA)
        self.assertEqual(ac.vento_escrito(n), "rajadas de 60 a 100 km/h")
        self.assertEqual(ac.chuva_escrita(n), "30 a 60 mm por hora ou 50 a 100 mm no dia")
        self.assertTrue(n["granizo"])
        self.assertEqual(ac.chuva_escrita(ac.numeros(AMARELO)), "20 a 30 mm por hora ou até 50 mm no dia")
        v = ac.numeros("Chuva superior a 60 mm/h ou maior que 100 mm/dia, ventos superiores a 100 km/h.")
        self.assertEqual(ac.vento_escrito(v), "rajadas acima de 100 km/h")
        self.assertEqual(ac.chuva_escrita(v), "acima de 60 mm por hora ou acima de 100 mm no dia")
        self.assertFalse(v["granizo"])

    def test_nao_inventa_o_que_o_aviso_nao_traz(self):
        texto = "INMET publica aviso iniciando em: 27/12/2026 08:45. Risco à saúde. Temperatura 5ºC acima da média por período de 3 até 5 dias."
        x = ac.agrupar([aviso(texto, evento="Onda de Calor", tipo="calor")])[0]
        b = ac.bloco(x)
        for proibido in ("Vento:", "Chuva:", "Granizo:", "Pico"):
            self.assertNotIn(proibido, b)
        self.assertIn("O que diz o aviso: Temperatura 5ºC acima da média", b)
        self.assertNotIn("iniciando em", b)


class ReelDeAlerta(unittest.TestCase):
    def montar(self, avisos):
        from padrao_alertas import montar
        return montar(avisos, "Paraná", "@previsaopr", AGORA, TZ)

    def test_legenda_e_fala_completas(self):
        beats, legenda, _ = self.montar([aviso()])
        for trecho in ("Tempestade — laranja (INMET)", "de seg 28/12 às 10h até seg 28/12 às 23h59",
                       "rajadas de 60 a 100 km/h", "30 a 60 mm por hora", "com risco de granizo",
                       f"{len(MUITAS)} cidades, incluindo Curitiba, Londrina", "@previsaopr"):
            self.assertIn(trecho, legenda)
        self.assertLessEqual(len(legenda), 2200)
        self.assertEqual(legenda, ac.sem_emoji(legenda))
        fala = " ".join(b["fala"] for b in beats)
        for trecho in ("quilômetros por hora", "granizo", "Curitiba", "Londrina", "Maringá"):
            self.assertIn(trecho, fala)
        painel = beats[0]["dados"]
        self.assertEqual([k for k, _ in painel["extras_painel"]], ["VENTO", "CHUVA", "GRANIZO"])

    def test_poucas_cidades_sao_todas_citadas(self):
        beats, legenda, _ = self.montar([aviso(cidades=["Lapa", "Curitiba"])])
        self.assertIn("Cidades: Curitiba e Lapa", legenda)
        self.assertIn("para Curitiba e Lapa", beats[0]["fala"])

    def test_nao_mistura_numeros_de_avisos_diferentes(self):
        vendaval = aviso("Ventos variando entre 80 e 90 km/h.", evento="Vendaval", tipo="vento", cidades=["Palmas"])
        _, legenda, _ = self.montar([aviso(), vendaval])
        self.assertIn("rajadas de 60 a 100 km/h", legenda.split("Vendaval —")[0])
        self.assertIn("rajadas de 80 a 90 km/h", legenda.split("Vendaval —")[1])

    def test_pico_so_como_estimativa(self):
        p = {"inicio": "2026-12-28T15:00:00-03:00", "fim": "2026-12-28T19:00:00-03:00"}
        beats, legenda, _ = self.montar([aviso(pico=p)])
        self.assertIn("entre 15h e 19h (estimativa", legenda)
        self.assertIn("entre quinze e dezenove horas", beats[1]["fala"])
        ini = datetime(2026, 12, 28, 0, tzinfo=TZ)
        plana = [{ini + timedelta(hours=h): 1.0 for h in range(24)}]
        self.assertIsNone(ac.pico(plana, ini, ini + timedelta(hours=24)))
        com = [{ini + timedelta(hours=h): (8.0 if 15 <= h < 19 else 0.2) for h in range(24)}]
        self.assertEqual(ac.pico(com, ini, ini + timedelta(hours=24))[0].hour, 15)


class ReelDasDezoito(unittest.TestCase):
    base = [dict(tipo="nenhum", fala="Amanhã no Paraná.", legenda="Amanhã no Paraná.", dados={}),
            dict(tipo="resumo", fala="Quadro.", legenda="Quadro.", dados={}),
            dict(tipo="cta", fala="Tchau.", legenda="Tchau.", dados={})]

    def test_laranja_abre_o_video(self):
        s = snap([aviso()])
        b = ac.abrir_noite(self.base, s)
        self.assertEqual(b[0]["fala"], "Amanhã tem alerta laranja de tempestade no Paraná: rajadas de até 100 "
                         "quilômetros por hora, risco de granizo, principalmente em Curitiba, Londrina e Maringá.")
        self.assertEqual(b[-3:], self.base)
        leg = ac.legenda_noite("Previsão para amanhã: 28/12/2026.\n\n🌧️ Chuva", s)
        self.assertTrue(leg.startswith("ALERTA LARANJA PARA AMANHÃ (28/12) NO PARANÁ"))
        for t in ("Validade:", "Vento:", "Chuva:", "Granizo:", "Cidades:"):
            self.assertIn(t, leg)
        self.assertNotIn("🌧", leg)

    def test_amarelo_so_breve_e_so_se_for_amplo(self):
        amplo = snap([aviso(AMARELO, sev="Moderate", cidades=["Curitiba", "Lapa"])])
        b = ac.abrir_noite(self.base, amplo)
        self.assertEqual((b[0], len(b)), (self.base[0], 4))
        self.assertIn("aviso amarelo de tempestade", b[1]["fala"])
        pequeno = snap([aviso(AMARELO, sev="Moderate", cidades=["Lapa", "Palmas"])])
        self.assertEqual(ac.abrir_noite(self.base, pequeno), self.base)

    def test_sem_alerta_ou_de_outro_dia_segue_como_antes(self):
        hoje = aviso(ini="2026-12-27T10:00:00-03:00", fim="2026-12-27T23:59:00-03:00")
        for s in (snap([]), snap([hoje]), {"alerta_amanha": {"erro": "x"}}, {}, snap([aviso()], data="2026-12-29")):
            self.assertEqual(ac.abrir_noite(self.base, s), self.base)
            self.assertEqual(ac.legenda_noite("Texto", s), "Texto")

    def test_cabe_no_story_sem_perder_alerta_quadro_ou_despedida(self):
        extra = dict(tipo="gancho", fala="Calor", legenda="Calor", dados={"tema": "calor"})
        b = ac.abrir_noite([self.base[0], extra] + self.base[1:], snap([aviso()]))
        novo, mudou = ac.caber_no_story(b, [10, 12, 9, 8, 24, 5])
        self.assertTrue(mudou)
        self.assertNotIn(extra, novo)
        self.assertEqual([x["tipo"] for x in novo], ["alerta", "alerta", "nenhum", "resumo", "cta"])


class Consulta(unittest.TestCase):
    def gravar(self, pasta):
        p = pasta / "snapshot.json"
        p.write_text(json.dumps({"forecast": {"tomorrow": {"date": "2026-12-28", "locations": []}}}))
        return p

    def test_inmet_fora_do_ar_nao_derruba(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            p = self.gravar(Path(d))
            with patch("tools.alerta_14h.fetch", side_effect=RuntimeError("fora do ar")):
                self.assertIn("erro", am.aplicar(p, AGORA))
            s = json.loads(p.read_text())
            self.assertEqual(ac.abrir_noite(ReelDasDezoito.base, s), ReelDasDezoito.base)

    def test_um_aviso_com_defeito_nao_esconde_os_outros(self):
        def fetch(url, *a):
            if url == base.INMET:
                return types.SimpleNamespace(json=lambda: {"hoje": [{"id": 1}], "futuro": [{"id": 2}]})
            if url.endswith("/1"):
                raise RuntimeError("500")
            return types.SimpleNamespace(content=b"x")
        with patch("tools.alerta_14h.fetch", side_effect=fetch), \
                patch("tools.alerta_14h.ler_cap", return_value=[aviso()]) as cap:
            avisos, falhas = am.consultar(AGORA)
        self.assertEqual((len(avisos), falhas), (1, ["1"]))
        # a noite enxerga até o fim de amanhã, não só as próximas 24 h
        self.assertGreater(cap.call_args.kwargs["horizonte"], timedelta(hours=30))


if __name__ == "__main__":
    unittest.main()
