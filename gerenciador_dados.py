"""
PROJETO CHRONOS — Gerenciador de Dados Históricos (1971 a 2026)
Integração multicompetições, campeonatos estaduais, cálculo de séries temporais,
H2H bilateral completo e contexto de copas.
"""

import os
import glob
import re
import csv
import threading
from bisect import bisect_left
from datetime import datetime
from collections import deque
import pandas as pd # type: ignore
import numpy as np # type: ignore

from config import _caminho
from utils import (
    tem_placar_valido,
    extrair_gols,
    extrair_gols_validos,
    extrair_penaltis,
    PROB_BASE_CASA,
    PROB_BASE_FORA,
    parse_data_historica,
    formatar_fase_universal,
    classificar_tipo_fase_copa,
    extrair_numero_rodada,
    calcular_momentum,
    calcular_desespero,
    calcular_soberba,
    estimar_probabilidades,
    calibrar_ia_confronto_h2h,
    recomendar_palpite_loteca_ia,
    canonicalizar_nome_time,
    metadados_competicao_contexto,
    estimar_chance_reserva_epoca,
    avaliar_desempenho_contextual_jogo,
    resumir_ultimos_5_contextual,
    calcular_peso_contexto_h2h,
    UF_CLUBES_CONHECIDOS,
)


