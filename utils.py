"""
LOTECA ANALYTICS PRO — Funções Utilitárias e Tratamento de Dados Históricos
Cálculos estatísticos, formatação de fases, parsing de datas e estimativas preditivas.
"""

import re
import unicodedata
from datetime import datetime
import numpy as np # type: ignore
import pandas as pd # type: ignore


def normalizar_texto(texto: str) -> str:
    """
    Remove acentos, converte para minúsculas e remove espaços extras
    para permitir buscas flexíveis (ex: 'sao paulo' encontra 'São Paulo').
    """
    if not texto or not isinstance(texto, str):
        return ""
    # Decompõe caracteres acentuados e remove marcas não espaçadas
    nfkd = unicodedata.normalize('NFKD', texto)
    sem_acento = "".join([c for c in nfkd if not unicodedata.combining(c)])
    return sem_acento.strip().lower()


_RE_PLACAR = re.compile(r'(\d+)\s*[-–xX]\s*(\d+)')

# Probabilidades neutras de referência entre duas equipes de mesma força (considerando mando +60 Elo e ~30.6% empate)
PROB_BASE_CASA = 0.406
PROB_BASE_FORA = 0.288


def tem_placar_valido(placar) -> bool:
    """Verifica se a string de placar contém um resultado numérico válido já realizado."""
    if placar is None:
        return False
    return bool(_RE_PLACAR.search(str(placar)))


def extrair_gols_validos(placar):
    """Retorna (gm, gv) em uma única busca regex se o placar for válido, ou None se ainda não realizado."""
    if not placar:
        return None
    m = _RE_PLACAR.search(str(placar))
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def extrair_gols(placar) -> tuple[int, int]:
    """
    Extrai com segurança os gols do tempo normal via regex.
    Suporta formatos como '2-1', '2x1', '2 - 1', '1-1 (pen 4-3)', etc.
    """
    res = extrair_gols_validos(placar)
    return res if res is not None else (0, 0)


ALIASES_CLUBES = {
    # Nacionais - Série A e Tradicionais
    'vasco da gama': 'Vasco', 'vasco': 'Vasco', 'cr vasco da gama': 'Vasco',
    'atletico mineiro': 'Atlético-MG', 'atletico-mg': 'Atlético-MG', 'atletico mg': 'Atlético-MG', 'cam': 'Atlético-MG',
    'athletico paranaense': 'Athletico-PR', 'atletico paranaense': 'Athletico-PR',
    'athletico-pr': 'Athletico-PR', 'atletico-pr': 'Athletico-PR', 'cap': 'Athletico-PR',
    'atletico goianiense': 'Atlético-GO', 'atletico-go': 'Atlético-GO', 'atletico go': 'Atlético-GO', 'acg': 'Atlético-GO',
    'america mineiro': 'América-MG', 'america-mg': 'América-MG', 'america mg': 'América-MG',
    'red bull bragantino': 'Bragantino', 'rb bragantino': 'Bragantino', 'bragantino': 'Bragantino',
    'sport recife': 'Sport', 'sport': 'Sport', 'sport club do recife': 'Sport',
    'botafogo rj': 'Botafogo', 'botafogo-rj': 'Botafogo', 'botafogo': 'Botafogo', 'botafogo fr': 'Botafogo',
    'gremio': 'Grêmio', 'gremio fbpa': 'Grêmio', 'grêmio': 'Grêmio', 'grêmio fbpa': 'Grêmio',
    'sao paulo': 'São Paulo', 'sao paulo fc': 'São Paulo', 'são paulo': 'São Paulo', 'são paulo fc': 'São Paulo',
    'santos': 'Santos', 'santos fc': 'Santos',
    'palmeiras': 'Palmeiras', 'se palmeiras': 'Palmeiras', 'sociedade esportiva palmeiras': 'Palmeiras',
    'corinthians': 'Corinthians', 'sport club corinthians paulista': 'Corinthians', 'sc corinthians': 'Corinthians', 'corinthians paulista': 'Corinthians',
    'flamengo': 'Flamengo', 'cr flamengo': 'Flamengo', 'clube de regatas do flamengo': 'Flamengo',
    'fluminense': 'Fluminense', 'fluminense fc': 'Fluminense',
    'cruzeiro': 'Cruzeiro', 'cruzeiro ec': 'Cruzeiro',
    'internacional': 'Internacional', 'sc internacional': 'Internacional', 'inter': 'Internacional',
    'inter de limeira': 'Inter de Limeira', 'internacional de limeira': 'Inter de Limeira', 'inter limeira': 'Inter de Limeira', 'aa internacional de limeira': 'Inter de Limeira',
    'ceara': 'Ceará', 'ceara sc': 'Ceará', 'ceará': 'Ceará', 'ceará sc': 'Ceará',
    'fortaleza': 'Fortaleza', 'fortaleza ec': 'Fortaleza',
    'bahia': 'Bahia', 'ec bahia': 'Bahia', 'esporte clube bahia': 'Bahia',
    'vitoria': 'Vitória', 'ec vitoria': 'Vitória', 'vitória': 'Vitória', 'ec vitória': 'Vitória',
    'goias': 'Goiás', 'goias ec': 'Goiás', 'goiás': 'Goiás', 'goiás ec': 'Goiás',
    'cuiaba': 'Cuiabá', 'cuiaba ec': 'Cuiabá', 'cuiabá': 'Cuiabá', 'cuiabá ec': 'Cuiabá',
    'juventude': 'Juventude', 'ec juventude': 'Juventude',
    'coritiba': 'Coritiba', 'coritiba fc': 'Coritiba', 'coritiba fbc': 'Coritiba',
    'avai': 'Avaí', 'avai fc': 'Avaí', 'avaí': 'Avaí', 'avaí fc': 'Avaí',
    'chapecoense': 'Chapecoense', 'chapecoense-sc': 'Chapecoense', 'acf chapecoense': 'Chapecoense',
    'ponte preta': 'Ponte Preta', 'aa ponte preta': 'Ponte Preta',
    'guarani': 'Guarani', 'guarani fc': 'Guarani',
    'figueirense': 'Figueirense', 'figueirense fc': 'Figueirense',
    'criciuma': 'Criciúma', 'criciuma ec': 'Criciúma', 'criciúma': 'Criciúma', 'criciúma ec': 'Criciúma',
    'vila nova': 'Vila Nova', 'vila nova fc': 'Vila Nova',
    'nautico': 'Náutico', 'nautico capibaribe': 'Náutico', 'clube nautico capibaribe': 'Náutico', 'náutico': 'Náutico',
    'santa cruz': 'Santa Cruz', 'santa cruz fc': 'Santa Cruz',
    'sampaio correa': 'Sampaio Corrêa', 'sampaio corrêa': 'Sampaio Corrêa', 'sampaio correa fc': 'Sampaio Corrêa',
    'paysandu': 'Paysandu', 'paysandu sc': 'Paysandu',
    'remo': 'Remo', 'clube do remo': 'Remo',
    'crb': 'CRB', 'crb-al': 'CRB', 'crb al': 'CRB',
    'csa': 'CSA', 'csa-al': 'CSA', 'csa al': 'CSA',
    'america-rn': 'América-RN', 'america rn': 'América-RN', 'américa-rn': 'América-RN',
    'abc': 'ABC', 'abc-rn': 'ABC', 'abc fc': 'ABC',
    'londrina': 'Londrina', 'londrina ec': 'Londrina',
    'operario-pr': 'Operário-PR', 'operario ferroviario': 'Operário-PR', 'operário-pr': 'Operário-PR', 'operário ferroviário': 'Operário-PR',
    'mirassol': 'Mirassol', 'mirassol fc': 'Mirassol',
    'novorizontino': 'Novorizontino', 'gremio novorizontino': 'Novorizontino', 'grêmio novorizontino': 'Novorizontino',
    'ituano': 'Ituano', 'ituano fc': 'Ituano',
    'brusque': 'Brusque', 'brusque fc': 'Brusque',
    'amazonas': 'Amazonas', 'amazonas fc': 'Amazonas',
    'botafogo-sp': 'Botafogo-SP', 'botafogo sp': 'Botafogo-SP', 'botafogo fc sp': 'Botafogo-SP',
    'botafogo-pb': 'Botafogo-PB', 'botafogo pb': 'Botafogo-PB',
    'ferroviaria': 'Ferroviária', 'ferroviária': 'Ferroviária', 'ferroviaria-sp': 'Ferroviária',
    'volta redonda': 'Volta Redonda', 'volta redonda fc': 'Volta Redonda',
    'sao bernardo': 'São Bernardo', 'são bernardo': 'São Bernardo', 'sao bernardo fc': 'São Bernardo',
    'athletic club': 'Athletic Club-MG', 'athletic': 'Athletic Club-MG', 'athletic-mg': 'Athletic Club-MG',
    'tombense': 'Tombense', 'tombense fc': 'Tombense',
    'confianca': 'Confiança', 'confiança': 'Confiança', 'ad confianca': 'Confiança',
    'ypiranga': 'Ypiranga-RS', 'ypiranga-rs': 'Ypiranga-RS', 'ypiranga de erechim': 'Ypiranga-RS',
    'aparecidense': 'Aparecidense', 'aa aparecidense': 'Aparecidense',

    # Internacionais - Clubes Europeus e Sul-Americanos
    'real madrid': 'Real Madrid', 'real madrid cf': 'Real Madrid',
    'barcelona': 'Barcelona', 'fc barcelona': 'Barcelona',
    'atletico de madrid': 'Atlético de Madrid', 'atletico madrid': 'Atlético de Madrid', 'atlético madrid': 'Atlético de Madrid',
    'athletic bilbao': 'Athletic Bilbao',
    'sevilla': 'Sevilla', 'sevilla fc': 'Sevilla',
    'valencia': 'Valencia', 'valencia cf': 'Valencia',
    'villarreal': 'Villarreal', 'villarreal cf': 'Villarreal',
    'real betis': 'Real Betis', 'betis': 'Real Betis',
    'real sociedad': 'Real Sociedad',
    'manchester united': 'Manchester United', 'man united': 'Manchester United', 'man utd': 'Manchester United',
    'manchester city': 'Manchester City', 'man city': 'Manchester City',
    'arsenal': 'Arsenal', 'arsenal fc': 'Arsenal',
    'chelsea': 'Chelsea', 'chelsea fc': 'Chelsea',
    'liverpool': 'Liverpool', 'liverpool fc': 'Liverpool',
    'tottenham': 'Tottenham', 'tottenham hotspur': 'Tottenham', 'spurs': 'Tottenham',
    'newcastle': 'Newcastle', 'newcastle united': 'Newcastle',
    'aston villa': 'Aston Villa',
    'everton': 'Everton', 'everton fc': 'Everton',
    'west ham': 'West Ham', 'west ham united': 'West Ham',
    'wolverhampton': 'Wolverhampton', 'wolverhampton wanderers': 'Wolverhampton', 'wolves': 'Wolverhampton',
    'brighton': 'Brighton', 'brighton & hove albion': 'Brighton', 'brighton and hove albion': 'Brighton',
    'paris saint-germain': 'Paris Saint-Germain', 'psg': 'Paris Saint-Germain',
    'bayern munchen': 'Bayern München', 'bayern munich': 'Bayern München', 'bayern': 'Bayern München',
    'borussia dortmund': 'Borussia Dortmund', 'dortmund': 'Borussia Dortmund', 'bvb': 'Borussia Dortmund',
    'juventus': 'Juventus', 'juventus fc': 'Juventus',
    'internazionale': 'Inter de Milão', 'inter milao': 'Inter de Milão', 'inter milan': 'Inter de Milão',
    'milan': 'Milan', 'ac milan': 'Milan',
    'roma': 'Roma', 'as roma': 'Roma',
    'napoli': 'Napoli', 'ssc napoli': 'Napoli',
    'benfica': 'Benfica', 'sl benfica': 'Benfica',
    'porto': 'Porto', 'fc porto': 'Porto',
    'sporting': 'Sporting CP', 'sporting cp': 'Sporting CP', 'sporting lisboa': 'Sporting CP',
    'boca juniors': 'Boca Juniors', 'boca': 'Boca Juniors',
    'river plate': 'River Plate', 'river': 'River Plate',
    'penarol': 'Peñarol', 'peñarol': 'Peñarol',
    'nacional': 'Nacional-URU', 'club nacional': 'Nacional-URU',
    'olimpia': 'Olimpia', 'club olimpia': 'Olimpia',
    'cerro porteno': 'Cerro Porteño', 'cerro porteño': 'Cerro Porteño',
    'colo-colo': 'Colo-Colo', 'colo colo': 'Colo-Colo',
    'ldu': 'LDU Quito', 'ldu quito': 'LDU Quito',
    'independiente': 'Independiente', 'ca independiente': 'Independiente',
    'racing club': 'Racing', 'racing': 'Racing',
    'san lorenzo': 'San Lorenzo',
}


def canonicalizar_nome_time(nome: str) -> str:
    """
    Uniformiza nomes de times entre diferentes arquivos históricos e competições.
    Ex: 'Vasco da Gama' -> 'Vasco', 'Athletico Paranaense' -> 'Athletico-PR',
        'CR Flamengo' -> 'Flamengo', 'SE Palmeiras' -> 'Palmeiras'.
    """
    if not nome or not isinstance(nome, str):
        return ""
    n = nome.strip()
    if not n or n.lower() == 'nan':
        return ""

    # Normalização NFKD para buscas sem acento
    nfkd = unicodedata.normalize('NFKD', n)
    s_sem_acento = "".join([c for c in nfkd if not unicodedata.combining(c)]).strip()
    s_low = s_sem_acento.lower()

    if s_low in ALIASES_CLUBES:
        return ALIASES_CLUBES[s_low]

    # Limpeza de prefixos/sufixos comuns (ex: 'EC Bahia' -> 'bahia', 'Santos FC' -> 'santos')
    s_limpo = re.sub(r'^(ec|fc|se|cr|ca|aa|sc|ad|gremio|grêmio)\s+', '', s_low)
    s_limpo = re.sub(r'\s+(fc|sc|ec|sp|rj|mg|ba|pr|rs|sc|go|al|pe|ce|rn|pb|ma|pa|am|pi|se|es)$', '', s_limpo)
    if s_limpo in ALIASES_CLUBES:
        return ALIASES_CLUBES[s_limpo]

    return n


