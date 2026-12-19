"""
PROJETO CHRONOS — Motor de Palpites e Aposta Automática da IA para Loteca
Analisa os 14 jogos de um concurso (aberto ou apurado) usando EXATAMENTE o mesmo
pipeline oficial do Raio-X Esportivo (42 features da temporada + contexto de copas
+ calibração H2H), garantindo 100% de consistência entre o Raio-X e a aba Loteca.
"""

from datetime import datetime, timedelta
import difflib
import math
import numpy as np  # type: ignore
import pandas as pd  # type: ignore

from gerenciador_dados import GerenciadorDados
from utils import (
    canonicalizar_nome_time,
    calibrar_ia_confronto_h2h,
    recomendar_palpite_loteca_ia,
    calcular_prob_13_e_14,
    aplicar_regras_zebra_calendario,
    aplicar_fator_decisivo_ultimos_mando,
    calcular_desespero,
    calcular_soberba,
)
from simular_loteca_ia import (
    ALIASES_LOTECA,
    _norm,
    _score_nome,
    _parse_data_jogo,
    _ap_para_seq,
    indexar_acervo,
    localizar_jogo,
    resolver_time_acervo,
    prever_por_times_acervo,
)


# Aliases extras para casar grafias da Caixa com os nomes usados nos CSVs do acervo
ALIASES_LOTECA_EXTRAS = {
    **ALIASES_LOTECA,
    'como': 'Como 1907',
    'olymp de marselha': 'Marseille',
    'olympique marselha': 'Marseille',
    'olympique de marselha': 'Marseille',
    'olympique de marseille': 'Marseille',
    'marselha': 'Marseille',
    'inter de milao': 'Inter de Milão',
    'inter milao': 'Inter de Milão',
    'internazionale': 'Inter de Milão',
    'milan': 'Milan',
    'ac milan': 'Milan',
    'malaga': 'Málaga',
    'valencia club': 'Valencia',
    'valencia cf': 'Valencia',
    'villarreal cf': 'Villarreal',
    'brighton': 'Brighton',
    'lyon': 'Lyon',
    'psg': 'Paris Saint-Germain',
}


def calcular_custo_loteca(duplos: int, triplos: int) -> tuple[int, float]:
    """Retorna (combinacoes, custo_reais) segundo a tabela oficial da Caixa."""
    combinacoes = (2 ** max(0, int(duplos))) * (3 ** max(0, int(triplos)))
    custo = 3.00 if combinacoes <= 2 else combinacoes * 1.50
    return combinacoes, custo


def _canon_loteca_unificado(nome: str, uf: str = '') -> str:
    """Resolve o nome da Loteca para o mesmo nome canônico usado no acervo/Raio-X."""
    n_base = _norm(nome)
    n_uf = f"{n_base} {uf.lower()}".strip() if uf else n_base
    if n_uf in ALIASES_LOTECA_EXTRAS:
        return canonicalizar_nome_time(ALIASES_LOTECA_EXTRAS[n_uf])
    if n_base in ALIASES_LOTECA_EXTRAS:
        return canonicalizar_nome_time(ALIASES_LOTECA_EXTRAS[n_base])
    if uf:
        c_uf = canonicalizar_nome_time(f"{nome} {uf}")
        if _norm(c_uf) != n_uf:
            return c_uf
    return canonicalizar_nome_time(nome)


def _similaridade_time_df(nome_lot: str, uf: str, nome_df: str) -> float:
    """Pontua similaridade entre um nome vindo da Caixa e o nome da linha do DataFrame."""
    can_lot = _norm(_canon_loteca_unificado(nome_lot, uf))
    can_df = _norm(canonicalizar_nome_time(nome_df))
    raw_df = _norm(nome_df)
    if not can_lot or not can_df:
        return 0.0
    if can_lot == can_df or can_lot == raw_df:
        return 1.0

    # Trata casos como "como" vs "como 1907" ou "lyon" vs "olympique lyonnais"
    toks_lot = can_lot.split()
    toks_df = can_df.split()
    if len(toks_lot) == 1 and len(toks_lot[0]) >= 4 and toks_lot[0] in toks_df:
        return 0.94

    sc = max(
        _score_nome(nome_lot, uf, nome_df),
        difflib.SequenceMatcher(None, can_lot, can_df).ratio(),
    )
    return sc


def garantir_indices_acervo(gerenciador: GerenciadorDados, cache_indices: dict = None) -> dict:
    """Garante que o acervo H2H/copas está carregado e retorna os índices prontos para lookup rápido."""
    if not gerenciador.h2h_carregado:
        gerenciador.carregar_h2h_global()
    if not getattr(gerenciador, 'copas_carregadas', False):
        gerenciador.carregar_base_copas_global()

    if cache_indices and cache_indices.get('idx_data') is not None:
        return cache_indices

    idx_data, norm_para_time, todos_times = indexar_acervo(gerenciador)
    novo_cache = {
        'idx_data': idx_data,
        'norm_para_time': norm_para_time,
        'todos_times': todos_times,
        'cache_times': {},
        'indices_ano': {},
    }
    if cache_indices is not None:
        cache_indices.update(novo_cache)
        return cache_indices
    return novo_cache


