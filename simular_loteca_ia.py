"""
PROJETO CHRONOS — Simulador Retroativo da IA nas últimas N rodadas da Loteca.

Para cada concurso apurado:
  1. Localiza cada um dos 14 jogos no acervo histórico (data ±3 dias + nome canônico/aproximado).
     Se a partida exata não constar nos CSVs, mas ambos os clubes existirem no acervo antes da
     data do jogo, reconstrói o estado pré-jogo (H2H, últimos jogos e contexto de copas).
  2. Reconstrói o estado PRÉ-JOGO estrito (zero data leakage: H2H, forma, tabela, Elo e pesos
     somente até a véspera).
  3. Calcula as probabilidades da IA (base + calibração das 42 features no confronto H2H).
  4. Monta 3 volantes: Seco (14 secos), Mínimo (1 duplo, R$ 3) e IA (até 3 duplos, R$ 12).
  5. Confere com o resultado oficial e gera um dashboard HTML interativo com os gráficos.

Uso:  .venv/bin/python simular_loteca_ia.py [qtd_rodadas]
"""

import os
import sys
import json
import time
import socket
import difflib
import subprocess
import unicodedata
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor

import pandas as pd  # type: ignore

from config import BASE_DIR
from raspador_loteca import RaspadorLoteca
from gerenciador_dados import GerenciadorDados
from utils import (
    canonicalizar_nome_time,
    estimar_probabilidades,
    calcular_desespero,
    calcular_soberba,
    calcular_momentum,
    calibrar_ia_confronto_h2h,
    recomendar_palpite_loteca_ia,
)

PASTA_SAIDA = os.path.join(BASE_DIR, 'relatorios')
CAIXA_HOST = 'servicebus2.caixa.gov.br'

# Aliases extras específicos de como a Caixa grafa clubes na Loteca
ALIASES_LOTECA = {
    'atletico mg': 'Atlético-MG',
    'atletico pr': 'Athletico-PR',
    'athletico pr': 'Athletico-PR',
    'atletico go': 'Atlético-GO',
    'america mg': 'América-MG',
    'america rn': 'América-RN',
    'botafogo sp': 'Botafogo-SP',
    'botafogo pb': 'Botafogo-PB',
    'botafogo rj': 'Botafogo',
    'operario pr': 'Operário-PR',
    'ypiranga rs': 'Ypiranga-RS',
    'inter de milao': 'Inter de Milão',
    'inter milao': 'Inter de Milão',
    'olymp de marselha': 'Olympique de Marseille',
    'olympique marselha': 'Olympique de Marseille',
    'olympique de marselha': 'Olympique de Marseille',
    'sporting portugal': 'Sporting CP',
    'valencia club': 'Valencia',
    'atletico madrid': 'Atlético de Madrid',
    'atletico de madrid': 'Atlético de Madrid',
    'rb bragantino': 'Bragantino',
    'red bull bragantino': 'Bragantino',
    'psg': 'Paris Saint-Germain',
    'paris saint germain': 'Paris Saint-Germain',
    'manchester utd': 'Manchester United',
    'manchester city': 'Manchester City',
    'bayern de munique': 'Bayern München',
    'bayern munique': 'Bayern München',
    'borussia dortmund': 'Borussia Dortmund',
    'real sociedad': 'Real Sociedad',
    'real betis': 'Real Betis',
    'rayo vallecano': 'Rayo Vallecano',
    'crystal palace': 'Crystal Palace',
    'leeds united': 'Leeds United',
    'aston villa': 'Aston Villa',
    'west ham': 'West Ham',
    'newcastle': 'Newcastle',
    'nottingham forest': 'Nottingham Forest',
    'tottenham': 'Tottenham',
    'sao paulo': 'São Paulo',
    'gremio': 'Grêmio',
    'ceara': 'Ceará',
    'vitoria': 'Vitória',
    'goias': 'Goiás',
    'cuiaba': 'Cuiabá',
    'avai': 'Avaí',
    'criciuma': 'Criciúma',
    'nautico': 'Náutico',
    'sampaio correa': 'Sampaio Corrêa',
    'confianca': 'Confiança',
    'ferroviaria': 'Ferroviária',
    'sao bernardo': 'São Bernardo',
    'athletic club': 'Athletic Club-MG',
    'athletic mg': 'Athletic Club-MG',
}


def _instalar_fallback_dns_caixa():
    """
    Se o resolver local (systemd-resolved) falhar ao resolver servicebus2.caixa.gov.br,
    usa resolução DNS direta (1.1.1.1 / 8.8.8.8) apenas para esse host oficial da Caixa.
    """
    try:
        socket.getaddrinfo(CAIXA_HOST, 443)
        return
    except socket.gaierror:
        pass

    ips = []
    for dns_srv in ('1.1.1.1', '8.8.8.8'):
        try:
            out = subprocess.check_output(
                ['dig', '+short', '+time=3', f'@{dns_srv}', CAIXA_HOST],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=6,
            )
            for ln in out.splitlines():
                ln = ln.strip()
                if ln and all(c.isdigit() or c == '.' for c in ln) and ln.count('.') == 3:
                    ips.append(ln)
            if ips:
                break
        except Exception:
            continue

    if not ips:
        return

    _orig_getaddrinfo = socket.getaddrinfo

    def _patched_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        if host == CAIXA_HOST:
            return _orig_getaddrinfo(ips[0], port, family, type, proto, flags)
        return _orig_getaddrinfo(host, port, family, type, proto, flags)

    socket.getaddrinfo = _patched_getaddrinfo
    print(f"DNS fallback ativo para {CAIXA_HOST} -> {ips[0]}")


def _norm(txt: str) -> str:
    nfkd = unicodedata.normalize('NFKD', str(txt or ''))
    s = ''.join(c for c in nfkd if not unicodedata.combining(c)).lower()
    for ch in ('/', '-', '.', '(', ')'):
        s = s.replace(ch, ' ')
    return ' '.join(s.split())


def _canonicalizar_loteca(nome: str, uf: str = '') -> str:
    n_base = _norm(nome)
    n_uf = f"{n_base} {uf.lower()}".strip() if uf else n_base
    if n_uf in ALIASES_LOTECA:
        return ALIASES_LOTECA[n_uf]
    if n_base in ALIASES_LOTECA:
        return ALIASES_LOTECA[n_base]
    if uf:
        c_uf = canonicalizar_nome_time(f"{nome} {uf}")
        if _norm(c_uf) != n_uf:
            return c_uf
    return canonicalizar_nome_time(nome)


def _score_nome(nome_lot: str, uf: str, cand: str) -> float:
    can_lot = _norm(_canonicalizar_loteca(nome_lot, uf))
    can_cand = _norm(cand)
    if not can_lot or not can_cand:
        return 0.0
    if can_lot == can_cand:
        return 1.0

    a = _norm(nome_lot)
    base = max(
        difflib.SequenceMatcher(None, a, can_cand).ratio(),
        difflib.SequenceMatcher(None, can_lot, can_cand).ratio(),
        difflib.SequenceMatcher(None, f"{a} {uf.lower()}".strip(), can_cand).ratio(),
    )
    tok_a = a.split()[0]
    if len(tok_a) >= 4 and (can_cand.startswith(tok_a) or tok_a in can_cand.split()):
        base = max(base, 0.80)
    if uf and can_cand.endswith(' ' + uf.lower()):
        base += 0.10
    elif uf and len(can_cand.split()) > 1 and len(can_cand.split()[-1]) == 2 and can_cand.split()[-1] != uf.lower():
        base -= 0.28  # UF diferente (ex: Atlético-GO vs Atlético-MG)
    return base


def _ap_para_seq(ap: float) -> str:
    pts = max(0, min(15, int(round(float(ap) * 15.0))))
    if pts == 14:
        pts = 13
    n_v = pts // 3
    n_e = pts % 3
    n_d = max(0, 5 - n_v - n_e)
    return 'V' * n_v + 'E' * n_e + 'D' * n_d


# ── 1. Download dos concursos ─────────────────────────────────────────────────
def baixar_concursos(qtd: int) -> list:
    _instalar_fallback_dns_caixa()
    r0 = RaspadorLoteca()
    ult = r0.obter_ultimo_apurado()
    if 'erro' in ult:
        raise RuntimeError(ult['erro'])
    fim = int(ult['numero'])
    inicio = max(1, fim - qtd + 1)
    numeros = list(range(inicio, fim + 1))

    em_cache = sum(
        1 for n in numeros
        if os.path.exists(os.path.join(RaspadorLoteca.PASTA_CACHE, f"concurso_{n}.json"))
    )
    print(f"Concursos {inicio}..{fim} ({len(numeros)} rodadas; {em_cache} já em cache)...")

    concluidos = [0]
    t0 = time.time()

    def _get(n):
        caminho = os.path.join(RaspadorLoteca.PASTA_CACHE, f"concurso_{n}.json")
        if os.path.exists(caminho):
            try:
                with open(caminho, 'r', encoding='utf-8') as f:
                    d = json.load(f)
                if d.get('jogos'):
                    concluidos[0] += 1
                    return d
            except Exception:
                pass

        r = RaspadorLoteca()
        for tent in range(4):
            d = r.obter_concurso(n)
            if 'erro' not in d and d.get('jogos'):
                concluidos[0] += 1
                if concluidos[0] % 50 == 0:
                    print(f"  progresso download: {concluidos[0]}/{len(numeros)} ({time.time() - t0:.1f}s)", flush=True)
                return d
            time.sleep(0.6 * (tent + 1))
        return None

    with ThreadPoolExecutor(max_workers=10) as ex:
        res = list(ex.map(_get, numeros))

    concursos = [c for c in res if c]
    print(f"  {len(concursos)}/{len(numeros)} concursos obtidos em {time.time() - t0:.1f}s.", flush=True)
    return concursos


# ── 2. Índices do acervo ──────────────────────────────────────────────────────
def indexar_acervo(g: GerenciadorDados) -> tuple[dict, dict, list]:
    idx_data = {}
    vistos = set()
    for lista in g.memoria_confrontos_geral.values():
        for j in lista:
            dt = j.get('data')
            if dt is None or id(j) in vistos:
                continue
            vistos.add(id(j))
            idx_data.setdefault(dt.date(), []).append(j)

    norm_para_time = {}
    todos_times = list(g.jogos_por_time.keys())
    for t in todos_times:
        norm_para_time[_norm(t)] = t
    return idx_data, norm_para_time, todos_times


def _parse_data_jogo(jl: dict, data_apuracao: str):
    for raw, offset in ((jl.get('data_jogo', ''), 0), (data_apuracao, -1)):
        txt = str(raw or '')[:10]
        try:
            return datetime.strptime(txt, '%d/%m/%Y') + timedelta(days=offset)
        except Exception:
            continue
    return None


def localizar_jogo(idx_data: dict, jl: dict, data_apuracao: str = ''):
    """Encontra a partida exata do acervo correspondente ao jogo da Loteca."""
    dt_full = _parse_data_jogo(jl, data_apuracao)
    if dt_full is None:
        return None, False
    dt = dt_full.date()
    melhor, melhor_sc, invertido = None, 0.0, False
    for delta in (0, -1, 1, -2, 2, -3, 3):
        for j in idx_data.get(dt + timedelta(days=delta), []):
            sm = _score_nome(jl['mandante'], jl.get('uf_mandante', ''), j['mandante'])
            sv = _score_nome(jl['visitante'], jl.get('uf_visitante', ''), j['visitante'])
            if min(sm, sv) >= 0.65 and sm + sv > melhor_sc:
                melhor, melhor_sc, invertido = j, sm + sv, False
            sm2 = _score_nome(jl['mandante'], jl.get('uf_mandante', ''), j['visitante'])
            sv2 = _score_nome(jl['visitante'], jl.get('uf_visitante', ''), j['mandante'])
            if min(sm2, sv2) >= 0.75 and sm2 + sv2 > melhor_sc + 0.15:
                melhor, melhor_sc, invertido = j, sm2 + sv2, True
        if melhor is not None and melhor_sc >= 1.85:
            break
    return melhor, invertido