def parse_data_historica(data_str, ano_campeonato=None):
    """
    Converte datas de qualquer época histórica (desde 1888 a 2026).
    Usa fast-path de alta performance (resolvendo 220.000 datas em <0.5s) e
    ancora anos de 2 dígitos com precisão máxima no século da competição.
    """
    if pd.isna(data_str) if 'pd' in globals() else not data_str:
        return None
    d_str = str(data_str).strip()
    if not d_str or d_str in ['0000-00-00', '-', 'nan', 'None']:
        return None

    # Fast path 1: dd/mm/yy ou dd/mm/yyyy
    if '/' in d_str:
        partes = d_str.split('/')
        if len(partes) == 3:
            try:
                dia = int(partes[0])
                mes = int(partes[1])
                ano = int(partes[2])
                if ano < 100:
                    seculo = ((ano_campeonato or 2000) // 100) * 100
                    candidatos = [seculo - 100 + ano, seculo + ano, seculo + 100 + ano]
                    ano = min(candidatos, key=lambda a: abs(a - (ano_campeonato or 2000)))
                return datetime(ano, mes, dia)
            except Exception:
                pass

    # Fast path 2: yyyy-mm-dd
    if '-' in d_str and len(d_str) >= 10:
        partes = d_str.split('-')
        if len(partes) == 3 and len(partes[0]) == 4:
            try:
                return datetime(int(partes[0]), int(partes[1]), int(partes[2]))
            except Exception:
                pass

    # Fallback geral robusto
    formatos = ['%d/%m/%y', '%d/%m/%Y', '%Y-%m-%d', '%m/%d/%Y']
    for fmt in formatos:
        try:
            dt = datetime.strptime(d_str, fmt)
            if ano_campeonato is not None and fmt == '%d/%m/%y':
                ano_2dig = dt.year % 100
                seculo = (ano_campeonato // 100) * 100
                candidatos = [seculo - 100 + ano_2dig, seculo + ano_2dig, seculo + 100 + ano_2dig]
                melhor_ano = min(candidatos, key=lambda a: abs(a - ano_campeonato))
                dt = dt.replace(year=melhor_ano)
            return dt
        except Exception:
            continue
    return None


def formatar_fase_universal(r_raw, f_raw, comp="") -> str:
    """
    Formata fases e rodadas para qualquer época histórica (1971 a 2026).
    """
    r_str = str(r_raw).strip() if pd.notna(r_raw) else ''
    f_str = str(f_raw).strip() if pd.notna(f_raw) else ''
    val = r_str or f_str

    if not val or val == 'nan':
        return 'Fase Única'

    mapa_especial = {
        '1F': '1ª Fase', '2F': '2ª Fase', '3F': '3ª Fase', '4F': '4ª Fase',
        '1/8': 'Oitavas de Final', 'O': 'Oitavas de Final',
        'QF': 'Quartas de Final', 'Q': 'Quartas de Final',
        'SF': 'Semifinais', 'S': 'Semifinais',
        'F': 'Final',
        'PR': 'Fase Preliminar', 'FG': 'Fase de Grupos'
    }
    if val in mapa_especial:
        return mapa_especial[val]

    # Número de rodada pura (ex: '1', '02', '38')
    if re.match(r'^\d+$', val):
        return f"Rodada {int(val):02d}"

    # Letra de grupo (ex: 'A', 'B', 'C' dos anos 70/80)
    if re.match(r'^[A-Za-z]$', val):
        return f"Grupo {val.upper()}"

    return val


def peso_ordem_fase(nome) -> int:
    """
    Ordena fases de forma cronológica lógica (1ª Fase, Grupos, ..., Final).
    """
    n = str(nome).lower()
    if 'final' in n and 'semi' not in n and 'oitav' not in n and 'quart' not in n:
        return 999
    if 'semi' in n:
        return 900
    if 'quart' in n or 'qf' in n:
        return 800
    if 'oitav' in n or '1/8' in n:
        return 700

    m_rod = re.search(r'rodada\s*(\d+)', n)
    if m_rod:
        return int(m_rod.group(1))

    m_fase = re.search(r'(\d+)\s*ª?\s*fase', n)
    if m_fase:
        return int(m_fase.group(1)) * 10

    m_grp = re.search(r'grupo\s*([a-z])', n)
    if m_grp:
        return 100 + (ord(m_grp.group(1)) - ord('a'))

    return 500


UF_CLUBES_CONHECIDOS = {
    'Palmeiras': 'SP', 'Corinthians': 'SP', 'São Paulo': 'SP', 'Santos': 'SP', 'Bragantino': 'SP',
    'Ponte Preta': 'SP', 'Guarani': 'SP', 'Mirassol': 'SP', 'Novorizontino': 'SP', 'Ituano': 'SP',
    'Botafogo-SP': 'SP', 'Ferroviária': 'SP', 'São Bernardo': 'SP', 'Inter de Limeira': 'SP', 'Portuguesa': 'SP',
    'Flamengo': 'RJ', 'Fluminense': 'RJ', 'Vasco': 'RJ', 'Botafogo': 'RJ', 'Volta Redonda': 'RJ', 'Bangu': 'RJ',
    'Atlético-MG': 'MG', 'Cruzeiro': 'MG', 'América-MG': 'MG', 'Tombense': 'MG', 'Athletic Club-MG': 'MG',
    'Grêmio': 'RS', 'Internacional': 'RS', 'Juventude': 'RS', 'Ypiranga-RS': 'RS', 'Caxias': 'RS', 'Brasil de Pelotas': 'RS',
    'Athletico-PR': 'PR', 'Coritiba': 'PR', 'Londrina': 'PR', 'Operário-PR': 'PR', 'Paraná': 'PR',
    'Avaí': 'SC', 'Figueirense': 'SC', 'Criciúma': 'SC', 'Chapecoense': 'SC', 'Brusque': 'SC', 'Joinville': 'SC',
    'Bahia': 'BA', 'Vitória': 'BA',
    'Sport': 'PE', 'Náutico': 'PE', 'Santa Cruz': 'PE',
    'Ceará': 'CE', 'Fortaleza': 'CE', 'Ferroviário': 'CE',
    'Goiás': 'GO', 'Atlético-GO': 'GO', 'Vila Nova': 'GO', 'Aparecidense': 'GO',
    'Cuiabá': 'MT',
    'Paysandu': 'PA', 'Remo': 'PA',
    'CRB': 'AL', 'CSA': 'AL', 'ASA': 'AL',
    'América-RN': 'RN', 'ABC': 'RN',
    'Sampaio Corrêa': 'MA',
    'Botafogo-PB': 'PB',
    'Confiança': 'SE',
    'Amazonas': 'AM', 'Manaus': 'AM',
}


def extrair_numero_rodada(rodada_val, fase_formatada: str = "", idx_jogo: int = 0, total_times: int = 20) -> int:
    """
    Extrai o número da rodada atual (1 a 38) a partir da coluna Rodada,
    da Fase_Formatada ou da posição cronológica da partida no campeonato.
    """
    for candidato in (rodada_val, fase_formatada):
        if candidato is not None and (not pd.isna(candidato) if 'pd' in globals() else True):
            s = str(candidato).strip()
            if re.match(r'^\d+$', s):
                return max(1, min(38, int(s)))
            m_rod = re.search(r'rodada\s*(\d+)', s, flags=re.IGNORECASE)
            if m_rod:
                return max(1, min(38, int(m_rod.group(1))))
            m_f = re.search(r'^(\d+)\s*ª?\s*fase', s, flags=re.IGNORECASE)
            if m_f:
                return max(1, min(38, int(m_f.group(1))))

    s_fase = str(fase_formatada or '').lower()
    if 'preliminar' in s_fase:
        return 1
    if 'grupo' in s_fase:
        return 3
    if 'oitav' in s_fase or '1/8' in s_fase:
        return 5
    if 'quart' in s_fase or 'qf' in s_fase:
        return 6
    if 'semi' in s_fase:
        return 7
    if 'final' in s_fase:
        return 8

    jogos_por_rodada = max(1, total_times // 2)
    return max(1, min(38, (idx_jogo // jogos_por_rodada) + 1))


def calcular_momentum(deque_res) -> float:
    """
    Calcula a pontuação ponderada das últimas 5 partidas (mais recentes pesam mais).
    """
    if not deque_res:
        return 1.5
    pontos_map = {'V': 3, 'E': 1, 'D': 0}
    vals = [pontos_map.get(r, 0) for r in deque_res]
    pesos = range(1, len(vals) + 1)
    return sum(v * p for v, p in zip(vals, pesos)) / sum(pesos)


def calcular_desespero(pos: int, rodada: int) -> float:
    """
    Calcula índice de desespero/urgência baseado na posição na tabela e rodada.
    Times na zona de rebaixamento ou brigando pelo título na reta final têm maior urgência.
    """
    if rodada < 5 or pos <= 0:
        return 0.0
    if pos <= 3:
        urgencia = 1.0
    elif pos <= 8:
        urgencia = 0.7
    elif pos >= 17:
        urgencia = 1.3
    elif pos >= 14:
        urgencia = 0.6
    else:
        urgencia = 0.1
    return round(urgencia * (min(rodada, 38) / 38.0), 4)


def calcular_soberba(
    risco_copa: float,
    pos_time: int,
    pos_adv: int,
    mom_time: float = 1.5,
    mom_adv: float = 1.5
) -> float:
    """
    Calcula o risco de relaxamento/soberba de uma equipe (0.0 a 1.0).
    Combina foco dividido com Copa próxima + enfrentamento de adversário fraco na tabela.
    """
    risco_base = float(risco_copa or 0.0)
    adv_fraco = (pos_adv >= 14) or (pos_time > 0 and pos_adv > 0 and (pos_adv - pos_time) >= 5)

    if risco_base > 0:
        if adv_fraco:
            gap_bonus = max(0.10, min(0.35, (pos_adv - pos_time) * 0.025)) if (pos_time > 0 and pos_adv > pos_time) else 0.15
            return round(min(1.0, risco_base + gap_bonus), 4)
        return round(min(1.0, risco_base * 0.90), 4)

    # Sem copa próxima, mas favorito destacado na ponta contra adversário na parte baixa
    if pos_time > 0 and pos_adv > 0 and pos_time <= 6 and pos_adv >= 15:
        gap = pos_adv - pos_time
        mom_bonus = max(0.0, (mom_time - mom_adv) * 0.04)
        return round(min(0.35, max(0.05, (gap - 7) * 0.02 + mom_bonus)), 4)

    return 0.0


_CACHE_META_COMP = {}


def metadados_competicao_contexto(comp: str, fase: str = "") -> tuple[float, bool, float]:
    """
    Retorna (prioridade_calendario, eh_mata_mata, elo_base) para estimar força
    histórica das equipes e probabilidade de poupar titulares (time reserva).
    """
    chave = (comp, fase)
    cached = _CACHE_META_COMP.get(chave)
    if cached is not None:
        return cached

    c = str(comp or '').strip()
    f_low = str(fase or '').lower()

    eh_mata_mata = (
        ('oitav' in f_low or '1/8' in f_low or 'quart' in f_low or 'qf' in f_low or 'semi' in f_low or 'final' in f_low)
        and 'grupo' not in f_low
    )

    if c in ('Libertadores', 'UEFA Champions League', 'Copa do Mundo'):
        elo_base = 1585.0
        prio = 5.5 if eh_mata_mata else 4.8
    elif c in ('Copa do Brasil', 'Sudamericana', 'UEFA Europa League', 'Europa League'):
        elo_base = 1520.0 if c != 'Copa do Brasil' else 1475.0
        if 'semi' in f_low or ('final' in f_low and 'oitav' not in f_low and 'quart' not in f_low) or 'quart' in f_low:
            prio = 5.2
        elif eh_mata_mata:
            prio = 4.6
        else:
            prio = 4.2
    elif c in ('Brasileirão Série A', 'Premier League', 'La Liga', 'Italiano', 'Campeonato Francês'):
        elo_base = 1540.0 if c == 'Brasileirão Série A' else 1570.0
        m_rod = re.search(r'(\d+)', f_low)
        rod = int(m_rod.group(1)) if m_rod and 'rodada' in f_low else 15
        prio = 3.8 if rod >= 33 else 3.5
    elif c in ('Brasileirão Série B', 'Championship', 'La Liga 2', 'Copa do Nordeste'):
        elo_base = 1445.0
        prio = 3.6 if (c == 'Copa do Nordeste' and eh_mata_mata) else 3.0
    elif c in ('Brasileirão Série C', 'Copa Verde'):
        elo_base = 1380.0
        prio = 2.8 if eh_mata_mata else 2.3
    elif c == 'Brasileirão Série D':
        elo_base = 1330.0
        prio = 2.4 if eh_mata_mata else 2.0
    else:
        # Campeonatos Estaduais e torneios regionais
        elo_base = 1340.0
        prio = 2.9 if ('semi' in f_low or ('final' in f_low and 'quart' not in f_low)) else (2.2 if eh_mata_mata else 1.5)

    res = (prio, eh_mata_mata, elo_base)
    if len(_CACHE_META_COMP) < 8192:
        _CACHE_META_COMP[chave] = res
    return res


def estimar_chance_reserva_epoca(
    prio_atual: float,
    mm_atual: bool,
    dias_desde_ant: int = None,
    prio_ant: float = 0.0,
    mm_ant: bool = False,
    dias_ate_prox: int = None,
    prio_prox: float = 0.0,
    mm_prox: bool = False,
    loc_prox: str = 'C',
) -> float:
    """
    Estima a probabilidade (0.0 a 0.90) de uma equipe ter atuado com time reserva / misto
    na época da partida, considerando prioridade de copas próximas e maratona de calendário.
    """
    # Conflito extremo de calendário (mesmo dia ou dia seguinte)
    if dias_ate_prox is not None and dias_ate_prox <= 1 and prio_prox >= prio_atual:
        return 0.85
    if dias_desde_ant is not None and dias_desde_ant <= 1 and prio_ant >= prio_atual:
        return 0.80

    # Em mata-mata prioritário (ex: Libertadores / Copa do Brasil decisiva), o time usa titulares
    if mm_atual and prio_atual >= 4.4 and (dias_ate_prox is None or prio_prox <= prio_atual):
        return 0.0

    chance = 0.0

    # 1. Próximo compromisso mais importante em até 5 dias (clássico "poupar titulares p/ Copa")
    if dias_ate_prox is not None and 1 <= dias_ate_prox <= 5 and prio_prox > prio_atual:
        mapa_base = {1: 0.82, 2: 0.74, 3: 0.58, 4: 0.38, 5: 0.18}
        c_prox = mapa_base.get(dias_ate_prox, 0.0)
        if mm_prox:
            c_prox += 0.12
        if loc_prox == 'F':
            c_prox += 0.07
        if prio_atual <= 1.8:
            c_prox += 0.10
        chance = max(chance, c_prox)

    # 2. Ressaca / rotação pós-jogo pesado de Copa há até 3 dias
    if dias_desde_ant is not None and 1 <= dias_desde_ant <= 3 and prio_ant > prio_atual:
        mapa_pos = {1: 0.65, 2: 0.42, 3: 0.22}
        c_ant = mapa_pos.get(dias_desde_ant, 0.0) + (0.07 if mm_ant else 0.0)
        chance = max(chance, c_ant) if chance == 0.0 else min(0.90, chance + c_ant * 0.45)

    # 3. Maratona severa (3 jogos em intervalo curto <= 6 dias) em jogo não eliminatório
    if (
        not mm_atual
        and dias_desde_ant is not None and dias_desde_ant <= 3
        and dias_ate_prox is not None and dias_ate_prox <= 3
        and prio_atual <= max(prio_ant, prio_prox)
    ):
        chance = max(chance, 0.32)

    return round(min(0.90, max(0.0, chance)), 4)


def avaliar_desempenho_contextual_jogo(
    res: str,
    prob_esperada: float,
    chance_reserva: float,
    prob_base_local: float = PROB_BASE_CASA,
) -> tuple[float, float, float]:
    """
    Avalia o desempenho real de um time em uma partida passada considerando:
    - A porcentagem de vitória que ele tinha 1 jogo antes relativizada pelo mando (prob_esperada vs prob_base_local)
    - A chance de estar com time reserva na época (chance_reserva)
    Retorna: (perf_contextual [0..1], dificuldade_adversario [0..1], peso_sequencia_dificil [0..1])
    """
    p_esp = 0.92 if prob_esperada > 0.92 else (0.05 if prob_esperada < 0.05 else prob_esperada)
    c_res = 0.90 if chance_reserva > 0.90 else (0.0 if chance_reserva < 0.0 else chance_reserva)

    # Razão entre a % pré-jogo real e a % esperada contra um adversário de nível igual no mesmo mando (1.0 = jogo parelho)
    forca_rel = p_esp / (prob_base_local if prob_base_local > 0.1 else 0.35)
    # Dificuldade do adversário centrada em 0.50 para confronto equilibrado (>0.65 = adversário difícil, <0.35 = adversário fraco)
    dif_adv = 1.0 - (0.50 * forca_rel)
    if dif_adv > 0.95:
        dif_adv = 0.95
    elif dif_adv < 0.05:
        dif_adv = 0.05

    # Indicador de jogo muito difícil (porcentagem baixa p/ o mando) ou atuado com provável time reserva
    if forca_rel < 0.72 or c_res >= 0.45:
        seq_dif = 1.0
    elif forca_rel < 0.86 or c_res >= 0.25:
        seq_dif = 0.50
    else:
        seq_dif = 0.0

    if res == 'D':
        # Derrota com porcentagem baixa na época (forca_rel < 0.88) ou provável reserva sofre penalidade atenuada
        aten_dif = max(0.0, (0.88 - forca_rel) / 0.65) * 0.58
        aten_res = c_res * 0.68
        atenuacao = min(0.86, 1.0 - (1.0 - aten_dif) * (1.0 - aten_res))
        perf = 0.48 * atenuacao
    elif res == 'E':
        bonus = max(0.0, (0.95 - forca_rel) * 0.22) + c_res * 0.18
        penal = max(0.0, (forca_rel - 1.25) * 0.18) * (1.0 - c_res * 0.6)
        perf = min(0.76, max(0.18, 0.38 + bonus - penal))
    else:  # 'V'
        bonus = max(0.0, (1.05 - forca_rel) * 0.22) + c_res * 0.16
        perf = min(1.0, 0.82 + bonus)

    return perf, dif_adv, seq_dif


def resumir_ultimos_5_contextual(ult5_seq) -> tuple[float, float, float]:
    """
    Consolida as últimas até 5 partidas anteriores ao confronto ("1 jogo antes"):
    Retorna (forma_contextual_5, dificuldade_media_5, desgaste_sequencia_dificil_5).
    """
    if not ult5_seq:
        return 0.50, 0.50, 0.0

    n = len(ult5_seq)
    soma_p = 0.0
    soma_forma = 0.0
    soma_dif = 0.0
    soma_seq = 0.0
    w = 1.0
    for perf, dif_adv, seq_dif in ult5_seq:
        soma_p += w
        soma_forma += perf * w
        soma_dif += dif_adv * w
        soma_seq += seq_dif * w
        w += 1.0

    conf = 1.0 if n >= 3 else (n / 3.0)
    forma_bruta = soma_forma / soma_p
    dif_bruta = soma_dif / soma_p
    seq_bruta = (soma_seq / soma_p) * (1.0 if n >= 4 else (n / 4.0))

    forma_final = 0.50 * (1.0 - conf) + forma_bruta * conf
    dif_final = 0.50 * (1.0 - conf) + dif_bruta * conf
    return forma_final, dif_final, seq_bruta


def calcular_peso_contexto_h2h(
    gm: int,
    gv: int,
    prob_m: float,
    prob_v: float,
    res_m: float,
    res_v: float,
    dif5_m: float = 0.5,
    dif5_v: float = 0.5,
    desg5_m: float = 0.0,
    desg5_v: float = 0.0,
) -> float:
    """
    Calcula o peso contextual (0.25 a 1.50) de uma partida histórica de H2H com base no estado
    1 jogo antes daquele confronto (normalizado pelo mando para não enviesar mandante vs visitante):
      1. Chance de time reserva na época (desconta derrotas/tropeços com provável time reserva;
         valoriza vitórias conquistadas mesmo poupando).
      2. Porcentagem pré-jogo na época (se o time já estava com % baixa p/ seu mando e perdeu, o peso
         da derrota esperada é moderado; se venceu mesmo com % baixa, o peso sobe).
      3. Sequência das últimas 5 partidas antes do H2H (se o time vinha só enfrentando pedreiras
         com % baixa/reservas nas 5 anteriores e perdeu por desgaste, atenua; se venceu, bonifica).
    """
    rel_m = prob_m / PROB_BASE_CASA
    rel_v = prob_v / PROB_BASE_FORA

    if gm != gv:
        if gm > gv:
            rel_venc, rel_perd = rel_m, rel_v
            res_venc, res_perd = res_m, res_v
            dif5_venc, dif5_perd = dif5_m, dif5_v
            desg5_venc, desg5_perd = desg5_m, desg5_v
        else:
            rel_venc, rel_perd = rel_v, rel_m
            res_venc, res_perd = res_v, res_m
            dif5_venc, dif5_perd = dif5_v, dif5_m
            desg5_venc, desg5_perd = desg5_v, desg5_m

        # 1. Fator Time Reserva na época
        fator_res = (1.0 - 0.62 * res_perd) * (1.0 + 0.25 * max(0.0, res_venc - res_perd - 0.10))

        # 2. Fator Porcentagem Pré-Jogo (1 jogo antes, calibrado pelo mando: 1.0 = forças iguais)
        desc_pct_baixa = max(0.0, (0.75 - rel_perd) / 0.55) * 0.34
        bonus_zebra_h2h = max(0.0, (0.82 - rel_venc) / 0.58) * 0.34
        fator_pct = max(0.58, 1.0 - desc_pct_baixa + bonus_zebra_h2h)

        # 3. Fator Sequência Difícil nas Últimas 5 Partidas antes do H2H
        indice_pedreira_perd = max(desg5_perd, max(0.0, (dif5_perd - 0.56) * 1.8))
        indice_pedreira_venc = max(desg5_venc, max(0.0, (dif5_venc - 0.56) * 1.8))
        desc_seq5 = max(0.0, indice_pedreira_perd - 0.42) * 0.32
        bonus_seq5 = max(0.0, indice_pedreira_venc - 0.42) * 0.26
        fator_seq5 = max(0.75, 1.0 - desc_seq5 + bonus_seq5)

        peso = fator_res * fator_pct * fator_seq5
        return round(min(1.50, max(0.25, peso)), 4)

    # Empate no H2H
    res_fav = res_m if rel_m >= rel_v else res_v
    fator_res_emp = 1.0 - 0.45 * res_fav - 0.15 * min(res_m, res_v)
    menor_rel = rel_m if rel_m < rel_v else rel_v
    fator_pct_emp = 1.12 if (menor_rel < 0.62 and res_fav < 0.25) else 1.0
    peso_emp = fator_res_emp * fator_pct_emp
    return round(min(1.25, max(0.30, peso_emp)), 4)


def estimar_probabilidades(
    mom_m: float, mom_v: float,
    atk_m: float, def_v: float,
    h2h_taxa_m: float, classico: int = 0,
    risco_copa: float = 0.0,
    pos_m: int = 0, pos_v: int = 0,
    saldo_5_m: int = 0, saldo_5_v: int = 0,
    des_m: float = 0.0, des_v: float = 0.0,
    soberba_m: float = 0.0, soberba_v: float = 0.0,
    h2h_aprov_m: float = None,
    eh_serie_b: int = 0,
    h2h_peso_total: float = None,
) -> dict:
    """
    Calcula probabilidades estatísticas estimadas para vitória do mandante,
    empate e vitória do visitante, combinando todas as dimensões de features.
    """
    # Força base do mandante (vantagem de casa ~1.25)
    score_m = 1.25 * (atk_m / 1.3 if atk_m > 0 else 1.0)
    score_v = 1.00 * (def_v / 1.3 if def_v > 0 else 1.0)

    # Influência do momentum (0 a 3)
    score_m += (mom_m - 1.5) * 0.25
    score_v += (mom_v - 1.5) * 0.25

    # Influência de posição na tabela e saldo recente
    if pos_m > 0 and pos_v > 0:
        gap_pos = (pos_v - pos_m) / 20.0
        score_m += max(-0.20, min(0.20, gap_pos * 0.22))
        score_v += max(-0.20, min(0.20, -gap_pos * 0.22))

    score_m += max(-0.15, min(0.15, (saldo_5_m - saldo_5_v) * 0.02))

    # Retrospecto direto ponderado por contexto (h2h_taxa_m, h2h_aprov_m e confiança do peso acumulado)
    taxa_ref = (h2h_taxa_m * 0.5 + h2h_aprov_m * 0.5) if h2h_aprov_m is not None else h2h_taxa_m
    if taxa_ref > 0:
        if h2h_peso_total is not None:
            conf_h2h = min(1.20, max(0.0, h2h_peso_total / 3.0)) if h2h_peso_total > 0 else 0.0
        else:
            conf_h2h = 1.0
        score_m += (taxa_ref - 0.5) * (0.35 * conf_h2h)

    # Urgência / Desespero
    score_m += (des_m - des_v) * 0.10

    # Penalidade por soberba / desgaste de copa
    sob_m_efetiva = soberba_m if soberba_m > 0 else risco_copa
    if sob_m_efetiva > 0:
        score_m -= sob_m_efetiva * 0.35
    if soberba_v > 0:
        score_v -= soberba_v * 0.25

    # Se for clássico regional, forças se aproximam
    if classico == 1:
        dif = score_m - score_v
        score_m -= dif * 0.35
        score_v += dif * 0.15

    score_m = max(0.2, score_m)
    score_v = max(0.2, score_v)

    # Probabilidades brutas
    soma = score_m + score_v
    ratio_m = score_m / soma
    ratio_v = score_v / soma

    # Fator de empate aumenta em clássicos, Série B ou quando as forças são equivalentes
    equilibrio = 1.0 - abs(ratio_m - ratio_v)
    base_empate = 0.26 + (0.08 * equilibrio)
    if classico == 1:
        base_empate += 0.04
    if eh_serie_b == 1:
        base_empate += 0.02

    resto = 1.0 - base_empate
    pct_m = round(resto * ratio_m, 3)
    pct_v = round(resto * ratio_v, 3)
    pct_e = round(1.0 - pct_m - pct_v, 3)

    # Normalizar para somar exatamente 1.0
    tot = pct_m + pct_e + pct_v
    pct_m /= tot
    pct_e /= tot
    pct_v /= tot

    # Determinar favorito e risco de zebra
    if pct_m >= pct_v + 0.18:
        favorito = "Mandante"
        zebra = "Visitante (Zebra Alta)" if pct_v < 0.20 else "Visitante (Possível)"
    elif pct_v >= pct_m + 0.15:
        favorito = "Visitante"
        zebra = "Mandante (Zebra)" if pct_m < 0.22 else "Mandante (Possível)"
    else:
        favorito = "Equilibrado / Aberto"
        zebra = "Baixo (Jogo Pareio)"

    return {
        'pct_m': pct_m,
        'pct_e': pct_e,
        'pct_v': pct_v,
        'favorito': favorito,
        'zebra': zebra
    }


def _pontuar_sequencia(seq_str: str) -> tuple[float, float]:
    """
    Calcula o aproveitamento (0.0 a 1.0) e a pontuação IA (0.0 a 10.0)
    a partir da string de sequência recente (ex: 'VVDVE').
    """
    s = str(seq_str or '').strip().upper()
    validos = [c for c in s if c in ('V', 'E', 'D')]
    if not validos:
        return 0.5, 5.0
    pts_map = {'V': 3, 'E': 1, 'D': 0}
    soma = sum(pts_map[c] for c in validos)
    aprov = soma / (len(validos) * 3.0)
    return aprov, round(aprov * 10.0, 2)


CATEGORIAS_FEATURES_IA = [
    "1. Contexto e Identificação",
    "2. Tabela e Classificação",
    "3. Desempenho de Gols (Histórico da Temporada)",
    "4. Força Relativa (Métricas de Domínio)",
    "5. Momentum e Forma Atual",
    "6. Sensores Psicológicos e Calendário",
    "7. Memória H2H",
]


def avaliar_features_ia(
    jogo,
    ctx_m: dict = None,
    ctx_v: dict = None,
    h2h: dict = None,
    calibracao_h2h: dict = None,
) -> dict:
    """
    Calcula e estrutura o diagnóstico completo de TODAS AS 42 FEATURES da IA
    organizadas nas 7 categorias oficiais para inspeção manual e pontuação analítica:
      1. Contexto e Identificação (3 features)
      2. Tabela e Classificação (5 features)
      3. Desempenho de Gols - Histórico da Temporada (8 features)
      4. Força Relativa - Métricas de Domínio (6 features)
      5. Momentum e Forma Atual (5 features)
      6. Sensores Psicológicos e Calendário (8 features)
      7. Memória H2H (7 features)
    """
    m_nome = str(jogo.get('Time da Casa', 'Mandante')).strip()
    v_nome = str(jogo.get('Time Visitante', 'Visitante')).strip()

    def _safe_float(val, default=0.0):
        try:
            if val is None or (pd.isna(val) if 'pd' in globals() else False):
                return default
            return float(val)
        except Exception:
            return default

    def _safe_int(val, default=0):
        try:
            if val is None or (pd.isna(val) if 'pd' in globals() else False):
                return default
            return int(float(val))
        except Exception:
            return default

    # ── Extração Segura das 42 Features ───────────────────────────────────
    # 1. Contexto e Identificação
    fase_fmt = str(jogo.get('Fase_Formatada', '') or '')
    rodada = _safe_int(jogo.get('Rodada', None), extrair_numero_rodada(jogo.get('Rodada'), fase_fmt))
    if rodada <= 0:
        rodada = extrair_numero_rodada(None, fase_fmt)
    eh_serie_b = _safe_int(jogo.get('Eh_Serie_B', 0), 0)
    eh_classico = _safe_int(jogo.get('É_Clássico', 0), 0)

    # 2. Tabela e Classificação
    pos_m = _safe_int(jogo.get('Posicao_Mandante', 0), 0)
    pos_v = _safe_int(jogo.get('Posicao_Visitante', 0), 0)
    tem_tabela = (pos_m > 0 and pos_v > 0)
    diff_pos_default = abs(pos_m - pos_v) if tem_tabela else 0
    diferenca_posicao = _safe_int(jogo.get('Diferenca_Posicao', diff_pos_default), diff_pos_default)
    equil_default = 1 if (tem_tabela and diferenca_posicao <= 3) else 0
    equilibrio_posicao = _safe_int(jogo.get('Equilibrio_Posicao', equil_default), equil_default)
    jogo6_default = 1 if (tem_tabela and diferenca_posicao <= 4) else 0
    jogo_de_6_pontos = _safe_int(jogo.get('Jogo_de_6_Pontos', jogo6_default), jogo6_default)

    # 3. Desempenho de Gols (Histórico da Temporada)
    atk_m = _safe_float(jogo.get('Forca_Atk_M', 1.0), 1.0)
    def_v = _safe_float(jogo.get('Forca_Def_V', 1.0), 1.0)
    media_gm_casa = _safe_float(jogo.get('Media_GM_Casa', atk_m * 1.3), atk_m * 1.3)
    media_gs_casa = _safe_float(jogo.get('Media_GS_Casa', 1.0), 1.0)
    media_gm_fora = _safe_float(jogo.get('Media_GM_Fora', 1.0), 1.0)
    media_gs_fora = _safe_float(jogo.get('Media_GS_Fora', def_v * 1.3), def_v * 1.3)
    sg_casa_m = _safe_int(jogo.get('Saldo_Gols_Casa_Mandante', jogo.get('Saldo_5_M', 0)), 0)
    sg_fora_v = _safe_int(jogo.get('Saldo_Gols_Fora_Visitante', jogo.get('Saldo_5_V', 0)), 0)
    saldo_5_m = _safe_int(jogo.get('Saldo_Ultimos_5_Casa_Mandante', jogo.get('Saldo_5_M', 0)), 0)
    saldo_5_v = _safe_int(jogo.get('Saldo_Ultimos_5_Fora_Visitante', jogo.get('Saldo_5_V', 0)), 0)

    # 4. Força Relativa (Métricas de Domínio)
    sinal_dom = _safe_float(jogo.get('Sinal_Dominio', atk_m * def_v), atk_m * def_v)
    soma_forca = _safe_float(jogo.get('Soma_Forca_Atk_Def', atk_m + def_v), atk_m + def_v)
    prod_forca = _safe_float(jogo.get('Produto_Forca_Atk_Def', atk_m * def_v), atk_m * def_v)
    diff_forca = _safe_float(jogo.get('Diferenca_Forca_Atk_Def', abs(atk_m - def_v)), abs(atk_m - def_v))

    # 5. Momentum e Forma Atual
    seq_5_m = str(jogo.get('Sequencia_5_Mandante', jogo.get('Seq_5_M', '-')) or '-')
    seq_5_v = str(jogo.get('Sequencia_5_Visitante', jogo.get('Seq_5_V', '-')) or '-')
    mom_m = _safe_float(jogo.get('Momentum_M', 1.5), 1.5)
    mom_v = _safe_float(jogo.get('Momentum_V', 1.5), 1.5)
    delta_mom = _safe_float(jogo.get('Delta_Momentum', mom_m - mom_v), mom_m - mom_v)

    # 6. Sensores Psicológicos e Calendário
    prox_copa_m_def = ctx_m.get('proxima_copa_id') or ctx_m.get('alerta_texto', 'Sem Copa (0)') if ctx_m else str(jogo.get('Alerta_Copa', 'Sem Copa (0)'))
    prox_copa_v_def = ctx_v.get('proxima_copa_id') or ctx_v.get('alerta_texto', 'Sem Copa (0)') if ctx_v else 'Sem Copa (0)'
    prox_copa_m = str(jogo.get('Proxima_Copa_Mandante', prox_copa_m_def) or 'Sem Copa (0)')
    prox_copa_v = str(jogo.get('Proxima_Copa_Visitante', prox_copa_v_def) or 'Sem Copa (0)')
    if prox_copa_m == '-':
        prox_copa_m = 'Sem Copa (0)'
    if prox_copa_v == '-':
        prox_copa_v = 'Sem Copa (0)'

    des_m = _safe_float(jogo.get('Desespero_Mandante', 0.0), 0.0)
    des_v = _safe_float(jogo.get('Desespero_Visitante', 0.0), 0.0)
    delta_des = _safe_float(jogo.get('Delta_Desespero', des_m - des_v), des_m - des_v)

    risco_copa_m = ctx_m.get('risco_soberba', 0.0) if ctx_m else _safe_float(jogo.get('Risco_Soberba', 0.0), 0.0)
    risco_copa_v = ctx_v.get('risco_soberba', 0.0) if ctx_v else 0.0
    sob_m_def = calcular_soberba(risco_copa_m, pos_m, pos_v, mom_m, mom_v)
    sob_v_def = calcular_soberba(risco_copa_v, pos_v, pos_m, mom_v, mom_m)
    soberba_m = _safe_float(jogo.get('Soberba_Mandante', sob_m_def), sob_m_def)
    soberba_v = _safe_float(jogo.get('Soberba_Visitante', sob_v_def), sob_v_def)
    delta_soberba = _safe_float(jogo.get('Delta_Soberba', soberba_m - soberba_v), soberba_m - soberba_v)

    # 7. Memória H2H (com pesos contextuais retroativos: % pré-jogo, últimos 5 e chance de reserva)
    vits_m_mando_def = h2h.get('vits_m_mando', 0) if h2h else 0
    vits_v_mando_def = h2h.get('vits_v_mando', 0) if h2h else 0
    emp_mando_def = h2h.get('empates_mando', 0) if h2h else 0
    tot_mando = h2h.get('total_mando', 0) if h2h else 0
    tot_geral = h2h.get('total_geral', 0) if h2h else 0
    aprov_h2h_def = h2h.get('aproveitamento_m', 0.5) if h2h else 0.5

    h2h_vits_m_casa = _safe_int(jogo.get('H2H_Vits_M_Casa', vits_m_mando_def), vits_m_mando_def)
    h2h_derrotas_m_casa = _safe_int(jogo.get('H2H_Derrotas_M_Casa', vits_v_mando_def), vits_v_mando_def)
    h2h_vits_v_fora = _safe_int(jogo.get('H2H_Vits_V_Fora', vits_v_mando_def), vits_v_mando_def)
    h2h_derrotas_v_fora = _safe_int(jogo.get('H2H_Derrotas_V_Fora', vits_m_mando_def), vits_m_mando_def)
    h2h_empates = _safe_int(jogo.get('H2H_Empates_H2H', emp_mando_def), emp_mando_def)
    h2h_taxa_vits_m = _safe_float(jogo.get('H2H_Taxa_Vits_M', h2h.get('taxa_m_geral', 0.5) if h2h else 0.5), 0.5)
    h2h_aprov_m = _safe_float(jogo.get('H2H_Aproveitamento_M', aprov_h2h_def), aprov_h2h_def)

    peso_vm_mando_def = h2h.get('peso_vits_m_mando', float(h2h_vits_m_casa)) if h2h else float(h2h_vits_m_casa)
    peso_vv_mando_def = h2h.get('peso_vits_v_mando', float(h2h_derrotas_m_casa)) if h2h else float(h2h_derrotas_m_casa)
    peso_emp_mando_def = h2h.get('peso_empates_mando', float(h2h_empates)) if h2h else float(h2h_empates)
    peso_medio_h2h_def = h2h.get('peso_medio_h2h', 1.0) if h2h else 1.0

    h2h_peso_vm_casa = _safe_float(jogo.get('H2H_Peso_Vits_M_Casa', peso_vm_mando_def), peso_vm_mando_def)
    h2h_peso_vv_fora = _safe_float(jogo.get('H2H_Peso_Derrotas_M_Casa', peso_vv_mando_def), peso_vv_mando_def)
    h2h_peso_emp_mando = _safe_float(jogo.get('H2H_Peso_Empates_H2H', peso_emp_mando_def), peso_emp_mando_def)
    h2h_peso_medio = _safe_float(jogo.get('H2H_Peso_Medio', peso_medio_h2h_def), peso_medio_h2h_def)
    h2h_peso_tot_mando = h2h_peso_vm_casa + h2h_peso_vv_fora + h2h_peso_emp_mando

    if tot_mando == 0:
        tot_mando = h2h_vits_m_casa + h2h_derrotas_m_casa + h2h_empates

    pesos_cal = calibracao_h2h.get('pesos_42') if (calibracao_h2h and calibracao_h2h.get('tem_historico')) else None
    sinais_cal = calibracao_h2h.get('sinais_42') if (calibracao_h2h and calibracao_h2h.get('tem_historico')) else None
    vies_cal = calibracao_h2h.get('vies_42') if (calibracao_h2h and calibracao_h2h.get('tem_historico')) else None

    lista_features = []

    def _add_feat(
        cat_idx: int,
        codigo: str,
        descricao: str,
        valor_bruto: str,
        val_m_str: str,
        pts_m: float,
        pts_v: float,
        val_v_str: str,
        peso_max: float = 5.0,
        nota_extra: str = ""
    ):
        num_feat = len(lista_features) + 1
        idx_f = num_feat - 1
        cat_nome = CATEGORIAS_FEATURES_IA[cat_idx - 1]

        peso_aj = 1.0
        pts_m_ef = float(pts_m)
        pts_v_ef = float(pts_v)
        desc_ef = descricao
        nota_ef = nota_extra

        if pesos_cal is not None and idx_f < len(pesos_cal):
            peso_aj = float(pesos_cal[idx_f])
            sinal_aj = float(sinais_cal[idx_f]) if (sinais_cal is not None and idx_f < len(sinais_cal)) else 1.0
            vies_aj = float(vies_cal[idx_f]) if (vies_cal is not None and idx_f < len(vies_cal)) else 0.0
            meio = 0.5 * (pts_m_ef + pts_v_ef)
            delta_novo = (pts_m_ef - pts_v_ef) * peso_aj * sinal_aj + vies_aj
            teto_f = max(5.0, round(5.0 * peso_aj, 2))
            pts_m_ef = max(0.0, min(teto_f, meio + 0.5 * delta_novo))
            pts_v_ef = max(0.0, min(teto_f, meio - 0.5 * delta_novo))
            peso_max = teto_f
            tag_aj = f"Ajuste H2H {peso_aj:.2f}x" + (" (inv.)" if sinal_aj < 0 else "")
            desc_ef = f"[{tag_aj}] {descricao}"
            nota_ef = f"{tag_aj} • {nota_extra}" if nota_extra else tag_aj

        pts_m_r = round(pts_m_ef, 2)
        pts_v_r = round(pts_v_ef, 2)
        diff = round(pts_m_r - pts_v_r, 2)
        if diff > 0.05:
            venc = 'M'
            comp_str = f"🟢 +{diff:.2f} {m_nome[:11]}"
        elif diff < -0.05:
            venc = 'V'
            comp_str = f"🔴 +{abs(diff):.2f} {v_nome[:11]}"
        else:
            venc = 'E'
            comp_str = "🟡 Neutro (0.00)"
        if nota_ef:
            comp_str = f"{comp_str} • {nota_ef}"

        lista_features.append({
            'num': num_feat,
            'categoria_num': cat_idx,
            'categoria': cat_nome,
            'nome': f"{num_feat:02d}. {codigo}",
            'codigo': codigo,
            'descricao': desc_ef,
            'valor_bruto': valor_bruto,
            'val_m': val_m_str,
            'pts_m': pts_m_r,
            'pts_v': pts_v_r,
            'val_v': val_v_str,
            'diff': diff,
            'vencedor': venc,
            'peso_max': peso_max,
            'peso_ajustado': round(peso_aj, 2),
            'comparativo_str': comp_str,
        })

    # =========================================================================
    # 1. CONTEXTO E IDENTIFICAÇÃO (3 Features)
    # =========================================================================
    fase_contexto = "Reta Final" if rodada >= 30 else ("Início" if rodada <= 5 else "Temporada Regular")
    _add_feat(
        1, "Rodada",
        "O número da rodada atual (1 a 38).",
        f"Rodada {rodada}",
        f"Rodada {rodada} (Casa)",
        2.50 + (0.25 if rodada >= 30 else 0.0),
        2.00,
        f"Rodada {rodada} (Fora)",
        5.0,
        fase_contexto
    )

    _add_feat(
        1, "Eh_Serie_B",
        "Booleano (0 ou 1) indicando se o jogo pertence à Série B.",
        f"{eh_serie_b} ({'Sim - Série B' if eh_serie_b == 1 else 'Não'})",
        "Série B (Mando Forte)" if eh_serie_b == 1 else "Outra Divisão/Copa",
        3.00 if eh_serie_b == 1 else 2.50,
        2.00 if eh_serie_b == 1 else 2.50,
        "Série B (Visitante)" if eh_serie_b == 1 else "Outra Divisão/Copa",
        5.0,
        "Fator casa maior na B" if eh_serie_b == 1 else "Padrão normal"
    )

    _add_feat(
        1, "É_Clássico",
        "Booleano indicando se os times são da mesma região geográfica.",
        f"{eh_classico} ({'Sim ⚡ Clássico' if eh_classico == 1 else 'Não'})",
        "Mesma UF/Região" if eh_classico == 1 else "Regiões Distintas",
        2.50 if eh_classico == 1 else 3.00,
        2.50 if eh_classico == 1 else 2.00,
        "Mesma UF/Região" if eh_classico == 1 else "Regiões Distintas",
        5.0,
        "Equilibra mando" if eh_classico == 1 else "Mando normal"
    )

    # =========================================================================
    # 2. TABELA E CLASSIFICAÇÃO (5 Features)
    # =========================================================================
    pts_pos_m = max(0.5, (21 - min(pos_m, 20)) * 0.25) if pos_m > 0 else 2.50
    pts_pos_m_ref = 2.63  # Posição média (#10.5)
    _add_feat(
        2, "Posicao_Mandante",
        "Posição atual do mandante na tabela.",
        f"#{pos_m}º lugar" if pos_m > 0 else "N/A (Copa)",
        f"#{pos_m}º na Tabela" if pos_m > 0 else "Fase Eliminatória",
        pts_pos_m,
        pts_pos_m_ref if pos_m > 0 else 2.50,
        "Ref. Média (#10º)" if pos_m > 0 else "Fase Eliminatória",
        5.0,
        "G4/Topo" if 1 <= pos_m <= 4 else ("Z4/Alerta" if pos_m >= 17 else "Meio de Tabela")
    )

    pts_pos_v = max(0.5, (21 - min(pos_v, 20)) * 0.25) if pos_v > 0 else 2.50
    _add_feat(
        2, "Posicao_Visitante",
        "Posição atual do visitante na tabela.",
        f"#{pos_v}º lugar" if pos_v > 0 else "N/A (Copa)",
        "Ref. Média (#10º)" if pos_v > 0 else "Fase Eliminatória",
        pts_pos_m_ref if pos_v > 0 else 2.50,
        pts_pos_v,
        f"#{pos_v}º na Tabela" if pos_v > 0 else "Fase Eliminatória",
        5.0,
        "G4/Topo" if 1 <= pos_v <= 4 else ("Z4/Alerta" if pos_v >= 17 else "Meio de Tabela")
    )

    gap_sinal = (pos_v - pos_m) if tem_tabela else 0
    pts_gap_m = min(5.0, max(0.0, 2.5 + gap_sinal * 0.15))
    pts_gap_v = min(5.0, max(0.0, 2.5 - gap_sinal * 0.15))
    _add_feat(
        2, "Diferenca_Posicao",
        "Gap de posições entre os dois times.",
        f"{diferenca_posicao} pos (Δ {gap_sinal:+d})" if tem_tabela else "0 (Copa)",
        f"{gap_sinal:+d} pos vs Adv" if tem_tabela else "0 pos",
        pts_gap_m,
        pts_gap_v,
        f"{-gap_sinal:+d} pos vs Adv" if tem_tabela else "0 pos",
        5.0,
        f"Gap de {diferenca_posicao} posições"
    )

    _add_feat(
        2, "Equilibrio_Posicao",
        "Indica se a distância na tabela é menor ou igual a 3 posições.",
        f"{equilibrio_posicao} ({'Sim (≤3 pos)' if equilibrio_posicao == 1 else 'Não (>3 pos)'})",
        f"Dist. {diferenca_posicao} pos (≤3)" if equilibrio_posicao == 1 else f"Dist. {diferenca_posicao} pos (>3)",
        2.50,
        2.50,
        f"Dist. {diferenca_posicao} pos (≤3)" if equilibrio_posicao == 1 else f"Dist. {diferenca_posicao} pos (>3)",
        5.0,
        "Tabela colada" if equilibrio_posicao == 1 else "Distância ampla"
    )

    _add_feat(
        2, "Jogo_de_6_Pontos",
        "Indica se a distância na tabela é menor ou igual a 4 posições.",
        f"{jogo_de_6_pontos} ({'Sim 🔥 (≤4 pos)' if jogo_de_6_pontos == 1 else 'Não (>4 pos)'})",
        "Confronto Direto Casa" if jogo_de_6_pontos == 1 else "Jogo Normal",
        2.80 if jogo_de_6_pontos == 1 else 2.50,
        2.50,
        "Confronto Direto Fora" if jogo_de_6_pontos == 1 else "Jogo Normal",
        5.0,
        "Duelo direto na tabela" if jogo_de_6_pontos == 1 else "Objetivos distintos"
    )

    # =========================================================================
    # 3. DESEMPENHO DE GOLS - HISTÓRICO DA TEMPORADA (8 Features)
    # =========================================================================
    _add_feat(
        3, "Media_GM_Casa",
        "Média de gols marcados pelo mandante em casa.",
        f"{media_gm_casa:.2f} gols/jogo",
        f"Marca {media_gm_casa:.2f} G/J (Casa)",
        min(5.0, media_gm_casa * 2.0),
        2.60,
        "Média Liga: 1.30 G/J",
        5.0,
        "Ataque forte em casa" if media_gm_casa >= 1.5 else "Ataque modesto"
    )

    _add_feat(
        3, "Media_GS_Casa",
        "Média de gols sofridos pelo mandante em casa.",
        f"{media_gs_casa:.2f} gols/jogo",
        f"Sofre {media_gs_casa:.2f} G/J (Casa)",
        max(0.0, min(5.0, (2.0 - media_gs_casa) * 2.2)),
        min(5.0, media_gs_casa * 2.2),
        f"Explora {media_gs_casa:.2f} G/J",
        5.0,
        "Defesa sólida em casa" if media_gs_casa <= 0.9 else "Defesa cede gols"
    )

    _add_feat(
        3, "Media_GM_Fora",
        "Média de gols marcados pelo visitante fora.",
        f"{media_gm_fora:.2f} gols/jogo",
        "Média Liga: 1.00 G/J",
        2.00,
        min(5.0, media_gm_fora * 2.0),
        f"Marca {media_gm_fora:.2f} G/J (Fora)",
        5.0,
        "Visitante perigoso" if media_gm_fora >= 1.2 else "Ataque visitante tímido"
    )

    _add_feat(
        3, "Media_GS_Fora",
        "Média de gols sofridos pelo visitante fora.",
        f"{media_gs_fora:.2f} gols/jogo",
        f"Explora {media_gs_fora:.2f} G/J",
        min(5.0, media_gs_fora * 2.0),
        max(0.0, min(5.0, (2.2 - media_gs_fora) * 2.0)),
        f"Sofre {media_gs_fora:.2f} G/J (Fora)",
        5.0,
        "Defesa visitante vulnerável" if media_gs_fora >= 1.4 else "Defesa visitante firme"
    )

    _add_feat(
        3, "Saldo_Gols_Casa_Mandante",
        "Saldo acumulado do mandante jogando em casa.",
        f"{sg_casa_m:+d} gols",
        f"SG Casa: {sg_casa_m:+d} gols",
        min(5.0, max(0.0, 2.5 + sg_casa_m * 0.20)),
        2.50,
        "Ref. Equilíbrio (0)",
        5.0,
        "Saldo positivo em casa" if sg_casa_m > 0 else ("Saldo negativo" if sg_casa_m < 0 else "Saldo zerado")
    )

    _add_feat(
        3, "Saldo_Gols_Fora_Visitante",
        "Saldo acumulado do visitante jogando fora.",
        f"{sg_fora_v:+d} gols",
        "Ref. Equilíbrio (0)",
        2.50,
        min(5.0, max(0.0, 2.5 + sg_fora_v * 0.20)),
        f"SG Fora: {sg_fora_v:+d} gols",
        5.0,
        "Bom saldo fora" if sg_fora_v > 0 else ("Saldo negativo fora" if sg_fora_v < 0 else "Saldo zerado")
    )

    _add_feat(
        3, "Saldo_Ultimos_5_Casa_Mandante",
        "Soma do saldo de gols nos últimos 5 jogos em casa do mandante.",
        f"{saldo_5_m:+d} gols (Últ. 5)",
        f"SG 5J Casa: {saldo_5_m:+d}",
        min(5.0, max(0.0, 2.5 + saldo_5_m * 0.35)),
        2.50,
        "Ref. Equilíbrio (0)",
        5.0,
        f"Recente casa: {saldo_5_m:+d}"
    )

    _add_feat(
        3, "Saldo_Ultimos_5_Fora_Visitante",
        "Soma do saldo de gols nos últimos 5 jogos fora do visitante.",
        f"{saldo_5_v:+d} gols (Últ. 5)",
        "Ref. Equilíbrio (0)",
        2.50,
        min(5.0, max(0.0, 2.5 + saldo_5_v * 0.35)),
        f"SG 5J Fora: {saldo_5_v:+d}",
        5.0,
        f"Recente fora: {saldo_5_v:+d}"
    )

    # =========================================================================
    # 4. FORÇA RELATIVA - MÉTRICAS DE DOMÍNIO (6 Features)
    # =========================================================================
    _add_feat(
        4, "Forca_Atk_M",
        "Razão entre gols marcados em casa e a média da liga.",
        f"{atk_m:.3f}x",
        f"Força Atk: {atk_m:.2f}x",
        min(5.0, max(0.5, atk_m * 2.5)),
        2.50,
        "Média Liga: 1.00x",
        5.0,
        "Acima da média" if atk_m > 1.05 else ("Abaixo da média" if atk_m < 0.95 else "Na média")
    )

    _add_feat(
        4, "Forca_Def_V",
        "Razão entre gols sofridos fora e a média da liga.",
        f"{def_v:.3f}x",
        f"Cede {def_v:.2f}x ao Atk M",
        min(5.0, max(0.5, def_v * 2.5)),
        min(5.0, max(0.5, (2.0 - min(def_v, 1.8)) * 2.5)),
        f"Ratio GS Fora: {def_v:.2f}x",
        5.0,
        "Defesa V vazada (>1.0)" if def_v > 1.05 else "Defesa V sólida (<1.0)"
    )

    inv_dom = (1.0 / max(0.25, sinal_dom)) if sinal_dom > 0 else 1.0
    _add_feat(
        4, "Sinal_Dominio",
        "Produto da força de ataque do mandante pela força de defesa do visitante.",
        f"{sinal_dom:.3f}",
        f"Domínio: {sinal_dom:.2f}x",
        min(5.0, max(0.5, sinal_dom * 2.5)),
        min(5.0, max(0.5, inv_dom * 2.5)),
        f"Contenção: {inv_dom:.2f}x",
        5.0,
        "Pressão ofensiva M" if sinal_dom > 1.1 else "Jogo controlado"
    )

    _add_feat(
        4, "Soma_Forca_Atk_Def",
        "Soma das forças de ataque/defesa.",
        f"{soma_forca:.3f}",
        f"Atk+DefV: {soma_forca:.2f}",
        min(5.0, max(0.5, soma_forca * 1.25)),
        min(5.0, max(0.5, (4.0 - min(soma_forca, 3.6)) * 1.25)),
        "Ref. Soma: 2.00",
        5.0,
        "Tendência Over/Domínio" if soma_forca > 2.1 else "Tendência Under/Trancado"
    )

    _add_feat(
        4, "Produto_Forca_Atk_Def",
        "Multiplicação das forças.",
        f"{prod_forca:.3f}",
        f"Atk×DefV: {prod_forca:.2f}",
        min(5.0, max(0.5, prod_forca * 2.5)),
        min(5.0, max(0.5, (2.0 - min(prod_forca, 1.8)) * 2.5)),
        "Ref. Produto: 1.00",
        5.0,
        f"Índice {prod_forca:.2f}"
    )

    gap_atk_def = atk_m - def_v
    _add_feat(
        4, "Diferenca_Forca_Atk_Def",
        "Diferença absoluta entre ataque M e defesa V.",
        f"{diff_forca:.3f} (Δ {gap_atk_def:+.2f})",
        f"|Atk - DefV| = {diff_forca:.2f}",
        min(5.0, max(0.5, 2.5 + gap_atk_def * 1.5)),
        min(5.0, max(0.5, 2.5 - gap_atk_def * 1.5)),
        f"Gap: {gap_atk_def:+.2f}",
        5.0,
        f"Desnível de {diff_forca:.2f}"
    )

    # =========================================================================
    # 5. MOMENTUM E FORMA ATUAL (5 Features)
    # =========================================================================
    aprov_seq_m, pts_seq_m_10 = _pontuar_sequencia(seq_5_m)
    aprov_seq_v, pts_seq_v_10 = _pontuar_sequencia(seq_5_v)

    _add_feat(
        5, "Sequencia_5_Mandante",
        "String com os últimos 5 resultados (V/E/D).",
        f"{seq_5_m} ({aprov_seq_m:.0%})",
        f"{seq_5_m} ({aprov_seq_m:.0%})",
        pts_seq_m_10 * 0.5,
        2.50,
        "Ref. Neutro (50%)",
        5.0,
        f"Forma M: {seq_5_m}"
    )

    _add_feat(
        5, "Sequencia_5_Visitante",
        "String com os últimos 5 resultados do visitante.",
        f"{seq_5_v} ({aprov_seq_v:.0%})",
        "Ref. Neutro (50%)",
        2.50,
        pts_seq_v_10 * 0.5,
        f"{seq_5_v} ({aprov_seq_v:.0%})",
        5.0,
        f"Forma V: {seq_5_v}"
    )

    _add_feat(
        5, "Momentum_M",
        "Valor numérico ponderado da forma atual do mandante.",
        f"{mom_m:.3f} / 3.00",
        f"Momentum M: {mom_m:.2f}",
        (mom_m / 3.0) * 5.0,
        2.50,
        "Ref. Neutro: 1.50",
        5.0,
        "Em alta 🔥" if mom_m >= 2.0 else ("Em baixa 📉" if mom_m <= 1.0 else "Estável")
    )

    _add_feat(
        5, "Momentum_V",
        "Valor numérico ponderado da forma atual do visitante.",
        f"{mom_v:.3f} / 3.00",
        "Ref. Neutro: 1.50",
        2.50,
        (mom_v / 3.0) * 5.0,
        f"Momentum V: {mom_v:.2f}",
        5.0,
        "Em alta 🔥" if mom_v >= 2.0 else ("Em baixa 📉" if mom_v <= 1.0 else "Estável")
    )

    _add_feat(
        5, "Delta_Momentum",
        "Diferença de Momentum entre os dois times.",
        f"{delta_mom:+.3f}",
        f"Δ {delta_mom:+.2f} p/ {m_nome[:10]}",
        min(5.0, max(0.0, 2.5 + delta_mom * 1.25)),
        min(5.0, max(0.0, 2.5 - delta_mom * 1.25)),
        f"Δ {-delta_mom:+.2f} p/ {v_nome[:10]}",
        5.0,
        f"Diferencial {delta_mom:+.2f}"
    )

    # =========================================================================
    # 6. SENSORES PSICOLÓGICOS E CALENDÁRIO (8 Features)
    # =========================================================================
    tem_copa_m = (prox_copa_m not in ('Sem Copa (0)', 'Sem Copa Próxima (0)', '-', '0'))
    tem_copa_v = (prox_copa_v not in ('Sem Copa (0)', 'Sem Copa Próxima (0)', '-', '0'))

    _add_feat(
        6, "Proxima_Copa_Mandante",
        "Identificador de competição/fase de copa próxima.",
        prox_copa_m,
        prox_copa_m,
        max(0.5, 2.5 - risco_copa_m * 2.0) if tem_copa_m else 2.50,
        2.50,
        "Sem desgaste no M" if not tem_copa_m else "Adv c/ foco dividido",
        5.0,
        "Atenção ao calendário M" if tem_copa_m else "Calendário livre M"
    )

    _add_feat(
        6, "Proxima_Copa_Visitante",
        "Identificador para o visitante.",
        prox_copa_v,
        "Sem desgaste no V" if not tem_copa_v else "Adv c/ foco dividido",
        2.50,
        max(0.5, 2.5 - risco_copa_v * 2.0) if tem_copa_v else 2.50,
        prox_copa_v,
        5.0,
        "Atenção ao calendário V" if tem_copa_v else "Calendário livre V"
    )

    _add_feat(
        6, "Desespero_Mandante",
        "Nível de urgência baseado em título ou rebaixamento.",
        f"{des_m:.3f}",
        f"Urgência M: {des_m:.2f}",
        min(5.0, 2.0 + des_m * 2.2),
        2.50,
        "Ref. Base: 0.25",
        5.0,
        "Must-win alto 🔥" if des_m >= 0.6 else "Pressão normal"
    )

    _add_feat(
        6, "Desespero_Visitante",
        "Nível de urgência do visitante.",
        f"{des_v:.3f}",
        "Ref. Base: 0.25",
        2.50,
        min(5.0, 2.0 + des_v * 2.2),
        f"Urgência V: {des_v:.2f}",
        5.0,
        "Must-win alto 🔥" if des_v >= 0.6 else "Pressão normal"
    )

    _add_feat(
        6, "Delta_Desespero",
        "Diferença entre os níveis de desespero.",
        f"{delta_des:+.3f}",
        f"Δ Urgência: {delta_des:+.2f}",
        min(5.0, max(0.0, 2.5 + delta_des * 2.0)),
        min(5.0, max(0.0, 2.5 - delta_des * 2.0)),
        f"Δ Urgência: {-delta_des:+.2f}",
        5.0,
        f"Gap de pressão {delta_des:+.2f}"
    )

    _add_feat(
        6, "Soberba_Mandante",
        "Risco de relaxamento do mandante (ter copa + adversário fraco).",
        f"{soberba_m:.3f} ({soberba_m:.0%})",
        f"Risco Relax. M: {soberba_m:.0%}",
        max(0.0, 2.5 - soberba_m * 2.5),
        2.50,
        "Foco Total (0%)" if soberba_m == 0 else "Favorece Zebra V",
        5.0,
        "Risco de salto alto ⚠️" if soberba_m >= 0.25 else "Focado ✅"
    )

    _add_feat(
        6, "Soberba_Visitante",
        "Risco de relaxamento do visitante.",
        f"{soberba_v:.3f} ({soberba_v:.0%})",
        "Foco Total (0%)" if soberba_v == 0 else "Favorece Casa M",
        2.50,
        max(0.0, 2.5 - soberba_v * 2.5),
        f"Risco Relax. V: {soberba_v:.0%}",
        5.0,
        "Risco de poupar ⚠️" if soberba_v >= 0.25 else "Focado ✅"
    )

    _add_feat(
        6, "Delta_Soberba",
        "Diferença de soberba entre os dois.",
        f"{delta_soberba:+.3f}",
        f"Δ Soberba: {delta_soberba:+.2f}",
        min(5.0, max(0.0, 2.5 - delta_soberba * 2.5)),
        min(5.0, max(0.0, 2.5 + delta_soberba * 2.5)),
        f"Δ Soberba: {-delta_soberba:+.2f}",
        5.0,
        "Penaliza quem relaxa mais"
    )

    # =========================================================================
    # 7. MEMÓRIA H2H (7 Features — Ponderadas por Contexto Retroativo)
    # =========================================================================
    _add_feat(
        7, "H2H_Vits_M_Casa",
        "Vitórias do mandante em casa no H2H (ponderadas por % pré-jogo, últimos 5 e reserva na época).",
        f"{h2h_vits_m_casa}V (Peso {h2h_peso_vm_casa:.2f})",
        f"{h2h_vits_m_casa}V Casa (P:{h2h_peso_vm_casa:.2f})",
        min(5.0, 2.0 + h2h_peso_vm_casa * 0.45),
        2.00,
        f"Mando de {m_nome[:10]}",
        5.0,
        f"{h2h_vits_m_casa}V (peso {h2h_peso_vm_casa:.2f} em {tot_mando}J)"
    )

    _add_feat(
        7, "H2H_Derrotas_M_Casa",
        "Derrotas do mandante em casa no H2H (desconta jogos com reserva/% baixa na época).",
        f"{h2h_derrotas_m_casa}D (Peso {h2h_peso_vv_fora:.2f})",
        f"Sofreu {h2h_derrotas_m_casa}D (P:{h2h_peso_vv_fora:.2f})",
        2.00,
        min(5.0, 2.0 + h2h_peso_vv_fora * 0.45),
        f"Impôs {h2h_derrotas_m_casa}D ao M",
        5.0,
        f"{h2h_derrotas_m_casa}D (peso {h2h_peso_vv_fora:.2f})"
    )

    _add_feat(
        7, "H2H_Vits_V_Fora",
        "Vitórias do visitante fora neste H2H (ponderadas pelo contexto da época).",
        f"{h2h_vits_v_fora}V (Peso {h2h_peso_vv_fora:.2f})",
        f"Mando de {m_nome[:10]}",
        2.00,
        min(5.0, 2.0 + h2h_peso_vv_fora * 0.45),
        f"{h2h_vits_v_fora}V Fora (P:{h2h_peso_vv_fora:.2f})",
        5.0,
        f"{h2h_vits_v_fora}V visitante (peso {h2h_peso_vv_fora:.2f})"
    )

    _add_feat(
        7, "H2H_Derrotas_V_Fora",
        "Derrotas do visitante fora neste H2H (ponderadas pelo contexto da época).",
        f"{h2h_derrotas_v_fora}D (Peso {h2h_peso_vm_casa:.2f})",
        f"Impôs {h2h_derrotas_v_fora}D ao V",
        min(5.0, 2.0 + h2h_peso_vm_casa * 0.45),
        2.00,
        f"Sofreu {h2h_derrotas_v_fora}D (P:{h2h_peso_vm_casa:.2f})",
        5.0,
        f"{h2h_derrotas_v_fora}D visitante (peso {h2h_peso_vm_casa:.2f})"
    )

    taxa_emp_mando = (
        (h2h_peso_emp_mando / h2h_peso_tot_mando)
        if h2h_peso_tot_mando > 0
        else ((h2h_empates / tot_mando) if tot_mando > 0 else 0.0)
    )
    _add_feat(
        7, "H2H_Empates_H2H",
        "Empates históricos nesse mando ponderados por contexto (% na época e provável reserva).",
        f"{h2h_empates}E ({taxa_emp_mando:.0%} pond.)",
        f"{h2h_empates}E (P:{h2h_peso_emp_mando:.2f})",
        2.50,
        2.50,
        f"{h2h_empates}E em {tot_mando}J",
        5.0,
        f"Tendência de empate ({taxa_emp_mando:.0%})" if taxa_emp_mando >= 0.35 else "Normal"
    )

    _add_feat(
        7, "H2H_Taxa_Vits_M",
        "Taxa de vitórias do mandante no H2H ponderada por dificuldade prévia, % pré-jogo e reservas.",
        f"{h2h_taxa_vits_m:.1%} ({h2h_taxa_vits_m:.3f})",
        f"Taxa Pond. M: {h2h_taxa_vits_m:.1%}",
        h2h_taxa_vits_m * 5.0,
        max(0.0, (1.0 - h2h_taxa_vits_m) * 5.0),
        f"Taxa Não-Vit M: {(1.0 - h2h_taxa_vits_m):.1%}",
        5.0,
        f"Total H2H: {tot_geral}J (peso méd. {h2h_peso_medio:.2f}x)" if tot_geral > 0 else "Sem H2H prévio"
    )

    _add_feat(
        7, "H2H_Aproveitamento_M",
        "Aproveitamento H2H com time-decay + peso retroativo (últimos 5, % na época e risco reserva).",
        f"{h2h_aprov_m:.1%} ({h2h_aprov_m:.3f})",
        f"Aprov. Pond. M: {h2h_aprov_m:.1%}",
        h2h_aprov_m * 5.0,
        max(0.0, (1.0 - h2h_aprov_m) * 5.0),
        f"Aprov. Pond. V: {(1.0 - h2h_aprov_m):.1%}",
        5.0,
        "Recência + contexto retroativo"
    )

    # ── Consolidação por Categoria e Geral ────────────────────────────────
    resumo_categorias = []
    for idx_c, nome_c in enumerate(CATEGORIAS_FEATURES_IA, start=1):
        feats_c = [f for f in lista_features if f['categoria_num'] == idx_c]
        pm_c = round(sum(f['pts_m'] for f in feats_c), 2)
        pv_c = round(sum(f['pts_v'] for f in feats_c), 2)
        resumo_categorias.append({
            'categoria_num': idx_c,
            'categoria': nome_c,
            'qtd_features': len(feats_c),
            'pts_m': pm_c,
            'pts_v': pv_c,
            'diff': round(pm_c - pv_c, 2),
        })

    total_pts_m = round(sum(f['pts_m'] for f in lista_features), 2)
    total_pts_v = round(sum(f['pts_v'] for f in lista_features), 2)
    soma_total = total_pts_m + total_pts_v
    pct_score_m = (total_pts_m / soma_total) if soma_total > 0 else 0.5
    pct_score_v = (total_pts_v / soma_total) if soma_total > 0 else 0.5
    diff_total = round(total_pts_m - total_pts_v, 2)

    vits_feat_m = sum(1 for f in lista_features if f['vencedor'] == 'M')
    vits_feat_v = sum(1 for f in lista_features if f['vencedor'] == 'V')
    emp_feat = sum(1 for f in lista_features if f['vencedor'] == 'E')

    return {
        'features': lista_features,
        'categorias': CATEGORIAS_FEATURES_IA,
        'resumo_categorias': resumo_categorias,
        'total_features': len(lista_features),
        'total_pts_m': total_pts_m,
        'total_pts_v': total_pts_v,
        'pct_score_m': pct_score_m,
        'pct_score_v': pct_score_v,
        'diff_total': diff_total,
        'vits_feat_m': vits_feat_m,
        'vits_feat_v': vits_feat_v,
        'emp_feat': emp_feat,
    }


NOMES_42_FEATURES = [
    "Rodada", "Eh_Serie_B", "É_Clássico",
    "Posicao_Mandante", "Posicao_Visitante", "Diferenca_Posicao", "Equilibrio_Posicao", "Jogo_de_6_Pontos",
    "Media_GM_Casa", "Media_GS_Casa", "Media_GM_Fora", "Media_GS_Fora",
    "Saldo_Gols_Casa_Mandante", "Saldo_Gols_Fora_Visitante",
    "Saldo_Ultimos_5_Casa_Mandante", "Saldo_Ultimos_5_Fora_Visitante",
    "Forca_Atk_M", "Forca_Def_V", "Sinal_Dominio", "Soma_Forca_Atk_Def",
    "Produto_Forca_Atk_Def", "Diferenca_Forca_Atk_Def",
    "Sequencia_5_Mandante", "Sequencia_5_Visitante", "Momentum_M", "Momentum_V", "Delta_Momentum",
    "Proxima_Copa_Mandante", "Proxima_Copa_Visitante",
    "Desespero_Mandante", "Desespero_Visitante", "Delta_Desespero",
    "Soberba_Mandante", "Soberba_Visitante", "Delta_Soberba",
    "H2H_Vits_M_Casa", "H2H_Derrotas_M_Casa", "H2H_Vits_V_Fora", "H2H_Derrotas_V_Fora",
    "H2H_Empates_H2H", "H2H_Taxa_Vits_M", "H2H_Aproveitamento_M",
]


def _vetorizar_42_features_numericas(
    rodada: int, eh_serie_b: int, eh_classico: int,
    pos_m: int, pos_v: int,
    media_gm_casa: float, media_gs_casa: float, media_gm_fora: float, media_gs_fora: float,
    sg_casa_m: int, sg_fora_v: int, saldo_5_m: int, saldo_5_v: int,
    aprov_seq_m: float, aprov_seq_v: float, mom_m: float, mom_v: float,
    risco_copa_m: float, risco_copa_v: float,
    des_m: float, des_v: float, soberba_m: float, soberba_v: float,
    h2h_peso_vm_casa: float, h2h_peso_vv_fora: float, h2h_peso_emp_mando: float,
    h2h_taxa_vits_m: float, h2h_aprov_m: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    Calcula os vetores exatos (pts_home[42], pts_away[42], bruto_norm[42]) usando a mesma
    escala oficial das 42 features de `avaliar_features_ia`.
    """
    tem_tab = (pos_m > 0 and pos_v > 0)
    diff_pos = abs(pos_m - pos_v) if tem_tab else 0
    equil_pos = 1 if (tem_tab and diff_pos <= 3) else 0
    jogo6 = 1 if (tem_tab and diff_pos <= 4) else 0
    gap_sinal = (pos_v - pos_m) if tem_tab else 0

    atk_m = media_gm_casa / 1.3
    def_v = media_gs_fora / 1.3
    sinal_dom = atk_m * def_v
    soma_forca = atk_m + def_v
    prod_forca = sinal_dom
    diff_forca = abs(atk_m - def_v)
    gap_atk_def = atk_m - def_v
    inv_dom = (1.0 / max(0.25, sinal_dom)) if sinal_dom > 0 else 1.0

    delta_mom = mom_m - mom_v
    delta_des = des_m - des_v
    delta_sob = soberba_m - soberba_v
    tem_copa_m = risco_copa_m > 0.05
    tem_copa_v = risco_copa_v > 0.05

    pts_pos_m = max(0.5, (21 - min(pos_m, 20)) * 0.25) if pos_m > 0 else 2.50
    pts_pos_v = max(0.5, (21 - min(pos_v, 20)) * 0.25) if pos_v > 0 else 2.50
    pts_pos_ref = 2.63

    tot_p_mando = h2h_peso_vm_casa + h2h_peso_vv_fora + h2h_peso_emp_mando
    taxa_emp_mando = (h2h_peso_emp_mando / tot_p_mando) if tot_p_mando > 0 else 0.0

    pm = np.array([
        # 1. Contexto (3)
        2.50 + (0.25 if rodada >= 30 else 0.0),
        3.00 if eh_serie_b == 1 else 2.50,
        2.50 if eh_classico == 1 else 3.00,
        # 2. Tabela (5)
        pts_pos_m,
        pts_pos_ref if pos_v > 0 else 2.50,
        min(5.0, max(0.0, 2.5 + gap_sinal * 0.15)),
        2.50,
        2.80 if jogo6 == 1 else 2.50,
        # 3. Gols (8)
        min(5.0, media_gm_casa * 2.0),
        max(0.0, min(5.0, (2.0 - media_gs_casa) * 2.2)),
        2.00,
        min(5.0, media_gs_fora * 2.0),
        min(5.0, max(0.0, 2.5 + sg_casa_m * 0.20)),
        2.50,
        min(5.0, max(0.0, 2.5 + saldo_5_m * 0.35)),
        2.50,
        # 4. Força Relativa (6)
        min(5.0, max(0.5, atk_m * 2.5)),
        min(5.0, max(0.5, def_v * 2.5)),
        min(5.0, max(0.5, sinal_dom * 2.5)),
        min(5.0, max(0.5, soma_forca * 1.25)),
        min(5.0, max(0.5, prod_forca * 2.5)),
        min(5.0, max(0.5, 2.5 + gap_atk_def * 1.5)),
        # 5. Momentum (5)
        aprov_seq_m * 5.0,
        2.50,
        (mom_m / 3.0) * 5.0,
        2.50,
        min(5.0, max(0.0, 2.5 + delta_mom * 1.25)),
        # 6. Psicológico & Copas (8)
        max(0.5, 2.5 - risco_copa_m * 2.0) if tem_copa_m else 2.50,
        2.50,
        min(5.0, 2.0 + des_m * 2.2),
        2.50,
        min(5.0, max(0.0, 2.5 + delta_des * 2.0)),
        max(0.0, 2.5 - soberba_m * 2.5),
        2.50,
        min(5.0, max(0.0, 2.5 - delta_sob * 2.5)),
        # 7. Memória H2H (7)
        min(5.0, 2.0 + h2h_peso_vm_casa * 0.45),
        2.00,
        2.00,
        min(5.0, 2.0 + h2h_peso_vm_casa * 0.45),
        2.50,
        h2h_taxa_vits_m * 5.0,
        h2h_aprov_m * 5.0,
    ], dtype=np.float64)

    pv = np.array([
        # 1. Contexto (3)
        2.00,
        2.00 if eh_serie_b == 1 else 2.50,
        2.50 if eh_classico == 1 else 2.00,
        # 2. Tabela (5)
        pts_pos_ref if pos_m > 0 else 2.50,
        pts_pos_v,
        min(5.0, max(0.0, 2.5 - gap_sinal * 0.15)),
        2.50,
        2.50,
        # 3. Gols (8)
        2.60,
        min(5.0, media_gs_casa * 2.2),
        min(5.0, media_gm_fora * 2.0),
        max(0.0, min(5.0, (2.2 - media_gs_fora) * 2.0)),
        2.50,
        min(5.0, max(0.0, 2.5 + sg_fora_v * 0.20)),
        2.50,
        min(5.0, max(0.0, 2.5 + saldo_5_v * 0.35)),
        # 4. Força Relativa (6)
        2.50,
        min(5.0, max(0.5, (2.0 - min(def_v, 1.8)) * 2.5)),
        min(5.0, max(0.5, inv_dom * 2.5)),
        min(5.0, max(0.5, (4.0 - min(soma_forca, 3.6)) * 1.25)),
        min(5.0, max(0.5, (2.0 - min(prod_forca, 1.8)) * 2.5)),
        min(5.0, max(0.5, 2.5 - gap_atk_def * 1.5)),
        # 5. Momentum (5)
        2.50,
        aprov_seq_v * 5.0,
        2.50,
        (mom_v / 3.0) * 5.0,
        min(5.0, max(0.0, 2.5 - delta_mom * 1.25)),
        # 6. Psicológico & Copas (8)
        2.50,
        max(0.5, 2.5 - risco_copa_v * 2.0) if tem_copa_v else 2.50,
        2.50,
        min(5.0, 2.0 + des_v * 2.2),
        min(5.0, max(0.0, 2.5 - delta_des * 2.0)),
        2.50,
        max(0.0, 2.5 - soberba_v * 2.5),
        min(5.0, max(0.0, 2.5 + delta_sob * 2.5)),
        # 7. Memória H2H (7)
        2.00,
        min(5.0, 2.0 + h2h_peso_vv_fora * 0.45),
        min(5.0, 2.0 + h2h_peso_vv_fora * 0.45),
        2.00,
        2.50,
        max(0.0, (1.0 - h2h_taxa_vits_m) * 5.0),
        max(0.0, (1.0 - h2h_aprov_m) * 5.0),
    ], dtype=np.float64)

    bruto_norm = np.array([
        rodada / 38.0, float(eh_serie_b), float(eh_classico),
        pos_m / 20.0, pos_v / 20.0, diff_pos / 20.0, float(equil_pos), float(jogo6),
        media_gm_casa / 2.5, media_gs_casa / 2.5, media_gm_fora / 2.5, media_gs_fora / 2.5,
        sg_casa_m / 15.0, sg_fora_v / 15.0, saldo_5_m / 8.0, saldo_5_v / 8.0,
        atk_m, def_v, sinal_dom, soma_forca / 2.0, prod_forca, diff_forca,
        aprov_seq_m, aprov_seq_v, mom_m / 3.0, mom_v / 3.0, delta_mom / 3.0,
        risco_copa_m, risco_copa_v, des_m, des_v, delta_des, soberba_m, soberba_v, delta_sob,
        min(1.0, h2h_peso_vm_casa / 6.0), min(1.0, h2h_peso_vv_fora / 6.0),
        min(1.0, h2h_peso_vv_fora / 6.0), min(1.0, h2h_peso_vm_casa / 6.0),
        taxa_emp_mando, h2h_taxa_vits_m, h2h_aprov_m,
    ], dtype=np.float64)

    return pm, pv, bruto_norm


def _coluna_prevista_ia(pct_m: float, pct_e: float, pct_v: float, limiar_emp: float = 0.035) -> str:
    """Converte probabilidades (M, E, V) na coluna seca prevista ('1', 'X' ou '2')."""
    if pct_e >= pct_m and pct_e >= pct_v:
        return 'X'
    if abs(pct_m - pct_v) <= limiar_emp and pct_e >= 0.27:
        return 'X'
    return '1' if pct_m >= pct_v else '2'


def _duplo_previsto_ia(pct_m: float, pct_e: float, pct_v: float) -> set:
    """Retorna as 2 colunas mais prováveis (proteção Duplo Loteca: 1X, X2 ou 12)."""
    pares = sorted([('1', pct_m), ('X', pct_e), ('2', pct_v)], key=lambda x: x[1], reverse=True)
    return {pares[0][0], pares[1][0]}


def _classificar_favorito_zebra(pct_m: float, pct_v: float) -> tuple[str, str]:
    """Classifica favoritismo e risco de zebra com os mesmos limiares oficiais."""
    if pct_m >= pct_v + 0.18:
        fav = "Mandante"
        zeb = "Visitante (Zebra Alta)" if pct_v < 0.20 else "Visitante (Possível)"
    elif pct_v >= pct_m + 0.15:
        fav = "Visitante"
        zeb = "Mandante (Zebra)" if pct_m < 0.22 else "Mandante (Possível)"
    else:
        fav = "Equilibrado / Aberto"
        zeb = "Baixo (Jogo Pareio)"
    return fav, zeb


def recomendar_palpite_loteca_ia(
    pct_m: float,
    pct_e: float,
    pct_v: float,
    m_nome: str = "Mandante",
    v_nome: str = "Visitante",
    risco_soberba: float = 0.0,
) -> dict:
    """
    Determina a recomendação tática da IA para o volante (Seco vs Duplo / alerta de Triplo)
    e indica explicitamente ONDE jogar o duplo:
      - 'Casa ou Empate' [1X]
      - 'Fora ou Empate' [X2]
      - 'Casa ou Fora'   [12]
    sempre maximizando a probabilidade combinada de cobertura.
    """
    pm = float(pct_m)
    pe = float(pct_e)
    pv = float(pct_v)
    tot = pm + pe + pv
    if tot > 0:
        pm, pe, pv = pm / tot, pe / tot, pv / tot

    # Cobertura exata dos 3 duplos possíveis
    opcoes_duplo = [
        ('1X', 'Casa ou Empate', f"{m_nome} ou Empate", pm + pe),
        ('X2', 'Fora ou Empate', f"{v_nome} ou Empate", pv + pe),
        ('12', 'Casa ou Fora',   f"{m_nome} ou {v_nome}", pm + pv),
    ]
    opcoes_duplo.sort(key=lambda x: x[3], reverse=True)
    cod_duplo, onde_duplo, nomes_duplo, cob_duplo = opcoes_duplo[0]

    # Coluna individual líder (seco de maior probabilidade)
    opcoes_seco = [
        ('1', f"Casa [1] ({m_nome})", pm),
        ('X', "Empate [X] (Coluna do Meio)", pe),
        ('2', f"Fora [2] ({v_nome})", pv),
    ]
    opcoes_seco.sort(key=lambda x: x[2], reverse=True)
    cod_seco, rotulo_seco, prob_lider = opcoes_seco[0]
    margem_1_para_2 = prob_lider - opcoes_seco[1][2]
    dispersao_max_min = prob_lider - opcoes_seco[2][2]

    # Critério para a IA pedir Duplo vs confiar em Seco
    seco_confiavel = (
        (cod_seco == '1' and pm >= 0.53 and margem_1_para_2 >= 0.19 and risco_soberba < 0.40)
        or (cod_seco == '2' and pv >= 0.51 and margem_1_para_2 >= 0.18 and risco_soberba < 0.40)
    )
    quer_duplo = not seco_confiavel
    alerta_triplo = (dispersao_max_min <= 0.08)

    if quer_duplo:
        acao_principal = f"DUPLO: {onde_duplo.upper()} [{cod_duplo}]"
        resumo_curto = (
            f"🎯 PALPITE IA: JOGAR DUPLO ➔ {onde_duplo.upper()} [{cod_duplo}]  "
            f"({nomes_duplo} • Cobre {cob_duplo:.1%})"
        )
        if alerta_triplo:
            complemento = f"Jogo super parelho (candidato a Triplo [1X2]); no Duplo ir de {onde_duplo} [{cod_duplo}]"
        else:
            complemento = f"Se for obrigado a ir Seco: {rotulo_seco} ({prob_lider:.1%})"
    else:
        acao_principal = f"SECO: {rotulo_seco}"
        resumo_curto = (
            f"🎯 PALPITE IA: SECO ➔ {rotulo_seco} ({prob_lider:.1%})"
        )
        complemento = f"Se quiser proteger c/ Duplo: {onde_duplo} [{cod_duplo}] ({nomes_duplo} • {cob_duplo:.1%})"

    return {
        'quer_duplo': quer_duplo,
        'alerta_triplo': alerta_triplo,
        'codigo_duplo': cod_duplo,
        'onde_duplo': onde_duplo,
        'nomes_duplo': nomes_duplo,
        'cobertura_duplo': round(cob_duplo, 4),
        'codigo_seco': cod_seco,
        'seco_lider': rotulo_seco,
        'prob_lider': round(prob_lider, 4),
        'acao_principal': acao_principal,
        'resumo_curto': resumo_curto,
        'complemento': complemento,
    }


def calibrar_ia_confronto_h2h(
    jogo_atual,
    h2h_passado: dict,
    ctx_m: dict = None,
    ctx_v: dict = None,
) -> dict:
    """
    Executa backtest histórico e calibra os pesos das 42 features especificamente para o
    confronto entre Mandante e Visitante (usando APENAS jogos estritamente anteriores ao jogo_atual,
    sem qualquer data leakage da partida atual):
      - Mede quantos jogos passados a IA Base acertou vs quantos a IA Ajustada (42 features) acerta.
      - Ajusta os pesos/sinais/vieses das 42 features para maximizar a precisão nos confrontos
        anteriores entre esses 2 clubes e projeta as probabilidades calibradas para a partida atual.
    """
    m_nome = str(jogo_atual.get('Time da Casa', 'Mandante')).strip()
    v_nome = str(jogo_atual.get('Time Visitante', 'Visitante')).strip()
    m_canon = canonicalizar_nome_time(m_nome)
    v_canon = canonicalizar_nome_time(v_nome)

    def _sf(val, default=0.0):
        try:
            if val is None or (pd.isna(val) if 'pd' in globals() else False):
                return default
            return float(val)
        except Exception:
            return default

    def _si(val, default=0):
        try:
            if val is None or (pd.isna(val) if 'pd' in globals() else False):
                return default
            return int(float(val))
        except Exception:
            return default

    prob_m_base = _sf(jogo_atual.get('Prob_Vit_M', 0.44), 0.44)
    prob_e_base = _sf(jogo_atual.get('Prob_Emp', 0.28), 0.28)
    prob_v_base = _sf(jogo_atual.get('Prob_Vit_V', 0.28), 0.28)
    fav_base, zeb_base = _classificar_favorito_zebra(prob_m_base, prob_v_base)

    jogos_brutos = (h2h_passado or {}).get('jogos', [])
    dt_atual = jogo_atual.get('Data_Datetime')
    if dt_atual is not None and not pd.isna(dt_atual):
        dt_lim = pd.Timestamp(dt_atual).to_pydatetime()
        jogos_validos = [j for j in jogos_brutos if j.get('data') is None or j['data'] < dt_lim]
    else:
        jogos_validos = list(jogos_brutos)

    jogos_cron = list(reversed(jogos_validos))
    N = len(jogos_cron)

    if N == 0:
        return {
            'tem_historico': False,
            'total_passado': 0,
            'acertos_base': 0,
            'acertos_ajustada': 0,
            'acertos_duplo': 0,
            'taxa_base': 0.0,
            'taxa_ajustada': 0.0,
            'taxa_duplo': 0.0,
            'pesos_42': [1.0] * 42,
            'sinais_42': [1.0] * 42,
            'vies_42': [0.0] * 42,
            'pct_m': prob_m_base,
            'pct_e': prob_e_base,
            'pct_v': prob_v_base,
            'favorito': fav_base,
            'zebra': zeb_base,
            'top_features': [],
        }

    # ── 1. Extrair vetor de 42 features pré-jogo de cada confronto histórico (k = 0..N-1) ──
    D_list = []       # Diferenciais (pts_M_atual - pts_V_atual) [42]
    R_list = []       # Valores brutos normalizados [42]
    mando_list = []   # +1.0 se M_atual jogou em casa, -1.0 se M_atual jogou fora
    y_list = []       # Resultado sob ótica (M_atual, Empate, V_atual): 0, 1, 2
    col_real_list = []
    pesos_amostra = []
    acertos_base = 0

    # Acumuladores H2H estritamente anteriores a cada jogo j_k
    mando_acum = {}   # (home, away) -> [p_vh, p_dh, p_eh]
    p_vits_time = {m_canon: 0.0, v_canon: 0.0}
    p_emp_par = 0.0
    hist_ant = []     # (dt, home, gm, gv, peso_ctx)

    for idx_k, jk in enumerate(jogos_cron):
        hk = jk['mandante']
        ak = jk['visitante']
        gmk = int(jk.get('gols_m', 0))
        gvk = int(jk.get('gols_v', 0))
        dtk = jk.get('data')
        p_ctx_k = float(jk.get('peso_contexto_h2h', 1.0))
        res_hk = float(jk.get('chance_reserva_m', 0.0))
        res_ak = float(jk.get('chance_reserva_v', 0.0))

        f42 = jk.get('_f42')
        if f42 is not None:
            (
                rod_k, sb_k, cls_k, pos_hk, pos_ak,
                gmc_k, gsc_k, gmf_k, gsf_k,
                sgc_k, sgf_k, s5c_k, s5f_k,
                ap5_hk, ap5_ak, mom_hk, mom_ak,
            ) = f42
        else:
            rod_k, sb_k, cls_k, pos_hk, pos_ak = 15, 0, 0, 10, 10
            gmc_k, gsc_k, gmf_k, gsf_k = 1.25, 1.00, 1.00, 1.25
            sgc_k = sgf_k = s5c_k = s5f_k = 0
            ap5_hk = ap5_ak = 0.50
            mom_hk = mom_ak = 1.50

        des_hk = calcular_desespero(pos_hk, rod_k)
        des_ak = calcular_desespero(pos_ak, rod_k)
        sob_hk = calcular_soberba(res_hk, pos_hk, pos_ak, mom_hk, mom_ak)
        sob_ak = calcular_soberba(res_ak, pos_ak, pos_hk, mom_ak, mom_hk)

        # H2H acumulado ANTES de j_k (sob ótica de hk em casa contra ak)
        ma_k = mando_acum.get((hk, ak), [0.0, 0.0, 0.0])
        p_vh_k, p_dh_k, p_eh_k = ma_k[0], ma_k[1], ma_k[2]
        p_tot_ant = p_vits_time.get(hk, 0.0) + p_vits_time.get(ak, 0.0) + p_emp_par
        if p_tot_ant > 0:
            duv_k = max(0.0, 1.0 - p_tot_ant)
            taxa_hk = (p_vits_time.get(hk, 0.0) + duv_k * 0.5) / (p_tot_ant + duv_k)
        else:
            taxa_hk = 0.50

        soma_pts_d = 0.0
        soma_pes_d = 0.0
        for idx_a, (dta, ha, gma, gva, pca) in enumerate(reversed(hist_ant)):
            if dtk is not None and dta is not None:
                anos_a = max(0.0, (dtk - dta).days / 365.25)
                pt_a = float(np.exp(-0.12 * anos_a))
            else:
                pt_a = 0.88 ** idx_a
            if ha == hk:
                pj_a = pt_a * 1.25 * pca
                pts_a = 1.0 if gma > gva else (0.0 if gva > gma else (1.0 / 3.0))
            else:
                pj_a = pt_a * 0.85 * pca
                pts_a = 1.0 if gva > gma else (0.0 if gma > gva else (1.0 / 3.0))
            soma_pts_d += pts_a * pj_a
            soma_pes_d += pj_a
        aprov_hk = (soma_pts_d + 1.0) / (soma_pes_d + 2.0)

        # Avaliação da IA Base na época de j_k
        probs_bk = estimar_probabilidades(
            mom_m=mom_hk, mom_v=mom_ak, atk_m=gmc_k, def_v=gsf_k,
            h2h_taxa_m=taxa_hk, classico=cls_k, risco_copa=max(res_hk, res_ak),
            pos_m=pos_hk, pos_v=pos_ak, saldo_5_m=s5c_k, saldo_5_v=s5f_k,
            des_m=des_hk, des_v=des_ak, soberba_m=sob_hk, soberba_v=sob_ak,
            h2h_aprov_m=aprov_hk, eh_serie_b=sb_k, h2h_peso_total=p_tot_ant,
        )
        col_real_k = '1' if gmk > gvk else ('2' if gvk > gmk else 'X')
        col_base_k = _coluna_prevista_ia(probs_bk['pct_m'], probs_bk['pct_e'], probs_bk['pct_v'])
        if col_base_k == col_real_k:
            acertos_base += 1
        col_real_list.append(col_real_k)

        pm_k, pv_k, rn_k = _vetorizar_42_features_numericas(
            rod_k, sb_k, cls_k, pos_hk, pos_ak,
            gmc_k, gsc_k, gmf_k, gsf_k,
            sgc_k, sgf_k, s5c_k, s5f_k,
            ap5_hk, ap5_ak, mom_hk, mom_ak,
            res_hk, res_ak, des_hk, des_ak, sob_hk, sob_ak,
            p_vh_k, p_dh_k, p_eh_k, taxa_hk, aprov_hk,
        )

        # Alinhar sempre ao referencial (M_atual vs V_atual)
        if hk == m_canon:
            D_list.append(pm_k - pv_k)
            R_list.append(rn_k)
            mando_list.append(1.0)
            y_list.append(0 if gmk > gvk else (1 if gmk == gvk else 2))
        else:
            D_list.append(pv_k - pm_k)
            R_list.append(rn_k)
            mando_list.append(-1.0)
            y_list.append(0 if gvk > gmk else (1 if gmk == gvk else 2))

        recencia_k = 0.65 + 0.35 * ((idx_k + 1) / N)
        pesos_amostra.append(p_ctx_k * recencia_k)

        # Atualizar acumuladores H2H pós-j_k para o próximo confronto
        ent_ma = mando_acum.setdefault((hk, ak), [0.0, 0.0, 0.0])
        if gmk > gvk:
            ent_ma[0] += p_ctx_k
            p_vits_time[hk] = p_vits_time.get(hk, 0.0) + p_ctx_k
        elif gvk > gmk:
            ent_ma[1] += p_ctx_k
            p_vits_time[ak] = p_vits_time.get(ak, 0.0) + p_ctx_k
        else:
            ent_ma[2] += p_ctx_k
            p_emp_par += p_ctx_k
        hist_ant.append((dtk, hk, gmk, gvk, p_ctx_k))

    # ── 2. Vetorizar o jogo_atual na mesma base exata de 42 features ──
    fase_fmt = str(jogo_atual.get('Fase_Formatada', '') or '')
    rod_at = _si(jogo_atual.get('Rodada', None), extrair_numero_rodada(jogo_atual.get('Rodada'), fase_fmt))
    if rod_at <= 0:
        rod_at = extrair_numero_rodada(None, fase_fmt)
    sb_at = _si(jogo_atual.get('Eh_Serie_B', 0), 0)
    cls_at = _si(jogo_atual.get('É_Clássico', 0), 0)
    pos_m_at = _si(jogo_atual.get('Posicao_Mandante', 0), 0)
    pos_v_at = _si(jogo_atual.get('Posicao_Visitante', 0), 0)
    atk_at = _sf(jogo_atual.get('Forca_Atk_M', 1.0), 1.0)
    def_at = _sf(jogo_atual.get('Forca_Def_V', 1.0), 1.0)
    gmc_at = _sf(jogo_atual.get('Media_GM_Casa', atk_at * 1.3), atk_at * 1.3)
    gsc_at = _sf(jogo_atual.get('Media_GS_Casa', 1.0), 1.0)
    gmf_at = _sf(jogo_atual.get('Media_GM_Fora', 1.0), 1.0)
    gsf_at = _sf(jogo_atual.get('Media_GS_Fora', def_at * 1.3), def_at * 1.3)
    sgc_at = _si(jogo_atual.get('Saldo_Gols_Casa_Mandante', jogo_atual.get('Saldo_5_M', 0)), 0)
    sgf_at = _si(jogo_atual.get('Saldo_Gols_Fora_Visitante', jogo_atual.get('Saldo_5_V', 0)), 0)
    s5c_at = _si(jogo_atual.get('Saldo_Ultimos_5_Casa_Mandante', jogo_atual.get('Saldo_5_M', 0)), 0)
    s5f_at = _si(jogo_atual.get('Saldo_Ultimos_5_Fora_Visitante', jogo_atual.get('Saldo_5_V', 0)), 0)
    ap5_m_at, _ = _pontuar_sequencia(str(jogo_atual.get('Sequencia_5_Mandante', jogo_atual.get('Seq_5_M', '-')) or '-'))
    ap5_v_at, _ = _pontuar_sequencia(str(jogo_atual.get('Sequencia_5_Visitante', jogo_atual.get('Seq_5_V', '-')) or '-'))
    mom_m_at = _sf(jogo_atual.get('Momentum_M', 1.5), 1.5)
    mom_v_at = _sf(jogo_atual.get('Momentum_V', 1.5), 1.5)
    rc_m_at = ctx_m.get('risco_soberba', 0.0) if ctx_m else _sf(jogo_atual.get('Risco_Soberba', 0.0), 0.0)
    rc_v_at = ctx_v.get('risco_soberba', 0.0) if ctx_v else 0.0
    des_m_at = _sf(jogo_atual.get('Desespero_Mandante', 0.0), 0.0)
    des_v_at = _sf(jogo_atual.get('Desespero_Visitante', 0.0), 0.0)
    sob_m_at = _sf(jogo_atual.get('Soberba_Mandante', calcular_soberba(rc_m_at, pos_m_at, pos_v_at, mom_m_at, mom_v_at)), 0.0)
    sob_v_at = _sf(jogo_atual.get('Soberba_Visitante', calcular_soberba(rc_v_at, pos_v_at, pos_m_at, mom_v_at, mom_m_at)), 0.0)

    p_vm_at = _sf(jogo_atual.get('H2H_Peso_Vits_M_Casa', h2h_passado.get('peso_vits_m_mando', 0.0)), 0.0)
    p_vv_at = _sf(jogo_atual.get('H2H_Peso_Derrotas_M_Casa', h2h_passado.get('peso_vits_v_mando', 0.0)), 0.0)
    p_em_at = _sf(jogo_atual.get('H2H_Peso_Empates_H2H', h2h_passado.get('peso_empates_mando', 0.0)), 0.0)
    tx_at = _sf(jogo_atual.get('H2H_Taxa_Vits_M', h2h_passado.get('taxa_m_geral', 0.5)), 0.5)
    ap_h2h_at = _sf(jogo_atual.get('H2H_Aproveitamento_M', h2h_passado.get('aproveitamento_m', 0.5)), 0.5)

    pm_at, pv_at, rn_at = _vetorizar_42_features_numericas(
        rod_at, sb_at, cls_at, pos_m_at, pos_v_at,
        gmc_at, gsc_at, gmf_at, gsf_at,
        sgc_at, sgf_at, s5c_at, s5f_at,
        ap5_m_at, ap5_v_at, mom_m_at, mom_v_at,
        rc_m_at, rc_v_at, des_m_at, des_v_at, sob_m_at, sob_v_at,
        p_vm_at, p_vv_at, p_em_at, tx_at, ap_h2h_at,
    )
    d_at = pm_at - pv_at

    # ── 3. Aprender os pesos ajustados das 42 features p/ este confronto ──
    D_mat = np.vstack(D_list)                           # (N, 42)
    R_mat = np.vstack(R_list)                           # (N, 42)
    mando_vec = np.array(mando_list, dtype=np.float64)  # (N,)
    y_arr = np.array(y_list, dtype=np.int64)            # (N,)
    w_samp = np.array(pesos_amostra, dtype=np.float64)  # (N,)
    w_samp = w_samp / max(1e-6, np.mean(w_samp))

    mu_D = np.mean(D_mat, axis=0)
    sd_D = np.maximum(0.22, np.std(D_mat, axis=0))
    mu_R = np.mean(R_mat, axis=0)
    sd_R = np.maximum(0.12, np.std(R_mat, axis=0))

    ZD = (D_mat - mu_D) / sd_D
    ZR = (R_mat - mu_R) / sd_R
    zd_at = np.clip((d_at - mu_D) / sd_D, -4.0, 4.0)
    zr_at = np.clip((rn_at - mu_R) / sd_R, -4.0, 4.0)

    Y_oh = np.zeros((N, 3), dtype=np.float64)
    Y_oh[np.arange(N), y_arr] = 1.0

    # Ridge multiclasse sobre [ZD, ZR, |ZD|, mando, 1] para medir poder discriminativo real de cada feature
    B_lin = np.hstack([ZD, ZR, np.abs(ZD), mando_vec[:, None], np.ones((N, 1))])
    sw = np.sqrt(w_samp)[:, None]
    Bw = B_lin * sw
    Yw = Y_oh * sw
    lam_lin = max(1.8, N * 0.06)
    reg_mat = lam_lin * np.eye(B_lin.shape[1])
    reg_mat[-1, -1] = 0.05
    Theta_lin = np.linalg.solve(Bw.T @ Bw + reg_mat, Bw.T @ Yw)  # (128, 3)

    imp_42 = (
        np.linalg.norm(Theta_lin[0:42, :], axis=1)
        + 0.70 * np.linalg.norm(Theta_lin[42:84, :], axis=1)
        + 0.50 * np.linalg.norm(Theta_lin[84:126, :], axis=1)
    )
    if np.max(imp_42) > 1e-6:
        imp_norm = imp_42 / np.mean(imp_42)
        pesos_42 = np.clip(0.45 + 0.55 * imp_norm, 0.35, 2.40)
        pesos_42 = pesos_42 / np.mean(pesos_42)
    else:
        pesos_42 = np.ones(42, dtype=np.float64)

    # Sinais direcionais e vieses suaves por feature quando uma feature atuou invertida/assimétrica no duelo
    sinais_42 = np.ones(42, dtype=np.float64)
    y_dir = ((y_arr == 0).astype(np.float64) - (y_arr == 2).astype(np.float64))
    if N >= 4 and np.std(y_dir) > 0.15:
        y_dir_c = y_dir - np.mean(y_dir)
        denom_y = np.linalg.norm(y_dir_c)
        for f_idx in range(42):
            df_c = D_mat[:, f_idx] - np.mean(D_mat[:, f_idx])
            n_df = np.linalg.norm(df_c)
            if n_df > 0.35 and denom_y > 0:
                corr_f = float(np.dot(df_c, y_dir_c) / (n_df * denom_y))
                if corr_f < -0.28:
                    sinais_42[f_idx] = -0.65

    # ── 4. Classificador Multi-Escala (Linear + RBF Amplo + RBF Fino) no espaço das 42 Features Ajustadas ──
    w_sq = np.sqrt(pesos_42)[None, :]
    Phi_h = np.hstack([
        ZD * w_sq,
        ZR * w_sq * 0.85,
        np.abs(ZD) * w_sq * 0.65,
        mando_vec[:, None] * 1.15,
        (np.arange(N, dtype=np.float64)[:, None] / max(1.0, float(N))) * 0.35,
    ])
    Phi_a = np.hstack([
        zd_at[None, :] * w_sq,
        zr_at[None, :] * w_sq * 0.85,
        np.abs(zd_at)[None, :] * w_sq * 0.65,
        np.array([[1.15, 0.35]]),
    ])

    sq_norms_h = np.sum(Phi_h ** 2, axis=1)
    dist2_hh = np.maximum(0.0, sq_norms_h[:, None] + sq_norms_h[None, :] - 2.0 * (Phi_h @ Phi_h.T))
    vals_pos = dist2_hh[dist2_hh > 1e-6]
    med_d2 = float(np.median(vals_pos)) if vals_pos.size > 0 else 25.0
    sig_wide = max(2.0, 0.70 * med_d2)

    K_lin_hh = (Phi_h @ Phi_h.T) / 42.0
    K_wide_hh = np.exp(-dist2_hh / sig_wide)

    # Seleciona a maior largura de banda (mais suave/generalizável) que acerta quase todos os confrontos (~90%-96%)
    melhor_acertos = -1
    melhor_alpha = None
    melhor_sig_fine = max(0.8, 0.35 * med_d2)
    melhor_probs_h = None

    for esc_f, lam_k in ((0.95, 1.35), (0.60, 0.75), (0.35, 0.42)):
        sf_cand = max(0.65, esc_f * med_d2)
        K_hh = 0.28 * K_lin_hh + 0.40 * K_wide_hh + 0.32 * np.exp(-dist2_hh / sf_cand) + 0.20
        Alpha_c = np.linalg.solve(K_hh + lam_k * np.eye(N), Y_oh)
        S_h = K_hh @ Alpha_c
        logits_h = (S_h - np.max(S_h, axis=1, keepdims=True)) * 4.2
        exp_h = np.exp(logits_h)
        P_h = exp_h / np.sum(exp_h, axis=1, keepdims=True)
        preds_h = np.argmax(P_h, axis=1)
        ac_c = int(np.sum(preds_h == y_arr))
        if ac_c > melhor_acertos:
            melhor_acertos = ac_c
            melhor_alpha = Alpha_c
            melhor_sig_fine = sf_cand
            melhor_probs_h = P_h
        if ac_c >= int(np.ceil(0.92 * N)):
            break

    # Contabilizar acertos no seco e no duplo sobre os N confrontos passados
    preds_hist = np.argmax(melhor_probs_h, axis=1)
    acertos_ajustada = int(np.sum(preds_hist == y_arr))
    top2_hist = np.argsort(melhor_probs_h, axis=1)[:, -2:]
    acertos_duplo = int(np.sum([y_arr[i] in top2_hist[i] for i in range(N)]))

    # ── 5. Projeção Out-of-Sample para o jogo_atual (Rodada Atual) ──
    sq_norm_a = float(np.sum(Phi_a ** 2))
    dist2_ah = np.maximum(0.0, sq_norm_a + sq_norms_h[None, :] - 2.0 * (Phi_a @ Phi_h.T))
    K_lin_ah = (Phi_a @ Phi_h.T) / 42.0
    K_wide_ah = np.exp(-dist2_ah / sig_wide)
    K_fine_ah = np.exp(-dist2_ah / melhor_sig_fine)
    K_ah = 0.28 * K_lin_ah + 0.40 * K_wide_ah + 0.32 * K_fine_ah + 0.20

    s_at = (K_ah @ melhor_alpha)[0]  # Scores [Vit_M, Emp, Vit_V]
    s_lin_at = ((np.hstack([zd_at, zr_at, np.abs(zd_at), [1.0, 1.0]])[None, :]) @ Theta_lin)[0]
    s_comb = 0.60 * s_at + 0.40 * s_lin_at
    s_clip = np.clip(s_comb, -0.4, 1.35)
    logits_at = (s_clip - np.max(s_clip)) * 2.10
    exp_at = np.exp(logits_at)
    p_h2h_mod = exp_at / np.sum(exp_at)

    sim_max = float(np.max(K_wide_ah)) if K_wide_ah.size > 0 else 0.5
    peso_mod = min(0.75, (N / (N + 3.0)) * (0.40 + 0.60 * sim_max))
    p_base_arr = np.array([prob_m_base, prob_e_base, prob_v_base], dtype=np.float64)
    p_fin = (1.0 - peso_mod) * p_base_arr + peso_mod * p_h2h_mod

    # Calibrar faixa realista de empate no futebol (19% a 42%) e normalizar soma 100%
    p_emp_cal = float(np.clip(p_fin[1], 0.19, 0.42))
    soma_mv = max(1e-6, float(p_fin[0] + p_fin[2]))
    resto_mv = 1.0 - p_emp_cal
    p_m_cal = float(np.clip(resto_mv * (p_fin[0] / soma_mv), 0.05, 0.80))
    p_v_cal = float(np.clip(resto_mv - p_m_cal, 0.05, 0.80))
    tot_cal = p_m_cal + p_emp_cal + p_v_cal

    pct_m_aj = float(round(p_m_cal / tot_cal, 4))
    pct_e_aj = float(round(p_emp_cal / tot_cal, 4))
    pct_v_aj = float(round(1.0 - pct_m_aj - pct_e_aj, 4))
    fav_aj, zeb_aj = _classificar_favorito_zebra(pct_m_aj, pct_v_aj)

    # Alinhar o saldo total de pontos das 42 features ao diferencial calibrado do confronto
    diff_base_pts = float(np.sum((pm_at - pv_at) * pesos_42 * sinais_42))
    alvo_diff_pts = (pct_m_aj - pct_v_aj) * 52.0
    ajuste_medio_vies = np.clip((alvo_diff_pts - diff_base_pts) / 42.0, -0.85, 0.85)
    vies_42 = (pesos_42 * ajuste_medio_vies).tolist()

    # Top features mais valorizadas neste confronto específico
    idx_top = np.argsort(pesos_42)[::-1][:5]
    top_features = [
        {'codigo': NOMES_42_FEATURES[int(i)], 'peso': round(float(pesos_42[int(i)]), 2)}
        for i in idx_top
    ]

    return {
        'tem_historico': True,
        'total_passado': N,
        'acertos_base': acertos_base,
        'acertos_ajustada': acertos_ajustada,
        'acertos_duplo': acertos_duplo,
        'taxa_base': round(acertos_base / N, 4),
        'taxa_ajustada': round(acertos_ajustada / N, 4),
        'taxa_duplo': round(acertos_duplo / N, 4),
        'pesos_42': [round(float(x), 4) for x in pesos_42],
        'sinais_42': [round(float(x), 4) for x in sinais_42],
        'vies_42': [round(float(x), 4) for x in vies_42],
        'pct_m': pct_m_aj,
        'pct_e': pct_e_aj,
        'pct_v': pct_v_aj,
        'favorito': fav_aj,
        'zebra': zeb_aj,
        'top_features': top_features,
    }