def _obter_indice_df_ano(gerenciador: GerenciadorDados, ano: int, cache_indices: dict = None) -> dict | None:
    """
    Carrega (usando cache_anos do GerenciadorDados) o DataFrame do ano e indexa por data
    e por par de clubes canônicos para lookup instantâneo de qualquer jogo (passado ou futuro).
    """
    if cache_indices is not None:
        ind_anos = cache_indices.setdefault('indices_ano', {})
        if ano in ind_anos:
            return ind_anos[ano]

    # Só carrega anos que existem no disco ou já estão no cache do gerenciador
    if ano not in gerenciador.cache_anos:
        anos_disp = set()
        for lst in gerenciador.anos_por_competicao.values():
            anos_disp.update(lst)
        if ano not in anos_disp:
            return None

    df = gerenciador.carregar_ano_completo(ano)
    if df is None or df.empty:
        return None

    por_data = {}
    por_par_canon = {}
    for pos_idx in range(len(df)):
        row = df.iloc[pos_idx]
        m_raw = str(row.get('Time da Casa', '') or '').strip()
        v_raw = str(row.get('Time Visitante', '') or '').strip()
        m_can = _norm(canonicalizar_nome_time(m_raw))
        v_can = _norm(canonicalizar_nome_time(v_raw))
        dt_val = row.get('Data_Datetime')
        dt_date = pd.Timestamp(dt_val).date() if dt_val is not None and not pd.isna(dt_val) else None

        item = (row, m_raw, v_raw, m_can, v_can, dt_date)
        if dt_date is not None:
            por_data.setdefault(dt_date, []).append(item)
        por_par_canon.setdefault((m_can, v_can), []).append(item)

    indice = {'df': df, 'por_data': por_data, 'por_par_canon': por_par_canon}
    if cache_indices is not None:
        cache_indices.setdefault('indices_ano', {})[ano] = indice
    return indice


def localizar_jogo_no_df_ano(
    gerenciador: GerenciadorDados,
    jl: dict,
    dt_ref: datetime = None,
    cache_indices: dict = None,
    apenas_anos_em_cache: bool = False,
) -> pd.Series | None:
    """
    Localiza a linha EXATA (pd.Series) do jogo da Loteca no DataFrame oficial do
    GerenciadorDados (carregar_ano_completo), cobrindo jogos futuros e já disputados.
    """
    m_nome = str(jl.get('mandante', '') or jl.get('mandante_completo', '')).split(' - ')[0].strip()
    v_nome = str(jl.get('visitante', '') or jl.get('visitante_completo', '')).split(' - ')[0].strip()
    uf_m = str(jl.get('uf_mandante', '') or '').strip()
    uf_v = str(jl.get('uf_visitante', '') or '').strip()

    if not m_nome or not v_nome:
        return None

    dt_alvo = dt_ref.date() if isinstance(dt_ref, datetime) else None
    anos_candidatos = []
    if dt_alvo is not None:
        anos_candidatos.append(dt_alvo.year)
        # Ligas europeias com jogos em jan-jun podem estar no arquivo da temporada do ano anterior
        if dt_alvo.month <= 6:
            anos_candidatos.append(dt_alvo.year - 1)
    else:
        anos_candidatos.extend(sorted(gerenciador.cache_anos.keys(), reverse=True))
        ano_now = datetime.now().year
        if ano_now not in anos_candidatos:
            anos_candidatos.insert(0, ano_now)

    m_can_alvo = _norm(_canon_loteca_unificado(m_nome, uf_m))
    v_can_alvo = _norm(_canon_loteca_unificado(v_nome, uf_v))

    melhor_row = None
    melhor_score = 0.0

    for ano in anos_candidatos:
        if apenas_anos_em_cache and ano not in gerenciador.cache_anos:
            continue
        indice = _obter_indice_df_ano(gerenciador, ano, cache_indices)
        if not indice:
            continue

        # 1. Tentativa direta por par canônico exato (muito rápida)
        cands_exatos = indice['por_par_canon'].get((m_can_alvo, v_can_alvo), [])
        if cands_exatos:
            if dt_alvo is not None:
                cands_ord = sorted(
                    cands_exatos,
                    key=lambda x: abs((x[5] - dt_alvo).days) if x[5] is not None else 9999
                )
                melhor_c = cands_ord[0]
                diff_dias = abs((melhor_c[5] - dt_alvo).days) if melhor_c[5] is not None else 0
                if diff_dias <= 14:
                    return melhor_c[0]
            else:
                return cands_exatos[-1][0]

        # 2. Busca por janela de data (±5 dias) com similaridade de nomes
        if dt_alvo is not None:
            for delta in (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, 5):
                for row, m_raw, v_raw, _mc, _vc, _dt in indice['por_data'].get(dt_alvo + timedelta(days=delta), []):
                    sm = _similaridade_time_df(m_nome, uf_m, m_raw)
                    sv = _similaridade_time_df(v_nome, uf_v, v_raw)
                    if min(sm, sv) >= 0.72:
                        # Leve preferência por data exata
                        sc = (sm + sv) - abs(delta) * 0.02
                        if sc > melhor_score:
                            melhor_score = sc
                            melhor_row = row
                if melhor_row is not None and melhor_score >= 1.90:
                    return melhor_row

    return melhor_row


