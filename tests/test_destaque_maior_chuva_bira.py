"""Regressão do destaque diário de acumulado de chuva do Bira."""
import pytest

from src.previsao.editorial.formats import destaque_maior_chuva_hoje
from src.previsao.editorial.duracao import cortar_para_janela


@pytest.mark.parametrize('volume', [0, 9.9, 10, None, float('nan'), True])
def test_sem_destaque_ate_dez_ou_sem_dado(volume):
    assert destaque_maior_chuva_hoje({
        'locations': [{'name': 'Curitiba', 'rain_mm': volume}]
    }) is None


def test_maior_volume_entre_todos_os_pontos():
    destaque = destaque_maior_chuva_hoje({'locations': [
        {'name': 'Curitiba', 'rain_mm': 10.1},
        {'name': 'Cascavel', 'rain_mm': 24},
        {'name': 'Londrina', 'rain_mm': 18},
    ]})
    assert destaque['dados']['local'] == 'Cascavel'
    assert destaque['dados']['numero'] == '24 mm'
    assert destaque['dados']['sub'] == 'MAIOR CHUVA DO DIA'
    assert 'Cascavel' in destaque['fala']


def test_acima_do_limiar_sem_arredondar_para_dez():
    destaque = destaque_maior_chuva_hoje({'locations': [
        {'name': 'Maringá', 'rain_mm': 10.1},
    ]})
    assert destaque['dados']['numero'] == '10,1 mm'


def test_corte_preserva_destaque():
    destaque = destaque_maior_chuva_hoje({'locations': [
        {'name': 'Cascavel', 'rain_mm': 24},
    ]})
    batidas = [
        {'tipo': 'nenhum'}, {'tipo': 'gancho'},
        {'tipo': 'resumo'}, destaque, {'tipo': 'cta'},
    ]
    restantes, cortadas = cortar_para_janela(batidas, [5, 10, 20, 5, 5])
    assert destaque in restantes
    assert 1 in cortadas