def resolver_time_acervo(nome: str, uf: str, norm_para_time: dict, todos_times: list, cache_res: dict):
    chave = (nome, uf)
    if chave in cache_res:
        return cache_res[chave]
    can = _canonicalizar_loteca(nome, uf)
    n_can = _norm(can)
    if n_can in norm_para_time:
        cache_res[chave] = norm_para_time[n_can]
        return norm_para_time[n_can]
    n_raw = _norm(nome)
    if n_raw in norm_para_time:
        cache_res[chave] = norm_para_time[n_raw]
        return norm_para_time[n_raw]

    melhor, melhor_sc = None, 0.0
    for t in todos_times:
        sc = _score_nome(nome, uf, t)
        if sc > melhor_sc:
            melhor, melhor_sc = t, sc
    res = melhor if melhor_sc >= 0.84 else None
    cache_res[chave] = res
    return res


# ── 3. Previsão pré-jogo da IA ────────────────────────────────────────────────
def prever_partida_exata(g: GerenciadorDados, j: dict) -> dict:
    m, v, dt = j['mandante'], j['visitante'], j['data']
    f42 = j.get('_f42') or (15, 0, 0, 10, 10, 1.25, 1.0, 1.0, 1.25, 0, 0, 0, 0, 0.5, 0.5, 1.5, 1.5)
    (rod, sb, cls, pos_m, pos_v, gmc, gsc, gmf, gsf, sgc, sgf, s5c, s5f, ap_m, ap_v, mom_m, mom_v) = f42

    h2h = g.obter_h2h_completo(m, v, data_limite=dt)
    res_m = float(j.get('chance_reserva_m', 0.0))
    res_v = float(j.get('chance_reserva_v', 0.0))
    des_m = calcular_desespero(pos_m, rod)
    des_v = calcular_desespero(pos_v, rod)
    sob_m = calcular_soberba(res_m, pos_m, pos_v, mom_m, mom_v)
    sob_v = calcular_soberba(res_v, pos_v, pos_m, mom_v, mom_m)

    base = estimar_probabilidades(
        mom_m=mom_m, mom_v=mom_v, atk_m=gmc, def_v=gsf,
        h2h_taxa_m=h2h['taxa_m_geral'], classico=cls, risco_copa=max(res_m, res_v),
        pos_m=pos_m, pos_v=pos_v, saldo_5_m=s5c, saldo_5_v=s5f,
        des_m=des_m, des_v=des_v, soberba_m=sob_m, soberba_v=sob_v,
        h2h_aprov_m=h2h['aproveitamento_m'],
        eh_serie_b=sb, h2h_peso_total=h2h['peso_total_geral'],
    )
    # Mistura com a força Elo pré-jogo da época (já calculada sem leakage)
    pm_e, pv_e = float(j.get('prob_m_epoca', 0.41)), float(j.get('prob_v_epoca', 0.29))
    pm_b = 0.5 * base['pct_m'] + 0.5 * pm_e
    pv_b = 0.5 * base['pct_v'] + 0.5 * pv_e
    pe_b = max(0.05, 1.0 - pm_b - pv_b)
    tot_b = pm_b + pe_b + pv_b
    pm_b, pe_b, pv_b = pm_b / tot_b, pe_b / tot_b, pv_b / tot_b

    serie = pd.Series({
        'Time da Casa': m, 'Time Visitante': v, 'Data_Datetime': pd.Timestamp(dt),
        'Rodada': rod, 'Eh_Serie_B': sb, 'É_Clássico': cls,
        'Posicao_Mandante': pos_m, 'Posicao_Visitante': pos_v,
        'Media_GM_Casa': gmc, 'Media_GS_Casa': gsc, 'Media_GM_Fora': gmf, 'Media_GS_Fora': gsf,
        'Forca_Atk_M': gmc / 1.3, 'Forca_Def_V': gsf / 1.3,
        'Saldo_Gols_Casa_Mandante': sgc, 'Saldo_Gols_Fora_Visitante': sgf,
        'Saldo_Ultimos_5_Casa_Mandante': s5c, 'Saldo_Ultimos_5_Fora_Visitante': s5f,
        'Sequencia_5_Mandante': _ap_para_seq(ap_m), 'Sequencia_5_Visitante': _ap_para_seq(ap_v),
        'Momentum_M': mom_m, 'Momentum_V': mom_v,
        'Desespero_Mandante': des_m, 'Desespero_Visitante': des_v,
        'Soberba_Mandante': sob_m, 'Soberba_Visitante': sob_v,
        'Risco_Soberba': max(res_m, res_v),
        'H2H_Taxa_Vits_M': h2h['taxa_m_geral'], 'H2H_Aproveitamento_M': h2h['aproveitamento_m'],
        'H2H_Peso_Vits_M_Casa': h2h['peso_vits_m_mando'],
        'H2H_Peso_Derrotas_M_Casa': h2h['peso_vits_v_mando'],
        'H2H_Peso_Empates_H2H': h2h['peso_empates_mando'],
        'Prob_Vit_M': pm_b, 'Prob_Emp': pe_b, 'Prob_Vit_V': pv_b,
    })
    cal = calibrar_ia_confronto_h2h(
        serie, h2h, ctx_m={'risco_soberba': res_m}, ctx_v={'risco_soberba': res_v}
    )
    if cal.get('tem_historico'):
        return {
            'pm': cal['pct_m'], 'pe': cal['pct_e'], 'pv': cal['pct_v'],
            'pm_base': pm_b, 'pe_base': pe_b, 'pv_base': pv_b,
            'risco': max(res_m, res_v), 'h2h': cal['total_passado'],
        }
    return {
        'pm': pm_b, 'pe': pe_b, 'pv': pv_b,
        'pm_base': pm_b, 'pe_base': pe_b, 'pv_base': pv_b,
        'risco': max(res_m, res_v), 'h2h': 0,
    }


def prever_por_times_acervo(g: GerenciadorDados, m: str, v: str, dt: datetime) -> dict | None:
    """
    Quando a partida exata não está nos CSVs (ex.: estadual/copa não raspada),
    mas os clubes existem no acervo antes de dt, reconstrói o pré-jogo sem leakage.
    """
    dt_ts = pd.Timestamp(dt)
    ult_c = g.obter_ultimos_jogos(m, 'casa', dt_ts, 5)
    ult_f = g.obter_ultimos_jogos(v, 'fora', dt_ts, 5)
    h2h = g.obter_h2h_completo(m, v, data_limite=dt)
    if not ult_c and not ult_f and h2h['total_geral'] == 0:
        return None

    s5c = sum(x['gols_pro'] - x['gols_contra'] for x in ult_c)
    s5f = sum(x['gols_pro'] - x['gols_contra'] for x in ult_f)
    gmc = (sum(x['gols_pro'] for x in ult_c) / len(ult_c)) if ult_c else 1.25
    gsc = (sum(x['gols_contra'] for x in ult_c) / len(ult_c)) if ult_c else 1.00
    gmf = (sum(x['gols_pro'] for x in ult_f) / len(ult_f)) if ult_f else 1.00
    gsf = (sum(x['gols_contra'] for x in ult_f) / len(ult_f)) if ult_f else 1.25
    seq_m = ''.join(('V' if x['gols_pro'] > x['gols_contra'] else ('E' if x['gols_pro'] == x['gols_contra'] else 'D')) for x in reversed(ult_c)) or '-'
    seq_v = ''.join(('V' if x['gols_pro'] > x['gols_contra'] else ('E' if x['gols_pro'] == x['gols_contra'] else 'D')) for x in reversed(ult_f)) or '-'
    mom_m = calcular_momentum(list(seq_m) if seq_m != '-' else [])
    mom_v = calcular_momentum(list(seq_v) if seq_v != '-' else [])

    ctx_m = g.obter_contexto_copa(m, dt)
    ctx_v = g.obter_contexto_copa(v, dt)
    res_m = float(ctx_m.get('risco_soberba', 0.0))
    res_v = float(ctx_v.get('risco_soberba', 0.0))

    base = estimar_probabilidades(
        mom_m=mom_m, mom_v=mom_v, atk_m=gmc, def_v=gsf,
        h2h_taxa_m=h2h['taxa_m_geral'], risco_copa=max(res_m, res_v),
        saldo_5_m=s5c, saldo_5_v=s5f,
        h2h_aprov_m=h2h['aproveitamento_m'],
        h2h_peso_total=h2h['peso_total_geral'],
    )
    pm_b, pe_b, pv_b = base['pct_m'], base['pct_e'], base['pct_v']

    serie = pd.Series({
        'Time da Casa': m, 'Time Visitante': v, 'Data_Datetime': dt_ts,
        'Rodada': 15, 'Eh_Serie_B': 0, 'É_Clássico': 0,
        'Posicao_Mandante': 0, 'Posicao_Visitante': 0,
        'Media_GM_Casa': gmc, 'Media_GS_Casa': gsc, 'Media_GM_Fora': gmf, 'Media_GS_Fora': gsf,
        'Forca_Atk_M': gmc / 1.3, 'Forca_Def_V': gsf / 1.3,
        'Saldo_Gols_Casa_Mandante': s5c, 'Saldo_Gols_Fora_Visitante': s5f,
        'Saldo_Ultimos_5_Casa_Mandante': s5c, 'Saldo_Ultimos_5_Fora_Visitante': s5f,
        'Sequencia_5_Mandante': seq_m, 'Sequencia_5_Visitante': seq_v,
        'Momentum_M': mom_m, 'Momentum_V': mom_v,
        'Desespero_Mandante': 0.0, 'Desespero_Visitante': 0.0,
        'Risco_Soberba': max(res_m, res_v),
        'H2H_Taxa_Vits_M': h2h['taxa_m_geral'], 'H2H_Aproveitamento_M': h2h['aproveitamento_m'],
        'H2H_Peso_Vits_M_Casa': h2h['peso_vits_m_mando'],
        'H2H_Peso_Derrotas_M_Casa': h2h['peso_vits_v_mando'],
        'H2H_Peso_Empates_H2H': h2h['peso_empates_mando'],
        'Prob_Vit_M': pm_b, 'Prob_Emp': pe_b, 'Prob_Vit_V': pv_b,
    })
    cal = calibrar_ia_confronto_h2h(serie, h2h, ctx_m=ctx_m, ctx_v=ctx_v)
    if cal.get('tem_historico'):
        return {
            'pm': cal['pct_m'], 'pe': cal['pct_e'], 'pv': cal['pct_v'],
            'pm_base': pm_b, 'pe_base': pe_b, 'pv_base': pv_b,
            'risco': max(res_m, res_v), 'h2h': cal['total_passado'],
        }
    return {
        'pm': pm_b, 'pe': pe_b, 'pv': pv_b,
        'pm_base': pm_b, 'pe_base': pe_b, 'pv_base': pv_b,
        'risco': max(res_m, res_v), 'h2h': 0,
    }


# ── 4. Filtro de Seleções Nacionais & Simulação Oficial (Motor Completo IA) ───
UFS_BRASIL = {
    'AC', 'AL', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MG', 'MS', 'MT',
    'PA', 'PB', 'PE', 'PI', 'PR', 'RJ', 'RN', 'RO', 'RR', 'RS', 'SC', 'SE', 'SP', 'TO',
}