def _serie_rapida_de_jogo_acervo(j_exato: dict) -> dict:
    """Reconstrói instantaneamente a linha de 42 features pré-jogo a partir do índice _f42 do acervo."""
    f42 = j_exato.get('_f42') or (15, 0, 0, 10, 10, 1.25, 1.0, 1.0, 1.25, 0, 0, 0, 0, 0.5, 0.5, 1.5, 1.5)
    rod, sb, cls, pos_m, pos_v, gmc, gsc, gmf, gsf, sgc, sgf, s5c, s5f, ap_m, ap_v, mom_m, mom_v = f42
    res_m = float(j_exato.get('chance_reserva_m', 0.0))
    res_v = float(j_exato.get('chance_reserva_v', 0.0))
    des_m = calcular_desespero(pos_m, rod) if pos_m > 0 else 0.0
    des_v = calcular_desespero(pos_v, rod) if pos_v > 0 else 0.0
    sob_m = calcular_soberba(res_m, pos_m, pos_v, mom_m, mom_v)
    sob_v = calcular_soberba(res_v, pos_v, pos_m, mom_v, mom_m)
    pts_m = int(j_exato.get('pts_tab_m', 0) or 0)
    pts_v = int(j_exato.get('pts_tab_v', 0) or 0)
    pm_e = float(j_exato.get('prob_m_epoca', 0.44))
    pv_e = float(j_exato.get('prob_v_epoca', 0.28))
    pe_e = max(0.06, 1.0 - pm_e - pv_e)
    dt_v = j_exato.get('data')
    return {
        'Time da Casa': j_exato['mandante'],
        'Time Visitante': j_exato['visitante'],
        'Placar': str(j_exato.get('placar', '-')),
        'Competicao': str(j_exato.get('competicao', '') or ''),
        'Fase_Formatada': str(j_exato.get('fase', '') or ''),
        'Data_Datetime': pd.Timestamp(dt_v) if dt_v is not None else None,
        'Rodada': rod,
        'Eh_Serie_B': sb,
        'É_Clássico': cls,
        'Posicao_Mandante': pos_m,
        'Posicao_Visitante': pos_v,
        'Pontos_Mandante': pts_m,
        'Pontos_Visitante': pts_v,
        'Diferenca_Pontos_Tabela': pts_m - pts_v,
        'Media_GM_Casa': gmc,
        'Media_GS_Casa': gsc,
        'Media_GM_Fora': gmf,
        'Media_GS_Fora': gsf,
        'Forca_Atk_M': gmc / 1.3,
        'Forca_Def_V': gsf / 1.3,
        'Saldo_Gols_Casa_Mandante': sgc,
        'Saldo_Gols_Fora_Visitante': sgf,
        'Saldo_Ultimos_5_Casa_Mandante': s5c,
        'Saldo_Ultimos_5_Fora_Visitante': s5f,
        'Sequencia_5_Mandante': _ap_para_seq(ap_m),
        'Sequencia_5_Visitante': _ap_para_seq(ap_v),
        'Momentum_M': mom_m,
        'Momentum_V': mom_v,
        'Desespero_Mandante': des_m,
        'Desespero_Visitante': des_v,
        'Soberba_Mandante': sob_m,
        'Soberba_Visitante': sob_v,
        'Risco_Soberba': max(res_m, res_v),
        'Prob_Vit_M': pm_e,
        'Prob_Emp': pe_e,
        'Prob_Vit_V': pv_e,
        'Prob_Vit_M_Bruto': pm_e,
        'Prob_Emp_Bruto': pe_e,
        'Prob_Vit_V_Bruto': pv_e,
    }