class GerenciadorDados:
    """
    Gerencia carregamento, indexação, memória estatística H2H e
    cruzamento de calendários do futebol brasileiro (nacionais e estaduais) e sul-americano.
    """

    NOME_ESTADUAIS_MAP = {
        'paulista': 'Campeonato Paulista',
        'carioca': 'Campeonato Carioca',
        'mineiro': 'Campeonato Mineiro',
        'gaucho': 'Campeonato Gaúcho',
        'goiano': 'Campeonato Goiano',
        'capixaba': 'Campeonato Capixaba',
        'bahia': 'Campeonato Baiano',
        'pernambucano': 'Campeonato Pernambucano',
        'paranaense': 'Campeonato Paranaense',
        'catarinense': 'Campeonato Catarinense',
        'cearense': 'Campeonato Cearense',
        'matogrossense': 'Campeonato Matogrossense',
        'sulmatogrossense': 'Campeonato Sul-Matogrossense',
        'paraibano': 'Campeonato Paraibano',
        'acreano': 'Campeonato Acreano',
        'alagoano': 'Campeonato Alagoano',
        'sergipano': 'Campeonato Sergipano',
        'potiguar': 'Campeonato Potiguar',
        'maranhense': 'Campeonato Maranhense',
        'paraense': 'Campeonato Paraense',
        'amazonense': 'Campeonato Amazonense',
        'brasiliense': 'Campeonato Brasiliense',
        'piauiense': 'Campeonato Piauiense',
        'rondoniense': 'Campeonato Rondoniense',
        'roraimense': 'Campeonato Roraimense',
        'amapaense': 'Campeonato Amapaense',
        'tocantinense': 'Campeonato Tocantinense',
    }

    def __init__(self):
        self.cache_anos = {}
        self.cache_competicao_ano = {}         # Cache rápido por (competicao, ano) / filepath p/ Raio-X histórico
        self.memoria_h2h = {}                  # Mando específico: (mandante, visitante)
        self.memoria_confrontos_geral = {}     # Bilateral: frozenset([timeA, timeB])
        self.jogos_por_time = {}               # Histórico global ordenado por time p/ últimos 5 jogos em qualquer época
        self.timeline_copas_por_time = {}
        self._rating_time = {}
        self._ult_ord_time = {}
        self._ult5_contextual_time = {}
        self._calendario_ord_por_time = {}
        self._atk_ewma_time = {}
        self._def_ewma_time = {}
        self._estado_hist_por_time = {}
        self._modelo_global_cache = {}
        self._cache_ia_epoca = {}
        self._lock_ia_epoca = threading.RLock()
        self.copas_carregadas = False
        self.h2h_carregado = False
        self._jogos_registrados_set = set()    # Deduplicação: (data_str, mandante, visitante, placar)
        self.anos_por_competicao = self._mapear_anos_disco()

    def invalidar_cache(self, ano: int = None):
        """Limpa o cache de dados e remepea os anos em disco após novas importações."""
        self._cache_ia_epoca.clear()
        if ano is not None:
            self.cache_anos.pop(ano, None)
            chaves_rem = [k for k in self.cache_competicao_ano if isinstance(k, tuple) and len(k) == 2 and k[1] == ano]
            for k in chaves_rem:
                self.cache_competicao_ano.pop(k, None)
        else:
            self.cache_anos.clear()
            self.cache_competicao_ano.clear()
            self.memoria_h2h.clear()
            self.memoria_confrontos_geral.clear()
            self.jogos_por_time.clear()
            self.timeline_copas_por_time.clear()
            self._rating_time.clear()
            self._ult_ord_time.clear()
            self._ult5_contextual_time.clear()
            self._calendario_ord_por_time.clear()
            self._atk_ewma_time.clear()
            self._def_ewma_time.clear()
            self._estado_hist_por_time.clear()
            self._modelo_global_cache.clear()
            self._jogos_registrados_set.clear()
            self.h2h_carregado = False
            self.copas_carregadas = False
        self.anos_por_competicao = self._mapear_anos_disco()

    def _mapear_anos_disco(self) -> dict:
        """Varre o disco local e mapeia todos os anos reais disponíveis, incluindo estaduais e ligas internacionais."""
        padroes = {
            'Brasileirão Série A':   'dados/brasil/brasileiraoA/brasileiraoA*.csv',
            'Brasileirão Série B':   'dados/brasil/brasileiraoB/brasileiraoB*.csv',
            'Brasileirão Série C':   'dados/brasil/brasileiraoC/brasileiraoC*.csv',
            'Brasileirão Série D':   'dados/brasil/brasileiraoD/brasileiraoD*.csv',
            'Copa do Brasil':        'dados/brasil/copadobrasil/copadobrasil*.csv',
            'Libertadores':          'dados/internacional/libertadores/libertadores*.csv',
            'Sudamericana':          'dados/internacional/sudamericana/sudamericana*.csv',
            'UEFA Champions League': 'dados/internacional/championsleague/champions*.csv',
            'UEFA Europa League':    'dados/internacional/europaleague/europaleague*.csv',
            'Premier League':        'dados/inglaterra/premier/premier*.csv',
            'La Liga':               'dados/espanha/laligaA/laliga*.csv',
            'Copa do Nordeste':      'dados/brasil/copadonordeste/copadonordeste*.csv',
            'Copa Verde':            'dados/brasil/copaverde/copaverde*.csv',
            'Italiano':              'dados/italia/serieA*.csv',
            'Campeonato Francês':    'dados/franca/ligue1/ligue1*.csv'
        }

        resultado = {}
        todos_anos = set()
        anos_estaduais_todos = set()

        # Torneios Nacionais, Continentais e Internacionais
        for comp, rel_pattern in padroes.items():
            full_pattern = _caminho(rel_pattern)
            anos = []
            for f in glob.glob(full_pattern):
                if os.path.getsize(f) > 50:
                    m = re.search(r'(\d{4})\.csv', f)
                    if m:
                        ano = int(m.group(1))
                        anos.append(ano)
                        todos_anos.add(ano)
            if anos:
                resultado[comp] = sorted(anos, reverse=True)

        # Mapeamento Dinâmico de Estaduais
        pasta_estaduais = _caminho('dados/brasil/estaduais')
        if os.path.exists(pasta_estaduais):
            for subpasta in os.listdir(pasta_estaduais):
                caminho_sub = os.path.join(pasta_estaduais, subpasta)
                if os.path.isdir(caminho_sub):
                    nome_comp = self.NOME_ESTADUAIS_MAP.get(subpasta.lower(), f"Campeonato {subpasta.capitalize()}")
                    anos_est = []
                    for f in glob.glob(os.path.join(caminho_sub, '*.csv')):
                        if os.path.getsize(f) > 50:
                            m = re.search(r'(\d{4})\.csv', f)
                            if m:
                                ano = int(m.group(1))
                                anos_est.append(ano)
                                todos_anos.add(ano)
                                anos_estaduais_todos.add(ano)
                    if anos_est:
                        resultado[nome_comp] = sorted(anos_est, reverse=True)

        resultado['Estaduais (Todos)'] = sorted(anos_estaduais_todos, reverse=True)
        resultado['Todas as Competições'] = sorted(todos_anos, reverse=True)
        return resultado

    @staticmethod
    def _ler_csv_seguro(caminho: str) -> pd.DataFrame:
        """Lê arquivo CSV tentando diferentes encodings para evitar falhas com acentos."""
        encodings = ['utf-8', 'utf-8-sig', 'latin1', 'cp1252']
        for enc in encodings:
            try:
                df = pd.read_csv(caminho, encoding=enc)
                df.columns = df.columns.str.strip()
                return df
            except UnicodeDecodeError:
                continue
            except Exception:
                break
        return pd.read_csv(caminho)

    def carregar_h2h_global(self):
        """
        Carrega e indexa em memória o histórico de confrontos diretos (H2H)
        de TODAS as competições disponíveis no acervo desde a sua origem:
        - Nacionais (Séries A, B, C, D e Copa do Brasil)
        - Estaduais (Paulista desde 1902, Carioca desde 1906, Mineiro, Gaúcho, etc.)
        - Internacionais (Libertadores, Sudamericana, Champions League, etc.)
        - Ligas Europeias (Premier League desde 1888, La Liga desde 1928, Serie A Italiana desde 1897, Campeonato Francês Ligue 1 desde 1932)
        Executa em tempo ultrarrápido (<0.6s para >220.000 partidas).
        """
        if self.h2h_carregado:
            return

        pasta_base = _caminho('dados')
        if not os.path.exists(pasta_base):
            self.h2h_carregado = True
            return

        conhecidos = {
            'dados/brasil/brasileiraoA': 'Brasileirão Série A',
            'dados/brasil/brasileiraoB': 'Brasileirão Série B',
            'dados/brasil/brasileiraoC': 'Brasileirão Série C',
            'dados/brasil/brasileiraoD': 'Brasileirão Série D',
            'dados/brasil/copadobrasil': 'Copa do Brasil',
            'dados/brasil/copadonordeste': 'Copa do Nordeste',
            'dados/brasil/copaverde': 'Copa Verde',
            'dados/internacional/championsleague': 'UEFA Champions League',
            'dados/internacional/libertadores': 'Libertadores',
            'dados/internacional/sudamericana': 'Sudamericana',
            'dados/internacional/copadomundo': 'Copa do Mundo',
            'dados/internacional/europaleague': 'UEFA Europa League',
            'dados/espanha/laligaA': 'La Liga',
            'dados/espanha/laligaB': 'La Liga 2',
            'dados/italia': 'Italiano',
            'dados/inglaterra/premier': 'Premier League',
            'dados/inglaterra/championship': 'Championship',
            'dados/franca/ligue1': 'Campeonato Francês',
            'dados/franca': 'Campeonato Francês',
        }

        self.timeline_copas_por_time.clear()
        self.jogos_por_time.clear()
        self._rating_time.clear()
        self._ult_ord_time.clear()
        self._ult5_contextual_time.clear()
        self._calendario_ord_por_time.clear()

        todos_jogos_jogados = []
        calendario_bruto = {}
        seq_fallback = 0

        for root, _, files in os.walk(pasta_base):
            csvs = [f for f in files if f.endswith('.csv')]
            if not csvs:
                continue
            norm_root = root.replace('\\', '/').rstrip('/')
            if 'dados/brasil/times' in norm_root or 'loteca_cache' in norm_root:
                continue

            comp_nome = None
            for k_prefix, k_nome in conhecidos.items():
                if norm_root.endswith(k_prefix) or k_prefix in norm_root:
                    comp_nome = k_nome
                    break

            if not comp_nome:
                if 'estaduais/' in norm_root:
                    sub = norm_root.split('estaduais/')[-1].split('/')[0].lower()
                    comp_nome = self.NOME_ESTADUAIS_MAP.get(sub, f"Campeonato {sub.capitalize()}")
                else:
                    comp_nome = os.path.basename(norm_root).capitalize()

            eh_copa = comp_nome in [
                'Copa do Brasil', 'Libertadores', 'Sudamericana',
                'UEFA Champions League', 'UEFA Europa League', 'Europa League',
                'Copa do Nordeste', 'Copa Verde', 'Copa do Mundo'
            ]

            for fname in csvs:
                filepath = os.path.join(root, fname)
                try:
                    if os.path.getsize(filepath) < 50:
                        continue
                except OSError:
                    continue

                m_ano = re.search(r'(\d{4})\.csv', fname)
                ano = int(m_ano.group(1)) if m_ano else 2000

                try:
                    with open(filepath, 'r', encoding='utf-8', errors='ignore') as fp:
                        reader = csv.reader(fp)
                        header = next(reader, None)
                        if not header:
                            continue
                        try:
                            c_m = header.index('Time da Casa')
                            c_v = header.index('Time Visitante')
                            c_p = header.index('Placar')
                            c_d = header.index('Data')
                            c_r = header.index('Rodada') if 'Rodada' in header else None
                            c_f = header.index('Fase') if 'Fase' in header else None
                        except ValueError:
                            continue

                        for row in reader:
                            if len(row) <= max(c_m, c_v, c_p):
                                continue
                            m_raw = row[c_m].strip()
                            v_raw = row[c_v].strip()
                            if not m_raw or not v_raw or m_raw.lower() == 'nan' or v_raw.lower() == 'nan':
                                continue

                            placar = row[c_p].strip()
                            gols_tupla = extrair_gols_validos(placar)
                            placar_valido = gols_tupla is not None
                            gm, gv = gols_tupla if placar_valido else (0, 0)
                            d_raw = row[c_d].strip() if c_d is not None and len(row) > c_d else ''
                            r_raw = row[c_r].strip() if c_r is not None and len(row) > c_r else ''
                            f_raw = row[c_f].strip() if c_f is not None and len(row) > c_f else ''

                            m_canon = canonicalizar_nome_time(m_raw)
                            v_canon = canonicalizar_nome_time(v_raw)

                            dt = parse_data_historica(d_raw, ano)
                            dt_key = dt.strftime('%Y-%m-%d') if dt else d_raw

                            chave_dedup = (dt_key, m_canon, v_canon, placar)
                            if chave_dedup in self._jogos_registrados_set:
                                continue
                            self._jogos_registrados_set.add(chave_dedup)

                            fase_formatada = formatar_fase_universal(r_raw, f_raw, comp_nome)
                            prio_comp, eh_mm, elo_base_comp = metadados_competicao_contexto(comp_nome, fase_formatada)

                            jogo_dict = None
                            if placar_valido:
                                seq_fallback += 1
                                ord_jogo = dt.toordinal() if dt is not None else (ano * 365 + (seq_fallback % 360))

                                # 1. Bilateral Geral (frozenset independente de mando)
                                chave_geral = frozenset([m_canon, v_canon])
                                if chave_geral not in self.memoria_confrontos_geral:
                                    self.memoria_confrontos_geral[chave_geral] = []

                                jogo_dict = {
                                    'data': dt,
                                    'data_raw': d_raw,
                                    'competicao': comp_nome,
                                    'placar': placar,
                                    'mandante': m_canon,
                                    'visitante': v_canon,
                                    'fase': fase_formatada,
                                    'gols_m': gm,
                                    'gols_v': gv,
                                    'ano': ano,
                                    'filepath': filepath,
                                    'eh_copa': eh_copa,
                                    'peso_contexto_h2h': 1.0,
                                    '_ord': ord_jogo,
                                    '_elo': elo_base_comp,
                                }
                                self.memoria_confrontos_geral[chave_geral].append(jogo_dict)
                                todos_jogos_jogados.append(jogo_dict)
                                self.jogos_por_time.setdefault(m_canon, []).append(jogo_dict)
                                self.jogos_por_time.setdefault(v_canon, []).append(jogo_dict)

                                # 2. Mando específico
                                chave_mando = (m_canon, v_canon)
                                if chave_mando not in self.memoria_h2h:
                                    self.memoria_h2h[chave_mando] = {'v_m': 0, 'v_v': 0, 'e': 0, 'jogos': []}
                                if gm > gv:
                                    self.memoria_h2h[chave_mando]['v_m'] += 1
                                elif gv > gm:
                                    self.memoria_h2h[chave_mando]['v_v'] += 1
                                else:
                                    self.memoria_h2h[chave_mando]['e'] += 1
                                self.memoria_h2h[chave_mando]['jogos'].append(jogo_dict)

                            # Índice de calendário por equipe (jogos realizados + agenda futura para detecção de reservas)
                            if dt is not None:
                                dt_ord_cal = dt.toordinal()
                                calendario_bruto.setdefault(m_canon, []).append((dt_ord_cal, prio_comp, eh_mm, 'C', jogo_dict))
                                calendario_bruto.setdefault(v_canon, []).append((dt_ord_cal, prio_comp, eh_mm, 'F', jogo_dict))

                            # 3. Contexto de copas
                            if eh_copa and dt:
                                res_m = ('V' if gm > gv else ('D' if gv > gm else 'E')) if placar_valido else '-'
                                res_v = ('V' if gv > gm else ('D' if gm > gv else 'E')) if placar_valido else '-'
                                self.timeline_copas_por_time.setdefault(m_canon, []).append({
                                    'data': dt, 'competicao': comp_nome, 'fase': fase_formatada,
                                    'adversario': v_canon, 'local': 'Casa', 'placar': placar,
                                    'resultado': res_m
                                })
                                self.timeline_copas_por_time.setdefault(v_canon, []).append({
                                    'data': dt, 'competicao': comp_nome, 'fase': fase_formatada,
                                    'adversario': m_canon, 'local': 'Fora', 'placar': placar,
                                    'resultado': res_v
                                })
                except Exception:
                    continue

        for t in self.timeline_copas_por_time:
            self.timeline_copas_por_time[t].sort(key=lambda x: x['data'])

        dt_min = datetime(1800, 1, 1)
        for t in self.jogos_por_time:
            self.jogos_por_time[t].sort(key=lambda x: x['data'] if x.get('data') is not None else dt_min, reverse=True)

        self._precalcular_pesos_contextuais_h2h(todos_jogos_jogados, calendario_bruto)

        self.h2h_carregado = True
        self.copas_carregadas = True

    def _precalcular_pesos_contextuais_h2h(self, todos_jogos: list, calendario_bruto: dict):
        """
        Calcula em passagem única cronológica (O(N), sem vazamento de dados futuros):
        - Chance de time reserva na época de cada partida via cruzamento de calendário
        - Força dinâmica e últimos 5 jogos contextuais estritamente 1 jogo antes do confronto
        - Porcentagem pré-jogo na época (prob_m_epoca / prob_v_epoca) e peso_contexto_h2h
        """
        # 1. Estimar chance de time reserva a partir do calendário completo de cada clube
        for time_c, lista_cal in calendario_bruto.items():
            lista_cal.sort(key=lambda x: x[0])
            self._calendario_ord_por_time[time_c] = [(x[0], x[1], x[2], x[3]) for x in lista_cal]
            n_cal = len(lista_cal)

            for i in range(n_cal):
                d_at, p_at, mm_at, loc_at, j_ref = lista_cal[i]
                if j_ref is None:
                    continue

                tem_ant = (i > 0 and (d_at - lista_cal[i - 1][0]) <= 4)
                tem_prox = (i + 1 < n_cal and (lista_cal[i + 1][0] - d_at) <= 5)
                if not tem_ant and not tem_prox:
                    continue

                dias_desde = None
                prio_ant = 0.0
                mm_ant = False
                if tem_ant:
                    melhor_score_ant = -1.0
                    for k in range(i - 1, max(-1, i - 6), -1):
                        d_k, p_k, mm_k, _, _ = lista_cal[k]
                        diff_ant = d_at - d_k
                        if diff_ant > 7:
                            break
                        d_efetivo = 1 if diff_ant <= 0 else diff_ant
                        sc = p_k * 10.0 - d_efetivo + (2.0 if mm_k else 0.0)
                        if sc > melhor_score_ant:
                            melhor_score_ant = sc
                            dias_desde = d_efetivo
                            prio_ant = p_k
                            mm_ant = mm_k

                dias_ate = None
                prio_prox = 0.0
                mm_prox = False
                loc_prox = 'C'
                if tem_prox:
                    melhor_score_prox = -1.0
                    for k in range(i + 1, min(n_cal, i + 6)):
                        d_k, p_k, mm_k, loc_k, _ = lista_cal[k]
                        diff_prox = d_k - d_at
                        if diff_prox > 7:
                            break
                        d_efetivo = 1 if diff_prox <= 0 else diff_prox
                        sc = (100.0 if p_k > p_at else 0.0) + p_k * 10.0 - d_efetivo + (3.0 if mm_k else 0.0)
                        if sc > melhor_score_prox:
                            melhor_score_prox = sc
                            dias_ate = d_efetivo
                            prio_prox = p_k
                            mm_prox = mm_k
                            loc_prox = loc_k

                c_res = estimar_chance_reserva_epoca(
                    p_at, mm_at,
                    dias_desde_ant=dias_desde, prio_ant=prio_ant, mm_ant=mm_ant,
                    dias_ate_prox=dias_ate, prio_prox=prio_prox, mm_prox=mm_prox, loc_prox=loc_prox,
                )
                if c_res > 0.0:
                    if loc_at == 'C':
                        j_ref['chance_reserva_m'] = c_res
                    else:
                        j_ref['chance_reserva_v'] = c_res

        # 2. Passagem cronológica estrita ("voltar 1 jogo antes" para cada partida da história)
        todos_jogos.sort(key=lambda x: x['_ord'])
        ratings = self._rating_time
        ult_ords = self._ult_ord_time
        ult5_map = self._ult5_contextual_time
        atk_ewma = self._atk_ewma_time
        def_ewma = self._def_ewma_time
        hist_estado = self._estado_hist_por_time
        atk_ewma.clear()
        def_ewma.clear()
        hist_estado.clear()
        self._modelo_global_cache.clear()
        self._dataset_global_2012 = None
        uf_map = UF_CLUBES_CONHECIDOS

        # Acumuladores leves por (competicao, ano, time) e forma recente p/ reconstruir as 42 features pré-jogo
        stats_ca = {}       # (comp, ano, time) -> [pts, jogos, gm_c, gs_c, jc, gm_f, gs_f, jf]
        ult_sg_casa = {}    # time -> deque(maxlen=5)
        ult_sg_fora = {}    # time -> deque(maxlen=5)
        ult_pts_geral = {}  # time -> deque(maxlen=5) de pontos gerais (3, 1, 0)
        ult_pts_casa = {}   # time -> deque(maxlen=5) de pontos EM CASA (3, 1, 0)
        ult_pts_fora = {}   # time -> deque(maxlen=5) de pontos FORA (3, 1, 0)

        for j in todos_jogos:
            m = j['mandante']
            v = j['visitante']
            comp_j = j['competicao']
            ano_j = j.get('ano', 2000)
            eh_copa_j = j.get('eh_copa', False)
            d_ord = j.pop('_ord', 0)
            elo_base = j.pop('_elo', 1450.0)

            if m not in ratings:
                r_m = elo_base
                ratings[m] = r_m
                ult_ords[m] = d_ord
                ult5_map[m] = deque(maxlen=5)
            else:
                r_m = ratings[m]
                if d_ord - ult_ords[m] > 120:
                    r_m = 0.80 * r_m + 0.20 * elo_base
                    ratings[m] = r_m

            if v not in ratings:
                r_v = elo_base
                ratings[v] = r_v
                ult_ords[v] = d_ord
                ult5_map[v] = deque(maxlen=5)
            else:
                r_v = ratings[v]
                if d_ord - ult_ords[v] > 120:
                    r_v = 0.80 * r_v + 0.20 * elo_base
                    ratings[v] = r_v

            # Snapshot pré-jogo das métricas de tabela, gols e momentum para calibração das 42 features
            chave_sm = (comp_j, ano_j, m)
            chave_sv = (comp_j, ano_j, v)
            sm_ca = stats_ca.get(chave_sm)
            sv_ca = stats_ca.get(chave_sv)

            if sm_ca is None:
                pts_mt = j_mt = gm_c = gs_c = jc = 0
            else:
                pts_mt, j_mt, gm_c, gs_c, jc = sm_ca[0], sm_ca[1], sm_ca[2], sm_ca[3], sm_ca[4]

            if sv_ca is None:
                pts_vt = j_vt = gm_f = gs_f = jf = 0
            else:
                pts_vt, j_vt, gm_f, gs_f, jf = sv_ca[0], sv_ca[1], sv_ca[5], sv_ca[6], sv_ca[7]

            rod_est = min(38, ((j_mt + j_vt) // 2) + 1)
            eh_sb = 1 if comp_j == 'Brasileirão Série B' else 0
            uf_m = uf_map.get(m)
            eh_cls = 1 if (uf_m and uf_m == uf_map.get(v)) else 0

            if eh_copa_j:
                pos_m_est = 0
                pos_v_est = 0
            else:
                ppg_m = (pts_mt / j_mt) if j_mt > 0 else 1.30
                ppg_v = (pts_vt / j_vt) if j_vt > 0 else 1.30
                pos_m_est = max(1, min(20, int(20.5 - (ppg_m / 2.45) * 19.0)))
                pos_v_est = max(1, min(20, int(20.5 - (ppg_v / 2.45) * 19.0)))

            med_gmc = (gm_c / jc) if jc > 0 else 1.25
            med_gsc = (gs_c / jc) if jc > 0 else 1.00
            med_gmf = (gm_f / jf) if jf > 0 else 1.00
            med_gsf = (gs_f / jf) if jf > 0 else 1.25
            sg_cm = gm_c - gs_c
            sg_fv = gm_f - gs_f

            dq_sgc = ult_sg_casa.get(m)
            dq_sgf = ult_sg_fora.get(v)
            s5_cm = sum(dq_sgc) if dq_sgc else 0
            s5_fv = sum(dq_sgf) if dq_sgf else 0

            dq_pm = ult_pts_geral.get(m)
            if dq_pm:
                n_pm = len(dq_pm)
                aprov_5m = sum(dq_pm) / (3.0 * n_pm)
                mom_5m = sum(val * idx_w for idx_w, val in enumerate(dq_pm, 1)) / (n_pm * (n_pm + 1) * 0.5)
            else:
                aprov_5m = 0.50
                mom_5m = 1.50

            dq_pv = ult_pts_geral.get(v)
            if dq_pv:
                n_pv = len(dq_pv)
                aprov_5v = sum(dq_pv) / (3.0 * n_pv)
                mom_5v = sum(val * idx_w for idx_w, val in enumerate(dq_pv, 1)) / (n_pv * (n_pv + 1) * 0.5)
            else:
                aprov_5v = 0.50
                mom_5v = 1.50

            j['_f42'] = (
                rod_est, eh_sb, eh_cls, pos_m_est, pos_v_est,
                med_gmc, med_gsc, med_gmf, med_gsf,
                sg_cm, sg_fv, s5_cm, s5_fv,
                aprov_5m, aprov_5v, mom_5m, mom_5v,
            )
            j['pts_tab_m'] = int(pts_mt) if not eh_copa_j else 0
            j['pts_tab_v'] = int(pts_vt) if not eh_copa_j else 0

            u5_m = ult5_map[m]
            u5_v = ult5_map[v]
            forma_m, dif5_m, desg5_m = resumir_ultimos_5_contextual(u5_m) if u5_m else (0.50, 0.50, 0.0)
            forma_v, dif5_v, desg5_v = resumir_ultimos_5_contextual(u5_v) if u5_v else (0.50, 0.50, 0.0)

            diff_elo = (r_m + 60.0 + (forma_m - 0.50) * 120.0) - (r_v + (forma_v - 0.50) * 120.0)
            if diff_elo > 900.0:
                diff_elo = 900.0
            elif diff_elo < -900.0:
                diff_elo = -900.0

            exp_m = 1.0 / (1.0 + 10.0 ** (-diff_elo / 400.0))
            p_emp = 0.24 + 0.08 * (1.0 - abs(2.0 * exp_m - 1.0))
            prob_m = (1.0 - p_emp) * exp_m
            prob_v = (1.0 - p_emp) * (1.0 - exp_m)

            res_m = j.get('chance_reserva_m', 0.0)
            res_v = j.get('chance_reserva_v', 0.0)
            gm = j['gols_m']
            gv = j['gols_v']

            peso_ctx = calcular_peso_contexto_h2h(
                gm, gv, prob_m, prob_v, res_m, res_v,
                dif5_m=dif5_m, dif5_v=dif5_v, desg5_m=desg5_m, desg5_v=desg5_v,
            )

            j['prob_m_epoca'] = prob_m
            j['prob_v_epoca'] = prob_v
            j['dif_ult5_m'] = dif5_m
            j['dif_ult5_v'] = dif5_v
            j['peso_contexto_h2h'] = peso_ctx

            # Ataque/Defesa EWMA ajustado por adversário + Elo + Forma Casa/Fora pré-jogo para o modelo global calibrado
            dq_pcm = ult_pts_casa.get(m)
            dq_pfm = ult_pts_fora.get(m)
            dq_pcv = ult_pts_casa.get(v)
            dq_pfv = ult_pts_fora.get(v)
            aprov_5c_m = ((sum(dq_pcm) + 1.62) / (3.0 * (len(dq_pcm) + 1.0))) if dq_pcm else 0.54
            aprov_5f_m = ((sum(dq_pfm) + 1.08) / (3.0 * (len(dq_pfm) + 1.0))) if dq_pfm else 0.36
            aprov_5c_v = ((sum(dq_pcv) + 1.62) / (3.0 * (len(dq_pcv) + 1.0))) if dq_pcv else 0.54
            aprov_5f_v = ((sum(dq_pfv) + 1.08) / (3.0 * (len(dq_pfv) + 1.0))) if dq_pfv else 0.36

            am_ew = atk_ewma.get(m, 1.25)
            dm_ew = def_ewma.get(m, 1.25)
            av_ew = atk_ewma.get(v, 1.25)
            dv_ew = def_ewma.get(v, 1.25)
            lam_m = max(0.25, am_ew * (dv_ew / 1.25) * 1.12)
            lam_v = max(0.25, av_ew * (dm_ew / 1.25) * 0.90)
            j['_elo_ewma'] = (r_m, r_v, lam_m, lam_v, aprov_5m, aprov_5v, aprov_5c_m, aprov_5f_v)
            if ano_j >= 2018:
                hist_estado.setdefault(m, []).append((d_ord, r_m, am_ew, dm_ew, aprov_5m, aprov_5c_m, aprov_5f_m))
                hist_estado.setdefault(v, []).append((d_ord, r_v, av_ew, dv_ew, aprov_5v, aprov_5c_v, aprov_5f_v))

            # Atualização pós-jogo para alimentar as partidas seguintes
            if gm > gv:
                res_str_m, res_str_v = 'V', 'D'
                pts_j_m, pts_j_v = 3, 0
            elif gv > gm:
                res_str_m, res_str_v = 'D', 'V'
                pts_j_m, pts_j_v = 0, 3
            else:
                res_str_m, res_str_v = 'E', 'E'
                pts_j_m, pts_j_v = 1, 1

            u5_m.append(avaliar_desempenho_contextual_jogo(res_str_m, prob_m, res_m, PROB_BASE_CASA))
            u5_v.append(avaliar_desempenho_contextual_jogo(res_str_v, prob_v, res_v, PROB_BASE_FORA))

            if sm_ca is None:
                stats_ca[chave_sm] = [pts_j_m, 1, gm, gv, 1, 0, 0, 0]
            else:
                sm_ca[0] += pts_j_m
                sm_ca[1] += 1
                sm_ca[2] += gm
                sm_ca[3] += gv
                sm_ca[4] += 1

            if sv_ca is None:
                stats_ca[chave_sv] = [pts_j_v, 1, 0, 0, 0, gv, gm, 1]
            else:
                sv_ca[0] += pts_j_v
                sv_ca[1] += 1
                sv_ca[5] += gv
                sv_ca[6] += gm
                sv_ca[7] += 1

            if dq_sgc is None:
                ult_sg_casa[m] = deque([gm - gv], maxlen=5)
            else:
                dq_sgc.append(gm - gv)

            if dq_sgf is None:
                ult_sg_fora[v] = deque([gv - gm], maxlen=5)
            else:
                dq_sgf.append(gv - gm)

            if dq_pm is None:
                ult_pts_geral[m] = deque([pts_j_m], maxlen=5)
            else:
                dq_pm.append(pts_j_m)

            if dq_pv is None:
                ult_pts_geral[v] = deque([pts_j_v], maxlen=5)
            else:
                dq_pv.append(pts_j_v)

            if dq_pcm is None:
                ult_pts_casa[m] = deque([pts_j_m], maxlen=5)
            else:
                dq_pcm.append(pts_j_m)

            if dq_pfv is None:
                ult_pts_fora[v] = deque([pts_j_v], maxlen=5)
            else:
                dq_pfv.append(pts_j_v)

            s_m = 1.0 if gm > gv else (0.0 if gv > gm else 0.5)
            mult_g = 1.0 + min(0.50, max(0, abs(gm - gv) - 1) * 0.18)
            k_base = 22.0 * mult_g
            if gm < gv:
                k_m = k_base * (1.0 - 0.55 * res_m)
                k_v = k_base * (1.0 - 0.35 * res_m)
            elif gv < gm:
                k_v = k_base * (1.0 - 0.55 * res_v)
                k_m = k_base * (1.0 - 0.35 * res_v)
            else:
                k_m = k_base * (1.0 - 0.30 * res_m)
                k_v = k_base * (1.0 - 0.30 * res_v)

            ratings[m] = r_m + k_m * (s_m - exp_m)
            ratings[v] = r_v + k_v * ((1.0 - s_m) - (1.0 - exp_m))
            alpha_ew = 0.14
            atk_ewma[m] = (1.0 - alpha_ew) * am_ew + alpha_ew * (gm / max(0.45, dv_ew / 1.25))
            def_ewma[m] = (1.0 - alpha_ew) * dm_ew + alpha_ew * (gv / max(0.45, av_ew / 1.25))
            atk_ewma[v] = (1.0 - alpha_ew) * av_ew + alpha_ew * (gv / max(0.45, dm_ew / 1.25))
            def_ewma[v] = (1.0 - alpha_ew) * dv_ew + alpha_ew * (gm / max(0.45, am_ew / 1.25))
            ult_ords[m] = d_ord
            ult_ords[v] = d_ord

    def obter_estado_elo_time(self, time: str, data_limite=None) -> tuple[float, float, float, float, float, float] | None:
        """
        Retorna (rating_elo, atk_ewma, def_ewma, aprov_5_geral, aprov_5_casa, aprov_5_fora)
        do time estritamente antes de data_limite (ou o estado mais recente se None/futuro).
        """
        if not self.h2h_carregado:
            self.carregar_h2h_global()

        t_can = canonicalizar_nome_time(str(time or ''))
        if not t_can:
            return None

        if data_limite is not None and not pd.isna(data_limite):
            dt_ord = pd.Timestamp(data_limite).to_pydatetime().toordinal()
            lst = self._estado_hist_por_time.get(t_can)
            if lst:
                # Busca binária pelo último registro com ord < dt_ord
                lo, hi = 0, len(lst)
                while lo < hi:
                    mid = (lo + hi) // 2
                    if lst[mid][0] < dt_ord:
                        lo = mid + 1
                    else:
                        hi = mid
                if lo > 0:
                    _, r_t, a_t, d_t, ap_t, ap_c_t, ap_f_t = lst[lo - 1]
                    return float(r_t), float(a_t), float(d_t), float(ap_t), float(ap_c_t), float(ap_f_t)

        if t_can in self._rating_time:
            r_t = float(self._rating_time[t_can])
            a_t = float(self._atk_ewma_time.get(t_can, 1.25))
            d_t = float(self._def_ewma_time.get(t_can, 1.25))
            ult5 = self.obter_resumo_ultimos_jogos(t_can, 'geral', data_limite, 5)
            ult5_c = self.obter_resumo_ultimos_jogos(t_can, 'casa', data_limite, 5)
            ult5_f = self.obter_resumo_ultimos_jogos(t_can, 'fora', data_limite, 5)
            ap_t = float(ult5['aproveitamento']) if ult5['jogos'] else 0.50
            ap_c_t = float(ult5_c['aproveitamento']) if ult5_c['jogos'] else 0.54
            ap_f_t = float(ult5_f['aproveitamento']) if ult5_f['jogos'] else 0.36
            return r_t, a_t, d_t, ap_t, ap_c_t, ap_f_t
        return None

    @staticmethod
    def _extrair_vetor_global_de_jogo_acervo(j: dict):
        """Extrai vetor padronizável de 25 features pré-jogo (incluindo últimos 5 em casa/fora) para o modelo global calibrado."""
        f42 = j.get('_f42')
        ew = j.get('_elo_ewma')
        if f42 is None or ew is None:
            return None
        rod, sb, cls, ph, pa, gmc, gsc, gmf, gsf, sgc, sgf, s5c, s5f, ap_h, ap_a, mh, ma = f42
        r_m, r_v, lam_m, lam_v, ap5_g_m, ap5_g_v, ap5_c_m, ap5_f_v = ew
        pm_e = float(j.get('prob_m_epoca', 0.43))
        pv_e = float(j.get('prob_v_epoca', 0.28))
        pe_e = max(0.05, 1.0 - pm_e - pv_e)
        diff_elo = (r_m - r_v + 60.0) / 400.0
        elo_old = float(np.log(max(0.02, pm_e) / max(0.02, pv_e)))
        pos_diff = ((pa - ph) / 20.0) if (ph > 0 and pa > 0) else 0.0
        res_diff = float(j.get('chance_reserva_v', 0.0)) - float(j.get('chance_reserva_m', 0.0))
        d5_diff = float(j.get('dif_ult5_m', 0.5)) - float(j.get('dif_ult5_v', 0.5))
        return np.array([
            diff_elo, abs(diff_elo), elo_old, abs(elo_old), pm_e, pv_e, pe_e,
            lam_m - lam_v, lam_m + lam_v, float(np.log(max(0.2, lam_m) / max(0.2, lam_v))),
            pos_diff, abs(pos_diff),
            gmc - gsf, gmf - gsc,
            (sgc - sgf) / 10.0, (s5c - s5f) / 5.0,
            ap5_g_m - ap5_g_v, (mh - ma) / 3.0,
            ap5_c_m, ap5_f_v, ap5_c_m - ap5_f_v,
            d5_diff, res_diff, float(cls), float(sb),
        ], dtype=np.float64)

    def _garantir_dataset_global_2012(self):
        """Pré-empilha uma única vez os vetores pré-jogo 2012+ ordenados por data ordinal p/ corte O(log N)."""
        ds = getattr(self, '_dataset_global_2012', None)
        if ds is not None:
            return ds

        registros = []
        vistos = set()
        for lst in self.memoria_confrontos_geral.values():
            for j in lst:
                jid = id(j)
                if jid in vistos:
                    continue
                vistos.add(jid)
                dt = j.get('data')
                if dt is None or dt.year < 2012:
                    continue
                vec = self._extrair_vetor_global_de_jogo_acervo(j)
                if vec is None:
                    continue
                gm, gv = int(j['gols_m']), int(j['gols_v'])
                y_val = 0 if gm > gv else (1 if gm == gv else 2)
                registros.append((dt.toordinal(), vec, y_val))

        if not registros:
            self._dataset_global_2012 = (np.empty(0, dtype=np.int64), np.empty((0, 25)), np.empty(0, dtype=np.int64))
            return self._dataset_global_2012

        registros.sort(key=lambda x: x[0])
        ords_arr = np.array([r[0] for r in registros], dtype=np.int64)
        X_arr = np.vstack([r[1] for r in registros])
        y_arr = np.array([r[2] for r in registros], dtype=np.int64)
        self._dataset_global_2012 = (ords_arr, X_arr, y_arr)
        return self._dataset_global_2012

    def obter_modelo_global_features(self, data_limite_treino=None) -> dict | None:
        """
        Treina (e guarda em cache) um Perceptron Softmax Linear global sobre os ~75.000 jogos
        modernos (2012+) do acervo para encontrar os pesos reais das features no futebol.
        """
        if not self.h2h_carregado:
            self.carregar_h2h_global()

        chave = pd.Timestamp(data_limite_treino).strftime('%Y-%m-%d') if (data_limite_treino is not None and not pd.isna(data_limite_treino)) else 'FULL'
        if chave in self._modelo_global_cache:
            return self._modelo_global_cache[chave]

        ords_arr, X_all, y_all = self._garantir_dataset_global_2012()
        if data_limite_treino is not None and not pd.isna(data_limite_treino):
            ord_corte = pd.Timestamp(data_limite_treino).to_pydatetime().toordinal()
            idx_lim = int(np.searchsorted(ords_arr, ord_corte, side='left'))
            X_tr = X_all[:idx_lim]
            y_tr = y_all[:idx_lim]
        else:
            X_tr = X_all
            y_tr = y_all

        if len(X_tr) < 200:
            self._modelo_global_cache[chave] = None
            return None
        mu = X_tr.mean(axis=0)
        sd = np.maximum(1e-4, X_tr.std(axis=0))
        Xn = np.hstack([(X_tr - mu) / sd, np.ones((len(X_tr), 1), dtype=np.float64)])

        F = Xn.shape[1]
        W = np.zeros((F, 3), dtype=np.float64)
        Y_oh = np.zeros((len(y_tr), 3), dtype=np.float64)
        Y_oh[np.arange(len(y_tr)), y_tr] = 1.0
        m_ad = np.zeros_like(W)
        v_ad = np.zeros_like(W)
        n_tr = float(len(y_tr))
        for ep in range(1, 200):
            Z = Xn @ W
            E = np.exp(Z - Z.max(axis=1, keepdims=True))
            P = E / E.sum(axis=1, keepdims=True)
            G = (Xn.T @ (P - Y_oh)) / n_tr + 2e-4 * W
            m_ad = 0.9 * m_ad + 0.1 * G
            v_ad = 0.999 * v_ad + 0.001 * (G * G)
            W -= 0.085 * (m_ad / (1.0 - 0.9 ** ep)) / (np.sqrt(v_ad / (1.0 - 0.999 ** ep)) + 1e-8)

        modelo = {'W': W, 'mu': mu, 'sd': sd, 'n_jogos': len(y_tr)}
        self._modelo_global_cache[chave] = modelo
        return modelo

    def prever_probabilidades_globais(
        self,
        jogo_row,
        ctx_m: dict = None,
        ctx_v: dict = None,
        data_limite_treino=None,
    ) -> dict | None:
        """
        Calcula (pct_m, pct_e, pct_v) calibradas pelo modelo global de ~75.000 jogos
        usando Elo pré-jogo, Ataque/Defesa EWMA, forma geral 5 jogos e features da partida.
        """
        modelo = self.obter_modelo_global_features(data_limite_treino=data_limite_treino)
        if modelo is None:
            return None

        m = str(jogo_row.get('Time da Casa', '') or '').strip()
        v = str(jogo_row.get('Time Visitante', '') or '').strip()
        dt = jogo_row.get('Data_Datetime')
        est_m = self.obter_estado_elo_time(m, dt)
        est_v = self.obter_estado_elo_time(v, dt)
        if est_m is None or est_v is None:
            return None

        r_m, am_ew, dm_ew, ap5_g_m, ap5_c_m, _ = est_m
        r_v, av_ew, dv_ew, ap5_g_v, _, ap5_f_v = est_v

        def _sf(val, default=0.0):
            try:
                if val is None or pd.isna(val):
                    return default
                return float(val)
            except Exception:
                return default

        lam_m = max(0.25, am_ew * (dv_ew / 1.25) * 1.12)
        lam_v = max(0.25, av_ew * (dm_ew / 1.25) * 0.90)
        diff_elo_raw = max(-900.0, min(900.0, (r_m + 60.0 + (ap5_g_m - 0.50) * 120.0) - (r_v + (ap5_g_v - 0.50) * 120.0)))
        exp_m = 1.0 / (1.0 + 10.0 ** (-diff_elo_raw / 400.0))
        pe_e = 0.24 + 0.08 * (1.0 - abs(2.0 * exp_m - 1.0))
        pm_e = (1.0 - pe_e) * exp_m
        pv_e = (1.0 - pe_e) * (1.0 - exp_m)

        diff_elo = (r_m - r_v + 60.0) / 400.0
        elo_old = float(np.log(max(0.02, pm_e) / max(0.02, pv_e)))
        ph = int(_sf(jogo_row.get('Posicao_Mandante', 0), 0))
        pa = int(_sf(jogo_row.get('Posicao_Visitante', 0), 0))
        pos_diff = ((pa - ph) / 20.0) if (ph > 0 and pa > 0) else 0.0

        gmc = _sf(jogo_row.get('Media_GM_Casa', am_ew), am_ew)
        gsc = _sf(jogo_row.get('Media_GS_Casa', dm_ew), dm_ew)
        gmf = _sf(jogo_row.get('Media_GM_Fora', av_ew), av_ew)
        gsf = _sf(jogo_row.get('Media_GS_Fora', dv_ew), dv_ew)
        sgc = _sf(jogo_row.get('Saldo_Gols_Casa_Mandante', 0.0), 0.0)
        sgf = _sf(jogo_row.get('Saldo_Gols_Fora_Visitante', 0.0), 0.0)
        s5c = _sf(jogo_row.get('Saldo_Ultimos_5_Casa_Mandante', 0.0), 0.0)
        s5f = _sf(jogo_row.get('Saldo_Ultimos_5_Fora_Visitante', 0.0), 0.0)
        mh = _sf(jogo_row.get('Momentum_M', ap5_g_m * 3.0), ap5_g_m * 3.0)
        ma = _sf(jogo_row.get('Momentum_V', ap5_g_v * 3.0), ap5_g_v * 3.0)
        res_m = float((ctx_m or {}).get('risco_soberba', _sf(jogo_row.get('Risco_Soberba', 0.0), 0.0)))
        res_v = float((ctx_v or {}).get('risco_soberba', 0.0))
        cls = int(_sf(jogo_row.get('É_Clássico', 0), 0))
        sb = int(_sf(jogo_row.get('Eh_Serie_B', 0), 0))

        vec = np.array([
            diff_elo, abs(diff_elo), elo_old, abs(elo_old), pm_e, pv_e, pe_e,
            lam_m - lam_v, lam_m + lam_v, float(np.log(max(0.2, lam_m) / max(0.2, lam_v))),
            pos_diff, abs(pos_diff),
            gmc - gsf, gmf - gsc,
            (sgc - sgf) / 10.0, (s5c - s5f) / 5.0,
            ap5_g_m - ap5_g_v, (mh - ma) / 3.0,
            ap5_c_m, ap5_f_v, ap5_c_m - ap5_f_v,
            0.0, 0.0, float(cls), float(sb),
        ], dtype=np.float64)

        vn = np.concatenate([(vec - modelo['mu']) / modelo['sd'], [1.0]])
        z = vn @ modelo['W']
        e = np.exp(z - float(np.max(z)))
        p = e / float(np.sum(e))
        pm_f = round(float(p[0]), 4)
        pe_f = round(float(p[1]), 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        return {'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f, 'elo_m': r_m, 'elo_v': r_v}

    def prever_por_elo_ewma(self, mandante: str, visitante: str, data_limite=None, data_limite_treino=None) -> dict | None:
        """Previsão direta via Elo c/ margem de gols + Ataque/Defesa EWMA para jogos fora dos CSVs."""
        est_m = self.obter_estado_elo_time(mandante, data_limite)
        est_v = self.obter_estado_elo_time(visitante, data_limite)
        if est_m is None or est_v is None:
            return None
        r_m, am_ew, dm_ew, ap5_g_m, _, _ = est_m
        r_v, av_ew, dv_ew, ap5_g_v, _, _ = est_v
        serie_sint = {
            'Time da Casa': mandante,
            'Time Visitante': visitante,
            'Data_Datetime': pd.Timestamp(data_limite) if data_limite is not None else pd.Timestamp.now(),
            'Posicao_Mandante': 0, 'Posicao_Visitante': 0,
            'Media_GM_Casa': am_ew, 'Media_GS_Casa': dm_ew,
            'Media_GM_Fora': av_ew, 'Media_GS_Fora': dv_ew,
            'Momentum_M': ap5_g_m * 3.0, 'Momentum_V': ap5_g_v * 3.0,
        }
        return self.prever_probabilidades_globais(serie_sint, data_limite_treino=data_limite_treino)

    def _estimar_reserva_incremental(self, time_canon: str, dt, comp: str, fase: str) -> float:
        """Calcula chance de reserva via busca binária no calendário quando um confronto novo é registrado."""
        if not isinstance(dt, datetime):
            return 0.0
        lista = self._calendario_ord_por_time.get(time_canon)
        if not lista:
            return 0.0
        d_at = dt.toordinal()
        p_at, mm_at, _ = metadados_competicao_contexto(comp, fase)
        idx = bisect_left(lista, (d_at, -1.0, False, ''))

        dias_desde, prio_ant, mm_ant = None, 0.0, False
        for k in range(max(0, idx - 5), min(len(lista), idx + 1)):
            d_k, p_k, mm_k, _ = lista[k]
            if 0 < d_at - d_k <= 7 and p_k > prio_ant:
                dias_desde, prio_ant, mm_ant = d_at - d_k, p_k, mm_k

        dias_ate, prio_prox, mm_prox, loc_prox = None, 0.0, False, 'C'
        for k in range(max(0, idx), min(len(lista), idx + 6)):
            d_k, p_k, mm_k, loc_k = lista[k]
            if 0 < d_k - d_at <= 7 and p_k > prio_prox:
                dias_ate, prio_prox, mm_prox, loc_prox = d_k - d_at, p_k, mm_k, loc_k

        return estimar_chance_reserva_epoca(
            p_at, mm_at,
            dias_desde_ant=dias_desde, prio_ant=prio_ant, mm_ant=mm_ant,
            dias_ate_prox=dias_ate, prio_prox=prio_prox, mm_prox=mm_prox, loc_prox=loc_prox,
        )

    def carregar_base_copas_global(self):
        """Carrega e indexa todas as competições e histórico de copas."""
        if not self.h2h_carregado:
            self.carregar_h2h_global()

    def registrar_confronto(self, m: str, v: str, placar: str, dt, comp: str, fase: str):
        """Registra confronto individual no histórico mando-específico e bilateral com deduplicação."""
        if not tem_placar_valido(placar):
            return
        m_canon = canonicalizar_nome_time(m)
        v_canon = canonicalizar_nome_time(v)
        dt_key = dt.strftime('%Y-%m-%d') if isinstance(dt, datetime) else str(dt)
        chave_dedup = (dt_key, m_canon, v_canon, str(placar).strip())
        if chave_dedup in self._jogos_registrados_set:
            return
        self._jogos_registrados_set.add(chave_dedup)

        gm, gv = extrair_gols(placar)
        _, _, elo_base = metadados_competicao_contexto(comp, fase)
        r_m = self._rating_time.get(m_canon, elo_base)
        r_v = self._rating_time.get(v_canon, elo_base)
        forma_m, dif5_m, desg5_m = resumir_ultimos_5_contextual(self._ult5_contextual_time.get(m_canon))
        forma_v, dif5_v, desg5_v = resumir_ultimos_5_contextual(self._ult5_contextual_time.get(v_canon))

        diff_elo = max(-900.0, min(900.0, (r_m + 60.0 + (forma_m - 0.5) * 120.0) - (r_v + (forma_v - 0.5) * 120.0)))
        exp_m = 1.0 / (1.0 + 10.0 ** (-diff_elo / 400.0))
        p_emp = 0.24 + 0.08 * (1.0 - abs(2.0 * exp_m - 1.0))
        prob_m = (1.0 - p_emp) * exp_m
        prob_v = (1.0 - p_emp) * (1.0 - exp_m)
        res_m = self._estimar_reserva_incremental(m_canon, dt, comp, fase)
        res_v = self._estimar_reserva_incremental(v_canon, dt, comp, fase)
        peso_ctx = calcular_peso_contexto_h2h(
            gm, gv, prob_m, prob_v, res_m, res_v,
            dif5_m=dif5_m, dif5_v=dif5_v, desg5_m=desg5_m, desg5_v=desg5_v,
        )

        jogo_dict = {
            'data': dt, 'competicao': comp, 'placar': placar,
            'mandante': m_canon, 'visitante': v_canon, 'fase': fase,
            'gols_m': gm, 'gols_v': gv,
            'prob_m_epoca': round(prob_m, 4), 'prob_v_epoca': round(prob_v, 4),
            'chance_reserva_m': res_m, 'chance_reserva_v': res_v,
            'dif_ult5_m': dif5_m, 'dif_ult5_v': dif5_v,
            'peso_contexto_h2h': peso_ctx,
        }

        # 1. Registro Mando Específico (m casa, v fora)
        chave_mando = (m_canon, v_canon)
        if chave_mando not in self.memoria_h2h:
            self.memoria_h2h[chave_mando] = {'v_m': 0, 'v_v': 0, 'e': 0, 'jogos': []}
        if gm > gv:
            self.memoria_h2h[chave_mando]['v_m'] += 1
        elif gv > gm:
            self.memoria_h2h[chave_mando]['v_v'] += 1
        else:
            self.memoria_h2h[chave_mando]['e'] += 1
        self.memoria_h2h[chave_mando]['jogos'].append(jogo_dict)

        # 2. Registro Bilateral Geral (frozenset independente de mando)
        chave_geral = frozenset([m_canon, v_canon])
        if chave_geral not in self.memoria_confrontos_geral:
            self.memoria_confrontos_geral[chave_geral] = []
        self.memoria_confrontos_geral[chave_geral].append(jogo_dict)

        # 3. Índice por equipe
        for t_c in (m_canon, v_canon):
            lst_t = self.jogos_por_time.setdefault(t_c, [])
            lst_t.append(jogo_dict)
            lst_t.sort(key=lambda x: x['data'] if x.get('data') is not None else datetime(1800, 1, 1), reverse=True)

    def obter_h2h_completo(self, mandante: str, visitante: str, data_limite=None, competicao: str = None) -> dict:
        """
        Retorna retrospecto histórico completo entre os dois times:
        - Confrontos gerais desde a 1ª edição de todas as competições
        - Confrontos no mando de campo atual
        - Lista completa ordenada de jogos anteriores (sem truncamento)
        - Suporte a filtro por data_limite (sem data leakage pré-jogo)
        - Suporte a filtro opcional por competição específica
        """
        if not self.h2h_carregado:
            self.carregar_h2h_global()

        m_canon = canonicalizar_nome_time(mandante)
        v_canon = canonicalizar_nome_time(visitante)

        chave_geral = frozenset([m_canon, v_canon])
        jogos_brutos = self.memoria_confrontos_geral.get(chave_geral, [])

        todas_comps = sorted(list(set(j['competicao'] for j in jogos_brutos if j.get('competicao'))))

        jogos_filtrados = []
        for j in jogos_brutos:
            if data_limite is not None and j.get('data') is not None:
                if j['data'] >= data_limite:
                    continue
            if competicao and competicao != 'Todas as Competições':
                if j.get('competicao') != competicao:
                    continue
            jogos_filtrados.append(j)

        jogos_ordenados = sorted(
            jogos_filtrados,
            key=lambda x: x['data'] if x.get('data') is not None else datetime(1900, 1, 1),
            reverse=True
        )

        v_m_geral = 0
        v_v_geral = 0
        emp_geral = 0
        gols_m_geral = 0
        gols_v_geral = 0

        v_m_mando = 0
        v_v_mando = 0
        emp_mando = 0
        jogos_mando_count = 0

        peso_vm_geral = 0.0
        peso_vv_geral = 0.0
        peso_emp_geral = 0.0

        peso_vm_mando = 0.0
        peso_vv_mando = 0.0
        peso_emp_mando = 0.0

        soma_pts_decay = 0.0
        soma_pesos_decay = 0.0

        dt_ref = data_limite if data_limite is not None else (
            jogos_ordenados[0].get('data') if jogos_ordenados else None
        )

        for idx_j, j in enumerate(jogos_ordenados):
            is_mandante_atual_home = (j['mandante'] == m_canon)
            gm = j.get('gols_m', 0)
            gv = j.get('gols_v', 0)
            peso_ctx = float(j.get('peso_contexto_h2h', 1.0))

            # Cálculo de peso com time-decay (jogos mais recentes pesam mais) + peso contextual retroativo
            dt_j = j.get('data')
            if dt_ref is not None and dt_j is not None:
                anos_atras = max(0.0, (dt_ref - dt_j).days / 365.25)
                peso_tempo = float(np.exp(-0.12 * anos_atras))
            else:
                peso_tempo = 0.88 ** idx_j

            if is_mandante_atual_home:
                gols_m_geral += gm
                gols_v_geral += gv
                jogos_mando_count += 1
                peso_jogo = peso_tempo * 1.25 * peso_ctx
                if gm > gv:
                    v_m_geral += 1
                    v_m_mando += 1
                    peso_vm_geral += peso_ctx
                    peso_vm_mando += peso_ctx
                    pts_m_jogo = 1.0
                elif gv > gm:
                    v_v_geral += 1
                    v_v_mando += 1
                    peso_vv_geral += peso_ctx
                    peso_vv_mando += peso_ctx
                    pts_m_jogo = 0.0
                else:
                    emp_geral += 1
                    emp_mando += 1
                    peso_emp_geral += peso_ctx
                    peso_emp_mando += peso_ctx
                    pts_m_jogo = 1.0 / 3.0
            else:
                gols_m_geral += gv
                gols_v_geral += gm
                peso_jogo = peso_tempo * 0.85 * peso_ctx
                if gv > gm:
                    v_m_geral += 1
                    peso_vm_geral += peso_ctx
                    pts_m_jogo = 1.0
                elif gm > gv:
                    v_v_geral += 1
                    peso_vv_geral += peso_ctx
                    pts_m_jogo = 0.0
                else:
                    emp_geral += 1
                    peso_emp_geral += peso_ctx
                    pts_m_jogo = 1.0 / 3.0

            soma_pts_decay += pts_m_jogo * peso_jogo
            soma_pesos_decay += peso_jogo

        tot_geral = len(jogos_ordenados)
        peso_tot_geral = peso_vm_geral + peso_emp_geral + peso_vv_geral
        peso_tot_mando = peso_vm_mando + peso_emp_mando + peso_vv_mando
        peso_medio_h2h = (peso_tot_geral / tot_geral) if tot_geral > 0 else 1.0

        if peso_tot_geral > 0:
            duvida_curta = max(0.0, 1.0 - peso_tot_geral)
            taxa_m_geral = (peso_vm_geral + duvida_curta * 0.5) / (peso_tot_geral + duvida_curta)
        else:
            taxa_m_geral = 0.5

        if peso_tot_mando > 0:
            duvida_mando = max(0.0, 1.0 - peso_tot_mando)
            taxa_m_mando = (peso_vm_mando + duvida_mando * 0.5) / (peso_tot_mando + duvida_mando)
        else:
            taxa_m_mando = 0.5

        # Aproveitamento H2H com fator de dúvida (Bayesian shrinkage k=2.0 p/ neutro 0.50), time-decay e peso contextual
        fator_duvida = 2.0
        aproveitamento_m = (soma_pts_decay + fator_duvida * 0.5) / (soma_pesos_decay + fator_duvida)

        primeiro_jogo = jogos_ordenados[-1] if jogos_ordenados else None
        ultimo_jogo = jogos_ordenados[0] if jogos_ordenados else None

        return {
            'total_geral': tot_geral,
            'vits_m_geral': v_m_geral,
            'vits_v_geral': v_v_geral,
            'empates_geral': emp_geral,
            'peso_vits_m_geral': round(peso_vm_geral, 4),
            'peso_vits_v_geral': round(peso_vv_geral, 4),
            'peso_empates_geral': round(peso_emp_geral, 4),
            'peso_total_geral': round(peso_tot_geral, 4),
            'peso_medio_h2h': round(peso_medio_h2h, 4),
            'gols_m_geral': gols_m_geral,
            'gols_v_geral': gols_v_geral,
            'taxa_m_geral': taxa_m_geral,
            'total_mando': jogos_mando_count,
            'vits_m_mando': v_m_mando,
            'vits_v_mando': v_v_mando,
            'empates_mando': emp_mando,
            'peso_vits_m_mando': round(peso_vm_mando, 4),
            'peso_vits_v_mando': round(peso_vv_mando, 4),
            'peso_empates_mando': round(peso_emp_mando, 4),
            'peso_total_mando': round(peso_tot_mando, 4),
            'taxa_m_mando': taxa_m_mando,
            'aproveitamento_m': round(aproveitamento_m, 4),
            'jogos': jogos_ordenados,
            'competicoes': todas_comps,
            'primeiro_jogo': primeiro_jogo,
            'ultimo_jogo': ultimo_jogo,
        }


    def obter_contexto_copa(self, time: str, data_jogo) -> dict:
        """
        Calcula o impacto real de calendário apertado e jogos de Copa na mesma semana
        (CDB, Libertadores, Sudamericana, Champions League, Europa League, etc.),
        considerando TANTO copa antes (desgaste/rotação) QUANTO copa depois (poupar titulares).
        """
        time_canon = canonicalizar_nome_time(time)
        if not data_jogo or pd.isna(data_jogo):
            return {
                'ultimo_jogo': None, 'dias_desde_ultimo': None,
                'proximo_jogo': None, 'dias_ate_proximo': None,
                'alerta_texto': '-', 'proxima_copa_id': 'Sem Copa (0)',
                'risco_soberba': 0.0, 'desgaste_fisico': 'Normal',
                'tem_copa_semana': False, 'jogos_semana': 0,
            }

        dt_ts = pd.Timestamp(data_jogo)
        d_ord = dt_ts.to_pydatetime().toordinal()

        # Conta quantos outros jogos o clube tem na janela de 7 dias ([-7, +7] dias) em qualquer competição
        jogos_semana = 0
        lista_cal = self._calendario_ord_por_time.get(time_canon)
        if lista_cal:
            idx_c = bisect_left(lista_cal, (d_ord - 7, -1.0, False, ''))
            for k in range(idx_c, len(lista_cal)):
                dk = lista_cal[k][0]
                if dk > d_ord + 7:
                    break
                if dk != d_ord:
                    jogos_semana += 1

        jogos = self.timeline_copas_por_time.get(time_canon) or self.timeline_copas_por_time.get(time)
        if not jogos:
            return {
                'ultimo_jogo': None, 'dias_desde_ultimo': None,
                'proximo_jogo': None, 'dias_ate_proximo': None,
                'alerta_texto': '-', 'proxima_copa_id': 'Sem Copa (0)',
                'risco_soberba': 0.0, 'desgaste_fisico': 'Normal',
                'tem_copa_semana': False, 'jogos_semana': jogos_semana,
            }

        passados = [j for j in jogos if j['data'] < dt_ts]
        futuros = [j for j in jogos if j['data'] > dt_ts]

        ult = max(passados, key=lambda x: x['data']) if passados else None
        prox = min(futuros, key=lambda x: x['data']) if futuros else None

        dias_desde = (dt_ts - ult['data']).days if ult else None
        dias_ate = (prox['data'] - dt_ts).days if prox else None

        alerta = '-'
        proxima_copa_id = 'Sem Copa (0)'
        risco_pre = 0.0
        risco_pos = 0.0
        desgaste = 'Normal'

        mapa_abrev = {
            'Copa do Brasil': 'CDB', 'Libertadores': 'LIB', 'Sudamericana': 'SUD',
            'UEFA Champions League': 'UCL', 'UEFA Europa League': 'UEL', 'Europa League': 'UEL',
            'Copa do Nordeste': 'CNE', 'Copa Verde': 'CV', 'Copa do Mundo': 'CDM',
        }

        # 1. Copa DEPOIS em até 7 dias (daqui a 1..7 dias -> já tem zebra na semana independente dos dias!)
        if dias_ate is not None and 1 <= dias_ate <= 7:
            comp_abrev = mapa_abrev.get(prox['competicao'], 'COPA')
            fase_prox = str(prox.get('fase', '') or '')
            f_low = fase_prox.lower()
            eh_mm = any(t in f_low for t in ('oitav', '1/8', 'quart', 'semi', 'final')) and 'grupo' not in f_low
            mapa_pre = {1: 0.88, 2: 0.80, 3: 0.72, 4: 0.64, 5: 0.58, 6: 0.54, 7: 0.50}
            risco_pre = mapa_pre.get(dias_ate, 0.50) + (0.10 if eh_mm else 0.0) + (0.05 if prox.get('local') == 'Fora' else 0.0)
            alerta = f"🔥 {comp_abrev} em {dias_ate}d"
            proxima_copa_id = f"{comp_abrev} ({fase_prox}) em {dias_ate}d" if fase_prox else alerta

        # 2. Copa ANTES em até 7 dias (teve copa há 1..7 dias -> já tem zebra na semana independente dos dias!)
        if dias_desde is not None and 1 <= dias_desde <= 7:
            comp_abrev_u = mapa_abrev.get(ult['competicao'], 'COPA')
            fase_ult = str(ult.get('fase', '') or '')
            f_low_u = fase_ult.lower()
            eh_mm_u = any(t in f_low_u for t in ('oitav', '1/8', 'quart', 'semi', 'final')) and 'grupo' not in f_low_u
            mapa_pos = {1: 0.82, 2: 0.74, 3: 0.66, 4: 0.60, 5: 0.55, 6: 0.52, 7: 0.50}
            risco_pos = mapa_pos.get(dias_desde, 0.50) + (0.08 if eh_mm_u else 0.0) + (0.06 if ult.get('local') == 'Fora' else 0.0)
            if alerta == '-':
                alerta = f"⚡ Jogou {comp_abrev_u} ({dias_desde}d)"
                proxima_copa_id = f"Pós-{comp_abrev_u} ({fase_ult}) há {dias_desde}d" if fase_ult else alerta
            else:
                alerta = f"{alerta} + Pós-{comp_abrev_u}({dias_desde}d)"

        # Combina pré-copa + pós-copa + aperto geral do calendário na semana
        tem_copa_semana = (risco_pre > 0.0 or risco_pos > 0.0)
        if tem_copa_semana:
            if risco_pre > 0.0 and risco_pos > 0.0:
                # Sanduíche de Copa na mesma semana (ex: ida quarta -> liga domingo -> volta quarta)
                risco = min(0.95, max(risco_pre, risco_pos) + 0.50 * min(risco_pre, risco_pos))
                desgaste = 'Crítico (Sanduíche Copa — Reserva)'
            else:
                risco = min(0.92, max(risco_pre, risco_pos))
                if jogos_semana >= 2:
                    risco = min(0.94, risco + 0.08)
                if risco >= 0.60:
                    desgaste = 'Crítico (Poupa Titulares)'
                elif risco >= 0.36:
                    desgaste = 'Alto (Calendário Apertado)'
                else:
                    desgaste = 'Moderado (Copa na Semana)'
        else:
            risco = 0.0
            if dias_ate is not None and dias_ate <= 14:
                comp_abrev = mapa_abrev.get(prox['competicao'], 'COPA')
                fase_prox = prox.get('fase', '')
                proxima_copa_id = f"{comp_abrev} ({fase_prox}) em {dias_ate}d"

        return {
            'ultimo_jogo': ult, 'dias_desde_ultimo': dias_desde,
            'proximo_jogo': prox, 'dias_ate_proximo': dias_ate,
            'alerta_texto': alerta, 'proxima_copa_id': proxima_copa_id,
            'risco_soberba': round(risco, 4), 'desgaste_fisico': desgaste,
            'tem_copa_semana': tem_copa_semana, 'jogos_semana': jogos_semana,
        }

    def carregar_ano_completo(self, ano: int) -> pd.DataFrame:
        """Carrega, integra e cacheia todos os campeonatos disponíveis do ano (nacionais e estaduais)."""
        if ano in self.cache_anos:
            return self.cache_anos[ano]

        self.carregar_base_copas_global()
        dfs_carregados = []

        # Times e Regiões (com fallback canônico de clubes conhecidos)
        path_times = _caminho(f'dados/brasil/times/times{ano}.csv')
        mapa_regiao = dict(UF_CLUBES_CONHECIDOS)
        if os.path.exists(path_times) and os.path.getsize(path_times) > 50:
            try:
                df_times = self._ler_csv_seguro(path_times)
                if 'time' in df_times.columns and 'região' in df_times.columns:
                    for _, r_t in df_times.iterrows():
                        t_raw = str(r_t['time']).strip()
                        reg_val = str(r_t['região']).strip()
                        if t_raw and reg_val:
                            mapa_regiao[t_raw] = reg_val
                            mapa_regiao[canonicalizar_nome_time(t_raw)] = reg_val
            except Exception:
                pass

        # 1. Ligas Nacionais (Séries A, B, C, D)
        for comp_nome, rel_path, is_b in [
            ('Brasileirão Série A', f'dados/brasil/brasileiraoA/brasileiraoA{ano}.csv', 0),
            ('Brasileirão Série B', f'dados/brasil/brasileiraoB/brasileiraoB{ano}.csv', 1),
            ('Brasileirão Série C', f'dados/brasil/brasileiraoC/brasileiraoC{ano}.csv', 0),
            ('Brasileirão Série D', f'dados/brasil/brasileiraoD/brasileiraoD{ano}.csv', 0),
        ]:
            p = _caminho(rel_path)
            if os.path.exists(p) and os.path.getsize(p) > 50:
                try:
                    df = self._ler_csv_seguro(p)
                    df['Competicao'] = comp_nome
                    df['Eh_Serie_B'] = is_b
                    df['Ano'] = ano
                    df = self._processar_campeonato_liga(df, mapa_regiao, ano, comp_nome)
                    dfs_carregados.append(df)
                except Exception as e:
                    print(f"Aviso: Erro em {comp_nome} {ano}: {e}")

        # 2. Copas Nacionais, Continentais e Internacionais
        for comp_nome, rel_pattern in [
            ('Copa do Brasil',        f'dados/brasil/copadobrasil/copadobrasil*{ano}.csv'),
            ('Libertadores',          f'dados/internacional/libertadores/libertadores*{ano}.csv'),
            ('Sudamericana',          f'dados/internacional/sudamericana/sudamericana*{ano}.csv'),
            ('UEFA Champions League', f'dados/internacional/championsleague/champions*{ano}.csv'),
            ('UEFA Europa League',    f'dados/internacional/europaleague/europaleague*{ano}.csv'),
            ('Copa do Nordeste',      f'dados/brasil/copadonordeste/copadonordeste*{ano}.csv'),
            ('Copa Verde',            f'dados/brasil/copaverde/copaverde*{ano}.csv'),
            ('Copa do Mundo',         f'dados/internacional/copadomundo/*{ano}.csv'),
        ]:
            for p in sorted(glob.glob(_caminho(rel_pattern))):
                if os.path.exists(p) and os.path.getsize(p) > 50:
                    try:
                        df = self._ler_csv_seguro(p)
                        df['Competicao'] = comp_nome
                        df['Eh_Serie_B'] = 0
                        df['Ano'] = ano
                        df = self._processar_copa(df, mapa_regiao, ano, comp_nome)
                        dfs_carregados.append(df)
                        break
                    except Exception as e:
                        print(f"Aviso: Erro em {comp_nome} {ano}: {e}")

        # 3. Ligas Europeias (se disponíveis para a temporada)
        for comp_nome, rel_pattern in [
            ('Premier League', f'dados/inglaterra/premier/premier*{ano}.csv'),
            ('La Liga',        f'dados/espanha/laligaA/laliga*{ano}.csv'),
            ('Italiano',       f'dados/italia/serieA*{ano}.csv'),
            ('Campeonato Francês', f'dados/franca/ligue1/ligue1*{ano}.csv'),
        ]:
            for p in glob.glob(_caminho(rel_pattern)):
                if os.path.exists(p) and os.path.getsize(p) > 50:
                    try:
                        df = self._ler_csv_seguro(p)
                        df['Competicao'] = comp_nome
                        df['Eh_Serie_B'] = 0
                        df['Ano'] = ano
                        df = self._processar_campeonato_liga(df, mapa_regiao, ano, comp_nome)
                        dfs_carregados.append(df)
                    except Exception as e:
                        print(f"Aviso: Erro em {comp_nome} {ano}: {e}")

        # 4. Campeonatos Estaduais do Ano
        pasta_estaduais = _caminho('dados/brasil/estaduais')
        if os.path.exists(pasta_estaduais):
            for subpasta in os.listdir(pasta_estaduais):
                caminho_sub = os.path.join(pasta_estaduais, subpasta)
                if os.path.isdir(caminho_sub):
                    # Procura arquivo correspondente ao ano (ex: paulista2026.csv, baiano2026.csv)
                    caminho_csv = os.path.join(caminho_sub, f"{subpasta}{ano}.csv")
                    if not os.path.exists(caminho_csv):
                        cands_est = sorted(glob.glob(os.path.join(caminho_sub, f"*{ano}.csv")))
                        if cands_est:
                            caminho_csv = cands_est[0]
                    if os.path.exists(caminho_csv) and os.path.getsize(caminho_csv) > 50:
                        nome_comp = self.NOME_ESTADUAIS_MAP.get(subpasta.lower(), f"Campeonato {subpasta.capitalize()}")
                        try:
                            df_est = self._ler_csv_seguro(caminho_csv)
                            df_est['Competicao'] = nome_comp
                            df_est['Eh_Serie_B'] = 0
                            df_est['Ano'] = ano
                            df_est = self._processar_campeonato_liga(df_est, mapa_regiao, ano, nome_comp)
                            dfs_carregados.append(df_est)
                        except Exception as e:
                            print(f"Aviso: Erro em {nome_comp} {ano}: {e}")

        if not dfs_carregados:
            raise FileNotFoundError(f"Nenhum arquivo com dados encontrado para o ano {ano}.")

        df_consolidado = pd.concat(dfs_carregados, ignore_index=True)
        self.cache_anos[ano] = df_consolidado
        return df_consolidado

    @staticmethod
    def _inicializar_dict_features() -> dict:
        """Inicializa o dicionário com todas as 42 features oficiais + colunas auxiliares."""
        colunas = [
            # 1. Contexto e Identificação
            'Rodada', 'É_Clássico',
            # 2. Tabela e Classificação
            'Posicao_Mandante', 'Posicao_Visitante', 'Diferenca_Posicao',
            'Equilibrio_Posicao', 'Jogo_de_6_Pontos',
            'Pontos_Mandante', 'Pontos_Visitante', 'Diferenca_Pontos_Tabela',
            # 3. Desempenho de Gols (Histórico da Temporada)
            'Media_GM_Casa', 'Media_GS_Casa', 'Media_GM_Fora', 'Media_GS_Fora',
            'Saldo_Gols_Casa_Mandante', 'Saldo_Gols_Fora_Visitante',
            'Saldo_Ultimos_5_Casa_Mandante', 'Saldo_Ultimos_5_Fora_Visitante',
            'Saldo_5_M', 'Saldo_5_V',
            # 4. Força Relativa (Métricas de Domínio)
            'Forca_Atk_M', 'Forca_Def_V', 'Sinal_Dominio',
            'Soma_Forca_Atk_Def', 'Produto_Forca_Atk_Def', 'Diferenca_Forca_Atk_Def',
            # 5. Momentum e Forma Atual
            'Sequencia_5_Mandante', 'Sequencia_5_Visitante',
            'Seq_5_M', 'Seq_5_V',
            'Momentum_M', 'Momentum_V', 'Delta_Momentum',
            # 6. Sensores Psicológicos e Calendário
            'Proxima_Copa_Mandante', 'Proxima_Copa_Visitante',
            'Desespero_Mandante', 'Desespero_Visitante', 'Delta_Desespero',
            'Soberba_Mandante', 'Soberba_Visitante', 'Delta_Soberba',
            'Alerta_Copa', 'Risco_Soberba',
            # 7. Memória H2H
            'H2H_Vits_M_Casa', 'H2H_Derrotas_M_Casa',
            'H2H_Vits_V_Fora', 'H2H_Derrotas_V_Fora',
            'H2H_Empates_H2H', 'H2H_Taxa_Vits_M', 'H2H_Aproveitamento_M',
            'H2H_Peso_Vits_M_Casa', 'H2H_Peso_Derrotas_M_Casa',
            'H2H_Peso_Empates_H2H', 'H2H_Peso_Total', 'H2H_Peso_Medio',
            # Auxiliares de Probabilidades e Favoritismo
            'Prob_Vit_M', 'Prob_Emp', 'Prob_Vit_V',
            'Prob_Vit_M_Bruto', 'Prob_Emp_Bruto', 'Prob_Vit_V_Bruto',
            'Favorito', 'Zebra', 'Indice_Zebra', 'Zebra_Alta',
        ]
        return {k: [] for k in colunas}

    def _processar_campeonato_liga(self, df: pd.DataFrame, mapa_regiao: dict, ano: int, comp_nome: str) -> pd.DataFrame:
        """Processamento robusto para qualquer liga / campeonato calculando todas as 42 features."""
        df['Data_Datetime'] = df['Data'].apply(lambda d: parse_data_historica(d, ano))
        df = df.dropna(subset=['Time da Casa', 'Time Visitante']).copy()
        
        df['Fase_Formatada'] = [
            formatar_fase_universal(r, f, comp_nome)
            for r, f in zip(df.get('Rodada', [None]*len(df)), df.get('Fase', [None]*len(df)))
        ]

        df = df.sort_values(by=['Data_Datetime', 'Fase_Formatada'], na_position='last').reset_index(drop=True)
        df['Gols_Mandante'] = df['Placar'].apply(lambda p: extrair_gols(p)[0])
        df['Gols_Visitante'] = df['Placar'].apply(lambda p: extrair_gols(p)[1])

        times_unicos = pd.concat([df['Time da Casa'], df['Time Visitante']]).dropna().unique()
        total_times = max(2, len(times_unicos))
        stats_times = {t: {
            'pontos': 0, 'jogos': 0, 'vitorias': 0, 'sg_casa': 0, 'sg_fora': 0,
            'gm_casa': 0, 'gs_casa': 0, 'jc': 0, 'gm_fora': 0, 'gs_fora': 0, 'jf': 0,
            'ult_saldos_casa': deque(maxlen=5), 'ult_saldos_fora': deque(maxlen=5),
            'ult_res': deque(maxlen=5)
        } for t in times_unicos}

        features = self._inicializar_dict_features()
        eh_serie_b = int(df['Eh_Serie_B'].iloc[0]) if 'Eh_Serie_B' in df.columns and not df.empty else 0

        for idx, row in df.iterrows():
            m = str(row['Time da Casa']).strip()
            v = str(row['Time Visitante']).strip()
            dt = row['Data_Datetime']
            gm, gv = row['Gols_Mandante'], row['Gols_Visitante']
            fase_fmt = str(row.get('Fase_Formatada', ''))

            # 1. Contexto e Identificação
            rodada_num = extrair_numero_rodada(row.get('Rodada'), fase_fmt, int(idx), total_times)
            features['Rodada'].append(rodada_num)

            m_canon = canonicalizar_nome_time(m)
            v_canon = canonicalizar_nome_time(v)
            reg_m = mapa_regiao.get(m) or mapa_regiao.get(m_canon)
            reg_v = mapa_regiao.get(v) or mapa_regiao.get(v_canon)
            eh_classico = 1 if (reg_m and reg_v and reg_m == reg_v) else 0
            features['É_Clássico'].append(eh_classico)

            # 2. Tabela e Classificação dinâmica pré-jogo
            df_c = pd.DataFrame.from_dict(stats_times, orient='index')
            df_c['sg_tot'] = df_c['sg_casa'] + df_c['sg_fora']
            df_c = df_c.sort_values(by=['pontos', 'vitorias', 'sg_tot'], ascending=False)
            df_c['pos'] = range(1, len(df_c) + 1)
            mapa_pos = df_c['pos'].to_dict()

            pos_m = int(mapa_pos.get(m, 20))
            pos_v = int(mapa_pos.get(v, 20))
            diff_pos = abs(pos_m - pos_v)
            equil_pos = 1 if diff_pos <= 3 else 0
            jogo_6_pts = 1 if diff_pos <= 4 else 0
            pts_m_tab = int(stats_times[m]['pontos'])
            pts_v_tab = int(stats_times[v]['pontos'])
            diff_pts_tab = pts_m_tab - pts_v_tab

            features['Posicao_Mandante'].append(pos_m)
            features['Posicao_Visitante'].append(pos_v)
            features['Diferenca_Posicao'].append(diff_pos)
            features['Equilibrio_Posicao'].append(equil_pos)
            features['Jogo_de_6_Pontos'].append(jogo_6_pts)
            features['Pontos_Mandante'].append(pts_m_tab)
            features['Pontos_Visitante'].append(pts_v_tab)
            features['Diferenca_Pontos_Tabela'].append(diff_pts_tab)

            # 3. Desempenho de Gols (Histórico da Temporada)
            sm, sv = stats_times[m], stats_times[v]
            media_gm_casa = round(sm['gm_casa'] / sm['jc'], 4) if sm['jc'] > 0 else 1.25
            media_gs_casa = round(sm['gs_casa'] / sm['jc'], 4) if sm['jc'] > 0 else 1.00
            media_gm_fora = round(sv['gm_fora'] / sv['jf'], 4) if sv['jf'] > 0 else 1.00
            media_gs_fora = round(sv['gs_fora'] / sv['jf'], 4) if sv['jf'] > 0 else 1.25

            sg_casa_m = int(sm['sg_casa'])
            sg_fora_v = int(sv['sg_fora'])
            saldo_5_m = int(sum(sm['ult_saldos_casa']))
            saldo_5_v = int(sum(sv['ult_saldos_fora']))

            features['Media_GM_Casa'].append(media_gm_casa)
            features['Media_GS_Casa'].append(media_gs_casa)
            features['Media_GM_Fora'].append(media_gm_fora)
            features['Media_GS_Fora'].append(media_gs_fora)
            features['Saldo_Gols_Casa_Mandante'].append(sg_casa_m)
            features['Saldo_Gols_Fora_Visitante'].append(sg_fora_v)
            features['Saldo_Ultimos_5_Casa_Mandante'].append(saldo_5_m)
            features['Saldo_Ultimos_5_Fora_Visitante'].append(saldo_5_v)
            features['Saldo_5_M'].append(saldo_5_m)
            features['Saldo_5_V'].append(saldo_5_v)

            # 4. Força Relativa (Métricas de Domínio)
            forca_atk_m = round(media_gm_casa / 1.3, 4)
            forca_def_v = round(media_gs_fora / 1.3, 4)
            sinal_dom = round(forca_atk_m * forca_def_v, 4)
            soma_forca = round(forca_atk_m + forca_def_v, 4)
            prod_forca = sinal_dom
            diff_forca = round(abs(forca_atk_m - forca_def_v), 4)

            features['Forca_Atk_M'].append(forca_atk_m)
            features['Forca_Def_V'].append(forca_def_v)
            features['Sinal_Dominio'].append(sinal_dom)
            features['Soma_Forca_Atk_Def'].append(soma_forca)
            features['Produto_Forca_Atk_Def'].append(prod_forca)
            features['Diferenca_Forca_Atk_Def'].append(diff_forca)

            # 5. Momentum e Forma Atual
            seq_5_m = ''.join(sm['ult_res']) or '-'
            seq_5_v = ''.join(sv['ult_res']) or '-'
            mom_m = round(calcular_momentum(sm['ult_res']), 4)
            mom_v = round(calcular_momentum(sv['ult_res']), 4)
            delta_mom = round(mom_m - mom_v, 4)

            features['Sequencia_5_Mandante'].append(seq_5_m)
            features['Sequencia_5_Visitante'].append(seq_5_v)
            features['Seq_5_M'].append(seq_5_m)
            features['Seq_5_V'].append(seq_5_v)
            features['Momentum_M'].append(mom_m)
            features['Momentum_V'].append(mom_v)
            features['Delta_Momentum'].append(delta_mom)

            # 6. Sensores Psicológicos e Calendário
            ctx_m = self.obter_contexto_copa(m, dt)
            ctx_v = self.obter_contexto_copa(v, dt)
            if ctx_m['alerta_texto'] != '-' and ctx_v['alerta_texto'] != '-':
                alerta = f"M:{ctx_m['alerta_texto']} | V:{ctx_v['alerta_texto']}"
            elif ctx_m['alerta_texto'] != '-':
                alerta = f"🏠 {ctx_m['alerta_texto']}"
            elif ctx_v['alerta_texto'] != '-':
                alerta = f"✈️ {ctx_v['alerta_texto']}"
            else:
                alerta = '-'
            risco_copa = max(ctx_m['risco_soberba'], ctx_v['risco_soberba'])

            des_m = calcular_desespero(pos_m, rodada_num)
            des_v = calcular_desespero(pos_v, rodada_num)
            delta_des = round(des_m - des_v, 4)

            soberba_m = calcular_soberba(ctx_m['risco_soberba'], pos_m, pos_v, mom_m, mom_v)
            soberba_v = calcular_soberba(ctx_v['risco_soberba'], pos_v, pos_m, mom_v, mom_m)
            delta_soberba = round(soberba_m - soberba_v, 4)

            features['Proxima_Copa_Mandante'].append(ctx_m['proxima_copa_id'])
            features['Proxima_Copa_Visitante'].append(ctx_v['proxima_copa_id'])
            features['Desespero_Mandante'].append(des_m)
            features['Desespero_Visitante'].append(des_v)
            features['Delta_Desespero'].append(delta_des)
            features['Soberba_Mandante'].append(soberba_m)
            features['Soberba_Visitante'].append(soberba_v)
            features['Delta_Soberba'].append(delta_soberba)
            features['Alerta_Copa'].append(alerta)
            features['Risco_Soberba'].append(max(risco_copa, soberba_m, soberba_v))

            # 7. Memória H2H (acumulado pré-jogo com pesos contextuais retroativos)
            h2h_info = self.obter_h2h_completo(m, v, data_limite=dt)
            vits_m_casa = int(h2h_info['vits_m_mando'])
            derrs_m_casa = int(h2h_info['vits_v_mando'])
            vits_v_fora = int(h2h_info['vits_v_mando'])
            derrs_v_fora = int(h2h_info['vits_m_mando'])
            emp_h2h = int(h2h_info['empates_mando'])
            taxa_vits_m = round(h2h_info['taxa_m_geral'], 4)
            aprov_h2h_m = round(h2h_info['aproveitamento_m'], 4)
            peso_tot_h2h = float(h2h_info['peso_total_geral'])

            features['H2H_Vits_M_Casa'].append(vits_m_casa)
            features['H2H_Derrotas_M_Casa'].append(derrs_m_casa)
            features['H2H_Vits_V_Fora'].append(vits_v_fora)
            features['H2H_Derrotas_V_Fora'].append(derrs_v_fora)
            features['H2H_Empates_H2H'].append(emp_h2h)
            features['H2H_Taxa_Vits_M'].append(taxa_vits_m)
            features['H2H_Aproveitamento_M'].append(aprov_h2h_m)
            features['H2H_Peso_Vits_M_Casa'].append(h2h_info['peso_vits_m_mando'])
            features['H2H_Peso_Derrotas_M_Casa'].append(h2h_info['peso_vits_v_mando'])
            features['H2H_Peso_Empates_H2H'].append(h2h_info['peso_empates_mando'])
            features['H2H_Peso_Total'].append(peso_tot_h2h)
            features['H2H_Peso_Medio'].append(h2h_info['peso_medio_h2h'])

            ult5_casa_m = self.obter_resumo_ultimos_jogos(m, 'casa', dt, 5)
            ult5_fora_v = self.obter_resumo_ultimos_jogos(v, 'fora', dt, 5)

            # Estimar probabilidades do confronto
            probs = estimar_probabilidades(
                mom_m=mom_m, mom_v=mom_v,
                atk_m=media_gm_casa, def_v=media_gs_fora,
                h2h_taxa_m=taxa_vits_m,
                classico=eh_classico,
                risco_copa=risco_copa,
                pos_m=pos_m, pos_v=pos_v,
                saldo_5_m=saldo_5_m, saldo_5_v=saldo_5_v,
                des_m=des_m, des_v=des_v,
                soberba_m=soberba_m, soberba_v=soberba_v,
                h2h_aprov_m=aprov_h2h_m,
                eh_serie_b=eh_serie_b,
                h2h_peso_total=peso_tot_h2h,
                rodada=rodada_num,
                risco_copa_m=ctx_m['risco_soberba'],
                risco_copa_v=ctx_v['risco_soberba'],
                eh_copa_jogo=False,
                diff_pts_tabela=diff_pts_tab,
                ult5_casa_m=ult5_casa_m,
                ult5_fora_v=ult5_fora_v,
            )
            features['Prob_Vit_M'].append(probs['pct_m'])
            features['Prob_Emp'].append(probs['pct_e'])
            features['Prob_Vit_V'].append(probs['pct_v'])
            features['Prob_Vit_M_Bruto'].append(probs.get('pct_m_bruto', probs['pct_m']))
            features['Prob_Emp_Bruto'].append(probs.get('pct_e_bruto', probs['pct_e']))
            features['Prob_Vit_V_Bruto'].append(probs.get('pct_v_bruto', probs['pct_v']))
            features['Favorito'].append(probs['favorito'])
            features['Zebra'].append(probs['zebra'])
            features['Indice_Zebra'].append(probs.get('indice_zebra', 0.0))
            features['Zebra_Alta'].append(bool(probs.get('zebra_alta', False)))

            # Atualização pós-jogo apenas se a partida já tiver placar válido
            if tem_placar_valido(row.get('Placar')):
                res_m = 'V' if gm > gv else ('D' if gv > gm else 'E')
                res_v = 'V' if gv > gm else ('D' if gm > gv else 'E')
                sm['ult_saldos_casa'].append(gm - gv)
                sm['ult_res'].append(res_m)
                sm['jc'] += 1; sm['gm_casa'] += gm; sm['gs_casa'] += gv; sm['sg_casa'] += (gm - gv)
                if gm > gv:   sm['pontos'] += 3; sm['vitorias'] += 1
                elif gm == gv: sm['pontos'] += 1

                sv['ult_saldos_fora'].append(gv - gm)
                sv['ult_res'].append(res_v)
                sv['jf'] += 1; sv['gm_fora'] += gv; sv['gs_fora'] += gm; sv['sg_fora'] += (gv - gm)
                if gv > gm:   sv['pontos'] += 3; sv['vitorias'] += 1
                elif gm == gv: sv['pontos'] += 1

                # Salvar no histórico de H2H para os próximos jogos
                self.registrar_confronto(m, v, row['Placar'], dt, row['Competicao'], row['Fase_Formatada'])

        for k, v in features.items():
            df[k] = v

        return df

    @staticmethod
    def _normalizar_fases_copa_df(df: pd.DataFrame, comp_nome: str) -> pd.DataFrame:
        """
        Normaliza contextualmente as fases de uma copa:
        1) Desambigua 'F' entre 'Grupo F' e 'Final' quando o torneio possui grupos A..F/H.
        2) Reconstrói 'Grupo A', 'Grupo B', ... automaticamente quando o CSV só traz 'FG' (Fase de Grupos).
        3) Divide a 'Fase de Liga' (Pontos Corridos moderna da Champions/Europa League) em
           'Fase de Liga - Rodada 01' .. 'Rodada 08' e marca Bloco_Classificacao='Fase de Liga'.
        """
        if df.empty:
            df['Fase_Formatada'] = []
            df['Bloco_Classificacao'] = []
            return df

        df = df.reset_index(drop=True).copy()
        r_vals = [str(x).strip() if pd.notna(x) else '' for x in df.get('Rodada', [None] * len(df))]
        f_vals = [str(x).strip() if pd.notna(x) else '' for x in df.get('Fase', [None] * len(df))]

        fases_fmt = [formatar_fase_universal(r, f, comp_nome) for r, f in zip(r_vals, f_vals)]

        # 1. Desambiguar 'F' (Grupo F vs Final) quando o torneio possui Grupo E (grupos A..F/H)
        tem_grupo_e = any(f == 'Grupo E' for f in fases_fmt)
        if tem_grupo_e:
            letras_outros_grupos = {f"Grupo {ch}" for ch in "ABCDEGHIJKL"}
            dts_grupos = [
                df.loc[i, 'Data_Datetime']
                for i, ff in enumerate(fases_fmt)
                if ff in letras_outros_grupos and pd.notna(df.loc[i, 'Data_Datetime'])
            ]
            max_dt_grupos = max(dts_grupos) if dts_grupos else None

            cods_mata_mata = {'Playoffs (Mata-Mata)', '16-avos de Final', 'Oitavas de Final', 'Quartas de Final', 'Semifinais'}
            idxs_mm = [i for i, ff in enumerate(fases_fmt) if ff in cods_mata_mata]
            primeiro_idx_mm = min(idxs_mm) if idxs_mm else None

            for i, (r_v, f_v, ff) in enumerate(zip(r_vals, f_vals, fases_fmt)):
                cod_bruto = f_v if (f_v and f_v.lower() != 'nan') else r_v
                if cod_bruto == 'F' and ff == 'Final':
                    dt_i = df.loc[i, 'Data_Datetime']
                    eh_grupo_f = False
                    if pd.notna(dt_i) and max_dt_grupos is not None:
                        if (dt_i - max_dt_grupos).days <= 20:
                            eh_grupo_f = True
                    elif primeiro_idx_mm is not None and i < primeiro_idx_mm:
                        eh_grupo_f = True
                    if eh_grupo_f:
                        fases_fmt[i] = 'Grupo F'

        # 2. Reconstruir Grupo A, Grupo B, ... quando o CSV trouxe apenas 'FG' -> 'Fase de Grupos'
        idxs_fg = [i for i, ff in enumerate(fases_fmt) if ff == 'Fase de Grupos']
        if idxs_fg and not any(ff.startswith('Grupo ') for ff in fases_fmt):
            adj = {}
            ordem_times = []
            for i in idxs_fg:
                tm = str(df.loc[i, 'Time da Casa']).strip()
                tv = str(df.loc[i, 'Time Visitante']).strip()
                if tm not in adj:
                    adj[tm] = set()
                    ordem_times.append(tm)
                if tv not in adj:
                    adj[tv] = set()
                    ordem_times.append(tv)
                adj[tm].add(tv)
                adj[tv].add(tm)

            visitados = set()
            componentes = []
            for tm in ordem_times:
                if tm in visitados:
                    continue
                comp_set = set()
                fila = [tm]
                visitados.add(tm)
                while fila:
                    cur = fila.pop(0)
                    comp_set.add(cur)
                    for nb in adj.get(cur, ()):
                        if nb not in visitados:
                            visitados.add(nb)
                            fila.append(nb)
                componentes.append(comp_set)

            if 2 <= len(componentes) <= 16 and all(3 <= len(c) <= 6 for c in componentes):
                mapa_time_grupo = {}
                for idx_g, comp_set in enumerate(componentes):
                    nome_grp = f"Grupo {chr(ord('A') + idx_g)}"
                    for t_g in comp_set:
                        mapa_time_grupo[t_g] = nome_grp
                for i in idxs_fg:
                    tm = str(df.loc[i, 'Time da Casa']).strip()
                    fases_fmt[i] = mapa_time_grupo.get(tm, 'Fase de Grupos')

        df['Fase_Formatada'] = fases_fmt
        df['_ordem_orig'] = range(len(df))
        df = df.sort_values(by=['Data_Datetime', '_ordem_orig'], na_position='last').reset_index(drop=True)

        # 3. Dividir Fase de Liga (Pontos Corridos da Champions/Europa League) em Rodadas 01..08
        idxs_fl = [i for i, ff in enumerate(df['Fase_Formatada']) if ff == 'Fase de Liga']
        blocos = []
        if idxs_fl:
            cont_jogos_fl = {}
            rod_por_idx = {}
            for i in idxs_fl:
                tm = str(df.loc[i, 'Time da Casa']).strip()
                tv = str(df.loc[i, 'Time Visitante']).strip()
                cont_jogos_fl[tm] = cont_jogos_fl.get(tm, 0) + 1
                cont_jogos_fl[tv] = cont_jogos_fl.get(tv, 0) + 1
                rod_por_idx[i] = max(cont_jogos_fl[tm], cont_jogos_fl[tv])

            novas_fases = list(df['Fase_Formatada'])
            for i, rod_fl in rod_por_idx.items():
                novas_fases[i] = f"Fase de Liga - Rodada {rod_fl:02d}"
            df['Fase_Formatada'] = novas_fases

        for ff in df['Fase_Formatada']:
            ff_s = str(ff)
            if ff_s.startswith('Fase de Liga'):
                blocos.append('Fase de Liga')
            elif ff_s.startswith('Grupo '):
                blocos.append(ff_s)
            else:
                blocos.append('')
        df['Bloco_Classificacao'] = blocos
        df = df.drop(columns=['_ordem_orig'], errors='ignore')
        return df

    def _processar_copa(self, df: pd.DataFrame, mapa_regiao: dict, ano: int, comp_nome: str) -> pd.DataFrame:
        """Processamento de copas (Fase de Liga em pontos corridos, Fase de Grupos A..H e Chaves Eliminatórias) com todas as 42 features."""
        df['Data_Datetime'] = df['Data'].apply(lambda d: parse_data_historica(d, ano))
        df = df.dropna(subset=['Time da Casa', 'Time Visitante']).copy()
        df['Gols_Mandante'] = df['Placar'].apply(lambda p: extrair_gols(p)[0])
        df['Gols_Visitante'] = df['Placar'].apply(lambda p: extrair_gols(p)[1])
        df = self._normalizar_fases_copa_df(df, comp_nome)

        times_unicos = pd.concat([df['Time da Casa'], df['Time Visitante']]).dropna().unique()
        total_times = max(2, len(times_unicos))
        stats_times = {t: {
            'gm_casa': 0, 'gs_casa': 0, 'jc': 0, 'sg_casa': 0,
            'gm_fora': 0, 'gs_fora': 0, 'jf': 0, 'sg_fora': 0,
            'ult_saldos_casa': deque(maxlen=5), 'ult_saldos_fora': deque(maxlen=5),
            'ult_res': deque(maxlen=5)
        } for t in times_unicos}

        # Tabelas dinâmicas por bloco classificatório ('Fase de Liga', 'Grupo A', 'Grupo B', ...)
        tabelas_bloco = {}
        for _, r_init in df.iterrows():
            bl = str(r_init.get('Bloco_Classificacao', '') or '')
            if bl:
                tb = tabelas_bloco.setdefault(bl, {})
                for t_b in (str(r_init['Time da Casa']).strip(), str(r_init['Time Visitante']).strip()):
                    if t_b not in tb:
                        tb[t_b] = {'pontos': 0, 'vitorias': 0, 'sg': 0, 'gp': 0, 'jogos': 0}

        features = self._inicializar_dict_features()

        for idx, row in df.iterrows():
            m = str(row['Time da Casa']).strip()
            v = str(row['Time Visitante']).strip()
            dt = row['Data_Datetime']
            gm, gv = row['Gols_Mandante'], row['Gols_Visitante']
            fase_fmt = str(row.get('Fase_Formatada', ''))
            bloco = str(row.get('Bloco_Classificacao', '') or '')

            # 1. Contexto e Identificação
            rodada_num = extrair_numero_rodada(row.get('Rodada'), fase_fmt, int(idx), total_times)
            features['Rodada'].append(rodada_num)

            m_canon = canonicalizar_nome_time(m)
            v_canon = canonicalizar_nome_time(v)
            reg_m = mapa_regiao.get(m) or mapa_regiao.get(m_canon)
            reg_v = mapa_regiao.get(v) or mapa_regiao.get(v_canon)
            eh_classico = 1 if (reg_m and reg_v and reg_m == reg_v) else 0
            features['É_Clássico'].append(eh_classico)

            # 2. Tabela e Classificação (real para Fase de Liga / Pontos Corridos e Grupos; neutra no Mata-Mata)
            if bloco and bloco in tabelas_bloco:
                tb_atual = tabelas_bloco[bloco]
                ord_tb = sorted(
                    tb_atual.items(),
                    key=lambda kv: (kv[1]['pontos'], kv[1]['vitorias'], kv[1]['sg'], kv[1]['gp']),
                    reverse=True,
                )
                mapa_pos_bl = {tm_k: pos_k for pos_k, (tm_k, _) in enumerate(ord_tb, 1)}
                pos_m = int(mapa_pos_bl.get(m, len(tb_atual)))
                pos_v = int(mapa_pos_bl.get(v, len(tb_atual)))
                diff_pos = abs(pos_m - pos_v)
                equil_pos = 1 if diff_pos <= (4 if bloco == 'Fase de Liga' else 1) else 0
                jogo_6_pts = 1 if diff_pos <= (6 if bloco == 'Fase de Liga' else 2) else 0
                pts_m_tab = int(tb_atual[m]['pontos'])
                pts_v_tab = int(tb_atual[v]['pontos'])
                diff_pts_tab = pts_m_tab - pts_v_tab
            else:
                pos_m = 0
                pos_v = 0
                diff_pos = 0
                equil_pos = 1
                jogo_6_pts = 1
                pts_m_tab = 0
                pts_v_tab = 0
                diff_pts_tab = 0

            features['Posicao_Mandante'].append(pos_m)
            features['Posicao_Visitante'].append(pos_v)
            features['Diferenca_Posicao'].append(diff_pos)
            features['Equilibrio_Posicao'].append(equil_pos)
            features['Jogo_de_6_Pontos'].append(jogo_6_pts)
            features['Pontos_Mandante'].append(pts_m_tab)
            features['Pontos_Visitante'].append(pts_v_tab)
            features['Diferenca_Pontos_Tabela'].append(diff_pts_tab)

            # 3. Desempenho de Gols
            sm, sv = stats_times[m], stats_times[v]
            media_gm_casa = round(sm['gm_casa'] / sm['jc'], 4) if sm['jc'] > 0 else 1.25
            media_gs_casa = round(sm['gs_casa'] / sm['jc'], 4) if sm['jc'] > 0 else 1.00
            media_gm_fora = round(sv['gm_fora'] / sv['jf'], 4) if sv['jf'] > 0 else 1.00
            media_gs_fora = round(sv['gs_fora'] / sv['jf'], 4) if sv['jf'] > 0 else 1.25

            sg_casa_m = int(sm['sg_casa'])
            sg_fora_v = int(sv['sg_fora'])
            saldo_5_m = int(sum(sm['ult_saldos_casa']))
            saldo_5_v = int(sum(sv['ult_saldos_fora']))

            features['Media_GM_Casa'].append(media_gm_casa)
            features['Media_GS_Casa'].append(media_gs_casa)
            features['Media_GM_Fora'].append(media_gm_fora)
            features['Media_GS_Fora'].append(media_gs_fora)
            features['Saldo_Gols_Casa_Mandante'].append(sg_casa_m)
            features['Saldo_Gols_Fora_Visitante'].append(sg_fora_v)
            features['Saldo_Ultimos_5_Casa_Mandante'].append(saldo_5_m)
            features['Saldo_Ultimos_5_Fora_Visitante'].append(saldo_5_v)
            features['Saldo_5_M'].append(saldo_5_m)
            features['Saldo_5_V'].append(saldo_5_v)

            # 4. Força Relativa
            forca_atk_m = round(media_gm_casa / 1.3, 4)
            forca_def_v = round(media_gs_fora / 1.3, 4)
            sinal_dom = round(forca_atk_m * forca_def_v, 4)
            soma_forca = round(forca_atk_m + forca_def_v, 4)
            prod_forca = sinal_dom
            diff_forca = round(abs(forca_atk_m - forca_def_v), 4)

            features['Forca_Atk_M'].append(forca_atk_m)
            features['Forca_Def_V'].append(forca_def_v)
            features['Sinal_Dominio'].append(sinal_dom)
            features['Soma_Forca_Atk_Def'].append(soma_forca)
            features['Produto_Forca_Atk_Def'].append(prod_forca)
            features['Diferenca_Forca_Atk_Def'].append(diff_forca)

            # 5. Momentum e Forma Atual
            seq_5_m = ''.join(sm['ult_res']) or '-'
            seq_5_v = ''.join(sv['ult_res']) or '-'
            mom_m = round(calcular_momentum(sm['ult_res']), 4)
            mom_v = round(calcular_momentum(sv['ult_res']), 4)
            delta_mom = round(mom_m - mom_v, 4)

            features['Sequencia_5_Mandante'].append(seq_5_m)
            features['Sequencia_5_Visitante'].append(seq_5_v)
            features['Seq_5_M'].append(seq_5_m)
            features['Seq_5_V'].append(seq_5_v)
            features['Momentum_M'].append(mom_m)
            features['Momentum_V'].append(mom_v)
            features['Delta_Momentum'].append(delta_mom)

            # 6. Sensores Psicológicos e Calendário
            ctx_m = self.obter_contexto_copa(m, dt)
            ctx_v = self.obter_contexto_copa(v, dt)
            if ctx_m['alerta_texto'] != '-' and ctx_v['alerta_texto'] != '-':
                alerta = f"M:{ctx_m['alerta_texto']} | V:{ctx_v['alerta_texto']}"
            elif ctx_m['alerta_texto'] != '-':
                alerta = f"🏠 {ctx_m['alerta_texto']}"
            elif ctx_v['alerta_texto'] != '-':
                alerta = f"✈️ {ctx_v['alerta_texto']}"
            else:
                alerta = '-'
            risco_copa = max(ctx_m['risco_soberba'], ctx_v['risco_soberba'])

            soberba_m = round(ctx_m['risco_soberba'] * 0.5, 4)
            soberba_v = round(ctx_v['risco_soberba'] * 0.5, 4)
            delta_soberba = round(soberba_m - soberba_v, 4)

            features['Proxima_Copa_Mandante'].append(ctx_m['proxima_copa_id'])
            features['Proxima_Copa_Visitante'].append(ctx_v['proxima_copa_id'])
            features['Desespero_Mandante'].append(0.5)
            features['Desespero_Visitante'].append(0.5)
            features['Delta_Desespero'].append(0.0)
            features['Soberba_Mandante'].append(soberba_m)
            features['Soberba_Visitante'].append(soberba_v)
            features['Delta_Soberba'].append(delta_soberba)
            features['Alerta_Copa'].append(alerta)
            features['Risco_Soberba'].append(risco_copa)

            # 7. Memória H2H (com pesos contextuais retroativos)
            h2h_info = self.obter_h2h_completo(m, v, data_limite=dt)
            vits_m_casa = int(h2h_info['vits_m_mando'])
            derrs_m_casa = int(h2h_info['vits_v_mando'])
            vits_v_fora = int(h2h_info['vits_v_mando'])
            derrs_v_fora = int(h2h_info['vits_m_mando'])
            emp_h2h = int(h2h_info['empates_mando'])
            taxa_vits_m = round(h2h_info['taxa_m_geral'], 4)
            aprov_h2h_m = round(h2h_info['aproveitamento_m'], 4)
            peso_tot_h2h = float(h2h_info['peso_total_geral'])

            features['H2H_Vits_M_Casa'].append(vits_m_casa)
            features['H2H_Derrotas_M_Casa'].append(derrs_m_casa)
            features['H2H_Vits_V_Fora'].append(vits_v_fora)
            features['H2H_Derrotas_V_Fora'].append(derrs_v_fora)
            features['H2H_Empates_H2H'].append(emp_h2h)
            features['H2H_Taxa_Vits_M'].append(taxa_vits_m)
            features['H2H_Aproveitamento_M'].append(aprov_h2h_m)
            features['H2H_Peso_Vits_M_Casa'].append(h2h_info['peso_vits_m_mando'])
            features['H2H_Peso_Derrotas_M_Casa'].append(h2h_info['peso_vits_v_mando'])
            features['H2H_Peso_Empates_H2H'].append(h2h_info['peso_empates_mando'])
            features['H2H_Peso_Total'].append(peso_tot_h2h)
            features['H2H_Peso_Medio'].append(h2h_info['peso_medio_h2h'])

            ult5_casa_m = self.obter_resumo_ultimos_jogos(m, 'casa', dt, 5)
            ult5_fora_v = self.obter_resumo_ultimos_jogos(v, 'fora', dt, 5)

            probs = estimar_probabilidades(
                mom_m=mom_m, mom_v=mom_v,
                atk_m=media_gm_casa, def_v=media_gs_fora,
                h2h_taxa_m=taxa_vits_m,
                classico=eh_classico,
                risco_copa=risco_copa,
                pos_m=pos_m, pos_v=pos_v,
                saldo_5_m=saldo_5_m, saldo_5_v=saldo_5_v,
                des_m=0.5, des_v=0.5,
                soberba_m=soberba_m, soberba_v=soberba_v,
                h2h_aprov_m=aprov_h2h_m,
                eh_serie_b=0,
                h2h_peso_total=peso_tot_h2h,
                rodada=rodada_num,
                risco_copa_m=ctx_m['risco_soberba'],
                risco_copa_v=ctx_v['risco_soberba'],
                eh_copa_jogo=True,
                diff_pts_tabela=diff_pts_tab,
                ult5_casa_m=ult5_casa_m,
                ult5_fora_v=ult5_fora_v,
            )
            features['Prob_Vit_M'].append(probs['pct_m'])
            features['Prob_Emp'].append(probs['pct_e'])
            features['Prob_Vit_V'].append(probs['pct_v'])
            features['Prob_Vit_M_Bruto'].append(probs.get('pct_m_bruto', probs['pct_m']))
            features['Prob_Emp_Bruto'].append(probs.get('pct_e_bruto', probs['pct_e']))
            features['Prob_Vit_V_Bruto'].append(probs.get('pct_v_bruto', probs['pct_v']))
            features['Favorito'].append(probs['favorito'])
            features['Zebra'].append(probs['zebra'])
            features['Indice_Zebra'].append(probs.get('indice_zebra', 0.0))
            features['Zebra_Alta'].append(bool(probs.get('zebra_alta', False)))

            # Atualiza estatísticas pós-jogo apenas se a partida já foi realizada
            if tem_placar_valido(row.get('Placar')):
                res_m = 'V' if gm > gv else ('D' if gv > gm else 'E')
                res_v = 'V' if gv > gm else ('D' if gm > gv else 'E')
                sm['ult_saldos_casa'].append(gm - gv)
                sm['ult_res'].append(res_m)
                sm['jc'] += 1; sm['gm_casa'] += gm; sm['gs_casa'] += gv; sm['sg_casa'] += (gm - gv)

                sv['ult_saldos_fora'].append(gv - gm)
                sv['ult_res'].append(res_v)
                sv['jf'] += 1; sv['gm_fora'] += gv; sv['gs_fora'] += gm; sv['sg_fora'] += (gv - gm)

                if bloco and bloco in tabelas_bloco:
                    tb_atual = tabelas_bloco[bloco]
                    tb_atual[m]['jogos'] += 1
                    tb_atual[v]['jogos'] += 1
                    tb_atual[m]['gp'] += gm
                    tb_atual[v]['gp'] += gv
                    tb_atual[m]['sg'] += (gm - gv)
                    tb_atual[v]['sg'] += (gv - gm)
                    if gm > gv:
                        tb_atual[m]['pontos'] += 3
                        tb_atual[m]['vitorias'] += 1
                    elif gv > gm:
                        tb_atual[v]['pontos'] += 3
                        tb_atual[v]['vitorias'] += 1
                    else:
                        tb_atual[m]['pontos'] += 1
                        tb_atual[v]['pontos'] += 1

                self.registrar_confronto(m, v, row['Placar'], dt, row['Competicao'], row['Fase_Formatada'])

        for k, v in features.items():
            df[k] = v

        return df

    def _carregar_mapa_regiao(self, ano: int) -> dict:
        """Carrega o mapeamento de UF/região dos clubes para o ano informado (com fallback canônico)."""
        path_times = _caminho(f'dados/brasil/times/times{ano}.csv')
        mapa_regiao = dict(UF_CLUBES_CONHECIDOS)
        if os.path.exists(path_times) and os.path.getsize(path_times) > 50:
            try:
                df_times = self._ler_csv_seguro(path_times)
                if 'time' in df_times.columns and 'região' in df_times.columns:
                    for _, r_t in df_times.iterrows():
                        t_raw = str(r_t['time']).strip()
                        reg_val = str(r_t['região']).strip()
                        if t_raw and reg_val:
                            mapa_regiao[t_raw] = reg_val
                            mapa_regiao[canonicalizar_nome_time(t_raw)] = reg_val
            except Exception:
                pass
        return mapa_regiao

    def _localizar_csv_competicao_ano(self, competicao: str, ano: int) -> tuple[str, bool]:
        """Localiza o arquivo CSV exato e indica se é copa para (competicao, ano)."""
        copas_padroes = {
            'Copa do Brasil':        f'dados/brasil/copadobrasil/copadobrasil{ano}.csv',
            'Libertadores':          f'dados/internacional/libertadores/libertadores{ano}.csv',
            'Sudamericana':          f'dados/internacional/sudamericana/sudamericana{ano}.csv',
            'UEFA Champions League': f'dados/internacional/championsleague/champions*{ano}.csv',
            'UEFA Europa League':    f'dados/internacional/europaleague/europaleague*{ano}.csv',
            'Copa do Nordeste':      f'dados/brasil/copadonordeste/copadonordeste{ano}.csv',
            'Copa Verde':            f'dados/brasil/copaverde/copaverde{ano}.csv',
            'Copa do Mundo':         f'dados/internacional/copadomundo/*{ano}.csv',
        }
        if competicao in copas_padroes:
            for p in glob.glob(_caminho(copas_padroes[competicao])):
                if os.path.exists(p) and os.path.getsize(p) > 50:
                    return p, True

        ligas_padroes = {
            'Brasileirão Série A': f'dados/brasil/brasileiraoA/brasileiraoA{ano}.csv',
            'Brasileirão Série B': f'dados/brasil/brasileiraoB/brasileiraoB{ano}.csv',
            'Brasileirão Série C': f'dados/brasil/brasileiraoC/brasileiraoC{ano}.csv',
            'Brasileirão Série D': f'dados/brasil/brasileiraoD/brasileiraoD{ano}.csv',
            'Premier League':      f'dados/inglaterra/premier/premier*{ano}.csv',
            'Championship':        f'dados/inglaterra/championship/*{ano}.csv',
            'La Liga':             f'dados/espanha/laligaA/laliga*{ano}.csv',
            'La Liga 2':           f'dados/espanha/laligaB/*{ano}.csv',
            'Italiano':            f'dados/italia/serieA*{ano}.csv',
            'Campeonato Francês':  f'dados/franca/ligue1/ligue1*{ano}.csv',
        }
        if competicao in ligas_padroes:
            for p in glob.glob(_caminho(ligas_padroes[competicao])):
                if os.path.exists(p) and os.path.getsize(p) > 50:
                    return p, False

        # Verificar estaduais
        pasta_est = _caminho('dados/brasil/estaduais')
        if os.path.exists(pasta_est):
            for sub, nome_est in self.NOME_ESTADUAIS_MAP.items():
                if nome_est == competicao:
                    p_est = os.path.join(pasta_est, sub, f"{sub}{ano}.csv")
                    if not os.path.exists(p_est):
                        cands_est = sorted(glob.glob(os.path.join(pasta_est, sub, f"*{ano}.csv")))
                        if cands_est:
                            p_est = cands_est[0]
                    if os.path.exists(p_est) and os.path.getsize(p_est) > 50:
                        return p_est, False

        return "", False

    def _obter_df_competicao_ano(
        self,
        competicao: str,
        ano: int,
        filepath: str = None,
        eh_copa: bool = None,
    ) -> pd.DataFrame:
        """
        Retorna o DataFrame processado (com todas as 42 features pré-jogo) apenas da competição
        e temporada solicitadas, utilizando cache instantâneo sem precisar processar todos os torneios do ano.
        """
        self.carregar_base_copas_global()

        if ano in self.cache_anos:
            df_ano = self.cache_anos[ano]
            if 'Competicao' in df_ano.columns:
                df_sub = df_ano[df_ano['Competicao'] == competicao]
                if not df_sub.empty:
                    return df_sub

        chave_comp = (competicao, int(ano))
        if chave_comp in self.cache_competicao_ano:
            return self.cache_competicao_ano[chave_comp]
        if filepath and filepath in self.cache_competicao_ano:
            return self.cache_competicao_ano[filepath]

        caminho_csv = filepath if (filepath and os.path.exists(filepath)) else ""
        is_copa = bool(eh_copa) if eh_copa is not None else False
        if not caminho_csv:
            caminho_csv, is_copa_det = self._localizar_csv_competicao_ano(competicao, int(ano))
            if eh_copa is None:
                is_copa = is_copa_det
        elif eh_copa is None:
            is_copa = competicao in (
                'Copa do Brasil', 'Libertadores', 'Sudamericana',
                'UEFA Champions League', 'UEFA Europa League', 'Europa League',
                'Copa do Nordeste', 'Copa Verde', 'Copa do Mundo',
            )

        if not caminho_csv or not os.path.exists(caminho_csv):
            return pd.DataFrame()

        try:
            df = self._ler_csv_seguro(caminho_csv)
            df['Competicao'] = competicao
            df['Eh_Serie_B'] = 1 if competicao in ('Brasileirão Série B', 'Championship', 'La Liga 2') else 0
            df['Ano'] = int(ano)
            mapa_regiao = self._carregar_mapa_regiao(int(ano))
            if is_copa:
                df_proc = self._processar_copa(df, mapa_regiao, int(ano), competicao)
            else:
                df_proc = self._processar_campeonato_liga(df, mapa_regiao, int(ano), competicao)

            self.cache_competicao_ano[chave_comp] = df_proc
            self.cache_competicao_ano[caminho_csv] = df_proc
            return df_proc
        except Exception:
            return pd.DataFrame()

    def obter_jogo_historico_completo(self, jogo_h2h: dict) -> pd.Series:
        """
        Reconstrói a linha completa (pd.Series com todas as 42 features pré-jogo, probabilidades,
        classificação e contexto de copas da época) para qualquer partida histórica clicada no H2H.
        """
        self.carregar_base_copas_global()

        comp = str(jogo_h2h.get('competicao', '') or '').strip()
        dt_alvo = jogo_h2h.get('data')
        ano = jogo_h2h.get('ano')
        if not ano:
            ano = dt_alvo.year if isinstance(dt_alvo, datetime) else 2026
        filepath = jogo_h2h.get('filepath')
        eh_copa = jogo_h2h.get('eh_copa')

        m_alvo = canonicalizar_nome_time(str(jogo_h2h.get('mandante', '')))
        v_alvo = canonicalizar_nome_time(str(jogo_h2h.get('visitante', '')))
        gm_alvo = int(jogo_h2h.get('gols_m', 0))
        gv_alvo = int(jogo_h2h.get('gols_v', 0))
        placar_alvo = str(jogo_h2h.get('placar', f'{gm_alvo}-{gv_alvo}')).strip()

        df_comp = self._obter_df_competicao_ano(comp, int(ano), filepath=filepath, eh_copa=eh_copa)

        # Fallback caso temporada europeia tenha cruzado ano civil sem filepath direto
        if df_comp.empty and not filepath and isinstance(dt_alvo, datetime):
            for ano_alt in (dt_alvo.year - 1, dt_alvo.year, dt_alvo.year + 1):
                if ano_alt != int(ano):
                    df_comp = self._obter_df_competicao_ano(comp, ano_alt, eh_copa=eh_copa)
                    if not df_comp.empty:
                        ano = ano_alt
                        break

        if not df_comp.empty:
            m_col = df_comp['Time da Casa'].astype(str).apply(canonicalizar_nome_time)
            v_col = df_comp['Time Visitante'].astype(str).apply(canonicalizar_nome_time)
            candidatos = df_comp[(m_col == m_alvo) & (v_col == v_alvo)]

            if not candidatos.empty:
                if dt_alvo is not None and 'Data_Datetime' in candidatos.columns:
                    exatos_dt = candidatos[candidatos['Data_Datetime'] == pd.Timestamp(dt_alvo)]
                    if not exatos_dt.empty:
                        return exatos_dt.iloc[0].copy()

                    # Caso haja pequena diferença de dia, pega o placar igual ou data mais próxima
                    exatos_placar = candidatos[
                        (candidatos['Gols_Mandante'] == gm_alvo) & (candidatos['Gols_Visitante'] == gv_alvo)
                    ]
                    if not exatos_placar.empty:
                        return exatos_placar.iloc[0].copy()

                    validos_dt = candidatos.dropna(subset=['Data_Datetime']).copy()
                    if not validos_dt.empty:
                        diffs = (validos_dt['Data_Datetime'] - pd.Timestamp(dt_alvo)).abs()
                        return validos_dt.loc[diffs.idxmin()].copy()

                exatos_placar = candidatos[
                    (candidatos['Gols_Mandante'] == gm_alvo) & (candidatos['Gols_Visitante'] == gv_alvo)
                ]
                if not exatos_placar.empty:
                    return exatos_placar.iloc[0].copy()
                return candidatos.iloc[0].copy()

        # Fallback sintético resiliente caso o CSV original não esteja disponível
        dt_ts = pd.Timestamp(dt_alvo) if dt_alvo is not None else None
        h2h_prev = self.obter_h2h_completo(m_alvo, v_alvo, data_limite=dt_alvo)
        ctx_m = self.obter_contexto_copa(m_alvo, dt_alvo)
        ctx_v = self.obter_contexto_copa(v_alvo, dt_alvo)
        ult_casa = self.obter_ultimos_jogos(m_alvo, 'casa', dt_ts, 5) if dt_ts is not None else []
        ult_fora = self.obter_ultimos_jogos(v_alvo, 'fora', dt_ts, 5) if dt_ts is not None else []

        saldo_5_m = sum(j['gols_pro'] - j['gols_contra'] for j in ult_casa)
        saldo_5_v = sum(j['gols_pro'] - j['gols_contra'] for j in ult_fora)
        media_gm_c = (sum(j['gols_pro'] for j in ult_casa) / len(ult_casa)) if ult_casa else 1.25
        media_gs_c = (sum(j['gols_contra'] for j in ult_casa) / len(ult_casa)) if ult_casa else 1.00
        media_gm_f = (sum(j['gols_pro'] for j in ult_fora) / len(ult_fora)) if ult_fora else 1.00
        media_gs_f = (sum(j['gols_contra'] for j in ult_fora) / len(ult_fora)) if ult_fora else 1.25
        seq_m = ''.join(('V' if j['gols_pro'] > j['gols_contra'] else ('E' if j['gols_pro'] == j['gols_contra'] else 'D')) for j in reversed(ult_casa)) or '-'
        seq_v = ''.join(('V' if j['gols_pro'] > j['gols_contra'] else ('E' if j['gols_pro'] == j['gols_contra'] else 'D')) for j in reversed(ult_fora)) or '-'
        mom_m = round(calcular_momentum(list(seq_m) if seq_m != '-' else []), 4)
        mom_v = round(calcular_momentum(list(seq_v) if seq_v != '-' else []), 4)
        risco_c = max(ctx_m['risco_soberba'], ctx_v['risco_soberba'])
        eh_copa_hist = comp in (
            'Copa do Brasil', 'Libertadores', 'Sudamericana',
            'UEFA Champions League', 'UEFA Europa League', 'Europa League',
            'Copa do Nordeste', 'Copa Verde', 'Copa do Mundo',
        )
        probs = estimar_probabilidades(
            mom_m=mom_m, mom_v=mom_v, atk_m=media_gm_c, def_v=media_gs_f,
            h2h_taxa_m=h2h_prev['taxa_m_geral'], risco_copa=risco_c,
            saldo_5_m=saldo_5_m, saldo_5_v=saldo_5_v,
            h2h_aprov_m=h2h_prev['aproveitamento_m'],
            h2h_peso_total=h2h_prev['peso_total_geral'],
            risco_copa_m=ctx_m['risco_soberba'],
            risco_copa_v=ctx_v['risco_soberba'],
            eh_copa_jogo=eh_copa_hist,
        )
        return pd.Series({
            'Time da Casa': m_alvo,
            'Time Visitante': v_alvo,
            'Placar': placar_alvo,
            'Data': dt_alvo.strftime('%d/%m/%Y') if dt_alvo else str(jogo_h2h.get('data_raw', 'N/D')),
            'Data_Datetime': dt_ts,
            'Competicao': comp or 'Campeonato',
            'Ano': int(ano),
            'Fase_Formatada': str(jogo_h2h.get('fase', 'Fase Única')),
            'Gols_Mandante': gm_alvo,
            'Gols_Visitante': gv_alvo,
            'Eh_Serie_B': 1 if comp == 'Brasileirão Série B' else 0,
            'É_Clássico': 0,
            'Pontos_Mandante': 0,
            'Pontos_Visitante': 0,
            'Diferenca_Pontos_Tabela': 0,
            'Media_GM_Casa': round(media_gm_c, 4),
            'Media_GS_Casa': round(media_gs_c, 4),
            'Media_GM_Fora': round(media_gm_f, 4),
            'Media_GS_Fora': round(media_gs_f, 4),
            'Forca_Atk_M': round(media_gm_c / 1.3, 4),
            'Forca_Def_V': round(media_gs_f / 1.3, 4),
            'Saldo_Ultimos_5_Casa_Mandante': saldo_5_m,
            'Saldo_Ultimos_5_Fora_Visitante': saldo_5_v,
            'Sequencia_5_Mandante': seq_m,
            'Sequencia_5_Visitante': seq_v,
            'Momentum_M': mom_m,
            'Momentum_V': mom_v,
            'Delta_Momentum': round(mom_m - mom_v, 4),
            'Alerta_Copa': ctx_m['alerta_texto'] if ctx_m['alerta_texto'] != '-' else ctx_v['alerta_texto'],
            'Risco_Soberba': risco_c,
            'H2H_Vits_M_Casa': h2h_prev['vits_m_mando'],
            'H2H_Derrotas_M_Casa': h2h_prev['vits_v_mando'],
            'H2H_Vits_V_Fora': h2h_prev['vits_v_mando'],
            'H2H_Derrotas_V_Fora': h2h_prev['vits_m_mando'],
            'H2H_Empates_H2H': h2h_prev['empates_mando'],
            'H2H_Taxa_Vits_M': round(h2h_prev['taxa_m_geral'], 4),
            'H2H_Aproveitamento_M': round(h2h_prev['aproveitamento_m'], 4),
            'H2H_Peso_Vits_M_Casa': h2h_prev['peso_vits_m_mando'],
            'H2H_Peso_Derrotas_M_Casa': h2h_prev['peso_vits_v_mando'],
            'H2H_Peso_Empates_H2H': h2h_prev['peso_empates_mando'],
            'H2H_Peso_Total': h2h_prev['peso_total_geral'],
            'H2H_Peso_Medio': h2h_prev['peso_medio_h2h'],
            'Prob_Vit_M': probs['pct_m'],
            'Prob_Emp': probs['pct_e'],
            'Prob_Vit_V': probs['pct_v'],
            'Prob_Vit_M_Bruto': probs.get('pct_m_bruto', probs['pct_m']),
            'Prob_Emp_Bruto': probs.get('pct_e_bruto', probs['pct_e']),
            'Prob_Vit_V_Bruto': probs.get('pct_v_bruto', probs['pct_v']),
            'Favorito': probs['favorito'],
            'Zebra': probs['zebra'],
            'Indice_Zebra': probs.get('indice_zebra', 0.0),
            'Zebra_Alta': bool(probs.get('zebra_alta', False)),
        })

    def obter_ultimos_jogos(self, time: str, local: str = 'geral', data_limite: pd.Timestamp = None, limite: int = 5) -> list:
        """
        Obtém os últimos jogos realizados de um time antes de data_limite em todas as competições e temporadas.
        - local='geral' (ou 'todos'): todos os jogos do time (em casa e fora, qualquer campeonato).
        - local='casa': apenas jogos como mandante.
        - local='fora': apenas jogos como visitante.
        """
        if not self.h2h_carregado:
            self.carregar_h2h_global()

        local_norm = str(local or 'geral').strip().lower()
        modo_geral = local_norm in ('geral', 'todos', 'all', '')
        busca_casa = (local_norm == 'casa')

        t_canon = canonicalizar_nome_time(str(time))
        dt_lim = pd.Timestamp(data_limite).to_pydatetime() if data_limite is not None and not pd.isna(data_limite) else None

        # Busca ultrarrápida no índice histórico global (funciona para qualquer ano/época, mesmo sem cache_anos carregado)
        lista_global = self.jogos_por_time.get(t_canon)
        if lista_global:
            resultado = []
            for j in lista_global:
                dt_j = j.get('data')
                if dt_j is None:
                    continue
                if dt_lim is not None and dt_j >= dt_lim:
                    continue

                eh_mandante = (j.get('mandante') == t_canon)
                eh_visitante = (j.get('visitante') == t_canon)
                if not eh_mandante and not eh_visitante:
                    continue

                if not modo_geral:
                    if busca_casa and not eh_mandante:
                        continue
                    if not busca_casa and not eh_visitante:
                        continue

                gm = int(j.get('gols_m', 0))
                gv = int(j.get('gols_v', 0))
                gp = gm if eh_mandante else gv
                gc = gv if eh_mandante else gm
                res = 'V' if gp > gc else ('E' if gp == gc else 'D')

                resultado.append({
                    'data': pd.Timestamp(dt_j),
                    'competicao': j.get('competicao', ''),
                    'fase': j.get('fase', ''),
                    'local': 'Casa' if eh_mandante else 'Fora',
                    'adversario': j.get('visitante', '') if eh_mandante else j.get('mandante', ''),
                    'placar': j.get('placar', ''),
                    'gols_pro': gp,
                    'gols_contra': gc,
                    'gols_m': gm,
                    'gols_v': gv,
                    'resultado': res,
                    'mandante': j.get('mandante', ''),
                    'visitante': j.get('visitante', ''),
                    'ano': j.get('ano'),
                    'filepath': j.get('filepath'),
                    'eh_copa': j.get('eh_copa'),
                })
                if len(resultado) >= limite:
                    break
            return resultado

        jogos = []
        # Fallback nos caches já carregados
        for ano, df in self.cache_anos.items():
            if 'Data_Datetime' not in df.columns:
                continue

            if data_limite is not None and not pd.isna(data_limite):
                mask_data = df['Data_Datetime'] < data_limite
            else:
                mask_data = df['Data_Datetime'].notna()

            if modo_geral:
                mask_time = (df['Time da Casa'] == time) | (df['Time Visitante'] == time)
            elif busca_casa:
                mask_time = df['Time da Casa'] == time
            else:
                mask_time = df['Time Visitante'] == time

            df_filtro = df[mask_data & mask_time].copy()
            df_filtro = df_filtro[df_filtro['Placar'].apply(tem_placar_valido)]

            for _, r in df_filtro.iterrows():
                eh_m = (r['Time da Casa'] == time)
                gm_r = int(r.get('Gols_Mandante', 0))
                gv_r = int(r.get('Gols_Visitante', 0))
                gp = gm_r if eh_m else gv_r
                gc = gv_r if eh_m else gm_r
                res = 'V' if gp > gc else ('E' if gp == gc else 'D')
                jogos.append({
                    'data': r['Data_Datetime'],
                    'competicao': r.get('Competicao', ''),
                    'fase': r.get('Fase_Formatada', ''),
                    'local': 'Casa' if eh_m else 'Fora',
                    'adversario': r['Time Visitante'] if eh_m else r['Time da Casa'],
                    'placar': r.get('Placar', ''),
                    'gols_pro': gp,
                    'gols_contra': gc,
                    'gols_m': gm_r,
                    'gols_v': gv_r,
                    'resultado': res,
                    'mandante': r['Time da Casa'],
                    'visitante': r['Time Visitante'],
                    'ano': int(r.get('Ano', ano)),
                    'filepath': None,
                    'eh_copa': None,
                })

        jogos.sort(key=lambda x: x['data'], reverse=True)
        return jogos[:limite]

    @staticmethod
    def chave_jogo_ia_epoca(item_jogo: dict) -> tuple:
        """Gera chave única determinística para cachear a previsão da IA na época de uma partida."""
        dt_val = item_jogo.get('data')
        if dt_val is not None and not pd.isna(dt_val):
            dt_str = pd.Timestamp(dt_val).strftime('%Y-%m-%d')
        else:
            dt_str = str(item_jogo.get('data_raw', '') or '')
        m_c = canonicalizar_nome_time(str(item_jogo.get('mandante', '')))
        v_c = canonicalizar_nome_time(str(item_jogo.get('visitante', '')))
        comp = str(item_jogo.get('competicao', '') or '').strip()
        placar = str(item_jogo.get('placar', '') or '').strip()
        return (dt_str, m_c, v_c, comp, placar)

    def obter_previsao_ia_epoca_jogo(self, item_jogo: dict, apenas_cache: bool = False) -> dict | None:
        """
        Reconstrói exatamente a previsão oficial da IA na época da partida (mesmo pipeline de 42 features
        + contexto de copas + calibração H2H do Raio-X da Época, sem vazamento de dados futuros) e compara
        quem a IA apontava que ganharia na época com o resultado real da partida.
        """
        if not item_jogo:
            return None

        chave = self.chave_jogo_ia_epoca(item_jogo)
        cached = self._cache_ia_epoca.get(chave)
        if cached is not None or apenas_cache:
            return cached

        dt_val = item_jogo.get('data')
        dt_py = pd.Timestamp(dt_val).to_pydatetime() if (dt_val is not None and not pd.isna(dt_val)) else None
        gm_raw = item_jogo.get('gols_m')
        gv_raw = item_jogo.get('gols_v')
        if gm_raw is None or gv_raw is None:
            gm_raw, gv_raw = extrair_gols(item_jogo.get('placar', ''))
        gm_int = int(gm_raw)
        gv_int = int(gv_raw)

        jogo_lookup = {
            'data': dt_py,
            'competicao': item_jogo.get('competicao', ''),
            'placar': item_jogo.get('placar', ''),
            'mandante': item_jogo.get('mandante', ''),
            'visitante': item_jogo.get('visitante', ''),
            'fase': item_jogo.get('fase', ''),
            'gols_m': gm_int,
            'gols_v': gv_int,
            'ano': item_jogo.get('ano'),
            'filepath': item_jogo.get('filepath'),
            'eh_copa': item_jogo.get('eh_copa'),
        }

        with self._lock_ia_epoca:
            cached = self._cache_ia_epoca.get(chave)
            if cached is not None:
                return cached

            serie_epoca = self.obter_jogo_historico_completo(jogo_lookup)
            m_raw = str(serie_epoca.get('Time da Casa', jogo_lookup['mandante'])).strip()
            v_raw = str(serie_epoca.get('Time Visitante', jogo_lookup['visitante'])).strip()
            data_jogo = serie_epoca.get('Data_Datetime')

            ctx_m = self.obter_contexto_copa(m_raw, data_jogo)
            ctx_v = self.obter_contexto_copa(v_raw, data_jogo)
            h2h = self.obter_h2h_completo(m_raw, v_raw, data_limite=data_jogo)
            ult5_casa_m = self.obter_resumo_ultimos_jogos(m_raw, 'casa', data_jogo, 5)
            ult5_fora_v = self.obter_resumo_ultimos_jogos(v_raw, 'fora', data_jogo, 5)
            prob_glob = self.prever_probabilidades_globais(serie_epoca, ctx_m=ctx_m, ctx_v=ctx_v)

        cal = calibrar_ia_confronto_h2h(
            serie_epoca,
            h2h,
            ctx_m=ctx_m,
            ctx_v=ctx_v,
            prob_global=prob_glob,
            ult5_casa_m=ult5_casa_m,
            ult5_fora_v=ult5_fora_v,
        )

        if cal.get('tem_historico') or cal.get('pct_m') is not None:
            pm = float(cal['pct_m'])
            pe = float(cal['pct_e'])
            pv = float(cal['pct_v'])
            favorito = str(cal.get('favorito', 'Equilibrado'))
            zebra = str(cal.get('zebra', 'Normal'))
        else:
            pm = float(serie_epoca.get('Prob_Vit_M', 0.44) or 0.44)
            pe = float(serie_epoca.get('Prob_Emp', 0.28) or 0.28)
            pv = float(serie_epoca.get('Prob_Vit_V', 0.28) or 0.28)
            favorito = str(serie_epoca.get('Favorito', 'Equilibrado') or 'Equilibrado')
            zebra = str(serie_epoca.get('Zebra', 'Normal') or 'Normal')

        soma_p = pm + pe + pv
        if soma_p > 0:
            pm, pe, pv = pm / soma_p, pe / soma_p, pv / soma_p

        m_exib = canonicalizar_nome_time(m_raw) or m_raw
        v_exib = canonicalizar_nome_time(v_raw) or v_raw
        soberba = float(serie_epoca.get('Risco_Soberba', 0) or 0)
        zebra_alta = bool(cal.get('zebra_alta', serie_epoca.get('Zebra_Alta', False)))

        rec_ia = recomendar_palpite_loteca_ia(
            pm, pe, pv,
            m_nome=m_exib, v_nome=v_exib,
            risco_soberba=soberba,
            zebra_alta=zebra_alta,
            lado_zebra=cal.get('lado_zebra'),
            ult5_casa_m=ult5_casa_m,
            ult5_fora_v=ult5_fora_v,
        )

        if pm >= pe and pm >= pv:
            col_prev = '1'
            quem_ganharia = m_exib
            prob_ganharia = pm
        elif pv >= pm and pv >= pe:
            col_prev = '2'
            quem_ganharia = v_exib
            prob_ganharia = pv
        else:
            col_prev = 'X'
            quem_ganharia = 'Empate'
            prob_ganharia = pe

        if gm_int > gv_int:
            col_real = '1'
            vencedor_real = m_exib
        elif gv_int > gm_int:
            col_real = '2'
            vencedor_real = v_exib
        else:
            col_real = 'X'
            vencedor_real = 'Empate'

        mapa_desc_seco = {
            '1': 'Coluna 1 (Casa)',
            'X': 'Coluna X (Empate)',
            '2': 'Coluna 2 (Fora)',
        }
        quer_duplo = bool(rec_ia['quer_duplo'])
        if quer_duplo:
            tipo_loteca = 'DUPLO'
            codigo_loteca = str(rec_ia['codigo_duplo'])
            prob_loteca = float(rec_ia['cobertura_duplo'])
            descricao_loteca = str(rec_ia['onde_duplo'])
        else:
            tipo_loteca = 'SECO'
            codigo_loteca = str(rec_ia['codigo_seco'])
            prob_loteca = float(rec_ia['prob_lider'])
            descricao_loteca = mapa_desc_seco.get(codigo_loteca, f'Coluna {codigo_loteca}')

        acertou_loteca = (col_real in set(codigo_loteca))

        info_ia = {
            'pm': round(pm, 4),
            'pe': round(pe, 4),
            'pv': round(pv, 4),
            'mandante': m_exib,
            'visitante': v_exib,
            'col_prev': col_prev,
            'quem_ganharia': quem_ganharia,
            'prob_ganharia': round(prob_ganharia, 4),
            'col_real': col_real,
            'vencedor_real': vencedor_real,
            'placar': str(item_jogo.get('placar', f'{gm_int}-{gv_int}')).strip(),
            'gols_m': gm_int,
            'gols_v': gv_int,
            'tipo_loteca': tipo_loteca,
            'codigo_loteca': codigo_loteca,
            'prob_loteca': round(prob_loteca, 4),
            'descricao_loteca': descricao_loteca,
            'acertou_loteca': acertou_loteca,
            'status_loteca_txt': f"({codigo_loteca}) Acertou" if acertou_loteca else f"({codigo_loteca}) Errou",
            'acertou_seco': (col_prev == col_real),
            'acertou_duplo': (col_real in set(rec_ia['codigo_duplo'])),
            'codigo_seco_loteca': rec_ia['codigo_seco'],
            'codigo_duplo': rec_ia['codigo_duplo'],
            'onde_duplo': rec_ia['onde_duplo'],
            'nomes_duplo': rec_ia['nomes_duplo'],
            'cobertura_duplo': float(rec_ia['cobertura_duplo']),
            'quer_duplo': quer_duplo,
            'zebra_alta': zebra_alta,
            'zebra': zebra,
            'favorito': favorito,
        }

        with self._lock_ia_epoca:
            self._cache_ia_epoca[chave] = info_ia
        return info_ia

    def obter_resumo_ultimos_jogos(self, time: str, local: str = 'geral', data_limite=None, limite: int = 5) -> dict:
        """Retorna estatísticas consolidadas e sequência dos últimos N jogos de um time (geral ou por mando)."""
        jogos = self.obter_ultimos_jogos(time, local=local, data_limite=data_limite, limite=limite)
        if not jogos:
            return {
                'jogos': [],
                'sequencia': '-',
                'v': 0, 'e': 0, 'd': 0,
                'gp': 0, 'gc': 0, 'sg': 0,
                'aproveitamento': 0.0,
            }

        v = sum(1 for j in jogos if j['gols_pro'] > j['gols_contra'])
        e = sum(1 for j in jogos if j['gols_pro'] == j['gols_contra'])
        d = sum(1 for j in jogos if j['gols_pro'] < j['gols_contra'])
        gp = sum(int(j['gols_pro']) for j in jogos)
        gc = sum(int(j['gols_contra']) for j in jogos)
        aprov = ((v * 3) + e) / (len(jogos) * 3)
        # Sequência cronológica do mais antigo para o mais recente (ex: V E V D V)
        seq = ''.join(j.get('resultado', '-') for j in reversed(jogos))

        return {
            'jogos': jogos,
            'sequencia': seq,
            'v': v, 'e': e, 'd': d,
            'gp': gp, 'gc': gc, 'sg': gp - gc,
            'aproveitamento': aprov,
        }

    @staticmethod
    def calcular_tabela_classificacao_df(df_jogos: pd.DataFrame, incluir_times_sem_placar: bool = True) -> pd.DataFrame:
        """
        Gera DataFrame de classificação (Pos, Time, P, J, V, E, D, GP, GC, SG, Aprov)
        a partir de qualquer recorte de partidas (Liga, Fase de Liga em pontos corridos ou Grupo A..H).
        """
        if df_jogos is None or df_jogos.empty:
            return pd.DataFrame()

        stats = {}
        if incluir_times_sem_placar:
            for _, r0 in df_jogos.iterrows():
                for t0 in (str(r0.get('Time da Casa', '')).strip(), str(r0.get('Time Visitante', '')).strip()):
                    if t0 and t0 not in stats:
                        stats[t0] = {'P': 0, 'J': 0, 'V': 0, 'E': 0, 'D': 0, 'GP': 0, 'GC': 0, 'SG': 0}

        df_validos = df_jogos[df_jogos['Placar'].apply(tem_placar_valido)]
        for _, r in df_validos.iterrows():
            m = str(r.get('Time da Casa', '')).strip()
            v = str(r.get('Time Visitante', '')).strip()
            if not m or not v:
                continue
            gm = int(r.get('Gols_Mandante', 0))
            gv = int(r.get('Gols_Visitante', 0))

            for t in (m, v):
                if t not in stats:
                    stats[t] = {'P': 0, 'J': 0, 'V': 0, 'E': 0, 'D': 0, 'GP': 0, 'GC': 0, 'SG': 0}

            stats[m]['J'] += 1
            stats[v]['J'] += 1
            stats[m]['GP'] += gm
            stats[v]['GP'] += gv
            stats[m]['GC'] += gv
            stats[v]['GC'] += gm
            stats[m]['SG'] += (gm - gv)
            stats[v]['SG'] += (gv - gm)

            if gm > gv:
                stats[m]['P'] += 3
                stats[m]['V'] += 1
                stats[v]['D'] += 1
            elif gm < gv:
                stats[v]['P'] += 3
                stats[v]['V'] += 1
                stats[m]['D'] += 1
            else:
                stats[m]['P'] += 1
                stats[v]['P'] += 1
                stats[m]['E'] += 1
                stats[v]['E'] += 1

        if not stats:
            return pd.DataFrame()

        df_tab = pd.DataFrame.from_dict(stats, orient='index')
        df_tab['Aprov'] = df_tab.apply(
            lambda row: f"{(row['P'] / (row['J'] * 3.0)) * 100:.0f}%" if row['J'] > 0 else "0%",
            axis=1
        )
        df_tab['_nome_ord'] = df_tab.index.astype(str)
        df_tab = df_tab.sort_values(
            by=['P', 'V', 'SG', 'GP', '_nome_ord'],
            ascending=[False, False, False, False, True],
        ).drop(columns=['_nome_ord'])
        df_tab.insert(0, 'Time', df_tab.index)
        df_tab.insert(0, 'Pos', range(1, len(df_tab) + 1))
        return df_tab.reset_index(drop=True)

    @staticmethod
    def montar_chaves_eliminatorias(df_fase: pd.DataFrame, nome_fase: str = "") -> list[dict]:
        """
        Agrupa os confrontos de uma fase eliminatória (Mata-Mata) em Chaves (Chave 1, Chave 2, ...),
        pareando automaticamente Jogo de Ida e Jogo de Volta (ou Jogo Único), calculando placar agregado,
        pênaltis / gols fora e identificando o clube classificado (ou Campeão na Final).
        """
        if df_fase is None or df_fase.empty:
            return []

        df_ord = df_fase.copy()
        df_ord['_orig_idx'] = df_ord.index
        if 'Data_Datetime' in df_ord.columns:
            df_ord = df_ord.sort_values(by=['Data_Datetime', '_orig_idx'], na_position='last')

        chaves_map = {}
        ordem_chaves = []
        for _, row in df_ord.iterrows():
            m = str(row.get('Time da Casa', '')).strip()
            v = str(row.get('Time Visitante', '')).strip()
            if not m or not v:
                continue
            cm = canonicalizar_nome_time(m) or m
            cv = canonicalizar_nome_time(v) or v
            par = frozenset([cm, cv])
            if par not in chaves_map:
                chaves_map[par] = {
                    'time_a': m,
                    'time_b': v,
                    'canon_a': cm,
                    'canon_b': cv,
                    'jogos': [],
                }
                ordem_chaves.append(par)

            placar = str(row.get('Placar', 'vs') or 'vs').strip()
            jogado = tem_placar_valido(placar)
            gm = int(row.get('Gols_Mandante', 0)) if jogado else 0
            gv = int(row.get('Gols_Visitante', 0)) if jogado else 0
            chaves_map[par]['jogos'].append({
                'orig_idx': int(row['_orig_idx']),
                'data': str(row.get('Data', '-') or '-'),
                'mandante': m,
                'visitante': v,
                'canon_m': cm,
                'canon_v': cv,
                'placar': placar,
                'jogado': jogado,
                'gm': gm,
                'gv': gv,
                'penaltis': extrair_penaltis(placar),
                'favorito': str(row.get('Favorito', '-') or '-'),
            })

        eh_final = 'final' in str(nome_fase or '').lower() and not any(
            x in str(nome_fase or '').lower() for x in ('semi', 'oitav', 'quart', '16-avos')
        )

        resultado = []
        for idx_c, par in enumerate(ordem_chaves, 1):
            ch = chaves_map[par]
            jogos = ch['jogos']
            ta, tb = ch['time_a'], ch['time_b']
            ca = ch['canon_a']

            gols_a = 0
            gols_b = 0
            fora_a = 0
            fora_b = 0
            algum_jogado = False
            todos_jogados = True
            pen_a = None
            pen_b = None

            for j in jogos:
                if not j['jogado']:
                    todos_jogados = False
                    continue
                algum_jogado = True
                if j['canon_m'] == ca:
                    gols_a += j['gm']
                    gols_b += j['gv']
                    fora_b += j['gv']
                    if j['penaltis'] is not None:
                        pen_a, pen_b = j['penaltis']
                else:
                    gols_b += j['gm']
                    gols_a += j['gv']
                    fora_a += j['gv']
                    if j['penaltis'] is not None:
                        pen_b, pen_a = j['penaltis']

            classificado = None
            criterio = ""
            if algum_jogado and todos_jogados:
                if pen_a is not None and pen_b is not None and pen_a != pen_b:
                    classificado = ta if pen_a > pen_b else tb
                    criterio = f"Pênaltis ({pen_a}-{pen_b})"
                elif gols_a != gols_b:
                    classificado = ta if gols_a > gols_b else tb
                    criterio = "Agregado" if len(jogos) > 1 else "Jogo Único"
                elif len(jogos) >= 2 and fora_a != fora_b:
                    classificado = ta if fora_a > fora_b else tb
                    criterio = f"Gols Fora ({fora_a}-{fora_b})"

            agregado_str = f"{gols_a} x {gols_b}" if algum_jogado else "vs"
            if pen_a is not None and pen_b is not None:
                agregado_str += f" (Pên. {pen_a}-{pen_b})"

            resultado.append({
                'numero': idx_c,
                'titulo_chave': "GRANDE FINAL" if (eh_final and len(ordem_chaves) == 1) else f"Chave {idx_c}",
                'fase': nome_fase,
                'eh_final': eh_final,
                'time_a': ta,
                'time_b': tb,
                'gols_a': gols_a,
                'gols_b': gols_b,
                'agregado_str': agregado_str,
                'classificado': classificado,
                'criterio': criterio,
                'concluida': bool(algum_jogado and todos_jogados),
                'jogos': jogos,
            })

        return resultado

    def obter_tabela_campeonato(self, competicao: str, ano: int, data_limite: pd.Timestamp = None, jogo_ref=None) -> pd.DataFrame:
        """
        Gera a tabela de classificação da competição até a data limite:
        - Ligas de pontos corridos: tabela geral do campeonato.
        - Copas c/ Fase de Liga (Champions/Europa League 2024+): tabela geral de 36 clubes da Fase de Liga.
        - Copas c/ Fase de Grupos (Libertadores, Sudamericana, Champions até 2023): tabela do Grupo da partida (ou todos os grupos).
        - Copas 100% eliminatórias (ex: Copa do Brasil): retorna vazio (sem tabela de pontos corridos).
        """
        df = self._obter_df_competicao_ano(competicao, int(ano))
        if df.empty or 'Data_Datetime' not in df.columns:
            return pd.DataFrame()

        df_comp = df.copy()
        if data_limite is not None and not pd.isna(data_limite):
            df_ate = df_comp[df_comp['Data_Datetime'] <= data_limite].copy()
            if not df_ate.empty:
                df_comp = df_ate

        if 'Bloco_Classificacao' in df_comp.columns:
            blocos_disp = [b for b in df_comp['Bloco_Classificacao'].dropna().unique() if str(b).strip()]
            if not blocos_disp:
                return pd.DataFrame()

            bloco_alvo = None
            if jogo_ref is not None:
                bl_j = str(jogo_ref.get('Bloco_Classificacao', '') or '').strip()
                if bl_j and bl_j in blocos_disp:
                    bloco_alvo = bl_j
                else:
                    ff_j = str(jogo_ref.get('Fase_Formatada', '') or '').strip()
                    if ff_j.startswith('Grupo ') and ff_j in blocos_disp:
                        bloco_alvo = ff_j
                    elif ff_j.startswith('Fase de Liga') and 'Fase de Liga' in blocos_disp:
                        bloco_alvo = 'Fase de Liga'
                    elif 'Fase de Liga' in blocos_disp:
                        bloco_alvo = 'Fase de Liga'
                    else:
                        # Partida de mata-mata após fase de grupos: encontra o grupo de um dos clubes
                        m_j = str(jogo_ref.get('Time da Casa', '')).strip()
                        v_j = str(jogo_ref.get('Time Visitante', '')).strip()
                        for bl_cand in sorted(blocos_disp):
                            sub_b = df_comp[df_comp['Bloco_Classificacao'] == bl_cand]
                            tms_b = set(sub_b['Time da Casa']).union(set(sub_b['Time Visitante']))
                            if m_j in tms_b or v_j in tms_b:
                                bloco_alvo = bl_cand
                                break

            if bloco_alvo is None:
                bloco_alvo = 'Fase de Liga' if 'Fase de Liga' in blocos_disp else sorted(blocos_disp)[0]

            df_recorte = df_comp[df_comp['Bloco_Classificacao'] == bloco_alvo].copy()
            df_tab = self.calcular_tabela_classificacao_df(df_recorte, incluir_times_sem_placar=True)
            if not df_tab.empty:
                df_tab.attrs['titulo_bloco'] = bloco_alvo
            return df_tab

        return self.calcular_tabela_classificacao_df(df_comp, incluir_times_sem_placar=False)