SELECOES_NACIONAIS_NORM = {
    'africa do sul', 'albania', 'alemanha', 'andorra', 'angola', 'arabia saudita', 'argelia',
    'argentina', 'armenia', 'australia', 'austria', 'azerbaijao', 'belgica', 'bielorrussia',
    'bolivia', 'bosnia', 'bosnia herzegovin', 'bosnia e herzegovina', 'brasil', 'bulgaria',
    'cabo verde', 'camaroes', 'canada', 'catar', 'qatar', 'cazaquistao', 'chile', 'china',
    'chipre', 'colombia', 'congo', 'coreia do sul', 'coreia do norte', 'costa do marfim',
    'costa rica', 'croacia', 'curacao', 'dinamarca', 'egito', 'el salvador', 'emirados arabes',
    'equador', 'escocia', 'escocia sct', 'eslovaquia', 'eslovenia', 'espanha', 'estados unidos',
    'eua', 'estonia', 'finlandia', 'franca', 'gabao', 'gana', 'georgia', 'gibraltar', 'grecia',
    'guadalupe', 'guatemala', 'guine', 'guinea bissau', 'guine bissau', 'haiti', 'holanda',
    'paises baixos', 'honduras', 'hungria', 'ilhas faroe', 'inglaterra', 'ira', 'iraque',
    'irlanda', 'irlanda do norte', 'islandia', 'israel', 'italia', 'jamaica', 'japao',
    'jordania', 'kosovo', 'letonia', 'liechtenstein', 'lituania', 'luxemburgo',
    'macedonia do nort', 'macedonia do norte', 'malta', 'marrocos', 'mexico', 'moldavia',
    'montenegro', 'nicaragua', 'nigeria', 'noruega', 'nova zelandia', 'pais de gales',
    'panama', 'paraguai', 'peru', 'polonia', 'portugal', 'quenia', 'republica tcheca',
    'tchequia', 'romenia', 'russia', 'san marino', 'senegal', 'servia', 'servia ser',
    'singapura', 'suecia', 'suica', 'tunisia', 'turquia', 'ucrania', 'uruguai',
    'uzbequistao', 'uzbequistao uzb', 'venezuela', 'zambia',
}


def detectar_jogos_selecao(concurso: dict) -> list[str]:
    """
    Retorna lista de jogos de seleções nacionais encontrados no concurso.
    Times com UF brasileira válida (ex.: BRASIL/RS = Brasil de Pelotas) são clubes e nunca são anulados.
    """
    achados = []
    for j in concurso.get('jogos', []):
        for kt, ku in (('mandante', 'uf_mandante'), ('visitante', 'uf_visitante')):
            t = str(j.get(kt, '') or '').strip()
            u = str(j.get(ku, '') or '').strip().upper()
            if u in UFS_BRASIL:
                continue
            tn = _norm(t)
            tn_limpo = (
                tn.replace(' fem', '')
                .replace(' sub20', '')
                .replace(' sub 20', '')
                .replace(' sub23', '')
                .replace(' sub 23', '')
                .replace(' olimpica', '')
                .strip()
            )
            if tn in SELECOES_NACIONAIS_NORM or tn_limpo in SELECOES_NACIONAIS_NORM:
                achados.append(f"J{j.get('seq')}: {j.get('mandante')} x {j.get('visitante')}")
                break
    return achados


def _classificar_regime_decisao(ja: dict) -> str:
    """Classifica qual regra tática principal governou a decisão da IA na partida."""
    zeb = str(ja.get('zebra', '') or '')
    if zeb.startswith('Descartada') and '20' in zeb:
        return 'desc_20'
    if zeb.startswith('Descartada'):
        return 'desc_mando'
    if ja.get('zebra_alta'):
        return 'zebra_ativa'
    if 'Empate Provável' in zeb or ('Ambos c/ Copa' in zeb and ja.get('codigo_seco') == 'X'):
        return 'ambos_emp'
    if 'Ambos c/ Copa' in zeb:
        return 'ambos_mando'
    return 'livre'


_SIM_STATE = {}


def _worker_simular_concurso(item: tuple) -> tuple[dict, int, int, int]:
    """Worker paralelo (fork COW no Linux) para simular 1 concurso completo com zero data leakage."""
    c, dt_treino = item
    g = _SIM_STATE['g']
    cache_indices = _SIM_STATE['cache_indices']
    analisar_fn = _SIM_STATE['analisar_fn']
    montar_fn = _SIM_STATE['montar_fn']

    dt_ap = str(c.get('data_apuracao', '') or '')
    analise = analisar_fn(
        g, c,
        cache_indices=cache_indices,
        data_limite_treino=dt_treino,
        usar_cache_rapido_historico=True,
    )

    v_3d = montar_fn(analise['jogos'], max_duplos=3, max_triplos=0)
    v_6d = montar_fn(analise['jogos'], max_duplos=6, max_triplos=0)
    v_4t = montar_fn(analise['jogos'], max_duplos=0, max_triplos=4)
    v_5d3t = montar_fn(analise['jogos'], max_duplos=5, max_triplos=3)

    mapa_jl = {int(j['seq']): j for j in c['jogos']}
    jogos_rod = []
    zebras_ativas_rod = 0
    descartadas_20_rod = 0
    t_jogos = t_exatos = t_recons = 0

    for ja in analise['jogos']:
        sq = int(ja['seq'])
        jl = mapa_jl.get(sq, {})
        col_real = str(jl.get('coluna', '-'))
        placar_str = str(jl.get('placar_str', '') or '-')
        if (not placar_str or placar_str == '-') and ja.get('jogo_row') is not None:
            placar_str = str(ja['jogo_row'].get('Placar', '-') or '-')

        u5c = ja.get('ult5_casa_m') or {}
        u5f = ja.get('ult5_fora_v') or {}
        regime = _classificar_regime_decisao(ja)
        if regime == 'zebra_ativa':
            zebras_ativas_rod += 1
        elif regime == 'desc_20':
            descartadas_20_rod += 1

        cod_v6 = v_6d['detalhes'][sq]['codigo']
        cod_v4t = v_4t['detalhes'][sq]['codigo']
        cod_v53 = v_5d3t['detalhes'][sq]['codigo']
        cod_v3d = v_3d['detalhes'][sq]['codigo']

        jogos_rod.append({
            's': sq,
            'm': ja['mandante'],
            'v': ja['visitante'],
            'cp': ja.get('campeonato', ''),
            'pl': placar_str,
            'r': col_real,
            'pm': round(float(ja['pm']), 3),
            'pe': round(float(ja['pe']), 3),
            'pv': round(float(ja['pv']), 3),
            'sc': ja['codigo_seco'],
            'dp': ja['codigo_duplo'],
            'v3': cod_v3d,
            'v6': cod_v6,
            'v4': cod_v4t,
            'v53': cod_v53,
            'uc': ja.get('ult5_casa_m_seq', '-'),
            'uf': ja.get('ult5_fora_v_seq', '-'),
            'apc': round(float(u5c.get('aproveitamento', 0.5) or 0.0), 3) if u5c.get('jogos') else 0.50,
            'apf': round(float(u5f.get('aproveitamento', 0.38) or 0.0), 3) if u5f.get('jogos') else 0.38,
            'dt': round(float(ja.get('diff_pts_tabela', 0.0)), 1),
            'di': round(float(ja.get('diff_pts_ia', 0.0)), 1),
            'pim': round(float(ja.get('pts_ia_m', 105.0)), 1),
            'piv': round(float(ja.get('pts_ia_v', 105.0)), 1),
            'rcm': round(float(ja.get('risco_copa_m', 0.0)), 2),
            'rcv': round(float(ja.get('risco_copa_v', 0.0)), 2),
            'iz': round(float(ja.get('indice_zebra', 0.0)), 2),
            'za': 1 if ja.get('zebra_alta') else 0,
            'zb': ja.get('zebra', ''),
            'rg': regime,
            'or': ja.get('origem', 'fallback'),
            'h2h': int(ja.get('h2h_total', 0)),
            'st': ja.get('etapas_probs'),
            'cm': ja.get('cats_pts_m'),
            'cv': ja.get('cats_pts_v'),
            'tf': [f"{x['codigo']} ({x['peso']}x)" for x in (ja.get('top_features') or [])[:3]],
        })

        t_jogos += 1
        if ja.get('origem') == 'exata':
            t_exatos += 1
        elif ja.get('origem') == 'acervo':
            t_recons += 1

    ac_seco = sum(1 for x in jogos_rod if x['r'] == x['sc'])
    ac_3d = sum(1 for x in jogos_rod if x['r'] in x['v3'])
    ac_6d = sum(1 for x in jogos_rod if x['r'] in x['v6'])
    ac_4t = sum(1 for x in jogos_rod if x['r'] in x['v4'])
    ac_5d3t = sum(1 for x in jogos_rod if x['r'] in x['v53'])

    rod_dict = {
        'concurso': int(c['numero']),
        'data': dt_ap,
        'seco': ac_seco,
        'd3': ac_3d,
        'd6': ac_6d,
        't4': ac_4t,
        'd5t3': ac_5d3t,
        'p13_6d': round(float(v_6d.get('prob_13_ou_14', 0.0)) * 100.0, 1),
        'p13_53': round(float(v_5d3t.get('prob_13_ou_14', 0.0)) * 100.0, 1),
        'zebras': zebras_ativas_rod,
        'desc20': descartadas_20_rod,
        'exatos': int(analise['tot_exatos']),
        'cobertos': int(analise['tot_cobertos']),
        'total': len(jogos_rod),
        'jogos': jogos_rod,
    }
    return rod_dict, t_jogos, t_exatos, t_recons