def calcular_ia_padrao_raio_x(
    gerenciador: GerenciadorDados,
    jogo_row: pd.Series,
    data_limite_treino=None,
) -> dict:
    """
    Executa EXATAMENTE o mesmo cálculo de probabilidades da IA exibido na
    JanelaRaioXJogo (aba Diagnóstico Tático & IA), garantindo 100% de igualdade.
    """
    m = str(jogo_row.get('Time da Casa', 'Mandante')).strip()
    v = str(jogo_row.get('Time Visitante', 'Visitante')).strip()
    data_jogo = jogo_row.get('Data_Datetime')

    ctx_m = gerenciador.obter_contexto_copa(m, data_jogo)
    ctx_v = gerenciador.obter_contexto_copa(v, data_jogo)
    h2h = gerenciador.obter_h2h_completo(m, v, data_limite=data_jogo)
    ult5_casa_m = gerenciador.obter_resumo_ultimos_jogos(m, 'casa', data_jogo, 5)
    ult5_fora_v = gerenciador.obter_resumo_ultimos_jogos(v, 'fora', data_jogo, 5)
    prob_glob = gerenciador.prever_probabilidades_globais(
        jogo_row, ctx_m=ctx_m, ctx_v=ctx_v, data_limite_treino=data_limite_treino
    )
    cal = calibrar_ia_confronto_h2h(
        jogo_row, h2h, ctx_m=ctx_m, ctx_v=ctx_v, prob_global=prob_glob,
        ult5_casa_m=ult5_casa_m, ult5_fora_v=ult5_fora_v,
    )

    soberba = float(jogo_row.get('Risco_Soberba', 0) or 0)
    if cal.get('tem_historico') or cal.get('pct_m') is not None:
        pm = float(cal['pct_m'])
        pe = float(cal['pct_e'])
        pv = float(cal['pct_v'])
        h2h_passado = int(cal.get('total_passado', 0))
    else:
        pm = float(jogo_row.get('Prob_Vit_M', 0.44) or 0.44)
        pe = float(jogo_row.get('Prob_Emp', 0.28) or 0.28)
        pv = float(jogo_row.get('Prob_Vit_V', 0.28) or 0.28)
        h2h_passado = 0

    return {
        'pm': pm,
        'pe': pe,
        'pv': pv,
        'risco': soberba,
        'h2h': h2h_passado,
        'zebra': str(cal.get('zebra', jogo_row.get('Zebra', 'Normal'))),
        'indice_zebra': float(cal.get('indice_zebra', jogo_row.get('Indice_Zebra', 0.0)) or 0.0),
        'zebra_alta': bool(cal.get('zebra_alta', jogo_row.get('Zebra_Alta', False))),
        'lado_zebra': cal.get('lado_zebra'),
        'diff_pts_tabela': float(cal.get('diff_pts_tabela', jogo_row.get('Diferenca_Pontos_Tabela', 0.0)) or 0.0),
        'diff_pts_ia': float(cal.get('diff_pts_ia', 0.0) or 0.0),
        'pts_ia_m': float(cal.get('pts_ia_m', 105.0) or 105.0),
        'pts_ia_v': float(cal.get('pts_ia_v', 105.0) or 105.0),
        'risco_copa_m': float(cal.get('risco_copa_m', ctx_m.get('risco_soberba', 0.0)) or 0.0),
        'risco_copa_v': float(cal.get('risco_copa_v', ctx_v.get('risco_soberba', 0.0)) or 0.0),
        'etapas_probs': cal.get('etapas_probs') or [[round(pm, 3), round(pe, 3), round(pv, 3)]] * 4,
        'cats_pts_m': cal.get('cats_pts_m') or [7.5, 12.5, 20.0, 15.0, 12.5, 20.0, 17.5],
        'cats_pts_v': cal.get('cats_pts_v') or [7.5, 12.5, 20.0, 15.0, 12.5, 20.0, 17.5],
        'top_features': cal.get('top_features') or [],
        'ult5_casa_m': ult5_casa_m,
        'ult5_fora_v': ult5_fora_v,
        'm_canon': canonicalizar_nome_time(m),
        'v_canon': canonicalizar_nome_time(v),
        'data_jogo': data_jogo,
    }


