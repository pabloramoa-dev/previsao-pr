"""Narração e rodízio com o cadastro real do Paraná, sem serviços externos."""
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import yaml

from src.previsao.editorial import cinco, boletim_util
from src.previsao import config, estado


@pytest.fixture
def pr(monkeypatch):
    root = Path(__file__).resolve().parents[1]
    monkeypatch.setenv('PREVISAO_CONFIG_DIR', str(root / 'config'))
    cadastro = yaml.safe_load((root / 'config/locais.yaml').read_text())
    monkeypatch.setattr(config, 'load_places', lambda: cadastro)
    places = cadastro['locations']
    return [dict(p, min_c=18.4 + i % 4, max_c=32.6 + i % 5, rain_mm=8,
                 uv_index_max=9) for i, p in enumerate(places)]


def test_rodizio_cobre_os_399_municipios_com_coleta_limitada(pr):
    assert len(pr) == 399
    assert len({c['ibge'] for c in pr}) == 399
    assert len({c['regiao_intermediaria_ibge'] for c in pr}) == 6
    vistas = set()
    por_id = {c['id']: c for c in pr}
    ciclos = {rotulo: len(ids) for rotulo, ids, _ in estado.regioes()}
    por_regiao = {rotulo: set() for rotulo in ciclos}
    for dia in range(max(ciclos.values())):
        atual = (datetime(2026, 12, 20) + timedelta(days=dia)).date()
        coleta = config.locations_for_daily_rotation(atual)
        assert len(coleta) == 18
        linhas = cinco.cinco_regioes([por_id[c['id']] for c in coleta], data_publicacao=atual)
        assert len(linhas) == 6
        assert not cinco.faltando(linhas)
        assert len({c['id'] for c in linhas}) == 6
        assert linhas == cinco.cinco_regioes(pr, data_publicacao=atual)
        for c in linhas:
            if dia < ciclos[c['regiao']]:
                assert c['id'] not in por_regiao[c['regiao']]
            por_regiao[c['regiao']].add(c['id'])
        vistas.update(c['id'] for c in linhas)
    assert vistas == set(por_id)


@pytest.mark.parametrize('amanha', [False, True])
def test_narra_numeros_de_cada_cidade_sem_agua_ou_guarda_chuva(pr, amanha):
    bloco = {'date': '2026-12-20', 'locations': pr}
    snapshot = {'forecast': {'today': bloco, 'tomorrow': bloco}}
    linhas = cinco.cinco_regioes(pr)
    beats = boletim_util.batidas_util(snapshot, amanha, linhas)
    fala = ' '.join(b['fala'] for b in beats).lower()
    assert 'beba água' not in fala
    assert 'guarda-chuva' not in fala
    resumo = next(b for b in beats if b['tipo'] == 'resumo')
    for c in resumo['dados']['cidades']:
        assert f"{c['nome']}: mínima de {c['min']:.0f} e máxima de {c['max']:.0f} graus." in resumo['fala']
    assert cinco.fala_resumo(linhas) == resumo['fala']


def test_cidade_sem_dados_tem_reserva_da_mesma_regiao(pr):
    selecionada = cinco.cinco_regioes(pr)[0]
    coletados = {c['id'] for c in config.locations_for_daily_rotation()}
    linhas = cinco.cinco_regioes([c for c in pr if c['id'] in coletados and c['id'] != selecionada['id']])
    assert linhas[0]['id'] != selecionada['id']
    assert linhas[0]['regiao'] == selecionada['regiao']
    assert not cinco.faltando(linhas)
