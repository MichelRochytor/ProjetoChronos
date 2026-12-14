"""
Projeto Chronos — Simulador Retroativo da IA nas últimas N rodadas da Loteca.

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


# ── 4. Simulação ──────────────────────────────────────────────────────────────
def simular(qtd: int = 500) -> dict:
    concursos = baixar_concursos(qtd)
    t0 = time.time()
    g = GerenciadorDados()
    g.carregar_h2h_global()
    g.carregar_base_copas_global()
    idx_data, norm_para_time, todos_times = indexar_acervo(g)
    cache_times = {}
    print(f"Acervo carregado em {time.time() - t0:.1f}s ({len(todos_times)} clubes). Simulando {len(concursos)} rodadas...", flush=True)

    rodadas = []
    tot_jogos = tot_exatos = tot_reconstruidos = 0
    t_sim = time.time()

    for idx_c, c in enumerate(sorted(concursos, key=lambda x: x['numero']), 1):
        dt_ap = c.get('data_apuracao', '')
        jogos_rod = []
        for jl in c['jogos']:
            col_real = jl.get('coluna')
            if col_real not in ('1', 'X', '2'):
                continue

            j, inv = localizar_jogo(idx_data, jl, dt_ap)
            origem = 'sem_base'
            if j is not None:
                pred = prever_partida_exata(g, j)
                if inv:
                    pred['pm'], pred['pv'] = pred['pv'], pred['pm']
                    pred['pm_base'], pred['pv_base'] = pred['pv_base'], pred['pm_base']
                origem = 'exata'
                tot_exatos += 1
            else:
                dt_j = _parse_data_jogo(jl, dt_ap)
                m_can = resolver_time_acervo(jl['mandante'], jl.get('uf_mandante', ''), norm_para_time, todos_times, cache_times)
                v_can = resolver_time_acervo(jl['visitante'], jl.get('uf_visitante', ''), norm_para_time, todos_times, cache_times)
                pred = None
                if dt_j is not None and m_can and v_can and m_can != v_can:
                    pred = prever_por_times_acervo(g, m_can, v_can, dt_j)
                if pred is not None:
                    origem = 'reconstruida'
                    tot_reconstruidos += 1
                else:
                    pred = {
                        'pm': 0.45, 'pe': 0.28, 'pv': 0.27,
                        'pm_base': 0.45, 'pe_base': 0.28, 'pv_base': 0.27,
                        'risco': 0.0, 'h2h': 0,
                    }

            rec = recomendar_palpite_loteca_ia(
                pred['pm'], pred['pe'], pred['pv'], jl['mandante'], jl['visitante'], pred['risco']
            )
            rec_base = recomendar_palpite_loteca_ia(
                pred['pm_base'], pred['pe_base'], pred['pv_base'], jl['mandante'], jl['visitante'], pred['risco']
            )
            jogos_rod.append({
                'seq': jl['seq'], 'm': jl['mandante'], 'v': jl['visitante'], 'placar': jl['placar_str'],
                'real': col_real,
                'pm': round(pred['pm'], 3), 'pe': round(pred['pe'], 3), 'pv': round(pred['pv'], 3),
                'seco': rec['codigo_seco'], 'seco_base': rec_base['codigo_seco'],
                'duplo': rec['codigo_duplo'], 'prob_lider': rec['prob_lider'],
                'quer_duplo': rec['quer_duplo'], 'alerta_triplo': rec['alerta_triplo'],
                'origem': origem, 'coberto': origem != 'sem_base',
                'h2h': pred['h2h'],
            })
            tot_jogos += 1

        if not jogos_rod:
            continue

        ac_seco = sum(1 for x in jogos_rod if x['real'] == x['seco'])
        ac_base = sum(1 for x in jogos_rod if x['real'] == x['seco_base'])

        ordem = sorted(jogos_rod, key=lambda x: x['prob_lider'])
        dup1 = {ordem[0]['seq']}
        dups_pedidos = [x['seq'] for x in ordem if x['quer_duplo']]
        dup3 = set(dups_pedidos[:3]) or dup1
        dup5 = set(dups_pedidos[:5]) or dup1
        dup_ilim = set(dups_pedidos) or dup1
        triplos_ia = {x['seq'] for x in jogos_rod if x['alerta_triplo']}
        duplos_full = {x['seq'] for x in jogos_rod if x['quer_duplo'] and not x['alerta_triplo']}
        secos_full = len(jogos_rod) - len(triplos_ia) - len(duplos_full)

        def _acertos(dups, triplos=None):
            triplos = triplos or set()
            return sum(
                1 for x in jogos_rod
                if (
                    True if x['seq'] in triplos
                    else (x['real'] in x['duplo'] if x['seq'] in dups else x['real'] == x['seco'])
                )
            )

        rodadas.append({
            'concurso': c['numero'], 'data': dt_ap,
            'seco': ac_seco, 'seco_base': ac_base,
            'minimo': _acertos(dup1), 'ia3': _acertos(dup3), 'ia5': _acertos(dup5),
            'ia_ilim': _acertos(dup_ilim),
            'ia_full': _acertos(duplos_full, triplos_ia),
            'n_duplos_ia': len(dup3),
            'n_duplos_ilim': len(dup_ilim),
            'n_secos_full': secos_full,
            'n_duplos_full': len(duplos_full),
            'n_triplos_full': len(triplos_ia),
            'cobertos': sum(1 for x in jogos_rod if x['coberto']),
            'exatos': sum(1 for x in jogos_rod if x['origem'] == 'exata'),
            'total': len(jogos_rod),
            'jogos': jogos_rod,
        })

        if idx_c % 100 == 0 or idx_c == len(concursos):
            print(f"  simulado: {idx_c}/{len(concursos)} rodadas ({time.time() - t_sim:.1f}s)", flush=True)

    return {
        'rodadas': rodadas,
        'tot_jogos': tot_jogos,
        'tot_exatos': tot_exatos,
        'tot_reconstruidos': tot_reconstruidos,
        'tot_cobertos': tot_exatos + tot_reconstruidos,
    }


# ── 5. Dashboard HTML ─────────────────────────────────────────────────────────
def gerar_html(res: dict, caminho: str):
    rod = res['rodadas']
    n = len(rod)

    def _media(k):
        return sum(r[k] for r in rod) / max(1, n)

    def _dist(k):
        d = [0] * 15
        for r in rod:
            d[min(14, r[k])] += 1
        return d

    def _faixa(k, alvo):
        return sum(1 for r in rod if r[k] >= alvo)

    jogos_all = [j for r in rod for j in r['jogos']]
    j_exatos = [j for j in jogos_all if j['origem'] == 'exata']
    j_recons = [j for j in jogos_all if j['origem'] == 'reconstruida']
    j_cob = [j for j in jogos_all if j['coberto']]
    j_sem = [j for j in jogos_all if not j['coberto']]

    def _tx(lst, k='seco'):
        return round(100.0 * sum(1 for j in lst if j['real'] == j[k]) / max(1, len(lst)), 1)

    # Agregação por ano
    por_ano = {}
    for r in rod:
        ano = r['data'][-4:] if len(r['data']) >= 4 and r['data'][-4:].isdigit() else 'N/D'
        a = por_ano.setdefault(ano, {'n': 0, 'seco': 0, 'minimo': 0, 'ia3': 0, 'ia5': 0, 'ia_ilim': 0, 'ia_full': 0, 'cob': 0, 'tot': 0})
        a['n'] += 1
        a['seco'] += r['seco']
        a['minimo'] += r['minimo']
        a['ia3'] += r['ia3']
        a['ia5'] += r['ia5']
        a['ia_ilim'] += r['ia_ilim']
        a['ia_full'] += r['ia_full']
        a['cob'] += r['cobertos']
        a['tot'] += r['total']

    anos_ord = sorted(por_ano.keys())
    serie_anos = {
        'anos': anos_ord,
        'qtd': [por_ano[a]['n'] for a in anos_ord],
        'seco': [round(por_ano[a]['seco'] / por_ano[a]['n'], 2) for a in anos_ord],
        'ia3': [round(por_ano[a]['ia3'] / por_ano[a]['n'], 2) for a in anos_ord],
        'ia5': [round(por_ano[a]['ia5'] / por_ano[a]['n'], 2) for a in anos_ord],
        'ia_ilim': [round(por_ano[a]['ia_ilim'] / por_ano[a]['n'], 2) for a in anos_ord],
        'ia_full': [round(por_ano[a]['ia_full'] / por_ano[a]['n'], 2) for a in anos_ord],
        'cobertura': [round(100.0 * por_ano[a]['cob'] / max(1, por_ano[a]['tot']), 1) for a in anos_ord],
    }

    resumo = {
        'n': n,
        'concurso_inicio': rod[0]['concurso'] if n else 0,
        'concurso_fim': rod[-1]['concurso'] if n else 0,
        'jogos': res['tot_jogos'],
        'exatos': res['tot_exatos'],
        'reconstruidos': res['tot_reconstruidos'],
        'cobertos': res['tot_cobertos'],
        'pct_cobertura': round(100.0 * res['tot_cobertos'] / max(1, res['tot_jogos']), 1),
        'media_seco_base': round(_media('seco_base'), 2),
        'media_seco': round(_media('seco'), 2),
        'media_min': round(_media('minimo'), 2),
        'media_ia3': round(_media('ia3'), 2),
        'media_ia5': round(_media('ia5'), 2),
        'media_ia_ilim': round(_media('ia_ilim'), 2),
        'media_duplos_ilim': round(_media('n_duplos_ilim'), 2),
        'min_duplos_ilim': min((r['n_duplos_ilim'] for r in rod), default=0),
        'max_duplos_ilim': max((r['n_duplos_ilim'] for r in rod), default=0),
        'media_ia_full': round(_media('ia_full'), 2),
        'media_secos_full': round(_media('n_secos_full'), 2),
        'media_duplos_full': round(_media('n_duplos_full'), 2),
        'media_triplos_full': round(_media('n_triplos_full'), 2),
        'max_seco': max((r['seco'] for r in rod), default=0),
        'min_seco': min((r['seco'] for r in rod), default=0),
        'max_ia3': max((r['ia3'] for r in rod), default=0),
        'max_ia5': max((r['ia5'] for r in rod), default=0),
        'max_ia_ilim': max((r['ia_ilim'] for r in rod), default=0),
        'max_ia_full': max((r['ia_full'] for r in rod), default=0),
        'r14_seco': _faixa('seco', 14), 'r14_min': _faixa('minimo', 14), 'r14_ia3': _faixa('ia3', 14), 'r14_ia5': _faixa('ia5', 14), 'r14_ia_ilim': _faixa('ia_ilim', 14), 'r14_ia_full': _faixa('ia_full', 14),
        'r13_seco': _faixa('seco', 13), 'r13_min': _faixa('minimo', 13), 'r13_ia3': _faixa('ia3', 13), 'r13_ia5': _faixa('ia5', 13), 'r13_ia_ilim': _faixa('ia_ilim', 13), 'r13_ia_full': _faixa('ia_full', 13),
        'r12_seco': _faixa('seco', 12), 'r12_ia3': _faixa('ia3', 12), 'r12_ia5': _faixa('ia5', 12), 'r12_ia_ilim': _faixa('ia_ilim', 12), 'r12_ia_full': _faixa('ia_full', 12),
        'r10_seco': _faixa('seco', 10), 'r10_ia3': _faixa('ia3', 10), 'r10_ia5': _faixa('ia5', 10), 'r10_ia_ilim': _faixa('ia_ilim', 10), 'r10_ia_full': _faixa('ia_full', 10),
        'tx_geral': _tx(jogos_all),
        'tx_base_geral': _tx(jogos_all, 'seco_base'),
        'tx_exata': _tx(j_exatos),
        'tx_recons': _tx(j_recons),
        'tx_cob': _tx(j_cob),
        'tx_sem': _tx(j_sem),
    }

    dados = {
        'labels': [str(r['concurso']) for r in rod],
        'datas': [r['data'] for r in rod],
        'seco': [r['seco'] for r in rod],
        'seco_base': [r['seco_base'] for r in rod],
        'minimo': [r['minimo'] for r in rod],
        'ia3': [r['ia3'] for r in rod],
        'ia5': [r['ia5'] for r in rod],
        'ia_ilim': [r['ia_ilim'] for r in rod],
        'ia_full': [r['ia_full'] for r in rod],
        'n_duplos_ilim': [r['n_duplos_ilim'] for r in rod],
        'comp_full': [f"{r['n_secos_full']}S/{r['n_duplos_full']}D/{r['n_triplos_full']}T" for r in rod],
        'cobertos': [r['cobertos'] for r in rod],
        'dist_seco': _dist('seco'),
        'dist_seco_base': _dist('seco_base'),
        'dist_min': _dist('minimo'),
        'dist_ia3': _dist('ia3'),
        'dist_ia5': _dist('ia5'),
        'dist_ia_ilim': _dist('ia_ilim'),
        'dist_ia_full': _dist('ia_full'),
        'anos': serie_anos,
        'rodadas': [
            {
                'c': r['concurso'], 'd': r['data'],
                's': r['seco'], 'sb': r['seco_base'], 'm': r['minimo'], 'i': r['ia3'], 'i5': r['ia5'],
                'il': r['ia_ilim'], 'nd': r['n_duplos_ilim'],
                'fl': r['ia_full'], 'cf': f"{r['n_secos_full']}S/{r['n_duplos_full']}D/{r['n_triplos_full']}T",
                'cob': r['cobertos'], 'ex': r['exatos'], 'tot': r['total'],
                'jogos': r['jogos'],
            }
            for r in reversed(rod)
        ],
    }

    html = f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Projeto Chronos — IA nas últimas {n} rodadas da Loteca</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>
 :root{{--bg:#080c14;--card:#111827;--bd:#223049;--txt:#f8fafc;--mut:#94a3b8;--cyan:#38bdf8;--green:#10b981;--purple:#a855f7;--amber:#f59e0b;--rose:#fb7185}}
 *{{box-sizing:border-box}}
 body{{background:var(--bg);color:var(--txt);font-family:Inter,Segoe UI,Arial,sans-serif;margin:0;padding:24px}}
 .wrap{{max-width:1440px;margin:0 auto}}
 h1{{margin:0 0 6px;font-size:26px}}
 .sub{{color:var(--cyan);margin-bottom:20px;font-size:14px}}
 .kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin-bottom:18px}}
 .k{{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:13px 14px}}
 .k span{{color:var(--mut);font-size:11px;font-weight:700;letter-spacing:.4px;text-transform:uppercase}}
 .k b{{display:block;font-size:24px;margin-top:5px}}
 .k small{{color:var(--mut);font-size:11px;display:block;margin-top:3px}}
 .card{{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:16px;margin-bottom:16px}}
 .card-head{{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px;margin-bottom:12px}}
 .card-head h2,.card-head h3{{margin:0;font-size:16px}}
 .btns{{display:flex;flex-wrap:wrap;gap:6px}}
 button.btn{{background:#182235;color:#cbd5e1;border:1px solid var(--bd);border-radius:6px;padding:6px 11px;font-size:12px;cursor:pointer;font-weight:600}}
 button.btn.active,button.btn:hover{{background:#1d4ed8;border-color:#3b82f6;color:#fff}}
 .grid2{{display:grid;grid-template-columns:1.5fr 1fr;gap:16px}}
 @media(max-width:960px){{.grid2{{grid-template-columns:1fr}}}}
 .controls{{display:flex;flex-wrap:wrap;gap:8px;align-items:center}}
 input.search{{background:#0d1424;border:1px solid var(--bd);color:var(--txt);padding:7px 11px;border-radius:6px;font-size:13px;min-width:230px}}
 table{{width:100%;border-collapse:collapse;font-size:13px}}
 th,td{{padding:7px 8px;border-bottom:1px solid #1e293b;text-align:center}}
 th{{color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:.4px;position:sticky;top:0;background:var(--card)}}
 tr.r:hover{{background:#162035;cursor:pointer}}
 .det td{{text-align:left;background:#0b1220;padding:10px 14px}}
 .jgrid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:6px 16px}}
 .jitem{{font-size:12px;padding:4px 0;border-bottom:1px dashed #1e293b}}
 .ok{{color:#34d399;font-weight:700}} .no{{color:var(--rose);font-weight:700}} .hi{{color:var(--amber);font-weight:700}} .muted{{color:var(--mut)}}
 .tag{{display:inline-block;padding:1px 6px;border-radius:4px;font-size:10px;font-weight:700;margin-left:4px}}
 .tag-ex{{background:#064e3b;color:#6ee7b7}} .tag-rc{{background:#312e81;color:#c7d2fe}} .tag-sb{{background:#334155;color:#cbd5e1}}
 .tab-scroll{{max-height:560px;overflow-y:auto}}
 .note{{color:var(--mut);font-size:12px;line-height:1.6}}
</style></head><body><div class="wrap">
<h1>⚡ Projeto Chronos — Simulação da IA nas últimas {n} rodadas da Loteca</h1>
<div class="sub">Concursos {resumo['concurso_inicio']} a {resumo['concurso_fim']} • {n} rodadas • {resumo['jogos']} jogos oficiais • gerado em {datetime.now().strftime('%d/%m/%Y %H:%M')}</div>

<div class="kpis">
 <div class="k"><span>Média • 14 Secos (IA 42f)</span><b style="color:var(--cyan)">{resumo['media_seco']} / 14</b><small>IA Base (sem calib. H2H): {resumo['media_seco_base']} • Taxa: {resumo['tx_geral']}%</small></div>
 <div class="k"><span>Média • IA (≤3 / ≤5 Duplos)</span><b style="color:var(--green)">{resumo['media_ia3']} / {resumo['media_ia5']}</b><small>Mín. 1D: {resumo['media_min']} • ≤3D (R$12) • ≤5D (R$48)</small></div>
 <div class="k"><span>Média • Duplos Ilimitados</span><b style="color:#ec4899">{resumo['media_ia_ilim']} / 14</b><small>Média {resumo['media_duplos_ilim']} duplos/rod. ({resumo['min_duplos_ilim']}–{resumo['max_duplos_ilim']})</small></div>
 <div class="k"><span>Média • IA Livre (S+D+T)</span><b style="color:#facc15">{resumo['media_ia_full']} / 14</b><small>Média {resumo['media_secos_full']}S / {resumo['media_duplos_full']}D / {resumo['media_triplos_full']}T por rodada</small></div>
 <div class="k"><span>Rodadas c/ 14 Pontos</span><b style="color:var(--amber)">{resumo['r14_seco']} / {resumo['r14_ia3']} / {resumo['r14_ia_ilim']} / {resumo['r14_ia_full']}</b><small>Seco / ≤3D / Ilim. / Livre (S+D+T)</small></div>
 <div class="k"><span>Rodadas c/ 13+ Pontos</span><b style="color:var(--amber)">{resumo['r13_seco']} / {resumo['r13_ia3']} / {resumo['r13_ia_ilim']} / {resumo['r13_ia_full']}</b><small>Seco / ≤3D / Ilim. / Livre (S+D+T)</small></div>
 <div class="k"><span>Rodadas c/ 12+ Pontos</span><b>{resumo['r12_seco']} / {resumo['r12_ia3']} / {resumo['r12_ia_ilim']} / {resumo['r12_ia_full']}</b><small>Seco / ≤3D / Ilim. / Livre (S+D+T)</small></div>
 <div class="k"><span>Rodadas c/ 10+ Pontos</span><b>{resumo['r10_seco']} / {resumo['r10_ia3']} / {resumo['r10_ia_ilim']} / {resumo['r10_ia_full']}</b><small>Seco / ≤3D / Ilim. / Livre (de {n})</small></div>
 <div class="k"><span>Cobertura do Acervo</span><b>{resumo['pct_cobertura']}%</b><small>{resumo['exatos']} exatos + {resumo['reconstruidos']} times / {resumo['jogos']}</small></div>
 <div class="k"><span>% Acerto Seco por Origem</span><b>{resumo['tx_exata']}% / {resumo['tx_recons']}%</b><small>Exato / Reconstruído • Sem base: {resumo['tx_sem']}%</small></div>
</div>

<div class="card">
 <div class="card-head">
  <h2>📈 Acertos da IA por rodada da Loteca (concurso a concurso)</h2>
  <div class="btns" id="rangeBtns">
   <button class="btn active" data-range="all">Todas ({n})</button>
   <button class="btn" data-range="200">Últimas 200</button>
   <button class="btn" data-range="100">Últimas 100</button>
   <button class="btn" data-range="50">Últimas 50</button>
  </div>
 </div>
 <canvas id="cLinha" height="95"></canvas>
</div>

<div class="grid2">
 <div class="card">
  <div class="card-head"><h3>📊 Distribuição de acertos (quantas rodadas fizeram X pontos)</h3></div>
  <canvas id="cDist" height="145"></canvas>
 </div>
 <div class="card">
  <div class="card-head">
   <h3>🎯 Faixas de acerto</h3>
   <div class="btns" id="pizzaBtns">
    <button class="btn active" data-mode="ia_full">IA Livre (S+D+T)</button>
    <button class="btn" data-mode="ia_ilim">Duplos Ilim.</button>
    <button class="btn" data-mode="ia5">IA (≤5D)</button>
    <button class="btn" data-mode="ia3">IA (≤3D)</button>
    <button class="btn" data-mode="seco">IA 42f Seco</button>
    <button class="btn" data-mode="seco_base">IA Base Seco</button>
   </div>
  </div>
  <canvas id="cPizza" height="145"></canvas>
 </div>
</div>

<div class="card">
 <div class="card-head"><h3>📅 Evolução anual — Média de acertos e cobertura do acervo por ano</h3></div>
 <canvas id="cAno" height="72"></canvas>
</div>

<div class="card">
 <div class="card-head">
  <h3>🗂️ Rodada a rodada (clique em uma linha para abrir os 14 palpites)</h3>
  <div class="controls">
   <input class="search" id="busca" placeholder="Filtrar por concurso, ano ou clube...">
   <div class="btns" id="filtrosTab">
    <button class="btn active" data-min="0">Todas</button>
    <button class="btn" data-min="10">Seco ≥10</button>
    <button class="btn" data-min="12">IA ≤3D ≥12</button>
    <button class="btn" data-min="13">S+D+T ≥13</button>
    <button class="btn" data-min="14">S+D+T = 14</button>
   </div>
  </div>
 </div>
 <div class="tab-scroll">
  <table id="tab">
   <thead><tr>
    <th>Concurso</th><th>Apuração</th><th>Seco Base</th><th>Seco 42f</th>
    <th>1D</th><th>≤3D</th><th>≤5D</th><th>Duplos Ilim.</th><th>IA Livre (S+D+T)</th><th>Base</th>
   </tr></thead>
   <tbody></tbody>
  </table>
 </div>
</div>

<p class="note"><strong>Metodologia (zero data leakage):</strong> Para cada um dos 14 confrontos de cada concurso, o simulador localiza a partida no acervo histórico do Projeto Chronos (data ±3 dias + canonicalização de nomes e UF). Quando encontrada (<em>Exato</em>), usa o estado estritamente pré-jogo (força Elo da época, posição estimada, médias de gols, saldo recente, risco de time reserva e H2H ponderado até a véspera) e executa a calibração das 42 features no confronto (<code>calibrar_ia_confronto_h2h</code>). Quando a partida exata não está nos CSVs (ex.: estadual/copa não importada), mas ambos os clubes têm histórico prévio no acervo (<em>Reconstruída</em>), o estado pré-jogo é montado exclusivamente com jogos anteriores à data. Jogos sem histórico disponível usam o prior estatístico da Loteca (45% / 28% / 27%).</p>
</div>

<script>
const D = {json.dumps(dados, ensure_ascii=False)};
const mediaMovel = (a, k) => a.map((_, i) => {{
 const s = a.slice(Math.max(0, i - k + 1), i + 1);
 return +(s.reduce((x, y) => x + y, 0) / s.length).toFixed(2);
}});

Chart.defaults.color = '#94a3b8';
Chart.defaults.borderColor = '#1e293b';

let chartLinha = null;
function renderLinha(rangeVal) {{
 const n = D.labels.length;
 const start = rangeVal === 'all' ? 0 : Math.max(0, n - Number(rangeVal));
 const labels = D.labels.slice(start);
 const datas = D.datas.slice(start);
 const seco = D.seco.slice(start);
 const secoBase = D.seco_base.slice(start);
 const ia3 = D.ia3.slice(start);
 const ia5 = D.ia5.slice(start);
 const iaIlim = D.ia_ilim.slice(start);
 const iaFull = D.ia_full.slice(start);
 const compFull = D.comp_full.slice(start);
 const mmSeco = mediaMovel(seco, 20);
 const mmBase = mediaMovel(secoBase, 20);
 const mmIa3 = mediaMovel(ia3, 20);
 const mmIa5 = mediaMovel(ia5, 20);
 const mmIlim = mediaMovel(iaIlim, 20);
 const mmFull = mediaMovel(iaFull, 20);

 if (chartLinha) chartLinha.destroy();
 chartLinha = new Chart(document.getElementById('cLinha'), {{
  type: 'bar',
  data: {{
   labels,
   datasets: [
    {{ type:'line', label:'Média móvel 20 (IA Livre S+D+T)', data:mmFull, borderColor:'#facc15', pointRadius:0, borderWidth:2.6, tension:.3, order:1 }},
    {{ type:'line', label:'Média móvel 20 (Duplos Ilim.)', data:mmIlim, borderColor:'#ec4899', pointRadius:0, borderWidth:2.2, tension:.3, order:1 }},
    {{ type:'line', label:'Média móvel 20 (IA ≤5D)', data:mmIa5, borderColor:'#f59e0b', pointRadius:0, borderWidth:1.8, tension:.3, order:1 }},
    {{ type:'line', label:'Média móvel 20 (IA ≤3D)', data:mmIa3, borderColor:'#10b981', pointRadius:0, borderWidth:2.0, tension:.3, order:1 }},
    {{ type:'line', label:'Média móvel 20 (IA Base Seco)', data:mmBase, borderColor:'#c084fc', pointRadius:0, borderWidth:1.8, borderDash:[5,4], tension:.3, order:1 }},
    {{ type:'line', label:'Média móvel 20 (IA 42f Seco)', data:mmSeco, borderColor:'#38bdf8', pointRadius:0, borderWidth:2.0, tension:.3, order:1 }},
    {{ label:'Acertos IA Livre (S+D+T)', data:iaFull, backgroundColor:'rgba(250,204,21,.22)', borderRadius:2, order:2 }},
    {{ label:'Acertos Duplos Ilimitados', data:iaIlim, backgroundColor:'rgba(236,72,153,.20)', borderRadius:2, order:3 }},
    {{ label:'Acertos IA (≤3 duplos)', data:ia3, backgroundColor:'rgba(16,185,129,.28)', borderRadius:2, order:4 }},
    {{ label:'Acertos IA 42f (14 Secos)', data:seco, backgroundColor:'rgba(56,189,248,.60)', borderRadius:2, order:5 }},
   ]
  }},
  options: {{
   responsive: true,
   interaction: {{ mode:'index', intersect:false }},
   plugins: {{
    tooltip: {{
     callbacks: {{
      title: (it) => 'Concurso ' + it[0].label + ' (' + datas[it[0].dataIndex] + ') • IA Livre: ' + compFull[it[0].dataIndex]
     }}
    }}
   }},
   scales: {{
    y: {{ min:0, max:14, ticks:{{ stepSize:1 }}, title:{{ display:true, text:'Acertos (de 14)' }} }},
    x: {{ ticks:{{ maxTicksLimit:28 }}, title:{{ display:true, text:'Concurso Loteca' }} }}
   }}
  }}
 }});
}}
renderLinha('all');

document.querySelectorAll('#rangeBtns .btn').forEach(b => {{
 b.onclick = () => {{
  document.querySelectorAll('#rangeBtns .btn').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  renderLinha(b.dataset.range);
 }};
}});

new Chart(document.getElementById('cDist'), {{
 type: 'bar',
 data: {{
  labels: [...Array(15).keys()].map(String),
  datasets: [
   {{ label:'IA 42f Seco', data:D.dist_seco, backgroundColor:'#38bdf8', borderRadius:3 }},
   {{ label:'IA Base Seco', data:D.dist_seco_base, backgroundColor:'#c084fc', borderRadius:3 }},
   {{ label:'IA (≤3D)', data:D.dist_ia3, backgroundColor:'#10b981', borderRadius:3 }},
   {{ label:'IA (≤5D)', data:D.dist_ia5, backgroundColor:'#f59e0b', borderRadius:3 }},
   {{ label:'Duplos Ilim.', data:D.dist_ia_ilim, backgroundColor:'#ec4899', borderRadius:3 }},
   {{ label:'IA Livre (S+D+T)', data:D.dist_ia_full, backgroundColor:'#facc15', borderRadius:3 }},
  ]
 }},
 options: {{
  scales: {{
   x: {{ title:{{ display:true, text:'Número de acertos na rodada' }} }},
   y: {{ title:{{ display:true, text:'Quantidade de rodadas' }} }}
  }}
 }}
}});

let chartPizza = null;
const faixa = (arr, lo, hi) => arr.filter(x => x >= lo && x <= hi).length;
function renderPizza(mode) {{
 const arr = D[mode];
 const counts = [faixa(arr,0,5), faixa(arr,6,7), faixa(arr,8,9), faixa(arr,10,11), faixa(arr,12,12), faixa(arr,13,13), faixa(arr,14,14)];
 if (chartPizza) chartPizza.destroy();
 chartPizza = new Chart(document.getElementById('cPizza'), {{
  type: 'doughnut',
  data: {{
   labels: ['0–5','6–7','8–9','10–11','12','13','14'],
   datasets: [{{ data:counts, backgroundColor:['#ef4444','#fb7185','#f59e0b','#38bdf8','#6366f1','#10b981','#fbbf24'], borderColor:'#111827', borderWidth:2 }}]
  }},
  options: {{
   plugins: {{
    legend: {{ position:'right' }},
    tooltip: {{
     callbacks: {{
      label: (ctx) => {{
       const pct = (100 * ctx.raw / Math.max(1, arr.length)).toFixed(1);
       return ` ${{ctx.label}} acertos: ${{ctx.raw}} rodadas (${{pct}}%)`;
      }}
     }}
    }}
   }}
  }}
 }});
}}
renderPizza('ia_full');
document.querySelectorAll('#pizzaBtns .btn').forEach(b => {{
 b.onclick = () => {{
  document.querySelectorAll('#pizzaBtns .btn').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  renderPizza(b.dataset.mode);
 }};
}});

new Chart(document.getElementById('cAno'), {{
 type: 'bar',
 data: {{
  labels: D.anos.anos.map((a, i) => a + ' (' + D.anos.qtd[i] + ')'),
  datasets: [
   {{ label:'Média 14 Secos', data:D.anos.seco, backgroundColor:'rgba(56,189,248,.75)', yAxisID:'y', borderRadius:4 }},
   {{ label:'Média IA (≤3D)', data:D.anos.ia3, backgroundColor:'rgba(16,185,129,.75)', yAxisID:'y', borderRadius:4 }},
   {{ label:'Média Duplos Ilim.', data:D.anos.ia_ilim, backgroundColor:'rgba(236,72,153,.75)', yAxisID:'y', borderRadius:4 }},
   {{ label:'Média IA Livre (S+D+T)', data:D.anos.ia_full, backgroundColor:'rgba(250,204,21,.82)', yAxisID:'y', borderRadius:4 }},
   {{ type:'line', label:'% Cobertura Acervo', data:D.anos.cobertura, borderColor:'#a855f7', backgroundColor:'#a855f7', borderWidth:2, tension:.25, yAxisID:'y1' }},
  ]
 }},
 options: {{
  scales: {{
   y: {{ min:0, max:14, title:{{ display:true, text:'Média de acertos' }} }},
   y1: {{ position:'right', min:0, max:100, grid:{{ drawOnChartArea:false }}, title:{{ display:true, text:'Cobertura acervo (%)' }} }}
  }}
 }}
}});

const tb = document.querySelector('#tab tbody');
const cor = x => x >= 13 ? 'hi' : (x >= 10 ? 'ok' : (x <= 5 ? 'no' : ''));
let filtroMin = 0;

function renderTabela() {{
 const q = document.getElementById('busca').value.trim().toLowerCase();
 tb.innerHTML = '';
 const filtradas = D.rodadas.filter(r => {{
  if (filtroMin === 10 && r.s < 10) return false;
  if (filtroMin === 12 && r.i < 12) return false;
  if (filtroMin === 13 && r.fl < 13) return false;
  if (filtroMin === 14 && r.fl < 14) return false;
  if (!q) return true;
  if (String(r.c).includes(q) || r.d.toLowerCase().includes(q)) return true;
  return r.jogos.some(j => j.m.toLowerCase().includes(q) || j.v.toLowerCase().includes(q));
 }});
 filtradas.forEach(r => {{
  const tr = document.createElement('tr');
  tr.className = 'r';
  tr.innerHTML = `<td><b>${{r.c}}</b></td><td>${{r.d}}</td><td class="muted">${{r.sb}}</td><td class="${{cor(r.s)}}">${{r.s}}</td><td class="${{cor(r.m)}}">${{r.m}}</td><td class="${{cor(r.i)}}">${{r.i}}</td><td class="${{cor(r.i5)}}">${{r.i5}}</td><td class="${{cor(r.il)}}">${{r.il}} <span class="muted">(${{r.nd}}D)</span></td><td class="${{cor(r.fl)}}">${{r.fl}} <span class="muted">(${{r.cf}})</span></td><td class="muted">${{r.ex}}/${{r.cob}}</td>`;
  const det = document.createElement('tr');
  det.className = 'det';
  det.style.display = 'none';
  tr.onclick = () => {{
   if (det.style.display === 'none') {{
    if (!det.dataset.loaded) {{
     det.innerHTML = '<td colspan="10"><div class="jgrid">' + r.jogos.map(j => {{
      const tag = j.origem === 'exata' ? '<span class="tag tag-ex">EXATO</span>' : (j.origem === 'reconstruida' ? '<span class="tag tag-rc">TIMES</span>' : '<span class="tag tag-sb">PRIOR</span>');
      const okS = j.real === j.seco ? 'ok' : 'no';
      const okD = j.duplo.includes(j.real) ? 'ok' : 'no';
      const recIA = j.alerta_triplo ? `<span class="ok">[1X2] TRIPLO</span>` : (j.quer_duplo ? `<span class="${{okD}}">[${{j.duplo}}] DUPLO</span>` : `<span class="${{okS}}">[${{j.seco}}] SECO</span>`);
      return `<div class="jitem"><b>${{String(j.seq).padStart(2,'0')}}.</b> ${{j.m}} <b>${{j.placar}}</b> ${{j.v}} • Real [<b>${{j.real}}</b>] • IA: ${{recIA}} • ${{(j.pm*100).toFixed(0)}}/${{(j.pe*100).toFixed(0)}}/${{(j.pv*100).toFixed(0)}}% ${{tag}}</div>`;
     }}).join('') + '</div></td>';
     det.dataset.loaded = '1';
    }}
    det.style.display = '';
   }} else {{
    det.style.display = 'none';
   }}
  }};
  tb.appendChild(tr);
  tb.appendChild(det);
 }});
}}
renderTabela();
document.getElementById('busca').addEventListener('input', renderTabela);
document.querySelectorAll('#filtrosTab .btn').forEach(b => {{
 b.onclick = () => {{
  document.querySelectorAll('#filtrosTab .btn').forEach(x => x.classList.remove('active'));
  b.classList.add('active');
  filtroMin = Number(b.dataset.min);
  renderTabela();
 }};
}});
</script></body></html>"""

    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    with open(caminho, 'w', encoding='utf-8') as f:
        f.write(html)
    return resumo


if __name__ == '__main__':
    qtd = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    res = simular(qtd)
    caminho = os.path.join(PASTA_SAIDA, f'simulacao_loteca_{qtd}_rodadas.html')
    resumo = gerar_html(res, caminho)
    with open(caminho.replace('.html', '.json'), 'w', encoding='utf-8') as f:
        json.dump({'resumo': resumo, 'rodadas': res['rodadas']}, f, ensure_ascii=False)
    print(json.dumps(resumo, indent=2, ensure_ascii=False))
    print(f"\nDashboard: {caminho}")