def analisar_concurso_loteca_ia(
    gerenciador: GerenciadorDados,
    concurso_dados: dict,
    cache_indices: dict = None,
    data_limite_treino=None,
    usar_cache_rapido_historico: bool = False,
) -> dict:
    """
    Executa a análise completa da IA para todos os jogos de um concurso da Loteca
    (funciona tanto para concursos ABERTOS quanto para concursos APURADOS),
    usando prioritariamente o mesmo cálculo oficial do Raio-X Esportivo.
    """
    indices = garantir_indices_acervo(gerenciador, cache_indices)
    idx_data = indices['idx_data']
    norm_para_time = indices['norm_para_time']
    todos_times = indices['todos_times']
    cache_times = indices['cache_times']

    jogos = concurso_dados.get('jogos', [])
    dt_ap = str(concurso_dados.get('data_apuracao', '') or '')
    eh_aberto = bool(concurso_dados.get('aberto_para_apostas', False))

    resultados = []
    tot_exatos = 0
    tot_reconstruidos = 0

    for jl in jogos:
        seq = int(jl.get('seq', len(resultados) + 1))
        m_nome = str(jl.get('mandante', '') or '').strip()
        v_nome = str(jl.get('visitante', '') or '').strip()
        m_comp = str(jl.get('mandante_completo', '') or m_nome).strip()
        v_comp = str(jl.get('visitante_completo', '') or v_nome).strip()
        uf_m = str(jl.get('uf_mandante', '') or '').strip()
        uf_v = str(jl.get('uf_visitante', '') or '').strip()

        dt_j = _parse_data_jogo(jl, dt_ap)
        dt_ref = dt_j if dt_j is not None else datetime.now()

        m_can = None
        v_can = None
        origem = 'fallback'
        jogo_row_encontrado = None
        pred = None

        # 1. PRIORIDADE MÁXIMA: localizar a partida exata no DataFrame do ano (idêntico ao Raio-X!)
        jogo_row = localizar_jogo_no_df_ano(
            gerenciador, jl, dt_ref=dt_j, cache_indices=indices,
            apenas_anos_em_cache=usar_cache_rapido_historico,
        )
        if jogo_row is not None:
            jogo_row_encontrado = jogo_row
            pred = calcular_ia_padrao_raio_x(gerenciador, jogo_row, data_limite_treino=data_limite_treino)
            m_can = pred['m_canon']
            v_can = pred['v_canon']
            if pred['data_jogo'] is not None and not pd.isna(pred['data_jogo']):
                dt_ref = pd.Timestamp(pred['data_jogo']).to_pydatetime()
            origem = 'exata'
            tot_exatos += 1
        else:
            # 2. Partida histórica em outro ano via índice H2H -> reconstrói igual ao Raio-X da Época
            j_exato, invertido = localizar_jogo(idx_data, jl, dt_ap)
            if j_exato is not None:
                try:
                    serie_epoca = (
                        _serie_rapida_de_jogo_acervo(j_exato)
                        if usar_cache_rapido_historico
                        else gerenciador.obter_jogo_historico_completo(j_exato)
                    )
                    jogo_row_encontrado = serie_epoca
                    pred = calcular_ia_padrao_raio_x(gerenciador, serie_epoca, data_limite_treino=data_limite_treino)
                    if invertido:
                        pred['pm'], pred['pv'] = pred['pv'], pred['pm']
                        pred['ult5_casa_m'] = None
                        pred['ult5_fora_v'] = None
                        if pred.get('etapas_probs'):
                            pred['etapas_probs'] = [[st[2], st[1], st[0]] for st in pred['etapas_probs']]
                        if pred.get('cats_pts_m') and pred.get('cats_pts_v'):
                            pred['cats_pts_m'], pred['cats_pts_v'] = pred['cats_pts_v'], pred['cats_pts_m']
                        pred['pts_ia_m'], pred['pts_ia_v'] = pred.get('pts_ia_v', 105.0), pred.get('pts_ia_m', 105.0)
                        pred['diff_pts_tabela'] = -float(pred.get('diff_pts_tabela', 0.0))
                        pred['diff_pts_ia'] = -float(pred.get('diff_pts_ia', 0.0))
                        pred['risco_copa_m'], pred['risco_copa_v'] = pred.get('risco_copa_v', 0.0), pred.get('risco_copa_m', 0.0)
                        m_can = pred['v_canon']
                        v_can = pred['m_canon']
                    else:
                        m_can = pred['m_canon']
                        v_can = pred['v_canon']
                    if pred['data_jogo'] is not None and not pd.isna(pred['data_jogo']):
                        dt_ref = pd.Timestamp(pred['data_jogo']).to_pydatetime()
                    origem = 'exata'
                    tot_exatos += 1
                except Exception:
                    pred = None

        # 3. Fallback: partida fora dos CSVs, mas clubes existem no acervo (Elo/EWMA global calibrado)
        if pred is None:
            m_can = resolver_time_acervo(
                _canon_loteca_unificado(m_nome, uf_m), uf_m, norm_para_time, todos_times, cache_times
            )
            v_can = resolver_time_acervo(
                _canon_loteca_unificado(v_nome, uf_v), uf_v, norm_para_time, todos_times, cache_times
            )
            if m_can and v_can and m_can != v_can:
                pred_elo = gerenciador.prever_por_elo_ewma(
                    m_can, v_can, data_limite=dt_ref, data_limite_treino=data_limite_treino
                )
                if pred_elo is not None:
                    h2h_r = gerenciador.obter_h2h_completo(m_can, v_can, data_limite=dt_ref)
                    ctx_m_r = gerenciador.obter_contexto_copa(m_can, dt_ref)
                    ctx_v_r = gerenciador.obter_contexto_copa(v_can, dt_ref)
                    u5c_r = gerenciador.obter_resumo_ultimos_jogos(m_can, 'casa', dt_ref, 5)
                    u5f_r = gerenciador.obter_resumo_ultimos_jogos(v_can, 'fora', dt_ref, 5)
                    rc_mr = float(ctx_m_r.get('risco_soberba', 0.0))
                    rc_vr = float(ctx_v_r.get('risco_soberba', 0.0))
                    pm_mr, pe_mr, pv_mr, _ = aplicar_fator_decisivo_ultimos_mando(
                        pred_elo['pct_m'], pred_elo['pct_e'], pred_elo['pct_v'],
                        ult5_casa_m=u5c_r, ult5_fora_v=u5f_r,
                    )
                    res_z_r = aplicar_regras_zebra_calendario(
                        pm_mr, pe_mr, pv_mr,
                        risco_copa_m=rc_mr, risco_copa_v=rc_vr,
                        soberba_m=rc_mr, soberba_v=rc_vr,
                        ult5_casa_m=u5c_r, ult5_fora_v=u5f_r,
                    )
                    pred = {
                        'pm': res_z_r['pct_m'], 'pe': res_z_r['pct_e'], 'pv': res_z_r['pct_v'],
                        'risco': max(rc_mr, rc_vr), 'h2h': h2h_r.get('total_geral', 0),
                        'zebra': res_z_r['zebra'], 'indice_zebra': res_z_r['indice_zebra'],
                        'zebra_alta': res_z_r['zebra_alta'], 'lado_zebra': res_z_r['lado_zebra'],
                        'ult5_casa_m': u5c_r, 'ult5_fora_v': u5f_r,
                    }
                else:
                    pred = prever_por_times_acervo(gerenciador, m_can, v_can, dt_ref)
            if pred is not None:
                origem = 'acervo'
                tot_reconstruidos += 1
            else:
                pred = {
                    'pm': 0.45, 'pe': 0.28, 'pv': 0.27,
                    'risco': 0.0, 'h2h': 0,
                }

        # Últimos 5 jogos gerais + Últimos 5 jogos no mando (Casa p/ mandante, Fora p/ visitante)
        dt_ts = pd.Timestamp(dt_ref) if dt_ref is not None else pd.Timestamp.now()
        ult5_m = gerenciador.obter_resumo_ultimos_jogos(m_can or m_nome, 'geral', dt_ts, 5)
        ult5_v = gerenciador.obter_resumo_ultimos_jogos(v_can or v_nome, 'geral', dt_ts, 5)
        ult5_casa_m = pred.get('ult5_casa_m') or gerenciador.obter_resumo_ultimos_jogos(m_can or m_nome, 'casa', dt_ts, 5)
        ult5_fora_v = pred.get('ult5_fora_v') or gerenciador.obter_resumo_ultimos_jogos(v_can or v_nome, 'fora', dt_ts, 5)

        pm, pe, pv = float(pred['pm']), float(pred['pe']), float(pred['pv'])
        rec = recomendar_palpite_loteca_ia(
            pm, pe, pv,
            m_nome=m_nome, v_nome=v_nome,
            risco_soberba=float(pred.get('risco', 0.0)),
            zebra_alta=bool(pred.get('zebra_alta', False)),
            lado_zebra=pred.get('lado_zebra'),
            ult5_casa_m=ult5_casa_m,
            ult5_fora_v=ult5_fora_v,
        )

        # Normaliza probabilidades para exibição consistente
        soma_p = pm + pe + pv
        if soma_p > 0:
            pm, pe, pv = pm / soma_p, pe / soma_p, pv / soma_p

        resultados.append({
            'seq': seq,
            'mandante': m_nome,
            'visitante': v_nome,
            'mandante_completo': m_comp,
            'visitante_completo': v_comp,
            'mandante_canon': m_can or m_nome,
            'visitante_canon': v_can or v_nome,
            'campeonato': (
                str(jogo_row_encontrado.get('Competicao', '') or '').strip()
                if jogo_row_encontrado is not None
                else str(jl.get('campeonato', '') or 'Loteca')
            ),
            'coluna_oficial': str(jl.get('coluna', '-') or '-').strip(),
            'pm': pm,
            'pe': pe,
            'pv': pv,
            'codigo_seco': rec['codigo_seco'],
            'codigo_duplo': rec['codigo_duplo'],
            'onde_duplo': rec['onde_duplo'],
            'prob_lider': float(rec['prob_lider']),
            'cobertura_duplo': float(rec['cobertura_duplo']),
            'quer_duplo': bool(rec['quer_duplo']),
            'alerta_triplo': bool(rec['alerta_triplo']),
            'acao_principal': rec['acao_principal'],
            'resumo_curto': rec['resumo_curto'],
            'complemento': rec['complemento'],
            'risco': float(pred.get('risco', 0.0)),
            'h2h_total': int(pred.get('h2h', 0)),
            'zebra': str(pred.get('zebra', '')),
            'indice_zebra': float(pred.get('indice_zebra', 0.0) or 0.0),
            'zebra_alta': bool(pred.get('zebra_alta', False)),
            'lado_zebra': pred.get('lado_zebra'),
            'diff_pts_tabela': float(pred.get('diff_pts_tabela', 0.0) or 0.0),
            'diff_pts_ia': float(pred.get('diff_pts_ia', 0.0) or 0.0),
            'pts_ia_m': float(pred.get('pts_ia_m', 105.0) or 105.0),
            'pts_ia_v': float(pred.get('pts_ia_v', 105.0) or 105.0),
            'risco_copa_m': float(pred.get('risco_copa_m', 0.0) or 0.0),
            'risco_copa_v': float(pred.get('risco_copa_v', 0.0) or 0.0),
            'etapas_probs': pred.get('etapas_probs') or [
                [round(pm, 3), round(pe, 3), round(pv, 3)],
                [round(pm, 3), round(pe, 3), round(pv, 3)],
                [round(pm, 3), round(pe, 3), round(pv, 3)],
                [round(pm, 3), round(pe, 3), round(pv, 3)],
            ],
            'cats_pts_m': pred.get('cats_pts_m') or [7.5, 12.5, 20.0, 15.0, 12.5, 20.0, 17.5],
            'cats_pts_v': pred.get('cats_pts_v') or [7.5, 12.5, 20.0, 15.0, 12.5, 20.0, 17.5],
            'top_features': pred.get('top_features') or [],
            'origem': origem,
            'ult5_m_seq': ult5_m['sequencia'],
            'ult5_v_seq': ult5_v['sequencia'],
            'ult5_casa_m_seq': ult5_casa_m['sequencia'],
            'ult5_fora_v_seq': ult5_fora_v['sequencia'],
            'ult5_m': ult5_m,
            'ult5_v': ult5_v,
            'ult5_casa_m': ult5_casa_m,
            'ult5_fora_v': ult5_fora_v,
            'jogo_row': jogo_row_encontrado,
        })

    resultados.sort(key=lambda x: x['seq'])

    return {
        'numero_concurso': concurso_dados.get('numero'),
        'aberto_para_apostas': eh_aberto,
        'jogos': resultados,
        'tot_exatos': tot_exatos,
        'tot_reconstruidos': tot_reconstruidos,
        'tot_cobertos': tot_exatos + tot_reconstruidos,
        'total_jogos': len(resultados),
    }