def simular(qtd: int = 600, anular_selecoes: bool = True) -> dict:
    import glob
    import multiprocessing as mp
    from ia_loteca import (
        analisar_concurso_loteca_ia,
        garantir_indices_acervo,
        localizar_jogo_no_df_ano,
        montar_volante_ia,
        _obter_indice_df_ano,
    )
    from utils import extrair_gols_validos

    concursos_brutos = baixar_concursos(qtd)
    mapa_c = {int(c['numero']): c for c in concursos_brutos if c and c.get('jogos')}

    # Inclui também qualquer concurso mais recente já salvo no cache local com gabarito completo (ex.: 1289)
    for fp_cache in glob.glob(os.path.join(RaspadorLoteca.PASTA_CACHE, 'concurso_*.json')):
        try:
            with open(fp_cache, 'r', encoding='utf-8') as f_c:
                dc = json.load(f_c)
            nc = int(dc.get('numero', 0))
            if nc > max(mapa_c.keys(), default=0) and dc.get('jogos'):
                if sum(1 for j in dc['jogos'] if str(j.get('coluna', '')) in ('1', 'X', '2')) == len(dc['jogos']):
                    mapa_c[nc] = dc
        except Exception:
            pass

    t0 = time.time()
    g = GerenciadorDados()
    g.carregar_h2h_global()
    g.carregar_base_copas_global()
    # Carrega DataFrames completos de 2025 e 2026 para paridade 100% literal com o Raio-X nas temporadas recentes
    for ano_rec in (2025, 2026):
        try:
            g.carregar_ano_completo(ano_rec)
        except Exception:
            pass

    nums_ord = sorted(mapa_c.keys())[-qtd:]
    janela_concursos = [mapa_c[n] for n in nums_ord]

    anulados_selecao = []
    anulados_incompletos = []
    concursos_validos = []
    for c in janela_concursos:
        jogos_c = c.get('jogos', [])
        if anular_selecoes:
            sels = detectar_jogos_selecao(c)
            if sels:
                anulados_selecao.append({
                    'concurso': int(c['numero']),
                    'data': str(c.get('data_apuracao', '') or ''),
                    'jogos_selecao': sels,
                })
                continue
        cols_validas = sum(1 for j in jogos_c if str(j.get('coluna', '')) in ('1', 'X', '2'))
        if cols_validas < 14:
            anulados_incompletos.append({
                'concurso': int(c['numero']),
                'data': str(c.get('data_apuracao', '') or ''),
                'motivo': f'Apenas {cols_validas}/14 jogos com resultado oficial (jogos cancelados/sorteio)',
            })
            continue
        concursos_validos.append(c)

    cache_indices = garantir_indices_acervo(g)
    for ano_rec in (2025, 2026):
        if ano_rec in g.cache_anos:
            _obter_indice_df_ano(g, ano_rec, cache_indices)

    # Pré-aquece os cortes trimestrais do modelo global uma única vez antes do fork paralelo
    itens_trabalho = []
    trimestres_unicos = set()
    for c in concursos_validos:
        dt_ap = str(c.get('data_apuracao', '') or '')
        dts_j = [d for d in (_parse_data_jogo(j, dt_ap) for j in c['jogos']) if d is not None]
        if dts_j:
            dt_min = min(dts_j)
            # Para o último concurso (ex.: 1289), usa dt_min exato p/ paridade 100%; para os demais, 1º dia do trimestre (estritamente <= dt_min)
            if int(c['numero']) == nums_ord[-1]:
                dt_treino = dt_min
            else:
                mes_q = ((dt_min.month - 1) // 3) * 3 + 1
                dt_treino = datetime(dt_min.year, mes_q, 1)
            trimestres_unicos.add(dt_treino)
        else:
            dt_treino = None
        itens_trabalho.append((c, dt_treino))

    for dt_q in sorted(trimestres_unicos):
        g.obter_modelo_global_features(data_limite_treino=dt_q)

    print(
        f"Acervo + {len(trimestres_unicos)} modelos trimestrais prontos em {time.time() - t0:.1f}s | "
        f"Janela: {nums_ord[0]}..{nums_ord[-1]} ({len(janela_concursos)} concursos) | "
        f"Anulados p/ seleção: {len(anulados_selecao)} | Incompletos/sorteio: {len(anulados_incompletos)} | "
        f"Válidos p/ simular: {len(concursos_validos)}",
        flush=True,
    )

    _SIM_STATE['g'] = g
    _SIM_STATE['cache_indices'] = cache_indices
    _SIM_STATE['analisar_fn'] = analisar_concurso_loteca_ia
    _SIM_STATE['montar_fn'] = montar_volante_ia

    rodadas = []
    tot_jogos = tot_exatos = tot_reconstruidos = 0
    t_sim = time.time()

    n_workers = min(max(1, (os.cpu_count() or 4)), 10)
    if sys.platform.startswith('linux') and n_workers > 1:
        ctx = mp.get_context('fork')
        with ctx.Pool(processes=n_workers) as pool:
            for idx_c, (rod_dict, tj, te, tr) in enumerate(pool.imap(_worker_simular_concurso, itens_trabalho, chunksize=6), 1):
                rodadas.append(rod_dict)
                tot_jogos += tj
                tot_exatos += te
                tot_reconstruidos += tr
                if idx_c % 50 == 0 or idx_c == len(itens_trabalho):
                    print(
                        f"  simulado ({n_workers} cores): {idx_c}/{len(itens_trabalho)} concursos válidos ({time.time() - t_sim:.1f}s) "
                        f"| último #{rod_dict['concurso']}: Seco={rod_dict['seco']}/14, 6D={rod_dict['d6']}/14, 5D+3T={rod_dict['d5t3']}/14",
                        flush=True,
                    )
    else:
        for idx_c, item in enumerate(itens_trabalho, 1):
            rod_dict, tj, te, tr = _worker_simular_concurso(item)
            rodadas.append(rod_dict)
            tot_jogos += tj
            tot_exatos += te
            tot_reconstruidos += tr
            if idx_c % 50 == 0 or idx_c == len(itens_trabalho):
                print(
                    f"  simulado: {idx_c}/{len(itens_trabalho)} concursos válidos ({time.time() - t_sim:.1f}s) "
                    f"| último #{rod_dict['concurso']}: Seco={rod_dict['seco']}/14, 6D={rod_dict['d6']}/14, 5D+3T={rod_dict['d5t3']}/14",
                    flush=True,
                )

    return {
        'qtd_verificados': len(janela_concursos),
        'concurso_inicio_janela': nums_ord[0] if nums_ord else 0,
        'concurso_fim_janela': nums_ord[-1] if nums_ord else 0,
        'anulados_selecao': anulados_selecao,
        'anulados_incompletos': anulados_incompletos,
        'rodadas': rodadas,
        'tot_jogos': tot_jogos,
        'tot_exatos': tot_exatos,
        'tot_reconstruidos': tot_reconstruidos,
        'tot_cobertos': tot_exatos + tot_reconstruidos,
    }


# ── 5. Dashboard HTML Interativo com Gráficos de Decisão da IA ────────────────
def gerar_html(res: dict, caminho: str) -> dict:
    rod = res['rodadas']
    n = len(rod)

    def _media(k):
        return round(sum(r[k] for r in rod) / max(1, n), 2)

    def _dist(k):
        d = [0] * 15
        for r in rod:
            d[min(14, max(0, int(r[k])))] += 1
        return d

    def _faixa(k, alvo):
        return sum(1 for r in rod if r[k] >= alvo)

    def _exato(k, alvo):
        return sum(1 for r in rod if r[k] == alvo)

    jogos_all = [j for r in rod for j in r['jogos']]
    tot_j = max(1, len(jogos_all))

    # Estatísticas por Regime de Decisão da IA
    nomes_regimes = {
        'desc_20': '🛡️ Zebra Descartada (> 20 pts)',
        'desc_mando': '🏠/✈️ Fortaleza / Colapso no Mando',
        'zebra_ativa': '🚨 Zebra de Copa na Semana (≤ 20 pts)',
        'ambos_emp': '⚖️ Ambos c/ Copa (Empate Topo)',
        'ambos_mando': '⚡ Ambos c/ Copa (Decidido p/ Mando)',
        'livre': '📅 Calendário Livre (42f + Casa/Fora)',
    }
    ordem_reg = ['desc_20', 'desc_mando', 'zebra_ativa', 'ambos_emp', 'ambos_mando', 'livre']
    reg_stats = []
    for rk in ordem_reg:
        sub = [j for j in jogos_all if j['rg'] == rk]
        qtd_r = len(sub)
        tx_s = round(100.0 * sum(1 for j in sub if j['r'] == j['sc']) / max(1, qtd_r), 1) if qtd_r else 0.0
        tx_6 = round(100.0 * sum(1 for j in sub if j['r'] in j['v6']) / max(1, qtd_r), 1) if qtd_r else 0.0
        tx_53 = round(100.0 * sum(1 for j in sub if j['r'] in j['v53']) / max(1, qtd_r), 1) if qtd_r else 0.0
        reg_stats.append({
            'key': rk,
            'nome': nomes_regimes[rk],
            'qtd': qtd_r,
            'tx_seco': tx_s,
            'tx_6d': tx_6,
            'tx_53': tx_53,
        })

    # Curva de calibração probabilística da opção escolhida no seco
    faixas_cal = [
        ('< 35%', 0.0, 0.35),
        ('35%–42%', 0.35, 0.42),
        ('42%–50%', 0.42, 0.50),
        ('50%–60%', 0.50, 0.60),
        ('60%–70%', 0.60, 0.70),
        ('≥ 70%', 0.70, 1.01),
    ]
    calib_labels, calib_prev, calib_real, calib_qtd = [], [], [], []
    for rot_b, lo_b, hi_b in faixas_cal:
        mapa_idx = {'1': 'pm', 'X': 'pe', '2': 'pv'}
        sub_b = [j for j in jogos_all if lo_b <= j[mapa_idx.get(j['sc'], 'pm')] < hi_b]
        if sub_b:
            p_med = round(100.0 * sum(j[mapa_idx.get(j['sc'], 'pm')] for j in sub_b) / len(sub_b), 1)
            r_med = round(100.0 * sum(1 for j in sub_b if j['r'] == j['sc']) / len(sub_b), 1)
        else:
            p_med = round(50.0 * (lo_b + min(1.0, hi_b)), 1)
            r_med = 0.0
        calib_labels.append(f"{rot_b} ({len(sub_b)}j)")
        calib_prev.append(p_med)
        calib_real.append(r_med)
        calib_qtd.append(len(sub_b))

    # Agregação por ano
    por_ano = {}
    for r in rod:
        ano = r['data'][-4:] if len(r['data']) >= 4 and r['data'][-4:].isdigit() else 'N/D'
        a = por_ano.setdefault(ano, {'n': 0, 'seco': 0, 'd6': 0, 't4': 0, 'd5t3': 0, 'p13_6d': 0, 'p13_53': 0})
        a['n'] += 1
        a['seco'] += r['seco']
        a['d6'] += r['d6']
        a['t4'] += r['t4']
        a['d5t3'] += r['d5t3']
        if r['d6'] >= 13:
            a['p13_6d'] += 1
        if r['d5t3'] >= 13:
            a['p13_53'] += 1

    anos_ord = sorted(por_ano.keys())
    serie_anos = {
        'anos': anos_ord,
        'qtd': [por_ano[a]['n'] for a in anos_ord],
        'seco': [round(por_ano[a]['seco'] / por_ano[a]['n'], 2) for a in anos_ord],
        'd6': [round(por_ano[a]['d6'] / por_ano[a]['n'], 2) for a in anos_ord],
        't4': [round(por_ano[a]['t4'] / por_ano[a]['n'], 2) for a in anos_ord],
        'd5t3': [round(por_ano[a]['d5t3'] / por_ano[a]['n'], 2) for a in anos_ord],
        'prem_6d': [por_ano[a]['p13_6d'] for a in anos_ord],
        'prem_53': [por_ano[a]['p13_53'] for a in anos_ord],
    }

    resumo = {
        'qtd_verificados': res['qtd_verificados'],
        'concurso_inicio_janela': res['concurso_inicio_janela'],
        'concurso_fim_janela': res['concurso_fim_janela'],
        'anulados_selecao': len(res['anulados_selecao']),
        'anulados_incompletos': len(res['anulados_incompletos']),
        'n_analisados': n,
        'concurso_inicio': rod[0]['concurso'] if n else 0,
        'concurso_fim': rod[-1]['concurso'] if n else 0,
        'jogos': res['tot_jogos'],
        'exatos': res['tot_exatos'],
        'reconstruidos': res['tot_reconstruidos'],
        'cobertos': res['tot_cobertos'],
        'pct_cobertura': round(100.0 * res['tot_cobertos'] / max(1, res['tot_jogos']), 1),
        'tx_acerto_seco_jogo': round(100.0 * sum(1 for j in jogos_all if j['r'] == j['sc']) / tot_j, 1),
        'tx_acerto_6d_jogo': round(100.0 * sum(1 for j in jogos_all if j['r'] in j['v6']) / tot_j, 1),
        'media_seco': _media('seco'),
        'media_3d': _media('d3'),
        'media_6d': _media('d6'),
        'media_4t': _media('t4'),
        'media_5d3t': _media('d5t3'),
        'max_seco': max((r['seco'] for r in rod), default=0),
        'max_6d': max((r['d6'] for r in rod), default=0),
        'max_4t': max((r['t4'] for r in rod), default=0),
        'max_5d3t': max((r['d5t3'] for r in rod), default=0),
        'p14_seco': _exato('seco', 14),
        'p13_ou_14_seco': _faixa('seco', 13),
        'p14_3d': _exato('d3', 14),
        'p13_ou_14_3d': _faixa('d3', 13),
        'p14_6d': _exato('d6', 14),
        'p13_ou_14_6d': _faixa('d6', 13),
        'pct_13_6d': round(100.0 * _faixa('d6', 13) / max(1, n), 2),
        'p14_4t': _exato('t4', 14),
        'p13_ou_14_4t': _faixa('t4', 13),
        'pct_13_4t': round(100.0 * _faixa('t4', 13) / max(1, n), 2),
        'p14_5d3t': _exato('d5t3', 14),
        'p13_ou_14_5d3t': _faixa('d5t3', 13),
        'pct_13_5d3t': round(100.0 * _faixa('d5t3', 13) / max(1, n), 2),
        'p12_6d': _faixa('d6', 12),
        'p12_5d3t': _faixa('d5t3', 12),
        'regimes': reg_stats,
    }

    dados_js = {
        'resumo': resumo,
        'anulados_selecao': res['anulados_selecao'],
        'anulados_incompletos': res['anulados_incompletos'],
        'labels': [str(r['concurso']) for r in rod],
        'datas': [r['data'] for r in rod],
        'seco': [r['seco'] for r in rod],
        'd3': [r['d3'] for r in rod],
        'd6': [r['d6'] for r in rod],
        't4': [r['t4'] for r in rod],
        'd5t3': [r['d5t3'] for r in rod],
        'dist_seco': _dist('seco'),
        'dist_6d': _dist('d6'),
        'dist_4t': _dist('t4'),
        'dist_5d3t': _dist('d5t3'),
        'regimes': reg_stats,
        'calib': {
            'labels': calib_labels,
            'prev': calib_prev,
            'real': calib_real,
            'qtd': calib_qtd,
        },
        'anos': serie_anos,
        'rodadas': list(reversed(rod)),  # Mais recente primeiro no explorador (ex.: 1289 no topo)
    }

    html_template = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Projeto Chronos — Backtest IA Loteca (Últimos __QTD_VER__ Concursos • Sem Seleções)</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
 :root{
  --bg:#070b12;--card:#0f172a;--card2:#131e33;--bd:#1e293b;--bd2:#334155;
  --txt:#f8fafc;--mut:#94a3b8;--cyan:#38bdf8;--green:#10b981;--emerald:#34d399;
  --purple:#a855f7;--amber:#f59e0b;--yellow:#facc15;--rose:#fb7185;--indigo:#6366f1;
 }
 *{box-sizing:border-box}
 body{background:var(--bg);color:var(--txt);font-family:Inter,Segoe UI,system-ui,sans-serif;margin:0;padding:20px 24px}
 .wrap{max-width:1540px;margin:0 auto}
 .topbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:flex-start;gap:14px;margin-bottom:18px;padding-bottom:14px;border-bottom:1px solid var(--bd)}
 h1{margin:0 0 6px;font-size:25px;letter-spacing:-.3px}
 .sub{color:var(--cyan);font-size:13.5px;line-height:1.5}
 .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:11px;margin-bottom:18px}
 .k{background:linear-gradient(180deg,var(--card),#0b1120);border:1px solid var(--bd);border-radius:11px;padding:13px 15px}
 .k span{color:var(--mut);font-size:11px;font-weight:700;letter-spacing:.45px;text-transform:uppercase}
 .k b{display:block;font-size:23px;margin-top:5px}
 .k small{color:var(--mut);font-size:11.5px;display:block;margin-top:4px;line-height:1.35}
 .card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:16px;margin-bottom:16px}
 .card-head{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px}
 .card-head h2,.card-head h3{margin:0;font-size:15.5px;display:flex;align-items:center;gap:8px}
 .btns{display:flex;flex-wrap:wrap;gap:6px}
 button.btn{background:#172236;color:#cbd5e1;border:1px solid var(--bd2);border-radius:7px;padding:6px 12px;font-size:12px;cursor:pointer;font-weight:600;transition:.15s}
 button.btn:hover{background:#1e3a8a;border-color:#3b82f6;color:#fff}
 button.btn.active{background:#2563eb;border-color:#60a5fa;color:#fff}
 button.btn-warn{background:#2c121e;color:#fda4af;border-color:#881337}
 button.btn-warn:hover,button.btn-warn.active{background:#9f1239;color:#fff}
 .grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
 .grid-exp{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;align-items:start}
 .grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
 @media(max-width:1180px){.grid2,.grid-exp,.grid3{grid-template-columns:1fr}}
 select.sel,input.search{background:#09101d;border:1px solid var(--bd2);color:var(--txt);padding:8px 12px;border-radius:7px;font-size:13px}
 select.sel{min-width:340px;font-weight:600;cursor:pointer}
 input.search{min-width:240px}
 table{width:100%;border-collapse:collapse;font-size:12.5px}
 th,td{padding:7px 8px;border-bottom:1px solid #182336;text-align:center}
 th{color:var(--mut);font-size:10.5px;text-transform:uppercase;letter-spacing:.4px;position:sticky;top:0;background:#0c1322;z-index:2}
 tr.jrow{cursor:pointer;transition:.12s}
 tr.jrow:hover{background:#17253d}
 tr.jrow.sel-row{background:#1e293b;outline:1.5px solid var(--cyan)}
 .ok{color:var(--emerald);font-weight:700}
 .no{color:var(--rose);font-weight:700}
 .hi{color:var(--yellow);font-weight:800}
 .muted{color:var(--mut)}
 .pill{display:inline-block;padding:2px 7px;border-radius:5px;font-size:10.5px;font-weight:700;white-space:nowrap}
 .p-z{background:#450a0a;color:#fca5a5;border:1px solid #991b1b}
 .p-d20{background:#064e3b;color:#6ee7b7;border:1px solid #047857}
 .p-dm{background:#1e3a8a;color:#93c5fd;border:1px solid #2563eb}
 .p-ae{background:#422006;color:#fde68a;border:1px solid #b45309}
 .p-lv{background:#1e293b;color:#cbd5e1}
 .banner-conc{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;background:#0a1120;border:1px solid var(--bd2);border-radius:10px;padding:11px 15px;margin-bottom:14px}
 .score-badges{display:flex;flex-wrap:wrap;gap:8px}
 .sbadge{padding:5px 11px;border-radius:7px;font-size:12.5px;font-weight:700;background:#152033;border:1px solid var(--bd2)}
 .sbadge.prem{background:#064e3b;border-color:#10b981;color:#6ee7b7}
 .sbadge.ouro{background:#422006;border-color:#f59e0b;color:#fde68a}
 .explain-box{background:#0a1222;border:1px solid #253855;border-left:4px solid var(--cyan);border-radius:9px;padding:13px 15px;margin-top:12px;font-size:13px;line-height:1.6}
 .explain-box b{color:#fff}
 .drawer{display:none;max-height:360px;overflow-y:auto;margin-bottom:16px}
 .tab-scroll{max-height:520px;overflow-y:auto}
</style>
</head>
<body>
<div class="wrap">

 <div class="topbar">
  <div>
   <h1>⚡ Projeto Chronos — Backtest Oficial nos Últimos __QTD_VER__ Concursos da Loteca</h1>
   <div class="sub" id="hdrSub">Carregando resultados consolidados...</div>
  </div>
  <div class="btns">
   <button class="btn btn-warn" id="btnToggleAnulados">🚫 Ver Concursos Anulados p/ Seleção (<span id="cntAnulados">0</span>)</button>
   <a href="#secExplorador" style="text-decoration:none"><button class="btn active">🔎 Ir p/ Explorador de Concursos & Gráficos de Decisão</button></a>
  </div>
 </div>

 <!-- Gaveta expansível dos concursos anulados por jogos de seleção -->
 <div class="card drawer" id="drawerAnulados">
  <div class="card-head">
   <h3>🚫 Concursos Anulados Automaticamente por Jogos de Seleção Nacional</h3>
   <span class="muted" style="font-size:12px">Regra aplicada: qualquer concurso contendo Seleção Nacional (Copa do Mundo, Eliminatórias, Euro, Copa América, Nations League, Amistosos FIFA) é anulado integralmente.</span>
  </div>
  <table id="tabAnulados">
   <thead><tr><th>Concurso</th><th>Data Apuração</th><th>Motivo / Jogos de Seleção Detectados</th></tr></thead>
   <tbody></tbody>
  </table>
 </div>

 <!-- KPIs Globais -->
 <div class="kpis" id="kpiGrid"></div>

 <!-- Gráfico 1: Linha do Tempo -->
 <div class="card">
  <div class="card-head">
   <h2>📈 Evolução Concurso a Concurso (Clique em qualquer barra/ponto para inspecionar o concurso abaixo!)</h2>
   <div class="btns" id="rangeBtns">
    <button class="btn active" data-range="all">Todos Analisados</button>
    <button class="btn" data-range="200">Últimos 200</button>
    <button class="btn" data-range="100">Últimos 100</button>
    <button class="btn" data-range="50">Últimos 50</button>
   </div>
  </div>
  <canvas id="cLinha" height="86"></canvas>
 </div>

 <!-- Gráficos 2 e 3: Distribuição de Acertos e Regimes de Decisão -->
 <div class="grid2">
  <div class="card">
   <div class="card-head"><h3>📊 Distribuição de Acertos por Concurso (0 a 14 pontos)</h3></div>
   <canvas id="cDist" height="140"></canvas>
  </div>
  <div class="card">
   <div class="card-head"><h3>🧠 Eficácia Real por Regra de Decisão da IA (Todos os Jogos)</h3></div>
   <canvas id="cRegimes" height="140"></canvas>
  </div>
 </div>

 <!-- Gráfico 4: Calibração & Evolução Anual -->
 <div class="grid2">
  <div class="card">
   <div class="card-head"><h3>🎯 Curva de Calibração (Probabilidade Prevista vs Taxa Real de Acerto Seco)</h3></div>
   <canvas id="cCalib" height="125"></canvas>
  </div>
  <div class="card">
   <div class="card-head"><h3>📅 Desempenho Médio e Concursos Premiados (13+) por Ano</h3></div>
   <canvas id="cAno" height="125"></canvas>
  </div>
 </div>

 <!-- EXPLORADOR INTERATIVO DE CADA CONCURSO + GRÁFICOS DE DECISÃO DA IA -->
 <div class="card" id="secExplorador" style="border-color:#2563eb;box-shadow:0 0 0 1px rgba(37,99,235,.25)">
  <div class="card-head">
   <h2>🔎 Explorador Individual de Concursos & Gráficos de Decisão da IA</h2>
   <div class="btns" id="filtroConcBtns">
    <button class="btn active" data-f="all">Todos</button>
    <button class="btn" data-f="14">🏆 Com 14 Pontos</button>
    <button class="btn" data-f="13_6d">🥈 ≥13 em 6 Duplos</button>
    <button class="btn" data-f="13_53">🥈 ≥13 em 5D+3T</button>
    <button class="btn" data-f="seco10">🔥 Seco ≥10</button>
    <button class="btn" data-f="zebra">🚨 Com Zebra Ativa</button>
   </div>
  </div>

  <div style="display:flex;flex-wrap:wrap;gap:9px;align-items:center;margin-bottom:14px">
   <button class="btn" id="btnPrevConc">◀ Mais Recente</button>
   <select class="sel" id="selConcurso"></select>
   <button class="btn" id="btnNextConc">Mais Antigo ▶</button>
   <input class="search" id="inpBuscaConc" placeholder="🔍 Buscar concurso (ex: 1289), data ou clube (ex: Flamengo, Chelsea)...">
   <span class="muted" id="lblContadorFiltro" style="font-size:12px"></span>
  </div>

  <div class="banner-conc" id="bannerConc"></div>

  <div class="grid-exp">
   <!-- Coluna Esquerda: Tabela dos 14 Jogos do Concurso Selecionado -->
   <div>
    <div style="font-size:12.5px;color:var(--cyan);font-weight:700;margin-bottom:7px">
     📋 14 JOGOS DO CONCURSO — Clique em qualquer jogo abaixo para abrir os 3 Gráficos de Decisão da IA à direita:
    </div>
    <div style="overflow-x:auto;border:1px solid var(--bd);border-radius:9px">
     <table id="tabJogosConc">
      <thead>
       <tr>
        <th>J</th>
        <th style="text-align:left">Confronto & Placar</th>
        <th>🏠Casa5 x ✈️Fora5</th>
        <th>ΔTab / ΔIA</th>
        <th>Regra / Zebra</th>
        <th>1 / X / 2</th>
        <th>Seco</th>
        <th>6D</th>
        <th>4T</th>
        <th>5D+3T</th>
       </tr>
      </thead>
      <tbody></tbody>
     </table>
    </div>
   </div>

   <!-- Coluna Direita: Mapa de Probabilidades dos 14 Jogos do Concurso -->
   <div style="background:var(--card2);border:1px solid var(--bd);border-radius:10px;padding:13px">
    <div style="font-size:13px;font-weight:700;margin-bottom:8px;color:#e2e8f0">
     📊 Mapa de Decisão do Concurso (Probabilidades Finais 1 / X / 2 nos 14 Jogos — Clique numa barra p/ focar o jogo)
    </div>
    <canvas id="cConc14" height="265"></canvas>
   </div>
  </div>

  <!-- Painel Inferior: Os 3 Gráficos de Decisão da IA para o Jogo Selecionado (1..14) -->
  <div style="margin-top:18px;padding-top:16px;border-top:1px solid var(--bd)">
   <div class="card-head" style="margin-bottom:8px">
    <h3 id="titJogoDecisao" style="color:var(--yellow);font-size:16.5px">🧠 Raio-X Gráfico da Decisão da IA — Jogo Selecionado</h3>
    <span class="muted" id="subJogoDecisao" style="font-size:12.5px"></span>
   </div>

   <div class="explain-box" id="boxExplicacaoIA"></div>

   <div class="grid3" style="margin-top:14px">
    <div style="background:var(--card2);border:1px solid var(--bd);border-radius:10px;padding:13px">
     <div style="font-size:12.5px;font-weight:700;margin-bottom:8px;color:var(--cyan)">
      1️⃣ Funil das 4 Etapas de Decisão (Como a % mudou até a escolha)
     </div>
     <canvas id="cEtapas" height="195"></canvas>
    </div>

    <div style="background:var(--card2);border:1px solid var(--bd);border-radius:10px;padding:13px">
     <div style="font-size:12.5px;font-weight:700;margin-bottom:8px;color:var(--emerald)">
      2️⃣ Placar das 7 Categorias das 42 Features (Casa vs Fora & Corte 20 pts)
     </div>
     <canvas id="cCats" height="195"></canvas>
    </div>

    <div style="background:var(--card2);border:1px solid var(--bd);border-radius:10px;padding:13px">
     <div style="font-size:12.5px;font-weight:700;margin-bottom:8px;color:var(--amber)">
      3️⃣ Sensores Decisivos: Mando (Casa 5J vs Fora 5J), Copa 7d & Zebra
     </div>
     <canvas id="cSensores" height="195"></canvas>
    </div>
   </div>
  </div>
 </div>

 <!-- Tabela Resumo de Todos os Concursos Analisados -->
 <div class="card">
  <div class="card-head">
   <h3>🗂️ Tabela Geral dos Concursos Analisados (Clique em qualquer linha para abrir os gráficos de decisão do concurso)</h3>
  </div>
  <div class="tab-scroll">
   <table id="tabTodosConcursos">
    <thead>
     <tr>
      <th>Concurso</th><th>Data</th><th>14 Secos</th><th>Até 3 Duplos</th>
      <th>Até 6 Duplos</th><th>Até 4 Triplos</th><th>5 Duplos + 3 Triplos</th>
      <th>Zebras Ativas</th><th>Descartes >20pts</th><th>Cobertura Acervo</th>
     </tr>
    </thead>
    <tbody></tbody>
   </table>
  </div>
 </div>

</div>

<script>
const D = __DADOS_JSON__;
const R = D.resumo;

Chart.defaults.color = '#94a3b8';
Chart.defaults.borderColor = '#1e293b';

// 1. Header & Gaveta de Seleções Anuladas
document.getElementById('hdrSub').innerHTML =
 `Janela verificada: <b>Concursos ${R.concurso_inicio_janela} a ${R.concurso_fim_janela}</b> (${R.qtd_verificados} concursos) &bull; ` +
 `<span style="color:#fda4af"><b>${R.anulados_selecao}</b> anulados por jogos de Seleção</span>` +
 (R.anulados_incompletos > 0 ? ` + <b>${R.anulados_incompletos}</b> incompletos/sorteio` : '') +
 ` &bull; <span style="color:#34d399"><b>${R.n_analisados} concursos de clubes analisados</b> (${R.jogos} jogos oficiais • zero data leakage)</span>`;

document.getElementById('cntAnulados').textContent = R.anulados_selecao;
const tbAnul = document.querySelector('#tabAnulados tbody');
D.anulados_selecao.slice().reverse().forEach(a => {
 const tr = document.createElement('tr');
 tr.innerHTML = `<td><b>#${a.concurso}</b></td><td>${a.data}</td><td style="text-align:left;color:#fda4af">${a.jogos_selecao.join(' &bull; ')}</td>`;
 tbAnul.appendChild(tr);
});
document.getElementById('btnToggleAnulados').onclick = function() {
 const dr = document.getElementById('drawerAnulados');
 const open = dr.style.display === 'block';
 dr.style.display = open ? 'none' : 'block';
 this.classList.toggle('active', !open);
};

// 2. KPIs Globais
const kpis = [
 {
  t: 'Concursos (Sem Seleções)',
  v: `${R.n_analisados} <span style="font-size:15px;color:#94a3b8">/ ${R.qtd_verificados}</span>`,
  c: 'var(--cyan)',
  s: `${R.anulados_selecao} anulados p/ seleção • Cobertura acervo: ${R.pct_cobertura}% (${R.cobertos}/${R.jogos} jogos)`
 },
 {
  t: '14 Secos (R$ 3,00)',
  v: `${R.media_seco} / 14`,
  c: '#38bdf8',
  s: `Taxa por jogo: ${R.tx_acerto_seco_jogo}% • Máx: ${R.max_seco}/14 • 13+ pts: ${R.p13_ou_14_seco}x (14 pts: ${R.p14_seco}x)`
 },
 {
  t: 'Até 6 Duplos (R$ 96,00)',
  v: `${R.media_6d} / 14`,
  c: '#34d399',
  s: `Premiados 13/14 pts: <b>${R.p13_ou_14_6d} concursos (${R.pct_13_6d}%)</b> • 14 pts: ${R.p14_6d}x • ≥12 pts: ${R.p12_6d}x`
 },
 {
  t: 'Até 4 Triplos (R$ 121,50)',
  v: `${R.media_4t} / 14`,
  c: '#c084fc',
  s: `Premiados 13/14 pts: <b>${R.p13_ou_14_4t} concursos (${R.pct_13_4t}%)</b> • 14 pts: ${R.p14_4t}x • Máx: ${R.max_4t}/14`
 },
 {
  t: '5 Duplos + 3 Triplos (Teto Caixa)',
  v: `${R.media_5d3t} / 14`,
  c: '#facc15',
  s: `Premiados 13/14 pts: <b>${R.p13_ou_14_5d3t} concursos (${R.pct_13_5d3t}%)</b> • 14 pts: ${R.p14_5d3t}x • ≥12 pts: ${R.p12_5d3t}x`
 },
 {
  t: 'Até 3 Duplos Econ. (R$ 12,00)',
  v: `${R.media_3d} / 14`,
  c: '#f59e0b',
  s: `Premiados 13/14 pts: ${R.p13_ou_14_3d} concursos • 14 pts: ${R.p14_3d}x`
 }
];
document.getElementById('kpiGrid').innerHTML = kpis.map(k =>
 `<div class="k"><span>${k.t}</span><b style="color:${k.c}">${k.v}</b><small>${k.s}</small></div>`
).join('');

// 3. Gráficos Globais
const mediaMovel = (a, k) => a.map((_, i) => {
 const s = a.slice(Math.max(0, i - k + 1), i + 1);
 return +(s.reduce((x, y) => x + y, 0) / s.length).toFixed(2);
});

let chartLinha = null;
function renderLinha(rangeVal) {
 const n = D.labels.length;
 const start = rangeVal === 'all' ? 0 : Math.max(0, n - Number(rangeVal));
 const labels = D.labels.slice(start);
 const datas = D.datas.slice(start);
 const seco = D.seco.slice(start);
 const d6 = D.d6.slice(start);
 const t4 = D.t4.slice(start);
 const d5t3 = D.d5t3.slice(start);

 if (chartLinha) chartLinha.destroy();
 chartLinha = new Chart(document.getElementById('cLinha'), {
  type: 'bar',
  data: {
   labels,
   datasets: [
    { type:'line', label:'Linha 13 Pontos (Prêmio)', data:labels.map(() => 13), borderColor:'rgba(251,191,36,.55)', borderDash:[6,4], pointRadius:0, borderWidth:1.5, order:0 },
    { type:'line', label:'Média Móvel 20 (5D+3T)', data:mediaMovel(d5t3, 20), borderColor:'#facc15', pointRadius:0, borderWidth:2.3, tension:.3, order:1 },
    { type:'line', label:'Média Móvel 20 (Até 6 Duplos)', data:mediaMovel(d6, 20), borderColor:'#34d399', pointRadius:0, borderWidth:2.2, tension:.3, order:1 },
    { type:'line', label:'Média Móvel 20 (14 Secos)', data:mediaMovel(seco, 20), borderColor:'#38bdf8', pointRadius:0, borderWidth:2.0, tension:.3, order:1 },
    { label:'5 Duplos + 3 Triplos', data:d5t3, backgroundColor:'rgba(250,204,21,.22)', borderRadius:2, order:2 },
    { label:'Até 6 Duplos', data:d6, backgroundColor:'rgba(16,185,129,.35)', borderRadius:2, order:3 },
    { label:'14 Secos', data:seco, backgroundColor:'rgba(56,189,248,.65)', borderRadius:2, order:4 }
   ]
  },
  options: {
   responsive: true,
   interaction: { mode:'index', intersect:false },
   onClick: (_, els) => {
    if (els && els.length > 0) {
     const numConc = Number(labels[els[0].index]);
     selecionarConcursoPorNumero(numConc, true);
    }
   },
   plugins: {
    tooltip: {
     callbacks: {
      title: (it) => `Concurso #${it[0].label} (${datas[it[0].dataIndex]}) — Clique p/ abrir detalhes`
     }
    }
   },
   scales: {
    y: { min:0, max:14, ticks:{ stepSize:1 }, title:{ display:true, text:'Acertos (0 a 14)' } },
    x: { ticks:{ maxTicksLimit:26 } }
   }
  }
 });
}
renderLinha('all');
document.querySelectorAll('#rangeBtns .btn').forEach(b => {
 b.onclick = () => {
  document.querySelectorAll('#rangeBtns .btn').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  renderLinha(b.dataset.range);
 };
});

new Chart(document.getElementById('cDist'), {
 type: 'bar',
 data: {
  labels: [...Array(15).keys()].map(x => x + ' pts'),
  datasets: [
   { label:'14 Secos', data:D.dist_seco, backgroundColor:'#38bdf8', borderRadius:3 },
   { label:'Até 6 Duplos', data:D.dist_6d, backgroundColor:'#10b981', borderRadius:3 },
   { label:'Até 4 Triplos', data:D.dist_4t, backgroundColor:'#a855f7', borderRadius:3 },
   { label:'5D + 3T', data:D.dist_5d3t, backgroundColor:'#facc15', borderRadius:3 }
  ]
 },
 options: {
  scales: {
   y: { title:{ display:true, text:'Qtd. de Concursos' } }
  }
 }
});

new Chart(document.getElementById('cRegimes'), {
 type: 'bar',
 data: {
  labels: D.regimes.map(r => `${r.nome.replace(/^[^ ]+ /,'')} (${r.qtd}j)`),
  datasets: [
   { label:'% Acerto no Seco', data:D.regimes.map(r => r.tx_seco), backgroundColor:'#38bdf8', borderRadius:4 },
   { label:'% Acerto em 6 Duplos', data:D.regimes.map(r => r.tx_6d), backgroundColor:'#10b981', borderRadius:4 },
   { label:'% Acerto em 5D+3T', data:D.regimes.map(r => r.tx_53), backgroundColor:'#facc15', borderRadius:4 }
  ]
 },
 options: {
  indexAxis: 'y',
  scales: {
   x: { min:0, max:100, title:{ display:true, text:'Taxa de Acerto Real (%)' } }
  }
 }
});

new Chart(document.getElementById('cCalib'), {
 type: 'bar',
 data: {
  labels: D.calib.labels,
  datasets: [
   { label:'Probabilidade Média Prevista (%)', data:D.calib.prev, backgroundColor:'rgba(99,102,241,.65)', borderRadius:4 },
   { label:'Taxa Real de Acerto no Seco (%)', data:D.calib.real, backgroundColor:'rgba(16,185,129,.78)', borderRadius:4 }
  ]
 },
 options: {
  scales: { y: { min:0, max:100, title:{ display:true, text:'Porcentagem (%)' } } }
 }
});

new Chart(document.getElementById('cAno'), {
 type: 'bar',
 data: {
  labels: D.anos.anos.map((a, i) => `${a} (${D.anos.qtd[i]})`),
  datasets: [
   { label:'Média 14 Secos', data:D.anos.seco, backgroundColor:'#38bdf8', yAxisID:'y', borderRadius:3 },
   { label:'Média 6 Duplos', data:D.anos.d6, backgroundColor:'#10b981', yAxisID:'y', borderRadius:3 },
   { label:'Média 5D+3T', data:D.anos.d5t3, backgroundColor:'#facc15', yAxisID:'y', borderRadius:3 },
   { type:'line', label:'Concursos ≥13 pts (5D+3T)', data:D.anos.prem_53, borderColor:'#fb7185', backgroundColor:'#fb7185', borderWidth:2.2, tension:.25, yAxisID:'y1' }
  ]
 },
 options: {
  scales: {
   y: { min:0, max:14, title:{ display:true, text:'Média de Acertos' } },
   y1: { position:'right', beginAtZero:true, grid:{ drawOnChartArea:false }, title:{ display:true, text:'Qtd. Concursos ≥13 pts' } }
  }
 }
});

// 4. Explorador Individual de Concursos + 4 Gráficos de Decisão da IA
const mapaPorNumero = {};
D.rodadas.forEach(r => { mapaPorNumero[r.concurso] = r; });

let listaFiltrada = D.rodadas.slice();
let filtroAtual = 'all';
let concAtual = D.rodadas[0] || null;
let chartConc14 = null, chartEtapas = null, chartCats = null, chartSensores = null;

function badgeRegime(j) {
 if (j.rg === 'desc_20') return `<span class="pill p-d20">🛡️ >20 pts (Zebra Desc.)</span>`;
 if (j.rg === 'desc_mando') return `<span class="pill p-dm">🏠/✈️ Mando Forte (Desc.)</span>`;
 if (j.rg === 'zebra_ativa') return `<span class="pill p-z">🚨 Zebra Copa (${Math.round(j.iz*100)}%)</span>`;
 if (j.rg === 'ambos_emp') return `<span class="pill p-ae">⚖️ Ambos Copa → Empate</span>`;
 if (j.rg === 'ambos_mando') return `<span class="pill p-dm">⚡ Ambos Copa → Mando</span>`;
 return `<span class="pill p-lv">📅 Livre (42f+Mando)</span>`;
}

function aplicarFiltroConcursos() {
 const q = document.getElementById('inpBuscaConc').value.trim().toLowerCase();
 listaFiltrada = D.rodadas.filter(r => {
  if (filtroAtual === '14' && r.d5t3 < 14 && r.d6 < 14 && r.t4 < 14 && r.seco < 14) return false;
  if (filtroAtual === '13_6d' && r.d6 < 13) return false;
  if (filtroAtual === '13_53' && r.d5t3 < 13) return false;
  if (filtroAtual === 'seco10' && r.seco < 10) return false;
  if (filtroAtual === 'zebra' && r.zebras <= 0) return false;
  if (!q) return true;
  if (String(r.concurso).includes(q) || r.data.toLowerCase().includes(q)) return true;
  return r.jogos.some(j => j.m.toLowerCase().includes(q) || j.v.toLowerCase().includes(q));
 });

 const sel = document.getElementById('selConcurso');
 sel.innerHTML = '';
 listaFiltrada.forEach(r => {
  const opt = document.createElement('option');
  opt.value = r.concurso;
  const star = (r.d6 >= 13 || r.d5t3 >= 13) ? '🏆 ' : '';
  opt.textContent = `${star}Concurso #${r.concurso} (${r.data}) — Seco: ${r.seco}/14 | 6D: ${r.d6}/14 | 4T: ${r.t4}/14 | 5D+3T: ${r.d5t3}/14`;
  sel.appendChild(opt);
 });
 document.getElementById('lblContadorFiltro').textContent = `${listaFiltrada.length} concurso(s) na lista`;

 if (listaFiltrada.length > 0) {
  const manter = concAtual && listaFiltrada.some(x => x.concurso === concAtual.concurso) ? concAtual : listaFiltrada[0];
  sel.value = manter.concurso;
  renderConcurso(manter);
 }
}

function selecionarConcursoPorNumero(num, scroll) {
 const r = mapaPorNumero[num];
 if (!r) return;
 concAtual = r;
 const sel = document.getElementById('selConcurso');
 if (![...sel.options].some(o => Number(o.value) === num)) {
  filtroAtual = 'all';
  document.getElementById('inpBuscaConc').value = '';
  document.querySelectorAll('#filtroConcBtns .btn').forEach(x => x.classList.toggle('active', x.dataset.f === 'all'));
  aplicarFiltroConcursos();
 }
 sel.value = num;
 renderConcurso(r);
 if (scroll) {
  document.getElementById('secExplorador').scrollIntoView({ behavior:'smooth', block:'start' });
 }
}

function renderConcurso(r) {
 if (!r) return;
 concAtual = r;
 const clsB = x => x === 14 ? 'sbadge ouro' : (x >= 13 ? 'sbadge prem' : 'sbadge');
 document.getElementById('bannerConc').innerHTML =
  `<div><b style="font-size:17px;color:#fff">Concurso #${r.concurso}</b> <span class="muted">• Apuração: ${r.data} • Cobertura acervo: ${r.cobertos}/${r.total} (${r.exatos} exatos) • Zebras ativas: ${r.zebras} • Descartes >20pts: ${r.desc20}</span></div>` +
  `<div class="score-badges">` +
   `<span class="${clsB(r.seco)}">14 Secos: ${r.seco}/14</span>` +
   `<span class="${clsB(r.d3)}">3 Duplos: ${r.d3}/14</span>` +
   `<span class="${clsB(r.d6)}">6 Duplos: ${r.d6}/14</span>` +
   `<span class="${clsB(r.t4)}">4 Triplos: ${r.t4}/14</span>` +
   `<span class="${clsB(r.d5t3)}">5D + 3T: ${r.d5t3}/14</span>` +
  `</div>`;

 // Tabela dos 14 jogos
 const tb = document.querySelector('#tabJogosConc tbody');
 tb.innerHTML = '';
 r.jogos.forEach((j, idx) => {
  const tr = document.createElement('tr');
  tr.className = 'jrow' + (idx === 0 ? ' sel-row' : '');
  tr.dataset.idx = idx;
  const okS = j.r === j.sc;
  const ok6 = j.v6.includes(j.r);
  const ok4 = j.v4.includes(j.r);
  const ok53 = j.v53.includes(j.r);
  const dtStr = (j.dt >= 0 ? '+' : '') + j.dt.toFixed(0);
  const diStr = (j.di >= 0 ? '+' : '') + j.di.toFixed(1);
  tr.innerHTML =
   `<td><b>J${String(j.s).padStart(2,'0')}</b></td>` +
   `<td style="text-align:left"><b>${j.m}</b> <span class="muted">x</span> <b>${j.v}</b> <span class="hi">${j.pl} [${j.r}]</span></td>` +
   `<td style="font-family:monospace;font-size:11.5px">${j.uc} <span class="muted">(${Math.round(j.apc*100)}%)</span> x ${j.uf} <span class="muted">(${Math.round(j.apf*100)}%)</span></td>` +
   `<td style="font-size:11.5px">${dtStr} / <b>${diStr}</b></td>` +
   `<td>${badgeRegime(j)}</td>` +
   `<td style="font-size:11.5px">${Math.round(j.pm*100)}/${Math.round(j.pe*100)}/${Math.round(j.pv*100)}%</td>` +
   `<td class="${okS?'ok':'no'}">[${j.sc}]${okS?'✅':'❌'}</td>` +
   `<td class="${ok6?'ok':'no'}">[${j.v6}]${ok6?'✅':'❌'}</td>` +
   `<td class="${ok4?'ok':'no'}">[${j.v4}]${ok4?'✅':'❌'}</td>` +
   `<td class="${ok53?'ok':'no'}">[${j.v53}]${ok53?'✅':'❌'}</td>`;
  tr.onclick = () => selecionarJogoDoConcurso(idx);
  tb.appendChild(tr);
 });

 // Gráfico horizontal dos 14 jogos do concurso
 if (chartConc14) chartConc14.destroy();
 chartConc14 = new Chart(document.getElementById('cConc14'), {
  type: 'bar',
  data: {
   labels: r.jogos.map(j => `J${String(j.s).padStart(2,'0')} ${j.m.slice(0,10)} x ${j.v.slice(0,10)} [${j.v6}]${j.v6.includes(j.r)?'✅':'❌'}`),
   datasets: [
    { label:'Casa [1] %', data:r.jogos.map(j => +(j.pm*100).toFixed(1)), backgroundColor:'#10b981' },
    { label:'Empate [X] %', data:r.jogos.map(j => +(j.pe*100).toFixed(1)), backgroundColor:'#f59e0b' },
    { label:'Fora [2] %', data:r.jogos.map(j => +(j.pv*100).toFixed(1)), backgroundColor:'#fb7185' }
   ]
  },
  options: {
   indexAxis: 'y',
   responsive: true,
   onClick: (_, els) => {
    if (els && els.length > 0) selecionarJogoDoConcurso(els[0].index);
   },
   scales: {
    x: { stacked:true, min:0, max:100, ticks:{ callback:v => v+'%' } },
    y: { stacked:true, ticks:{ font:{ size:11 } } }
   },
   plugins: {
    legend: { position:'top' },
    tooltip: {
     callbacks: {
      afterBody: (it) => {
       const j = r.jogos[it[0].dataIndex];
       return `Real: ${j.pl} [${j.r}] | Seco: [${j.sc}] | 6D: [${j.v6}] | Regra: ${j.zb}`;
      }
     }
    }
   }
  }
 });

 if (r.jogos.length > 0) selecionarJogoDoConcurso(0);
}

function explicarDecisaoJogo(j) {
 const p1 = (j.pm*100).toFixed(1), pX = (j.pe*100).toFixed(1), p2 = (j.pv*100).toFixed(1);
 const st = j.st || [[j.pm,j.pe,j.pv],[j.pm,j.pe,j.pv],[j.pm,j.pe,j.pv],[j.pm,j.pe,j.pv]];
 let passos = [];
 passos.push(`<b>1. Força Base & H2H (${j.h2h} confrontos):</b> A âncora global (Elo/EWMA) iniciou em <b>${(st[0][0]*100).toFixed(1)}% / ${(st[0][1]*100).toFixed(1)}% / ${(st[0][2]*100).toFixed(1)}%</b> e, após o Perceptron das 42 features (${j.pim} x ${j.piv} pts, saldo <b>${j.di>=0?'+':''}${j.di} pts IA</b> | tabela <b>${j.dt>=0?'+':''}${j.dt} pts</b>), ficou em <b>${(st[1][0]*100).toFixed(1)}% / ${(st[1][1]*100).toFixed(1)}% / ${(st[1][2]*100).toFixed(1)}%</b>.`);
 passos.push(`<b>2. Fator Decisivo Casa 5J vs Fora 5J:</b> ${j.m} em casa vinha de <b>${j.uc} (${Math.round(j.apc*100)}%)</b> contra ${j.v} fora com <b>${j.uf} (${Math.round(j.apf*100)}%)</b>, ajustando as probabilidades para <b>${(st[2][0]*100).toFixed(1)}% / ${(st[2][1]*100).toFixed(1)}% / ${(st[2][2]*100).toFixed(1)}%</b>.`);

 if (j.rg === 'desc_20') {
  passos.push(`<b>3. Regra de Corte > 20 Pontos (Zebra Descartada):</b> Apesar de Copa na semana (risco M:${Math.round(j.rcm*100)}% / V:${Math.round(j.rcv*100)}%), a diferença de pontuação superou 20 pontos (<b>${j.zb}</b>) — a IA <b>descartou a zebra</b> e manteve o favorito no seco <b>[${j.sc}]</b>.`);
 } else if (j.rg === 'desc_mando') {
  passos.push(`<b>3. Fortaleza / Colapso no Mando:</b> Mesmo com Copa na semana, o desempenho extremo nos últimos 5 jogos no mando (<b>${j.zb}</b>) impediu virada artificial para zebra, mantendo <b>[${j.sc}]</b>.`);
 } else if (j.rg === 'zebra_ativa') {
  passos.push(`<b>3. Zebra de Copa na Semana (≤ 20 pts):</b> Com Copa nos 7 dias (M:${Math.round(j.rcm*100)}% / V:${Math.round(j.rcv*100)}%) e diferença ≤ 20 pontos, a Zebra ativou (<b>${Math.round(j.iz*100)}%</b>). Como a IA pediu duplo <b>[${j.dp}]</b>, na aposta seca aplicou a regra anti-favorito marcando <b>[${j.sc}]</b>!`);
 } else if (j.rg === 'ambos_emp') {
  passos.push(`<b>3. Ambos com Copa na Semana:</b> Os dois clubes dividiram foco com Copa na semana sem disparidade > 20 pts (<b>${j.zb}</b>), tornando o <b>Empate [X] (${pX}%)</b> a escolha seca principal.`);
 } else if (j.rg === 'ambos_mando') {
  passos.push(`<b>3. Ambos com Copa Decidido pelo Mando:</b> Os dois clubes tinham Copa na semana, mas a superioridade nos últimos 5 jogos em casa/fora definiu <b>[${j.sc}]</b> (${j.zb}).`);
 } else {
  passos.push(`<b>3. Calendário Livre de Copa:</b> Sem desgaste de Copa na janela de 7 dias (Zebra = 0%), valeu puramente o equilíbrio das 42 features + últimos 5 jogos Casa/Fora → Probabilidades finais <b>${p1}% / ${pX}% / ${p2}%</b>.`);
 }

 passos.push(`<b>4. Decisão no Volante Otimizado (DP + 2-Opt):</b> Seco <b>[${j.sc}]</b> ${j.r===j.sc?'✅':'❌'} &bull; 6 Duplos: <b>[${j.v6}]</b> ${j.v6.includes(j.r)?'✅':'❌'} &bull; 4 Triplos: <b>[${j.v4}]</b> ${j.v4.includes(j.r)?'✅':'❌'} &bull; 5D+3T: <b>[${j.v53}]</b> ${j.v53.includes(j.r)?'✅':'❌'} &bull; Resultado Oficial: <b>${j.pl} [${j.r}]</b>.`);
 return passos.join('<br>');
}

function selecionarJogoDoConcurso(idx) {
 if (!concAtual || !concAtual.jogos[idx]) return;
 document.querySelectorAll('#tabJogosConc tr.jrow').forEach((tr, i) => {
  tr.classList.toggle('sel-row', i === idx);
 });
 const j = concAtual.jogos[idx];
 document.getElementById('titJogoDecisao').textContent =
  `🧠 Decisão da IA — Concurso #${concAtual.concurso} • Jogo ${String(j.s).padStart(2,'0')}: ${j.m} x ${j.v} (Placar Real: ${j.pl} [${j.r}])`;
 document.getElementById('subJogoDecisao').textContent =
  j.tf && j.tf.length ? `Top Features no H2H: ${j.tf.join(' • ')}` : `Competição: ${j.cp || 'Loteca'}`;
 document.getElementById('boxExplicacaoIA').innerHTML = explicarDecisaoJogo(j);

 const st = j.st || [[j.pm,j.pe,j.pv],[j.pm,j.pe,j.pv],[j.pm,j.pe,j.pv],[j.pm,j.pe,j.pv]];
 if (chartEtapas) chartEtapas.destroy();
 chartEtapas = new Chart(document.getElementById('cEtapas'), {
  type: 'bar',
  data: {
   labels: ['1. Elo/EWMA', '2. 42f + H2H', '3. Casa5 x Fora5', '4. Copa/Zebra/20p'],
   datasets: [
    { label:`Casa [1] (${j.m.slice(0,10)})`, data:st.map(x => +(x[0]*100).toFixed(1)), backgroundColor:'#10b981', borderRadius:3 },
    { label:'Empate [X]', data:st.map(x => +(x[1]*100).toFixed(1)), backgroundColor:'#f59e0b', borderRadius:3 },
    { label:`Fora [2] (${j.v.slice(0,10)})`, data:st.map(x => +(x[2]*100).toFixed(1)), backgroundColor:'#fb7185', borderRadius:3 }
   ]
  },
  options: {
   scales: { y: { min:0, max:90, ticks:{ callback:v => v+'%' } } }
  }
 });

 const cats = ['1.Contexto','2.Tabela','3.Gols','4.Força','5.Momentum','6.Copas/Psic.','7.Memória H2H'];
 const cm = j.cm || [7.5,12.5,20,15,12.5,20,17.5];
 const cv = j.cv || [7.5,12.5,20,15,12.5,20,17.5];
 if (chartCats) chartCats.destroy();
 chartCats = new Chart(document.getElementById('cCats'), {
  type: 'bar',
  data: {
   labels: cats,
   datasets: [
    { label:`🏠 ${j.m.slice(0,12)} (${j.pim} pts)`, data:cm, backgroundColor:'#38bdf8', borderRadius:3 },
    { label:`✈️ ${j.v.slice(0,12)} (${j.piv} pts)`, data:cv, backgroundColor:'#a855f7', borderRadius:3 }
   ]
  },
  options: {
   indexAxis: 'y',
   scales: { x: { beginAtZero:true, title:{ display:true, text:`Pontos Ponderados (Δ IA = ${j.di>=0?'+':''}${j.di} pts | Corte Zebra = ±20 pts)` } } }
  }
 });

 if (chartSensores) chartSensores.destroy();
 chartSensores = new Chart(document.getElementById('cSensores'), {
  type: 'bar',
  data: {
   labels: ['🏠 Casa 5J %', '✈️ Fora 5J %', '⚡ Copa Casa %', '⚡ Copa Fora %', '🚨 Índ. Zebra %', '|Δ Pts| vs 20p'],
   datasets: [{
    label: 'Intensidade do Fator (%)',
    data: [
     Math.round(j.apc * 100),
     Math.round(j.apf * 100),
     Math.round(j.rcm * 100),
     Math.round(j.rcv * 100),
     Math.round(j.iz * 100),
     Math.min(100, Math.round((Math.max(Math.abs(j.dt), Math.abs(j.di)) / 20.0) * 100))
    ],
    backgroundColor: ['#10b981', '#6366f1', '#f59e0b', '#f97316', '#ef4444', (Math.max(Math.abs(j.dt), Math.abs(j.di)) > 20 ? '#34d399' : '#38bdf8')],
    borderRadius: 4
   }]
  },
  options: {
   plugins: {
    legend: { display:false },
    tooltip: {
     callbacks: {
      afterLabel: (ctx) => ctx.dataIndex === 5 ? '(100% = atingiu o corte de >20 pts que descarta a zebra)' : ''
     }
    }
   },
   scales: { y: { min:0, max:100, ticks:{ callback:v => v+'%' } } }
  }
 });
}

// Eventos do Explorador
document.getElementById('selConcurso').onchange = function() {
 const r = mapaPorNumero[Number(this.value)];
 if (r) renderConcurso(r);
};
document.getElementById('inpBuscaConc').addEventListener('input', aplicarFiltroConcursos);
document.querySelectorAll('#filtroConcBtns .btn').forEach(b => {
 b.onclick = () => {
  document.querySelectorAll('#filtroConcBtns .btn').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  filtroAtual = b.dataset.f;
  aplicarFiltroConcursos();
 };
});
document.getElementById('btnPrevConc').onclick = () => {
 if (!concAtual || !listaFiltrada.length) return;
 const i = listaFiltrada.findIndex(x => x.concurso === concAtual.concurso);
 if (i > 0) {
  document.getElementById('selConcurso').value = listaFiltrada[i - 1].concurso;
  renderConcurso(listaFiltrada[i - 1]);
 }
};
document.getElementById('btnNextConc').onclick = () => {
 if (!concAtual || !listaFiltrada.length) return;
 const i = listaFiltrada.findIndex(x => x.concurso === concAtual.concurso);
 if (i >= 0 && i < listaFiltrada.length - 1) {
  document.getElementById('selConcurso').value = listaFiltrada[i + 1].concurso;
  renderConcurso(listaFiltrada[i + 1]);
 }
};

// 5. Tabela Geral de Todos os Concursos Analisados
const tbAll = document.querySelector('#tabTodosConcursos tbody');
const clsC = x => x === 14 ? 'hi' : (x >= 13 ? 'ok' : (x <= 5 ? 'no' : ''));
D.rodadas.forEach(r => {
 const tr = document.createElement('tr');
 tr.className = 'jrow';
 tr.innerHTML =
  `<td><b>#${r.concurso}</b></td><td>${r.data}</td>` +
  `<td class="${clsC(r.seco)}">${r.seco}/14</td>` +
  `<td class="${clsC(r.d3)}">${r.d3}/14</td>` +
  `<td class="${clsC(r.d6)}"><b>${r.d6}/14</b></td>` +
  `<td class="${clsC(r.t4)}">${r.t4}/14</td>` +
  `<td class="${clsC(r.d5t3)}"><b>${r.d5t3}/14</b></td>` +
  `<td>${r.zebras}</td><td>${r.desc20}</td>` +
  `<td class="muted">${r.exatos}/${r.cobertos}</td>`;
 tr.onclick = () => selecionarConcursoPorNumero(r.concurso, true);
 tbAll.appendChild(tr);
});

aplicarFiltroConcursos();
</script>
</body>
</html>"""

    html_final = (
        html_template
        .replace('__QTD_VER__', str(resumo['qtd_verificados']))
        .replace('__DADOS_JSON__', json.dumps(dados_js, ensure_ascii=False))
    )

    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, 'w', encoding='utf-8') as f:
        f.write(html_final)
    return resumo


if __name__ == '__main__':
    qtd = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    res = simular(qtd, anular_selecoes=True)
    caminho = os.path.join(PASTA_SAIDA, f'simulacao_loteca_{qtd}_rodadas.html')
    resumo = gerar_html(res, caminho)
    with open(caminho.replace('.html', '.json'), 'w', encoding='utf-8') as f:
        json.dump(
            {
                'resumo': resumo,
                'anulados_selecao': res['anulados_selecao'],
                'anulados_incompletos': res['anulados_incompletos'],
                'rodadas': res['rodadas'],
            },
            f,
            ensure_ascii=False,
        )
    print(json.dumps(resumo, indent=2, ensure_ascii=False))
    print(f"\nDashboard HTML gerado em: {caminho}")