def montar_volante_ia(
    analise_jogos: list,
    max_duplos: int = 6,
    max_triplos: int = 0,
) -> dict:
    """
    Monta automaticamente o volante de 14 jogos da Loteca usando OTIMIZAÇÃO MATEMÁTICA
    EXATA (Programação Dinâmica + Refinamento 2-Opt sobre distribuição Poisson-Binomial)
    para maximizar diretamente a probabilidade de 13 ou 14 acertos (P(acertos >= 13))
    respeitando estritamente os limites `max_duplos` e `max_triplos`.
    """
    max_d = max(0, min(14, int(max_duplos)))
    max_t = max(0, min(14, int(max_triplos)))

    jogos_validos = list(analise_jogos or [])
    n = len(jogos_validos)
    if n == 0:
        return {
            'palpites': {}, 'tipos': {}, 'detalhes': {},
            'secos': 0, 'duplos': 0, 'triplos': 0,
            'max_duplos': max_d, 'max_triplos': max_t,
            'combinacoes': 1, 'custo': 3.0,
            'prob_14': 0.0, 'prob_13_ou_14': 0.0,
            'excede_limite_caixa': False,
        }

    # Pré-calcula (seco_cod, p_seco, duplo_set, p_duplo) de cada jogo respeitando o codigo_seco anti-favorito em jogos de zebra
    info = []
    for j in jogos_validos:
        pm = max(1e-4, float(j.get('pm', 0.44)))
        pe = max(1e-4, float(j.get('pe', 0.28)))
        pv = max(1e-4, float(j.get('pv', 0.28)))
        s = pm + pe + pv
        pm, pe, pv = pm / s, pe / s, pv / s
        mapa_p = {'1': pm, 'X': pe, '2': pv}
        ord_c = sorted([('1', pm), ('X', pe), ('2', pv)], key=lambda x: x[1], reverse=True)
        c1_lider, p1_lider = ord_c[0]
        c2_lider, p2_lider = ord_c[1]

        cod_seco_ia = str(j.get('codigo_seco', c1_lider))
        if cod_seco_ia not in ('1', 'X', '2'):
            cod_seco_ia = c1_lider
        p_seco_ia = max(1e-4, mapa_p[cod_seco_ia])

        cod_duplo_ia = str(j.get('codigo_duplo', ''))
        duplo_set = set(c for c in cod_duplo_ia if c in ('1', 'X', '2'))
        if len(duplo_set) != 2:
            duplo_set = {c1_lider, c2_lider}
        p_duplo_ia = min(0.9999, max(1e-4, sum(mapa_p[c] for c in duplo_set)))

        info.append((j, cod_seco_ia, p_seco_ia, duplo_set, p_duplo_ia))

    # 1. Programação Dinâmica exata maximizando sum(log p_i) = log P(14 acertos)
    NEG = -1e18
    dp = np.full((n + 1, max_d + 1, max_t + 1), NEG, dtype=np.float64)
    esc = np.zeros((n + 1, max_d + 1, max_t + 1), dtype=np.int8)  # 0=seco, 1=duplo, 2=triplo
    dp[0, 0, 0] = 0.0
    for i in range(n):
        _, _, p1, _, p12 = info[i]
        l1 = math.log(p1)
        l12 = math.log(p12)
        for d in range(max_d + 1):
            for t in range(max_t + 1):
                cur = dp[i, d, t]
                if cur <= NEG / 2:
                    continue
                if cur + l1 > dp[i + 1, d, t]:
                    dp[i + 1, d, t] = cur + l1
                    esc[i + 1, d, t] = 0
                if d + 1 <= max_d and cur + l12 > dp[i + 1, d + 1, t]:
                    dp[i + 1, d + 1, t] = cur + l12
                    esc[i + 1, d + 1, t] = 1
                if t + 1 <= max_t and cur > dp[i + 1, d, t + 1]:
                    dp[i + 1, d, t + 1] = cur
                    esc[i + 1, d, t + 1] = 2

    best_v = NEG
    bd = bt = 0
    for d in range(max_d + 1):
        for t in range(max_t + 1):
            if dp[n, d, t] > best_v:
                best_v = dp[n, d, t]
                bd, bt = d, t

    estado = [0] * n
    d, t = bd, bt
    for i in range(n - 1, -1, -1):
        e = int(esc[i + 1, d, t])
        estado[i] = e
        if e == 2:
            t -= 1
        elif e == 1:
            d -= 1

    # 2. Refinamento local 2-Opt maximizando DIRETAMENTE P(13 ou 14 acertos)
    def _probs_estado(st):
        return [1.0 if st[i] == 2 else (info[i][4] if st[i] == 1 else info[i][2]) for i in range(n)]

    p14_best, p13_best = calcular_prob_13_e_14(_probs_estado(estado))
    for _ in range(30):
        melhorou = False
        for i in range(n):
            for j_idx in range(i + 1, n):
                if estado[i] == estado[j_idx]:
                    continue
                estado[i], estado[j_idx] = estado[j_idx], estado[i]
                cand14, cand13 = calcular_prob_13_e_14(_probs_estado(estado))
                if cand13 > p13_best + 1e-12:
                    p14_best, p13_best = cand14, cand13
                    melhorou = True
                else:
                    estado[i], estado[j_idx] = estado[j_idx], estado[i]
        if not melhorou:
            break

    # 3. Montagem final do dicionário de palpites
    palpites = {}
    tipos = {}
    detalhes = {}
    qtd_duplos = 0
    qtd_triplos = 0
    for i in range(n):
        j, c1, _, c12, _ = info[i]
        seq = j['seq']
        if estado[i] == 2:
            cols = {'1', 'X', '2'}
            tipo = 'TRIPLO'
            codigo = '1X2'
            qtd_triplos += 1
        elif estado[i] == 1:
            cols = set(c12)
            tipo = 'DUPLO'
            codigo = ''.join(c for c in ('1', 'X', '2') if c in cols)
            qtd_duplos += 1
        else:
            cols = {c1}
            tipo = 'SECO'
            codigo = c1

        palpites[seq] = cols
        tipos[seq] = tipo
        detalhes[seq] = {
            'tipo': tipo,
            'codigo': codigo,
            'colunas': cols,
            'jogo': j,
        }

    qtd_secos = max(0, n - qtd_duplos - qtd_triplos)
    combinacoes, custo = calcular_custo_loteca(qtd_duplos, qtd_triplos)

    return {
        'palpites': palpites,
        'tipos': tipos,
        'detalhes': detalhes,
        'secos': qtd_secos,
        'duplos': qtd_duplos,
        'triplos': qtd_triplos,
        'max_duplos': max_d,
        'max_triplos': max_t,
        'combinacoes': combinacoes,
        'custo': custo,
        'prob_14': round(p14_best, 6),
        'prob_13_ou_14': round(p13_best, 6),
        'excede_limite_caixa': combinacoes > 864,
    }
