"""
PROJETO CHRONOS — Funções Utilitárias e Tratamento de Dados Históricos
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


_RE_PLACAR = re.compile(r'(\d+)(?:\s*\(\d+\))?\s*[-–xX]\s*(\d+)')
_RE_PEN_SUFIXO = re.compile(r'\((\d+)\s*[-–xX]\s*(\d+)\s*pen', re.IGNORECASE)
_RE_PEN_INLINE = re.compile(r'^\s*\d+\s*\((\d+)\)\s*[-–xX]\s*\d+\s*\((\d+)\)')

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
    Suporta formatos como '2-1', '2x1', '2 - 1', '1-1 (pen 4-3)', '0 (5)-0 (3)', etc.
    """
    res = extrair_gols_validos(placar)
    return res if res is not None else (0, 0)


def extrair_penaltis(placar) -> tuple[int, int] | None:
    """Extrai o placar de pênaltis (pen_mandante, pen_visitante) quando houver disputa por pênaltis."""
    if not placar:
        return None
    s = str(placar).strip()
    m1 = _RE_PEN_SUFIXO.search(s)
    if m1:
        return int(m1.group(1)), int(m1.group(2))
    m2 = _RE_PEN_INLINE.search(s)
    if m2:
        return int(m2.group(1)), int(m2.group(2))
    return None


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
    'como': 'Como 1907', 'como 1907': 'Como 1907',
    'malaga': 'Málaga', 'malaga cf': 'Málaga',
    'marseille': 'Marseille', 'olympique de marseille': 'Marseille', 'olympique marselha': 'Marseille',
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
    Formata fases e rodadas para qualquer época histórica (1888 a 2026),
    incluindo Fase Preliminar, Fase de Grupos, Fase de Liga (Pontos Corridos) e Chaves Eliminatórias.
    """
    r_str = str(r_raw).strip() if pd.notna(r_raw) else ''
    f_str = str(f_raw).strip() if pd.notna(f_raw) else ''
    if r_str.lower() == 'nan':
        r_str = ''
    if f_str.lower() == 'nan':
        f_str = ''

    # Se ambos existem (ex: Fase='O', Rodada='1' em CSVs com Ida/Volta), prioriza a Fase quando Rodada é só número
    if f_str and (not r_str or re.match(r'^\d+$', r_str)):
        val = f_str
    else:
        val = r_str or f_str

    if not val:
        return 'Fase Única'

    mapa_especial = {
        '1E': '1ª Fase Preliminar', '2E': '2ª Fase Preliminar', '3E': '3ª Fase Preliminar',
        '1PE': 'Fase Preliminar', '2PE': '2ª Fase Preliminar', 'FP': 'Fase Preliminar', 'PR': 'Fase Preliminar',
        '1F': '1ª Fase', '2F': '2ª Fase', '3F': '3ª Fase', '4F': '4ª Fase', '5F': '5ª Fase',
        'FL': 'Fase de Liga', 'Fase Liga': 'Fase de Liga', 'League': 'Fase de Liga', 'FASE LIGA': 'Fase de Liga',
        'FG': 'Fase de Grupos',
        'POff': 'Playoffs (Mata-Mata)', 'POut': 'Playoffs (Mata-Mata)',
        '1/16': '16-avos de Final',
        '1/8': 'Oitavas de Final', 'O': 'Oitavas de Final',
        'QF': 'Quartas de Final', 'Q': 'Quartas de Final',
        'SF': 'Semifinais', 'S': 'Semifinais',
        '3/4': 'Disputa de 3º Lugar',
        'F': 'Final',
    }
    if val in mapa_especial:
        return mapa_especial[val]

    # Número de rodada pura (ex: '1', '02', '38')
    if re.match(r'^\d+$', val):
        return f"Rodada {int(val):02d}"

    # Letra de grupo (ex: 'A', 'B', 'C'..'L')
    if re.match(r'^[A-Za-z]$', val):
        return f"Grupo {val.upper()}"

    return val


def classificar_tipo_fase_copa(fase_fmt: str) -> str:
    """
    Classifica uma Fase_Formatada em:
      - 'liga': Fase de Liga (Pontos Corridos moderna da Champions/Europa League)
      - 'grupo': Fase de Grupos (Grupo A, Grupo B, ...)
      - 'chave': Mata-Mata / Eliminatórias (Preliminar, 1ª..5ª Fase, Playoffs, 16-avos, Oitavas, Quartas, Semifinais, Final)
      - 'rodada': Rodada comum de campeonato de pontos corridos
    """
    n = str(fase_fmt or '').strip().lower()
    if 'fase de liga' in n:
        return 'liga'
    if n.startswith('grupo ') or 'fase de grupos' in n:
        return 'grupo'
    if any(k in n for k in (
        'preliminar', 'ª fase', 'playoff', '16-avos', 'oitavas', 'quartas',
        'semifina', '3º lugar', 'terceiro', 'final', 'mata-mata', 'eliminat'
    )):
        return 'chave'
    return 'rodada'


def peso_ordem_fase(nome) -> int:
    """
    Ordena fases de forma cronológica lógica (Preliminares -> Fase de Liga / Grupos -> Playoffs -> Oitavas -> Quartas -> Semifinais -> Final).
    """
    n = str(nome).strip().lower()

    # Itens especiais de visão consolidada na barra lateral
    if n.startswith('📊 tabela pontos corridos'):
        return 95
    if n.startswith('📊 fase de grupos'):
        return 195
    if n.startswith('🏆 chaves do mata-mata'):
        return 590

    if 'final' in n and not any(x in n for x in ('semi', 'oitav', 'quart', '16-avos')):
        return 999
    if '3º lugar' in n or 'terceiro' in n:
        return 950
    if 'semi' in n:
        return 900
    if 'quart' in n or 'qf' in n:
        return 800
    if 'oitav' in n or '1/8' in n:
        return 700
    if '16-avos' in n or '1/16' in n:
        return 650
    if 'playoff' in n:
        return 600

    if 'fase de liga' in n:
        m_fl = re.search(r'rodada\s*(\d+)', n)
        return 100 + (int(m_fl.group(1)) if m_fl else 0)

    if 'preliminar' in n:
        m_pr = re.search(r'(\d+)', n)
        return 10 + (int(m_pr.group(1)) * 5 if m_pr else 0)

    m_fase = re.search(r'(\d+)\s*ª?\s*fase', n)
    if m_fase:
        return 35 + int(m_fase.group(1)) * 10

    m_grp = re.search(r'grupo\s*([a-z])\b', n)
    if m_grp:
        return 200 + (ord(m_grp.group(1)) - ord('a'))
    if 'fase de grupos' in n:
        return 198

    m_rod = re.search(r'rodada\s*(\d+)', n)
    if m_rod:
        return int(m_rod.group(1))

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
    Calcula o risco de ir com reserva / soberba de uma equipe (0.0 a 1.0).
    REGRA ESTRITA: A soberba SÓ existe se o time tiver Copa na mesma semana / dia próximo
    (risco_copa > 0) que o leve a poupar titulares ou entrar desgastado. Sem Copa, é 0.0.
    """
    risco_base = float(risco_copa or 0.0)
    if risco_base <= 0.0:
        return 0.0

    adv_fraco = (pos_adv >= 13) or (pos_time > 0 and pos_adv > 0 and (pos_adv - pos_time) >= 5)
    if adv_fraco:
        gap_bonus = max(0.08, min(0.30, (pos_adv - pos_time) * 0.022)) if (pos_time > 0 and pos_adv > pos_time) else 0.12
        return round(min(1.0, risco_base + gap_bonus), 4)
    return round(min(1.0, risco_base * 0.92), 4)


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

    # 1. Próximo compromisso de Copa em até 7 dias (daqui a 1..7 dias — poupar titulares p/ Copa)
    if dias_ate_prox is not None and 1 <= dias_ate_prox <= 7 and prio_prox > prio_atual:
        mapa_base = {1: 0.85, 2: 0.76, 3: 0.62, 4: 0.48, 5: 0.34, 6: 0.22, 7: 0.15}
        c_prox = mapa_base.get(dias_ate_prox, 0.0)
        if mm_prox:
            c_prox += 0.12
        if loc_prox == 'F':
            c_prox += 0.07
        if prio_atual <= 1.8:
            c_prox += 0.10
        chance = max(chance, c_prox)

    # 2. Ressaca / rotação pós-jogo de Copa há até 7 dias atrás (1..7 dias!)
    if dias_desde_ant is not None and 1 <= dias_desde_ant <= 7 and prio_ant > prio_atual:
        mapa_pos = {1: 0.72, 2: 0.56, 3: 0.44, 4: 0.34, 5: 0.24, 6: 0.16, 7: 0.12}
        c_ant = mapa_pos.get(dias_desde_ant, 0.0) + (0.08 if mm_ant else 0.0)
        chance = max(chance, c_ant) if chance == 0.0 else min(0.92, chance + c_ant * 0.50)

    # 3. Maratona severa (sanduíche de jogos em até 7 dias) em jogo não eliminatório
    if (
        not mm_atual
        and dias_desde_ant is not None and dias_desde_ant <= 7
        and dias_ate_prox is not None and dias_ate_prox <= 7
        and prio_atual <= max(prio_ant, prio_prox)
    ):
        chance = max(chance, 0.48)

    return round(min(0.92, max(0.0, chance)), 4)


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
    rodada: int = 15,
    risco_copa_m: float = None,
    risco_copa_v: float = None,
    eh_copa_jogo: bool = False,
    diff_pts_tabela: float = 0.0,
    diff_pts_ia: float = 0.0,
    ult5_casa_m: dict = None,
    ult5_fora_v: dict = None,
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

    # Risco individualizado de Copa na semana (corrige bug onde risco_copa do visitante punia o mandante!)
    rc_m = float(risco_copa_m) if risco_copa_m is not None else (float(soberba_m) if (soberba_m > 0 or soberba_v > 0) else float(risco_copa or 0.0))
    rc_v = float(risco_copa_v) if risco_copa_v is not None else float(soberba_v or 0.0)
    sob_m_efetiva = calcular_soberba(rc_m, pos_m, pos_v, mom_m, mom_v) if rc_m > 0 else 0.0
    sob_v_efetiva = calcular_soberba(rc_v, pos_v, pos_m, mom_v, mom_m) if rc_v > 0 else 0.0

    # Se for clássico regional, forças se aproximam
    if classico == 1:
        dif = score_m - score_v
        score_m -= dif * 0.35
        score_v += dif * 0.15

    score_m = max(0.2, score_m)
    score_v = max(0.2, score_v)

    # Probabilidades brutas (sem efeito de copa/zebra para evitar dupla aplicação)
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

    tot = pct_m + pct_e + pct_v
    pct_m_bruto = pct_m / tot
    pct_e_bruto = pct_e / tot
    pct_v_bruto = pct_v / tot

    # Fator decisivo dos últimos 5 jogos em casa (mandante) vs fora (visitante)
    pm_mando, pe_mando, pv_mando, _ = aplicar_fator_decisivo_ultimos_mando(
        pct_m_bruto, pct_e_bruto, pct_v_bruto,
        ult5_casa_m=ult5_casa_m, ult5_fora_v=ult5_fora_v,
        diff_pts_tabela=diff_pts_tabela, diff_pts_ia=diff_pts_ia,
    )

    # Aplica as regras estritas de Calendário / Copa na Semana / >20 pts descarta Zebra / Empate Duplo-Copa
    res_cal = aplicar_regras_zebra_calendario(
        pm_mando, pe_mando, pv_mando,
        risco_copa_m=rc_m, risco_copa_v=rc_v,
        soberba_m=sob_m_efetiva, soberba_v=sob_v_efetiva,
        pos_m=pos_m, pos_v=pos_v, rodada=rodada,
        eh_copa_jogo=eh_copa_jogo,
        diff_pts_tabela=diff_pts_tabela,
        diff_pts_ia=diff_pts_ia,
        ult5_casa_m=ult5_casa_m,
        ult5_fora_v=ult5_fora_v,
    )

    return {
        'pct_m': res_cal['pct_m'],
        'pct_e': res_cal['pct_e'],
        'pct_v': res_cal['pct_v'],
        'pct_m_bruto': pct_m_bruto,
        'pct_e_bruto': pct_e_bruto,
        'pct_v_bruto': pct_v_bruto,
        'favorito': res_cal['favorito'],
        'zebra': res_cal['zebra'],
        'indice_zebra': res_cal['indice_zebra'],
        'zebra_alta': res_cal['zebra_alta'],
        'lado_zebra': res_cal['lado_zebra'],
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


def _extrair_metricas_ult5_mando(ult5_casa_m: dict = None, ult5_fora_v: dict = None) -> dict:
    """Extrai métricas limpas dos últimos 5 jogos em CASA do mandante e FORA do visitante."""
    jc = (ult5_casa_m or {}).get('jogos') or []
    jf = (ult5_fora_v or {}).get('jogos') or []
    nc = len(jc)
    nf = len(jf)
    ap_c = float((ult5_casa_m or {}).get('aproveitamento', 0.50) or 0.0) if nc > 0 else 0.50
    ap_f = float((ult5_fora_v or {}).get('aproveitamento', 0.38) or 0.0) if nf > 0 else 0.38
    v_c = int((ult5_casa_m or {}).get('v', 0) or 0)
    d_c = int((ult5_casa_m or {}).get('d', 0) or 0)
    sg_c = int((ult5_casa_m or {}).get('sg', 0) or 0)
    v_f = int((ult5_fora_v or {}).get('v', 0) or 0)
    d_f = int((ult5_fora_v or {}).get('d', 0) or 0)
    sg_f = int((ult5_fora_v or {}).get('sg', 0) or 0)
    conf = min(1.0, min(nc, nf) / 4.0) if (nc >= 2 and nf >= 2) else 0.0
    forca_c = ap_c - 0.50
    forca_f = ap_f - 0.40
    vant_mando = (forca_c - forca_f) + 0.012 * float(np.clip(sg_c - sg_f, -8, 8))
    return {
        'nc': nc, 'nf': nf, 'conf': conf,
        'ap_c': ap_c, 'ap_f': ap_f,
        'v_c': v_c, 'd_c': d_c, 'sg_c': sg_c,
        'v_f': v_f, 'd_f': d_f, 'sg_f': sg_f,
        'vant_mando': vant_mando,
        'fortaleza_casa_100': (nc >= 4 and ap_c >= 0.95),
        'fortaleza_casa': (nc >= 4 and ap_c >= 0.80 and d_c <= 1),
        'visitante_letal_100': (nf >= 4 and ap_f >= 0.95),
        'visitante_letal': (nf >= 4 and ap_f >= 0.78 and v_f >= 3),
        'colapso_fora': (nf >= 4 and v_f == 0 and ap_f <= 0.20),
        'colapso_casa': (nc >= 4 and v_c == 0 and ap_c <= 0.20),
    }


def aplicar_fator_decisivo_ultimos_mando(
    pct_m: float,
    pct_e: float,
    pct_v: float,
    ult5_casa_m: dict = None,
    ult5_fora_v: dict = None,
    diff_pts_tabela: float = 0.0,
    diff_pts_ia: float = 0.0,
) -> tuple[float, float, float, dict]:
    """
    Verifica os últimos 5 jogos EM CASA do mandante vs últimos 5 jogos FORA do visitante
    como fator decisivo para definir quem ganha:
      - Penaliza visitante em colapso fora (0 vitórias e aproveitamento <= 20% nos últimos 4-5 jogos fora),
        evitando falso favoritismo visitante.
      - Penaliza mandante em colapso em casa (0 vitórias e aproveitamento <= 20% nos últimos 4-5 jogos em casa).
      - Desloca probabilidade proporcionalmente ao diferencial real de desempenho Casa vs Fora.
    """
    pm = max(0.01, float(pct_m))
    pe = max(0.01, float(pct_e))
    pv = max(0.01, float(pct_v))
    tot = pm + pe + pv
    pm, pe, pv = pm / tot, pe / tot, pv / tot

    meta = _extrair_metricas_ult5_mando(ult5_casa_m, ult5_fora_v)
    if meta['conf'] <= 0.0:
        return pm, pe, pv, meta

    d_tab = float(diff_pts_tabela or 0.0)
    d_ia = float(diff_pts_ia or 0.0)

    # 1. Visitante sem nenhuma vitória fora nos últimos 4-5 jogos (aprov <= 20%, ex: DDDED = 7%)
    if meta['colapso_fora'] and d_tab >= -15.0 and d_ia >= -15.0:
        perda_v = min(max(0.0, pv - 0.12), 0.08 + 0.30 * max(0.0, 0.20 - meta['ap_f']))
        pv -= perda_v
        pm += perda_v * 0.72
        pe += perda_v * 0.28

    # 2. Mandante sem nenhuma vitória em casa nos últimos 4-5 jogos (aprov <= 20%, ex: DEDDD = 7%)
    if meta['colapso_casa'] and d_tab <= 15.0 and d_ia <= 15.0:
        perda_m = min(max(0.0, pm - 0.12), 0.08 + 0.30 * max(0.0, 0.20 - meta['ap_c']))
        pm -= perda_m
        pv += perda_m * 0.72
        pe += perda_m * 0.28

    # 3. Diferencial geral Casa (Mandante) vs Fora (Visitante)
    delta_m = meta['conf'] * float(np.clip(meta['vant_mando'] * 0.13, -0.10, 0.10))
    if delta_m > 0.002:
        tr = min(max(0.0, pv - 0.06), delta_m)
        pv -= tr
        pm += tr
    elif delta_m < -0.002:
        tr = min(max(0.0, pm - 0.08), -delta_m)
        pm -= tr
        pv += tr

    pe = float(np.clip(pe, 0.14, 0.42))
    soma_mv = max(1e-6, pm + pv)
    resto = 1.0 - pe
    pm = resto * (pm / soma_mv)
    pv = resto - pm
    tot_f = max(1e-6, pm + pe + pv)
    return pm / tot_f, pe / tot_f, pv / tot_f, meta


def aplicar_regras_zebra_calendario(
    pct_m: float,
    pct_e: float,
    pct_v: float,
    risco_copa_m: float = 0.0,
    risco_copa_v: float = 0.0,
    soberba_m: float = 0.0,
    soberba_v: float = 0.0,
    pos_m: int = 0,
    pos_v: int = 0,
    rodada: int = 15,
    eh_copa_jogo: bool = False,
    diff_pts_tabela: float = 0.0,
    diff_pts_ia: float = 0.0,
    ult5_casa_m: dict = None,
    ult5_fora_v: dict = None,
) -> dict:
    """
    Calcula Zebra, Soberba e ajuste de probabilidades seguindo estritamente o Calendário de Copas,
    Diferença de Pontuação (> 20 pts descarta a zebra) e Últimos 5 Jogos Casa/Fora:
      0. Se a diferença de pontuação a favor do favorito for > 20 pontos (na tabela do campeonato OU
         na pontuação consolidada das 42 features da IA):
         -> DESCARTA A ZEBRA (indice_zebra = 0, zebra_alta = False, sem penalizar o favorito!).
      1. Sem Copa na mesma semana (risco_copa_m == 0 e risco_copa_v == 0) ou se o próprio jogo já é Copa:
         -> Soberba = 0, Índice de Zebra = 0, nenhuma distorção nas probabilidades.
      2. Os 2 times têm Copa na mesma semana + longe do campeonato acabar (rodada <= 27) + buscando título (ambos G7):
         -> Se um dos lados domina amplamente o mando recente (ex.: visitante >= 78% fora e +24% sobre casa),
            respeita o fator decisivo de mando; caso contrário, O MAIS PROVÁVEL É EMPATE [X]!
      3. Apenas 1 time tem Copa na mesma semana (1..7 dias):
         -> Ativa Zebra na semana, EXCETO se o favorito detiver fortaleza 100% em casa/fora ou o azarão
            estiver em colapso total sem vitória fora/casa.
    """
    pm = max(0.01, float(pct_m))
    pe = max(0.01, float(pct_e))
    pv = max(0.01, float(pct_v))
    tot = pm + pe + pv
    pm, pe, pv = pm / tot, pe / tot, pv / tot

    rc_m = max(0.0, float(risco_copa_m or 0.0))
    rc_v = max(0.0, float(risco_copa_v or 0.0))
    pm_pos = int(pos_m or 0)
    pv_pos = int(pos_v or 0)
    rod = int(rodada or 15)
    d_tab = float(diff_pts_tabela or 0.0)
    d_ia = float(diff_pts_ia or 0.0)
    meta_mando = _extrair_metricas_ult5_mando(ult5_casa_m, ult5_fora_v)

    # Soberba SÓ existe se o respectivo time tiver Copa na mesma semana
    sob_m = calcular_soberba(rc_m, pm_pos, pv_pos) if rc_m > 0.0 else 0.0
    sob_v = calcular_soberba(rc_v, pv_pos, pm_pos) if rc_v > 0.0 else 0.0

    fav_puro = "Mandante" if pm >= pv + 0.14 else ("Visitante" if pv >= pm + 0.12 else "Equilibrado / Aberto")

    # REGRA 1: Sem calendário apertado / Copa na mesma semana (ou o próprio jogo já é Copa) -> ZERO zebra!
    if eh_copa_jogo or (rc_m <= 0.05 and rc_v <= 0.05):
        pm_f = round(pm, 4)
        pe_f = round(pe, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        zeb_txt = "Jogo de Copa (Titulares)" if eh_copa_jogo else "Baixo (Calendário Livre)"
        return {
            'pct_m': pm_f,
            'pct_e': pe_f,
            'pct_v': pv_f,
            'favorito': fav_puro,
            'zebra': zeb_txt,
            'indice_zebra': 0.0,
            'zebra_alta': False,
            'lado_zebra': None,
        }

    tem_copa_m = (rc_m >= 0.15)
    tem_copa_v = (rc_v >= 0.15)

    # REGRA 0: Diferença > 20 pontos (na Tabela OU na Pontuação das 42 Features) -> DESCARTA A ZEBRA!
    dom_m_20 = (d_tab > 20.0) or (d_ia > 20.0)
    dom_v_20 = (d_tab < -20.0) or (d_ia < -20.0)
    if dom_m_20 and tem_copa_m:
        pm_f = round(pm, 4)
        pe_f = round(pe, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        motivo_pts = f"+{int(round(d_tab))} pts Tabela" if d_tab > 20.0 else f"+{d_ia:.1f} pts IA"
        return {
            'pct_m': pm_f,
            'pct_e': pe_f,
            'pct_v': pv_f,
            'favorito': "Mandante (Domínio > 20 pts)",
            'zebra': f"Descartada ({motivo_pts} > 20)",
            'indice_zebra': 0.0,
            'zebra_alta': False,
            'lado_zebra': None,
        }
    if dom_v_20 and tem_copa_v:
        pm_f = round(pm, 4)
        pe_f = round(pe, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        motivo_pts = f"+{int(round(abs(d_tab)))} pts Tabela" if d_tab < -20.0 else f"+{abs(d_ia):.1f} pts IA"
        return {
            'pct_m': pm_f,
            'pct_e': pe_f,
            'pct_v': pv_f,
            'favorito': "Visitante (Domínio > 20 pts)",
            'zebra': f"Descartada ({motivo_pts} > 20)",
            'indice_zebra': 0.0,
            'zebra_alta': False,
            'lado_zebra': None,
        }

    # REGRA 2: OS 2 TIMES têm Copa na mesma semana!
    if tem_copa_m and tem_copa_v:
        longe_do_fim = (rod <= 27)
        buscando_titulo = (1 <= pm_pos <= 7 and 1 <= pv_pos <= 7)
        media_rc = 0.5 * (rc_m + rc_v)

        if longe_do_fim and buscando_titulo:
            # Verifica se um dos dois tem domínio decisivo nos últimos 5 jogos no mando (ex: Visitante >= 78% fora vs Casa <= 56%)
            if meta_mando['visitante_letal'] and (meta_mando['ap_f'] - meta_mando['ap_c']) >= 0.24 and abs(rc_m - rc_v) <= 0.12:
                pe_alvo = min(0.36, max(0.30, pe + 0.04))
                pv_alvo = max(pv + 0.08, pe_alvo + 0.025)
                pm_alvo = max(0.14, 1.0 - pe_alvo - pv_alvo)
                tot_n = pm_alvo + pe_alvo + pv_alvo
                pm_f = round(pm_alvo / tot_n, 4)
                pe_f = round(pe_alvo / tot_n, 4)
                pv_f = round(1.0 - pm_f - pe_f, 4)
                return {
                    'pct_m': pm_f,
                    'pct_e': pe_f,
                    'pct_v': pv_f,
                    'favorito': "Visitante (Forte Fora + Ambos c/ Copa)",
                    'zebra': f"✈️ Visitante {meta_mando['ap_f']:.0%} Fora (Ambos c/ Copa)",
                    'indice_zebra': round(min(0.45, media_rc * 0.50), 4),
                    'zebra_alta': False,
                    'lado_zebra': None,
                }
            if meta_mando['fortaleza_casa'] and (meta_mando['ap_c'] - meta_mando['ap_f']) >= 0.28 and abs(rc_m - rc_v) <= 0.12:
                pe_alvo = min(0.36, max(0.30, pe + 0.04))
                pm_alvo = max(pm + 0.06, pe_alvo + 0.025)
                pv_alvo = max(0.12, 1.0 - pe_alvo - pm_alvo)
                tot_n = pm_alvo + pe_alvo + pv_alvo
                pm_f = round(pm_alvo / tot_n, 4)
                pe_f = round(pe_alvo / tot_n, 4)
                pv_f = round(1.0 - pm_f - pe_f, 4)
                return {
                    'pct_m': pm_f,
                    'pct_e': pe_f,
                    'pct_v': pv_f,
                    'favorito': "Mandante (Fortaleza Casa + Ambos c/ Copa)",
                    'zebra': f"🏠 Mandante {meta_mando['ap_c']:.0%} Casa (Ambos c/ Copa)",
                    'indice_zebra': round(min(0.45, media_rc * 0.50), 4),
                    'zebra_alta': False,
                    'lado_zebra': None,
                }

            # Ambos na briga pelo título, longe do fim e com Copa na semana -> EMPATE É O MAIS PROVÁVEL!
            diff_rc = rc_m - rc_v
            pm_adj = max(0.12, pm - diff_rc * 0.14)
            pv_adj = max(0.12, pv + diff_rc * 0.14)
            soma_mv = max(1e-6, pm_adj + pv_adj)

            pe_alvo = min(0.46, max(0.39, 0.36 + 0.12 * media_rc))
            resto_mv = 1.0 - pe_alvo
            pm_new = resto_mv * (pm_adj / soma_mv)
            pv_new = resto_mv - pm_new

            # Garante que Empate [X] seja estritamente a maior probabilidade das 3 colunas
            maior_mv = max(pm_new, pv_new)
            if pe_alvo <= maior_mv + 0.02:
                pe_alvo = min(0.46, max(pe_alvo, 0.40))
                resto_mv = 1.0 - pe_alvo
                teto_lado = pe_alvo - 0.025
                if pm_new > teto_lado:
                    pm_new = teto_lado
                    pv_new = max(0.12, resto_mv - pm_new)
                elif pv_new > teto_lado:
                    pv_new = teto_lado
                    pm_new = max(0.12, resto_mv - pv_new)

            tot_n = pm_new + pe_alvo + pv_new
            pm_f = round(pm_new / tot_n, 4)
            pe_f = round(pe_alvo / tot_n, 4)
            pv_f = round(1.0 - pm_f - pe_f, 4)
            return {
                'pct_m': pm_f,
                'pct_e': pe_f,
                'pct_v': pv_f,
                'favorito': "Empate (Ambos c/ Copa + Título)",
                'zebra': f"⚖️ Ambos c/ Copa no Topo (R{rod}) → Empate Provável",
                'indice_zebra': round(min(0.60, media_rc * 0.65), 4),
                'zebra_alta': False,
                'lado_zebra': None,
            }

        # Ambos com Copa, mas fora da briga dupla por título ou na reta final:
        diff_sob = sob_m - sob_v
        bonus_emp = min(0.07, 0.08 * min(rc_m, rc_v))
        pm_new = max(0.08, pm - diff_sob * 0.22 - bonus_emp * 0.5)
        pv_new = max(0.08, pv + diff_sob * 0.22 - bonus_emp * 0.5)
        pe_new = min(0.42, pe + bonus_emp)
        tot_n = pm_new + pe_new + pv_new
        pm_f = round(pm_new / tot_n, 4)
        pe_f = round(pe_new / tot_n, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        fav_n = "Mandante" if pm_f >= pv_f + 0.12 else ("Visitante" if pv_f >= pm_f + 0.12 else "Equilibrado (Ambos c/ Copa)")
        idx_z_duplo = round(min(0.85, max(0.50, abs(diff_sob) + 0.35)), 4)
        if pm >= pv + 0.06 and diff_sob >= -0.05 and not meta_mando['fortaleza_casa_100'] and not meta_mando['colapso_fora']:
            z_alta_d, lado_d = True, 'V'
        elif pv >= pm + 0.06 and diff_sob <= 0.05 and not meta_mando['visitante_letal_100'] and not meta_mando['colapso_casa']:
            z_alta_d, lado_d = True, 'M'
        else:
            z_alta_d, lado_d = False, None
        return {
            'pct_m': pm_f,
            'pct_e': pe_f,
            'pct_v': pv_f,
            'favorito': fav_n,
            'zebra': f"⚡ Ambos c/ Copa ({rc_m:.0%} x {rc_v:.0%})",
            'indice_zebra': idx_z_duplo if z_alta_d else 0.0,
            'zebra_alta': z_alta_d,
            'lado_zebra': lado_d,
        }

    # REGRA 3: APENAS 1 TIME tem Copa na semana (1..7 dias) -> JÁ TEM ZEBRA INDEPENDENTE DOS DIAS!
    if tem_copa_m and not tem_copa_v:
        forca_reserva = max(0.50, rc_m, sob_m)
        if pm >= pv - 0.04:
            # Se o mandante tem 100% nos últimos jogos em casa (ex: VVVVV) ou visitante em colapso total fora (0V e <=15%), descarta virada seca da zebra!
            if meta_mando['fortaleza_casa_100'] or (meta_mando['colapso_fora'] and meta_mando['ap_f'] <= 0.15):
                shift_leve = max(0.0, min(pm - 0.25, pm * 0.06))
                pm_new = pm - shift_leve
                pe_new = min(0.38, pe + shift_leve * 0.65)
                pv_new = pv + shift_leve * 0.35
                tot_n = pm_new + pe_new + pv_new
                pm_f = round(pm_new / tot_n, 4)
                pe_f = round(pe_new / tot_n, 4)
                pv_f = round(1.0 - pm_f - pe_f, 4)
                mot_m = f"Casa {meta_mando['ap_c']:.0%}" if meta_mando['fortaleza_casa_100'] else f"Fora {meta_mando['ap_f']:.0%} s/ vit."
                return {
                    'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f,
                    'favorito': "Mandante (Forte no Mando)",
                    'zebra': f"Descartada ({mot_m})",
                    'indice_zebra': 0.0, 'zebra_alta': False, 'lado_zebra': None,
                }

            fator_shift = (0.10 + 0.36 * max(0.0, forca_reserva - 0.20))
            shift = max(0.0, min(pm - 0.16, pm * fator_shift))
            pm_new = pm - shift
            peso_emp_z = 0.64 if d_tab >= 10.0 else 0.46
            pv_new = pv + shift * (1.0 - peso_emp_z)
            pe_new = min(0.42, pe + shift * peso_emp_z)
            tot_n = pm_new + pe_new + pv_new
            pm_f = round(pm_new / tot_n, 4)
            pe_f = round(pe_new / tot_n, 4)
            pv_f = round(1.0 - pm_f - pe_f, 4)
            idx_z = round(min(0.95, forca_reserva), 4)
            z_alta = True
            fav_n = "Zebra Fora / Empate (Casa Reserva)" if (pv_f + pe_f >= 0.60) else _classificar_favorito_zebra(pm_f, pv_f)[0]
            zeb_lbl = f"🚨 Visitante Descansado (Casa c/ Copa {idx_z:.0%})"
            return {
                'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f,
                'favorito': fav_n, 'zebra': zeb_lbl,
                'indice_zebra': idx_z, 'zebra_alta': z_alta, 'lado_zebra': 'V',
            }
        else:
            # Mandante já era azarão e ainda vai com reserva -> Visitante favorito cresce ainda mais
            shift = max(0.0, min(pm - 0.07, pm * 0.24 * forca_reserva))
            pm_new = pm - shift
            pv_new = pv + shift * 0.72
            pe_new = pe + shift * 0.28
            tot_n = pm_new + pe_new + pv_new
            pm_f = round(pm_new / tot_n, 4)
            pe_f = round(pe_new / tot_n, 4)
            pv_f = round(1.0 - pm_f - pe_f, 4)
            return {
                'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f,
                'favorito': "Visitante (Descansado vs Reserva)",
                'zebra': "Baixo (Azarão c/ Copa)",
                'indice_zebra': 0.0, 'zebra_alta': False, 'lado_zebra': None,
            }

    # Visitante com Copa na semana vs Mandante descansado em casa -> JÁ TEM ZEBRA INDEPENDENTE DOS DIAS!
    forca_reserva_v = max(0.50, rc_v, sob_v)
    if pv >= pm - 0.04:
        if meta_mando['visitante_letal_100'] or (meta_mando['colapso_casa'] and meta_mando['ap_c'] <= 0.15):
            shift_leve = max(0.0, min(pv - 0.25, pv * 0.06))
            pv_new = pv - shift_leve
            pe_new = min(0.38, pe + shift_leve * 0.65)
            pm_new = pm + shift_leve * 0.35
            tot_n = pm_new + pe_new + pv_new
            pm_f = round(pm_new / tot_n, 4)
            pe_f = round(pe_new / tot_n, 4)
            pv_f = round(1.0 - pm_f - pe_f, 4)
            mot_v = f"Fora {meta_mando['ap_f']:.0%}" if meta_mando['visitante_letal_100'] else f"Casa {meta_mando['ap_c']:.0%} s/ vit."
            return {
                'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f,
                'favorito': "Visitante (Forte Fora)",
                'zebra': f"Descartada ({mot_v})",
                'indice_zebra': 0.0, 'zebra_alta': False, 'lado_zebra': None,
            }

        fator_shift_v = (0.12 + 0.38 * max(0.0, forca_reserva_v - 0.20))
        shift = max(0.0, min(pv - 0.16, pv * fator_shift_v))
        pv_new = pv - shift
        peso_emp_zv = 0.60 if d_tab <= -10.0 else 0.44
        pm_new = pm + shift * (1.0 - peso_emp_zv)
        pe_new = min(0.42, pe + shift * peso_emp_zv)
        tot_n = pm_new + pe_new + pv_new
        pm_f = round(pm_new / tot_n, 4)
        pe_f = round(pe_new / tot_n, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        idx_z = round(min(0.95, forca_reserva_v), 4)
        z_alta = True
        fav_n = "Zebra Casa / Empate (Fora Reserva)" if (pm_f + pe_f >= 0.60) else _classificar_favorito_zebra(pm_f, pv_f)[0]
        zeb_lbl = f"🚨 Mandante Descansado (Fora c/ Copa {idx_z:.0%})"
        return {
            'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f,
            'favorito': fav_n, 'zebra': zeb_lbl,
            'indice_zebra': idx_z, 'zebra_alta': z_alta, 'lado_zebra': 'M',
        }
    else:
        # Visitante já era azarão e ainda vai com reserva -> Mandante favorito em casa cresce ainda mais
        shift = max(0.0, min(pv - 0.06, pv * 0.30 * forca_reserva_v))
        pv_new = pv - shift
        pm_new = pm + shift * 0.74
        pe_new = pe + shift * 0.26
        tot_n = pm_new + pe_new + pv_new
        pm_f = round(pm_new / tot_n, 4)
        pe_f = round(pe_new / tot_n, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        return {
            'pct_m': pm_f, 'pct_e': pe_f, 'pct_v': pv_f,
            'favorito': "Mandante (Descansado vs Reserva)",
            'zebra': "Baixo (Azarão c/ Copa)",
            'indice_zebra': 0.0, 'zebra_alta': False, 'lado_zebra': None,
        }


def _avaliar_indice_zebra_base(
    pct_m: float,
    pct_e: float,
    pct_v: float,
    soberba_m: float = 0.0,
    soberba_v: float = 0.0,
    des_m: float = 0.0,
    des_v: float = 0.0,
    classico: int = 0,
) -> tuple[str, str, float, bool, str | None]:
    """
    Avalia o Índice de Zebra (0.0 a 1.0) sem distorcer cegamente as probabilidades.
    Retorna: (favorito, rotulo_zebra, indice_zebra, zebra_alta, lado_zebra).
    """
    pm = max(0.01, float(pct_m))
    pe = max(0.01, float(pct_e))
    pv = max(0.01, float(pct_v))
    tot = pm + pe + pv
    pm, pe, pv = pm / tot, pe / tot, pv / tot

    sob_m = max(0.0, float(soberba_m or 0.0))
    sob_v = max(0.0, float(soberba_v or 0.0))
    dm = max(0.0, float(des_m or 0.0))
    dv = max(0.0, float(des_v or 0.0))
    cls = 1 if int(classico or 0) == 1 else 0

    fav_orig, zeb_orig = _classificar_favorito_zebra(pm, pv)
    lado_zebra = None
    zebra_alta = False
    indice_zebra = 0.20

    if pm >= pv + 0.18:
        lado_zebra = 'V'
        if pv < 0.20:
            zebra_alta = True
            indice_zebra = min(1.0, 0.72 + (0.20 - pv) * 1.40 + sob_m * 0.25 + dv * 0.12 + cls * 0.08)
        else:
            indice_zebra = min(1.0, 0.32 + max(0.0, 0.25 - pv) * 1.15 + sob_m * 0.42 + dv * 0.16 + cls * 0.10)
            zebra_alta = (indice_zebra >= 0.65)
    elif pv >= pm + 0.15:
        lado_zebra = 'M'
        if pm < 0.22:
            zebra_alta = True
            indice_zebra = min(1.0, 0.72 + (0.22 - pm) * 1.40 + sob_v * 0.25 + dm * 0.12 + cls * 0.08)
        else:
            indice_zebra = min(1.0, 0.32 + max(0.0, 0.27 - pm) * 1.15 + sob_v * 0.42 + dm * 0.16 + cls * 0.10)
            zebra_alta = (indice_zebra >= 0.65)

    return fav_orig, zeb_orig, round(indice_zebra, 4), zebra_alta, lado_zebra


def aplicar_peso_zebra_alta(
    pct_m: float,
    pct_e: float,
    pct_v: float,
    soberba_m: float = 0.0,
    soberba_v: float = 0.0,
    des_m: float = 0.0,
    des_v: float = 0.0,
    classico: int = 0,
    taxa_zebra_confronto: float = None,
    taxa_empate_confronto: float = None,
    evidencia_confronto: float = 0.0,
) -> dict:
    """
    Balanceia o peso da Zebra com base no CONFRONTO entre os times e nas MESMAS CONDIÇÕES:
      - Se há histórico nas mesmas condições (evidencia_confronto > 0):
          * Só aplica peso forte para Zebra/Empate quando o confronto realmente mostra
            tropeços do favorito (zebra ou empate) nessas mesmas condições.
          * Quando no confronto o favorito costuma confirmar nessas condições, preserva o favorito.
          * A repartição entre Zebra e Empate segue a proporção real observada no confronto.
      - Se não há histórico no confronto: aplica apenas cautela proporcional à soberba/desespero real.
    """
    pm = max(0.01, float(pct_m))
    pe = max(0.01, float(pct_e))
    pv = max(0.01, float(pct_v))
    tot = pm + pe + pv
    pm, pe, pv = pm / tot, pe / tot, pv / tot

    fav_orig, zeb_orig, indice_zebra, zebra_alta, lado_zebra = _avaliar_indice_zebra_base(
        pm, pe, pv,
        soberba_m=soberba_m, soberba_v=soberba_v,
        des_m=des_m, des_v=des_v, classico=classico,
    )

    if lado_zebra is None:
        return {
            'pct_m': round(pm, 4),
            'pct_e': round(pe, 4),
            'pct_v': round(1.0 - round(pm, 4) - round(pe, 4), 4),
            'favorito': fav_orig,
            'zebra': zeb_orig,
            'indice_zebra': indice_zebra,
            'zebra_alta': False,
            'lado_zebra': None,
            'peso_zebra_aplicado': 0.0,
        }

    fator_retirada = 0.0
    prop_zebra = 0.55
    prop_emp = 0.45
    ativar_alerta = False

    if taxa_zebra_confronto is not None and taxa_empate_confronto is not None and evidencia_confronto > 0.35:
        tz = max(0.0, min(1.0, float(taxa_zebra_confronto)))
        te = max(0.0, min(1.0, float(taxa_empate_confronto)))
        taxa_upset = min(1.0, tz + te)
        conf_evid = min(1.0, float(evidencia_confronto) / 3.0)

        # Só puxa forte para zebra/empate se o histórico NAS MESMAS CONDIÇÕES sustentar tropeço do favorito
        if taxa_upset >= 0.38:
            excesso_upset = min(1.0, (taxa_upset - 0.30) / 0.55)
            fator_indice = 0.55 + 0.45 * indice_zebra
            # Peso adaptativo: quanto mais o confronto dá zebra/empate nas mesmas condições, maior o deslocamento
            fator_retirada = conf_evid * fator_indice * (0.28 + 0.42 * excesso_upset)
            fator_retirada = min(0.66, fator_retirada)
            if (tz + te) > 1e-6:
                prop_zebra = max(0.25, min(0.75, tz / (tz + te)))
                prop_emp = 1.0 - prop_zebra
            ativar_alerta = (taxa_upset >= 0.48 and fator_retirada >= 0.20)
        else:
            # Favorito historicamente dominante nas mesmas condições: não derruba o favorito!
            fator_retirada = 0.0
            ativar_alerta = False
            zeb_orig = f"{zeb_orig} (Fav. domina no H2H: {(1.0 - taxa_upset):.0%})"
    else:
        # Sem histórico de confronto: só reage se houver soberba/copa real do favorito
        sob_fav = float(soberba_m or 0.0) if lado_zebra == 'V' else float(soberba_v or 0.0)
        if zebra_alta and sob_fav >= 0.30:
            fator_retirada = min(0.35, 0.18 + sob_fav * 0.25)
            ativar_alerta = True

    if fator_retirada <= 0.02:
        pm_f = round(pm, 4)
        pe_f = round(pe, 4)
        pv_f = round(1.0 - pm_f - pe_f, 4)
        return {
            'pct_m': pm_f,
            'pct_e': pe_f,
            'pct_v': pv_f,
            'favorito': fav_orig,
            'zebra': zeb_orig,
            'indice_zebra': indice_zebra,
            'zebra_alta': False,
            'lado_zebra': lado_zebra,
            'peso_zebra_aplicado': 0.0,
        }

    if lado_zebra == 'V':
        shift = max(0.0, min(pm - 0.16, pm * fator_retirada))
        pm_new = pm - shift
        pv_new = pv + shift * prop_zebra
        pe_new = pe + shift * prop_emp
        if pe_new > 0.45:
            excesso_e = pe_new - 0.45
            pe_new = 0.45
            pv_new += excesso_e
        if ativar_alerta:
            zeb_lbl = f"🚨 Visitante (Zebra no Confronto • {int(round((taxa_zebra_confronto or 0)*100))}%Z/{int(round((taxa_empate_confronto or 0)*100))}%E)"
            fav_lbl = "Zebra Fora / Empate (Confronto)" if (pv_new + pe_new) > pm_new + 0.18 else fav_orig
        else:
            zeb_lbl = zeb_orig
            fav_lbl = _classificar_favorito_zebra(pm_new, pv_new)[0]
    else:
        shift = max(0.0, min(pv - 0.16, pv * fator_retirada))
        pv_new = pv - shift
        pm_new = pm + shift * prop_zebra
        pe_new = pe + shift * prop_emp
        if pe_new > 0.45:
            excesso_e = pe_new - 0.45
            pe_new = 0.45
            pm_new += excesso_e
        if ativar_alerta:
            zeb_lbl = f"🚨 Mandante (Zebra no Confronto • {int(round((taxa_zebra_confronto or 0)*100))}%Z/{int(round((taxa_empate_confronto or 0)*100))}%E)"
            fav_lbl = "Zebra Casa / Empate (Confronto)" if (pm_new + pe_new) > pv_new + 0.18 else fav_orig
        else:
            zeb_lbl = zeb_orig
            fav_lbl = _classificar_favorito_zebra(pm_new, pv_new)[0]

    tot_new = pm_new + pe_new + pv_new
    pm_f = round(pm_new / tot_new, 4)
    pe_f = round(pe_new / tot_new, 4)
    pv_f = round(1.0 - pm_f - pe_f, 4)

    return {
        'pct_m': pm_f,
        'pct_e': pe_f,
        'pct_v': pv_f,
        'favorito': fav_lbl,
        'zebra': zeb_lbl,
        'indice_zebra': indice_zebra,
        'zebra_alta': ativar_alerta,
        'lado_zebra': lado_zebra,
        'peso_zebra_aplicado': round(shift, 4),
    }


def _treinar_perceptron_balanceamento_features(
    D_mat: np.ndarray,
    mando_vec: np.ndarray,
    z_vec: np.ndarray,
    y_arr: np.ndarray,
    pesos_amostra: np.ndarray,
    max_epocas: int = 240,
) -> dict:
    """
    Perceptron focado 100% no balanceamento dos pesos NÃO-NEGATIVOS das 42 features
    do confronto + bias de mando + peso de zebra aprendido nos jogos passados:

        score_k = sum_i(w[i] * d_k[i]) + b_mando * mando_k - w_zebra * z_k

    Regras estritas preservadas:
      - w[i] >= 0.15 (NUNCA inverte a direção lógica de nenhuma das 42 features!).
      - w_zebra >= 0.0 (só freia o favorito se nos confrontos passados o favorito realmente tropeçou).
      - tau_emp > 0 define a zona central de empate (-tau_emp <= score <= +tau_emp).
      - Pocket Perceptron mantém o melhor conjunto de pesos que acerta a maioria dos jogos.
    """
    N, F = D_mat.shape
    w = np.ones(F, dtype=np.float64)
    b_mando = 0.0
    w_zebra = 0.0

    # Normaliza pesos das amostras para média 1.0
    w_s = np.asarray(pesos_amostra, dtype=np.float64)
    w_s = np.clip(w_s / max(1e-6, float(np.mean(w_s))), 0.25, 3.0)

    # Escala inicial dos scores brutos (sum(d_k)) para calibrar tau_emp e taxa de aprendizado
    scores_ini = D_mat @ w
    std_ini = max(3.0, float(np.std(scores_ini)))
    taxa_emp_hist = float(np.sum(w_s[y_arr == 1])) / max(1e-6, float(np.sum(w_s)))
    # Zona inicial de empate proporcional à dispersão dos scores e taxa real de empates
    tau_emp = max(1.2, std_ini * (0.22 + 0.45 * taxa_emp_hist))

    # Normalizador por amostra para passo estável do Perceptron
    norma_d = np.sqrt(np.sum(D_mat ** 2, axis=1) + 16.0)

    def _avaliar(wv, bm, wz, te):
        sc = (D_mat @ wv) + bm * mando_vec - wz * z_vec
        preds = np.where(sc > te, 0, np.where(sc < -te, 2, 1))
        ac = int(np.sum(preds == y_arr))
        ac_pond = float(np.sum(w_s[preds == y_arr]))
        return sc, preds, ac, ac_pond

    _, _, best_ac, best_pond = _avaliar(w, b_mando, w_zebra, tau_emp)
    w_best = w.copy()
    bm_best = b_mando
    wz_best = w_zebra
    te_best = tau_emp
    epocas_rodadas = 0
    margem = max(0.35, std_ini * 0.06)

    for ep in range(max_epocas):
        epocas_rodadas = ep + 1
        eta = 0.20 / (1.0 + 0.015 * ep)
        atualizou = False

        indices = range(N) if (ep % 2 == 0) else range(N - 1, -1, -1)
        for k in indices:
            dk = D_mat[k]
            mk = float(mando_vec[k])
            zk = float(z_vec[k])
            yk = int(y_arr[k])
            sc_k = float(np.dot(w, dk) + b_mando * mk - w_zebra * zk)

            passo = (eta * float(w_s[k])) / float(norma_d[k])

            if yk == 0 and sc_k <= tau_emp + margem:
                # Deveria ser Vitória Mandante -> reforça features positivas, reduz negativas
                w = np.clip(w + passo * dk, 0.15, 2.80)
                b_mando = float(np.clip(b_mando + passo * mk * 1.5, -4.0, 4.0))
                w_zebra = float(np.clip(w_zebra - passo * zk * 1.2, 0.0, 2.2))
                if sc_k > 0:
                    tau_emp = max(0.8, tau_emp - eta * 0.06 * float(w_s[k]))
                atualizou = True
            elif yk == 2 and sc_k >= -(tau_emp + margem):
                # Deveria ser Vitória Visitante -> reforça features negativas, reduz positivas
                w = np.clip(w - passo * dk, 0.15, 2.80)
                b_mando = float(np.clip(b_mando - passo * mk * 1.5, -4.0, 4.0))
                w_zebra = float(np.clip(w_zebra + passo * zk * 1.2, 0.0, 2.2))
                if sc_k < 0:
                    tau_emp = max(0.8, tau_emp - eta * 0.06 * float(w_s[k]))
                atualizou = True
            elif yk == 1 and abs(sc_k) > max(0.4, tau_emp - margem * 0.5):
                # Deveria ser Empate -> freia o lado que exagerou no score e ajusta tau_emp / w_zebra
                sinal_erro = 1.0 if sc_k > 0 else -1.0
                w = np.clip(w - (passo * 0.70 * sinal_erro) * dk, 0.15, 2.80)
                b_mando = float(np.clip(b_mando - passo * 0.8 * sinal_erro * mk, -4.0, 4.0))
                if sinal_erro * zk > 0:
                    # Era favorito apontado por z_k e empatou -> aumenta o peso de zebra!
                    w_zebra = float(np.clip(w_zebra + passo * abs(zk) * 1.6, 0.0, 2.2))
                tau_emp = min(std_ini * 0.95, tau_emp + eta * 0.10 * float(w_s[k]))
                atualizou = True

        # Re-normaliza média dos 42 pesos para 1.0 (mantém a escala das 42 features sempre limpa!)
        media_w = float(np.mean(w))
        if media_w > 1e-6:
            w = w / media_w
            b_mando /= media_w
            w_zebra /= media_w
            tau_emp /= media_w
        # Puxão bem leve em direção a 1.0 para evitar overfitting em poucos jogos
        w = 0.992 * w + 0.008 * 1.0
        tau_emp = float(np.clip(tau_emp, 0.8, max(3.5, std_ini * 0.85)))
        w_zebra = float(np.clip(w_zebra, 0.0, 2.2))

        _, _, ac, ac_pond = _avaliar(w, b_mando, w_zebra, tau_emp)
        if ac > best_ac or (ac == best_ac and ac_pond > best_pond):
            best_ac = ac
            best_pond = ac_pond
            w_best = w.copy()
            bm_best = b_mando
            wz_best = w_zebra
            te_best = tau_emp

        if not atualizou:
            break
        if best_ac == N and ep >= 20:
            break

    sc_best, preds_best, _, _ = _avaliar(w_best, bm_best, wz_best, te_best)
    return {
        'w': w_best,
        'b_mando': bm_best,
        'w_zebra': wz_best,
        'tau_emp': te_best,
        'acertos': best_ac,
        'epocas': epocas_rodadas,
        'scores_hist': sc_best,
        'preds_hist': preds_best,
    }


def _scores_perceptron_para_probs(
    score: float,
    escala_score: float,
    tau_emp: float,
    taxa_emp_base: float = 0.28,
) -> tuple[float, float, float]:
    """
    Converte o score linear balanceado das 42 features em probabilidades realistas
    (Casa, Empate, Fora) preservando 100% a ordem e coerência das features:
      - score > 0 => Mandante > Visitante (sempre!)
      - score < 0 => Visitante > Mandante (sempre!)
      - Empate é máximo em score == 0 (até ~36%) e cai suavemente com |score| (até ~16%).
    """
    esc = max(4.5, float(escala_score))
    z_val = float(score) / esc

    # Empate realista no futebol: máximo perto de score=0 (~33%-37%), caindo em jogos desequilibrados (~16%-20%)
    p_emp_pico = float(np.clip(0.28 + 0.24 * float(taxa_emp_base), 0.30, 0.38))
    largura_emp = max(0.85, (float(tau_emp) / esc) * 1.45)
    p_emp = float(np.clip(0.16 + (p_emp_pico - 0.16) * np.exp(-0.5 * ((z_val / largura_emp) ** 2)), 0.16, 0.38))

    # Divisão entre Mandante e Visitante estritamente monotônica no score balanceado
    ratio_m = float(1.0 / (1.0 + np.exp(-np.clip(z_val * 1.35, -6.0, 6.0))))
    resto = 1.0 - p_emp
    p_m = float(np.clip(resto * ratio_m, 0.05, 0.80))
    p_v = float(np.clip(resto - p_m, 0.05, 0.80))
    tot = p_m + p_emp + p_v
    pm_f = round(p_m / tot, 4)
    pe_f = round(p_emp / tot, 4)
    pv_f = round(1.0 - pm_f - pe_f, 4)
    return pm_f, pe_f, pv_f


def _treinar_perceptron_ajuste_total_confronto(
    X: np.ndarray,
    y: np.ndarray,
    pesos_amostra: np.ndarray,
    max_epocas: int = 500,
) -> dict:
    """
    Perceptron Multicamadas (1 camada oculta, NumPy puro) sobre as 42 features balanceadas
    do confronto. Ajusta iterativamente os pesos até acertar todos os jogos passados
    do confronto (ex.: 101/101 em Manchester City x Chelsea), com regularização leve.
    """
    N, F = X.shape
    H = min(56, max(16, N // 2 + 10))
    rng = np.random.RandomState(42)
    W1 = rng.randn(F, H) * np.sqrt(2.0 / (F + H))
    b1 = np.zeros(H, dtype=np.float64)
    W2 = rng.randn(H, 3) * np.sqrt(2.0 / (H + 3))
    b2 = np.zeros(3, dtype=np.float64)

    Y = np.zeros((N, 3), dtype=np.float64)
    Y[np.arange(N), y] = 1.0
    ws = np.asarray(pesos_amostra, dtype=np.float64)
    ws = np.clip(ws / max(1e-6, float(np.mean(ws))), 0.30, 2.80)[:, None]

    params = [W1, b1, W2, b2]
    m_ad = [np.zeros_like(p) for p in params]
    v_ad = [np.zeros_like(p) for p in params]
    lr = 0.032
    l2 = 2e-4

    best_ac = -1
    best_params = [p.copy() for p in params]
    best_P = None
    epocas_rodadas = 0

    for ep in range(1, max_epocas + 1):
        epocas_rodadas = ep
        Z1 = X @ params[0] + params[1]
        A1 = np.tanh(Z1)
        Z2 = A1 @ params[2] + params[3]
        Z2s = Z2 - np.max(Z2, axis=1, keepdims=True)
        E = np.exp(Z2s)
        P = E / np.sum(E, axis=1, keepdims=True)

        preds = np.argmax(P, axis=1)
        ac = int(np.sum(preds == y))
        if ac > best_ac:
            best_ac = ac
            best_params = [p.copy() for p in params]
            best_P = P.copy()
        if ac == N:
            best_ac = ac
            best_params = [p.copy() for p in params]
            best_P = P.copy()
            break

        dZ2 = ((P - Y) * ws) / N
        dW2 = A1.T @ dZ2 + l2 * params[2]
        db2 = np.sum(dZ2, axis=0)
        dA1 = dZ2 @ params[2].T
        dZ1 = dA1 * (1.0 - A1 * A1)
        dW1 = X.T @ dZ1 + l2 * params[0]
        db1 = np.sum(dZ1, axis=0)

        grads = [dW1, db1, dW2, db2]
        bc1 = 1.0 - 0.9 ** ep
        bc2 = 1.0 - 0.999 ** ep
        for i in range(4):
            m_ad[i] = 0.9 * m_ad[i] + 0.1 * grads[i]
            v_ad[i] = 0.999 * v_ad[i] + 0.001 * (grads[i] ** 2)
            mh = m_ad[i] / bc1
            vh = v_ad[i] / bc2
            params[i] -= lr * mh / (np.sqrt(vh) + 1e-8)

    if best_P is None:
        Z1 = X @ best_params[0] + best_params[1]
        Z2 = np.tanh(Z1) @ best_params[2] + best_params[3]
        Z2s = Z2 - np.max(Z2, axis=1, keepdims=True)
        E = np.exp(Z2s)
        best_P = E / np.sum(E, axis=1, keepdims=True)

    return {
        'W1': best_params[0],
        'b1': best_params[1],
        'W2': best_params[2],
        'b2': best_params[3],
        'acertos': best_ac,
        'epocas': epocas_rodadas,
        'P_hist': best_P,
    }


def recomendar_palpite_loteca_ia(
    pct_m: float,
    pct_e: float,
    pct_v: float,
    m_nome: str = "Mandante",
    v_nome: str = "Visitante",
    risco_soberba: float = 0.0,
    zebra_alta: bool = False,
    lado_zebra: str = None,
    ult5_casa_m: dict = None,
    ult5_fora_v: dict = None,
) -> dict:
    """
    Determina a recomendação tática da IA para o volante (Seco vs Duplo / alerta de Triplo)
    e indica explicitamente ONDE jogar o duplo:
      - 'Casa ou Empate' [1X]
      - 'Fora ou Empate' [X2]
      - 'Casa ou Fora'   [12]
    Regra especial de Zebra na Semana:
      Se houver Zebra na semana (`zebra_alta=True`) e a IA pedir Duplo (`quer_duplo=True`),
      na aposta SECA nunca marca o favorito com Copa — escolhe entre a 2ª opção do duplo
      e o oposto ao favorito (ex.: se escolheu [1X] com zebra fora, no seco vai de [X] ou [2]).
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
    mapa_col = {
        '1': (f"Casa [1] ({m_nome})", pm),
        'X': ("Empate [X] (Coluna do Meio)", pe),
        '2': (f"Fora [2] ({v_nome})", pv),
    }
    opcoes_seco = [
        ('1', mapa_col['1'][0], pm),
        ('X', mapa_col['X'][0], pe),
        ('2', mapa_col['2'][0], pv),
    ]
    opcoes_seco.sort(key=lambda x: x[2], reverse=True)
    cod_seco, rotulo_seco, prob_lider = opcoes_seco[0]
    margem_1_para_2 = prob_lider - opcoes_seco[1][2]
    dispersao_max_min = prob_lider - opcoes_seco[2][2]

    # Se tem zebra na semana, a IA sempre pede proteção (ou aplica o seco anti-favorito!)
    seco_confiavel = (
        not zebra_alta
        and (
            (cod_seco == '1' and pm >= 0.53 and margem_1_para_2 >= 0.19 and risco_soberba < 0.40)
            or (cod_seco == '2' and pv >= 0.51 and margem_1_para_2 >= 0.18 and risco_soberba < 0.40)
        )
    )
    quer_duplo = not seco_confiavel
    alerta_triplo = (dispersao_max_min <= 0.08)

    # REGRA DE SECO NA ZEBRA DA SEMANA + DESEMPATE DECISIVO POR ÚLTIMOS 5 JOGOS CASA/FORA:
    # Se tem zebra na semana e a IA quer duplo (ex: [1X]), no SECO marca a 2ª opção do duplo ou o oposto (ex: [X] ou [2])!
    meta_mando = _extrair_metricas_ult5_mando(ult5_casa_m, ult5_fora_v)
    prob_seco_efetivo = prob_lider
    if zebra_alta and quer_duplo:
        col_fav_copa = '1' if lado_zebra == 'V' else ('2' if lado_zebra == 'M' else opcoes_seco[0][0])
        if cod_seco == col_fav_copa and col_fav_copa in ('1', '2'):
            segunda_duplo = next((c for c in cod_duplo if c != col_fav_copa), 'X')
            col_oposta = '2' if col_fav_copa == '1' else '1'
            cands_anti = []
            for c_cand in dict.fromkeys([segunda_duplo, col_oposta]):
                rot_c, pr_c = mapa_col[c_cand]
                bonus_m = 0.0
                if meta_mando['conf'] > 0.0:
                    if c_cand == '2' and abs(pe - pv) <= 0.025 and meta_mando['ap_f'] >= 0.73 and (meta_mando['ap_f'] - meta_mando['ap_c']) >= 0.22:
                        bonus_m = 0.025
                    elif c_cand == '1' and abs(pe - pm) <= 0.025 and meta_mando['ap_c'] >= 0.73 and (meta_mando['ap_c'] - meta_mando['ap_f']) >= 0.22:
                        bonus_m = 0.025
                cands_anti.append((c_cand, rot_c, pr_c, pr_c + bonus_m))
            cands_anti.sort(key=lambda x: x[3], reverse=True)
            cod_seco, rotulo_seco, prob_seco_efetivo, _ = cands_anti[0]
    elif not zebra_alta and meta_mando['conf'] > 0.0 and cod_seco in ('1', '2') and abs(pm - pv) <= 0.04:
        # Jogo super equilibrado entre Casa e Fora: últimos 5 jogos no mando decidem quem ganha!
        if meta_mando['vant_mando'] >= 0.18 and pm + 0.04 >= pe:
            cod_seco, rotulo_seco, prob_seco_efetivo = '1', mapa_col['1'][0], pm
        elif meta_mando['vant_mando'] <= -0.18 and pv + 0.04 >= pe:
            cod_seco, rotulo_seco, prob_seco_efetivo = '2', mapa_col['2'][0], pv

    if quer_duplo:
        acao_principal = f"DUPLO: {onde_duplo.upper()} [{cod_duplo}]"
        resumo_curto = (
            f"🎯 PALPITE IA: JOGAR DUPLO ➔ {onde_duplo.upper()} [{cod_duplo}]  "
            f"({nomes_duplo} • Cobre {cob_duplo:.1%})"
        )
        if zebra_alta:
            complemento = f"🚨 Zebra na Semana: no Seco ir de {rotulo_seco} ({prob_seco_efetivo:.1%})"
        elif alerta_triplo:
            complemento = f"Jogo super parelho (candidato a Triplo [1X2]); no Duplo ir de {onde_duplo} [{cod_duplo}]"
        else:
            complemento = f"Se for obrigado a ir Seco: {rotulo_seco} ({prob_seco_efetivo:.1%})"
    else:
        acao_principal = f"SECO: {rotulo_seco}"
        resumo_curto = (
            f"🎯 PALPITE IA: SECO ➔ {rotulo_seco} ({prob_seco_efetivo:.1%})"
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
        'prob_lider': round(prob_seco_efetivo, 4),
        'acao_principal': acao_principal,
        'resumo_curto': resumo_curto,
        'complemento': complemento,
    }


def calcular_prob_13_e_14(probs_escolhidas: list) -> tuple[float, float]:
    """
    Calcula via distribuição Poisson-Binomial exata (para 14 jogos independentes):
      - p14: probabilidade exata de 14 acertos
      - p13_ou_14: probabilidade exata de 13 ou 14 acertos (faixas premiadas da Loteca)
    """
    if not probs_escolhidas:
        return 0.0, 0.0
    ps = [max(0.0, min(1.0, float(p))) for p in probs_escolhidas]
    p14 = 1.0
    for p in ps:
        p14 *= p
    p13 = 0.0
    for i, p in enumerate(ps):
        if p > 1e-9:
            p13 += (p14 / p) * (1.0 - p)
        else:
            prod = 1.0 - p
            for j, pj in enumerate(ps):
                if j != i:
                    prod *= pj
            p13 += prod
    return float(p14), float(min(1.0, p14 + p13))


def calibrar_ia_confronto_h2h(
    jogo_atual,
    h2h_passado: dict,
    ctx_m: dict = None,
    ctx_v: dict = None,
    prob_global: dict = None,
    ult5_casa_m: dict = None,
    ult5_fora_v: dict = None,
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

    prob_m_base = _sf(jogo_atual.get('Prob_Vit_M_Bruto', jogo_atual.get('Prob_Vit_M', 0.44)), 0.44)
    prob_e_base = _sf(jogo_atual.get('Prob_Emp_Bruto', jogo_atual.get('Prob_Emp', 0.28)), 0.28)
    prob_v_base = _sf(jogo_atual.get('Prob_Vit_V_Bruto', jogo_atual.get('Prob_Vit_V', 0.28)), 0.28)

    tem_global = bool(
        prob_global
        and prob_global.get('pct_m') is not None
        and prob_global.get('pct_e') is not None
        and prob_global.get('pct_v') is not None
    )
    if tem_global:
        pm_glob = float(prob_global['pct_m'])
        pe_glob = float(prob_global['pct_e'])
        pv_glob = float(prob_global['pct_v'])
        sg = max(1e-6, pm_glob + pe_glob + pv_glob)
        pm_glob, pe_glob, pv_glob = pm_glob / sg, pe_glob / sg, pv_glob / sg
    else:
        pm_glob, pe_glob, pv_glob = prob_m_base, prob_e_base, prob_v_base

    comp_at = str(jogo_atual.get('Competicao', '') or '').strip()
    eh_copa_at = comp_at in (
        'Copa do Brasil', 'Libertadores', 'Sudamericana',
        'UEFA Champions League', 'UEFA Europa League', 'Europa League',
        'Copa do Nordeste', 'Copa Verde', 'Copa do Mundo',
    )
    fase_fmt_top = str(jogo_atual.get('Fase_Formatada', '') or '')
    rod_top = _si(jogo_atual.get('Rodada', None), extrair_numero_rodada(jogo_atual.get('Rodada'), fase_fmt_top))
    if rod_top <= 0:
        rod_top = extrair_numero_rodada(None, fase_fmt_top)
    pos_m_top = _si(jogo_atual.get('Posicao_Mandante', 0), 0)
    pos_v_top = _si(jogo_atual.get('Posicao_Visitante', 0), 0)

    rc_m_ctx = float(ctx_m.get('risco_soberba', 0.0)) if ctx_m else _sf(jogo_atual.get('Soberba_Mandante', 0.0), 0.0)
    rc_v_ctx = float(ctx_v.get('risco_soberba', 0.0)) if ctx_v else _sf(jogo_atual.get('Soberba_Visitante', 0.0), 0.0)
    sob_m_ctx = calcular_soberba(rc_m_ctx, pos_m_top, pos_v_top) if rc_m_ctx > 0 else 0.0
    sob_v_ctx = calcular_soberba(rc_v_ctx, pos_v_top, pos_m_top) if rc_v_ctx > 0 else 0.0
    des_m_ctx = _sf(jogo_atual.get('Desespero_Mandante', 0.0), 0.0)
    des_v_ctx = _sf(jogo_atual.get('Desespero_Visitante', 0.0), 0.0)
    cls_ctx = _si(jogo_atual.get('É_Clássico', 0), 0)
    pts_tab_m_top = _sf(jogo_atual.get('Pontos_Mandante', 0.0), 0.0)
    pts_tab_v_top = _sf(jogo_atual.get('Pontos_Visitante', 0.0), 0.0)
    diff_pts_tab_at = _sf(jogo_atual.get('Diferenca_Pontos_Tabela', pts_tab_m_top - pts_tab_v_top), pts_tab_m_top - pts_tab_v_top)

    pm_g0, pe_g0, pv_g0, _ = aplicar_fator_decisivo_ultimos_mando(
        pm_glob, pe_glob, pv_glob,
        ult5_casa_m=ult5_casa_m, ult5_fora_v=ult5_fora_v,
        diff_pts_tabela=diff_pts_tab_at, diff_pts_ia=0.0,
    )
    res_cal_0 = aplicar_regras_zebra_calendario(
        pm_g0, pe_g0, pv_g0,
        risco_copa_m=rc_m_ctx, risco_copa_v=rc_v_ctx,
        soberba_m=sob_m_ctx, soberba_v=sob_v_ctx,
        pos_m=pos_m_top, pos_v=pos_v_top, rodada=rod_top,
        eh_copa_jogo=eh_copa_at,
        diff_pts_tabela=diff_pts_tab_at,
        diff_pts_ia=0.0,
        ult5_casa_m=ult5_casa_m,
        ult5_fora_v=ult5_fora_v,
    )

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
            'pct_m': res_cal_0['pct_m'],
            'pct_e': res_cal_0['pct_e'],
            'pct_v': res_cal_0['pct_v'],
            'favorito': res_cal_0['favorito'],
            'zebra': res_cal_0['zebra'],
            'indice_zebra': res_cal_0['indice_zebra'],
            'zebra_alta': res_cal_0['zebra_alta'],
            'lado_zebra': res_cal_0['lado_zebra'],
            'diff_pts_tabela': round(diff_pts_tab_at, 2),
            'diff_pts_ia': 0.0,
            'pts_ia_m': 105.0,
            'pts_ia_v': 105.0,
            'risco_copa_m': round(rc_m_ctx, 3),
            'risco_copa_v': round(rc_v_ctx, 3),
            'etapas_probs': [
                [round(pm_glob, 3), round(pe_glob, 3), round(pv_glob, 3)],
                [round(pm_glob, 3), round(pe_glob, 3), round(pv_glob, 3)],
                [round(pm_g0, 3), round(pe_g0, 3), round(pv_g0, 3)],
                [round(res_cal_0['pct_m'], 3), round(res_cal_0['pct_e'], 3), round(res_cal_0['pct_v'], 3)],
            ],
            'cats_pts_m': [7.5, 12.5, 20.0, 15.0, 12.5, 20.0, 17.5],
            'cats_pts_v': [7.5, 12.5, 20.0, 15.0, 12.5, 20.0, 17.5],
            'top_features': [],
        }

    # ── 1. Extrair vetor de 42 features pré-jogo + sinais de zebra de cada confronto histórico (k = 0..N-1) ──
    D_list = []       # Diferenciais (pts_M_atual - pts_V_atual) [42]
    R_list = []       # Valores brutos normalizados [42]
    mando_list = []   # +1.0 se M_atual jogou em casa, -1.0 se M_atual jogou fora
    fav_base_list = []     # Favoritismo base sob ótica M_atual - V_atual na época de j_k
    idx_zebra_list = []    # Índice de zebra na época de j_k (0..1)
    sinal_zebra_list = []  # +idx_z se M_atual era a zebra, -idx_z se V_atual era a zebra, 0 se parelho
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
        idx_zk = float(probs_bk.get('indice_zebra', 0.20))
        lado_zk = probs_bk.get('lado_zebra')  # 'M' (mandante hk) ou 'V' (visitante ak)
        if hk == m_canon:
            D_list.append(pm_k - pv_k)
            R_list.append(rn_k)
            mando_list.append(1.0)
            fav_base_list.append(float(probs_bk['pct_m']) - float(probs_bk['pct_v']))
            idx_zebra_list.append(idx_zk)
            sinal_zebra_list.append(idx_zk if lado_zk == 'M' else (-idx_zk if lado_zk == 'V' else 0.0))
            y_list.append(0 if gmk > gvk else (1 if gmk == gvk else 2))
        else:
            D_list.append(pv_k - pm_k)
            R_list.append(rn_k)
            mando_list.append(-1.0)
            fav_base_list.append(float(probs_bk['pct_v']) - float(probs_bk['pct_m']))
            idx_zebra_list.append(idx_zk)
            sinal_zebra_list.append(idx_zk if lado_zk == 'V' else (-idx_zk if lado_zk == 'M' else 0.0))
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

    # ── 3. Perceptron de Balanceamento das 42 Features (pesos >= 0, sem inverter regras!) ──
    D_mat = np.vstack(D_list)                                       # (N, 42) — diferencial bruto das 42 features
    mando_vec = np.array(mando_list, dtype=np.float64)              # (N,)
    fav_base_vec = np.array(fav_base_list, dtype=np.float64)        # (N,)
    idx_zebra_vec = np.array(idx_zebra_list, dtype=np.float64)      # (N,)
    sinal_zebra_vec = np.array(sinal_zebra_list, dtype=np.float64)  # (N,) — +idx_z se M era zebra, -idx_z se V era zebra
    y_arr = np.array(y_list, dtype=np.int64)                        # (N,)
    w_samp = np.array(pesos_amostra, dtype=np.float64)              # (N,)
    w_samp = w_samp / max(1e-6, np.mean(w_samp))

    # Vetor de sinal de favoritismo/zebra para o Perceptron:
    # z_k > 0 quando M_atual era super-favorito (V_atual era zebra); z_k < 0 quando V_atual era super-favorito
    z_vec = -sinal_zebra_vec * 6.0

    fav_at_val = float(prob_m_base - prob_v_base)
    _, _, idx_z_at_base, z_alta_base, lado_z_at_base = _avaliar_indice_zebra_base(
        prob_m_base, prob_e_base, prob_v_base,
        soberba_m=sob_m_ctx, soberba_v=sob_v_ctx,
        des_m=des_m_ctx, des_v=des_v_ctx, classico=cls_ctx,
    )
    z_at_val = (idx_z_at_base * 6.0) if lado_z_at_base == 'V' else (-(idx_z_at_base * 6.0) if lado_z_at_base == 'M' else 0.0)

    # Medir similaridade de condições (42 features + mesmo mando + favoritismo parecido)
    mu_D = np.mean(D_mat, axis=0)
    sd_D = np.maximum(0.25, np.std(D_mat, axis=0))
    ZD = np.clip((D_mat - mu_D) / sd_D, -4.0, 4.0)
    zd_at = np.clip((d_at - mu_D) / sd_D, -4.0, 4.0)

    dist2_feat = np.mean((ZD - zd_at[None, :]) ** 2, axis=1)
    med_df = max(0.35, float(np.median(dist2_feat))) if N > 1 else 1.0
    sim_feat = np.exp(-dist2_feat / (2.0 * med_df))
    fator_mando_sim = np.where(mando_vec > 0, 1.35, 0.65)
    fator_fav_sim = np.exp(-((fav_base_vec - fav_at_val) ** 2) / 0.14)
    sim_cond_vec = sim_feat * fator_mando_sim * (0.55 + 0.45 * fator_fav_sim)

    # Peso de treino combina relevância histórica + proximidade das mesmas condições
    w_treino_perc = w_samp * (0.60 + 0.80 * sim_cond_vec)

    # Treina Etapa 1: Perceptron linear nos 42 pesos não-negativos das features + mando + freio de zebra
    res_perc = _treinar_perceptron_balanceamento_features(
        D_mat, mando_vec, z_vec, y_arr, w_treino_perc, max_epocas=200
    )

    pesos_42_lin = res_perc['w']
    b_mando_perc = float(res_perc['b_mando'])
    w_zebra_perc = float(res_perc['w_zebra'])
    tau_emp_perc = float(res_perc['tau_emp'])
    scores_hist = res_perc['scores_hist']

    # Etapa 2: Perceptron Multicamadas ajustando os pesos das 42 features até acertar todos os jogos do confronto
    R_mat = np.vstack(R_list)
    mu_R = np.mean(R_mat, axis=0)
    sd_R = np.maximum(0.12, np.std(R_mat, axis=0))
    ZR = np.clip((R_mat - mu_R) / sd_R, -4.0, 4.0)
    zr_at = np.clip((rn_at - mu_R) / sd_R, -4.0, 4.0)

    w_sqrt = np.sqrt(pesos_42_lin)[None, :]
    X_mlp_h = np.hstack([
        ZD * w_sqrt,
        ZR * w_sqrt * 0.65,
        mando_vec[:, None] * 1.15,
        (z_vec[:, None] / 6.0) * 0.85,
    ])
    x_mlp_at = np.concatenate([
        zd_at * np.sqrt(pesos_42_lin),
        zr_at * np.sqrt(pesos_42_lin) * 0.65,
        np.array([1.15, (z_at_val / 6.0) * 0.85], dtype=np.float64),
    ])

    res_mlp = _treinar_perceptron_ajuste_total_confronto(
        X_mlp_h, y_arr, w_treino_perc, max_epocas=500
    )
    acertos_ajustada = int(res_mlp['acertos'])
    epocas_perc = int(res_mlp['epocas'])
    P_hist_mlp = res_mlp['P_hist']

    # Combina a importância positiva das 42 features aprendida nas Etapas 1 e 2 (sempre > 0, média 1.0!)
    imp_mlp_42 = (
        np.linalg.norm(res_mlp['W1'][0:42, :], axis=1)
        + 0.55 * np.linalg.norm(res_mlp['W1'][42:84, :], axis=1)
    )
    if float(np.mean(imp_mlp_42)) > 1e-6:
        imp_mlp_norm = imp_mlp_42 / float(np.mean(imp_mlp_42))
        pesos_42 = np.clip(0.55 * pesos_42_lin + 0.45 * imp_mlp_norm, 0.20, 2.80)
        pesos_42 = pesos_42 / float(np.mean(pesos_42))
    else:
        pesos_42 = pesos_42_lin

    # Regras das 42 features 100% preservadas: NUNCA inverte sinal e NUNCA injeta viés artificial nas features
    sinais_42 = np.ones(42, dtype=np.float64)
    vies_42 = [0.0] * 42

    # Escala dos scores históricos e taxa de empates ponderada no confronto
    escala_s = max(6.5, float(np.std(scores_hist)) * 1.15)
    taxa_emp_hist = float(np.sum(w_treino_perc[y_arr == 1])) / max(1e-6, float(np.sum(w_treino_perc)))

    # Contabilizar acertos no duplo sobre os N confrontos passados
    top2_hist = np.argsort(P_hist_mlp, axis=1)[:, -2:]
    acertos_duplo = int(np.sum([int(y_arr[i]) in top2_hist[i] for i in range(N)]))

    # ── 4. Projeção Balanceada (Score das 42 Features + Perceptron Ajustado do Confronto) ──
    score_features_at = float(np.dot(pesos_42, d_at))
    freio_zebra_at = w_zebra_perc * z_at_val
    score_at_total = score_features_at + b_mando_perc * 1.0 - freio_zebra_at

    pm_feat, pe_feat, pv_feat = _scores_perceptron_para_probs(
        score_at_total, escala_s, tau_emp_perc, taxa_emp_hist
    )

    # Projeção suavizada (com temperatura controlada) do Perceptron 100% ajustado no confronto
    z1_at = x_mlp_at @ res_mlp['W1'] + res_mlp['b1']
    z2_at = np.tanh(z1_at) @ res_mlp['W2'] + res_mlp['b2']
    z2_t = (z2_at - float(np.max(z2_at))) / 2.25
    e_at = np.exp(z2_t)
    p_mlp_at = e_at / float(np.sum(e_at))

    # Combinação calibrada:
    # Quando temos a âncora global treinada nos ~75.000 jogos reais (Elo c/ margem + EWMA + forma geral),
    # ela comanda a calibração probabilística (74%) combinada ao Perceptron balanceado do confronto (26%).
    if tem_global:
        peso_mlp = min(0.12, (N / (N + 10.0)) * 0.12)
        peso_feat = min(0.14, (N / (N + 6.0)) * 0.14)
        peso_glob = 1.0 - peso_mlp - peso_feat
        p_m_mix = peso_glob * pm_glob + peso_feat * pm_feat + peso_mlp * float(p_mlp_at[0])
        p_e_mix = peso_glob * pe_glob + peso_feat * pe_feat + peso_mlp * float(p_mlp_at[1])
        p_v_mix = peso_glob * pv_glob + peso_feat * pv_feat + peso_mlp * float(p_mlp_at[2])
    else:
        peso_mlp = min(0.38, (N / (N + 6.0)) * 0.38)
        peso_feat = min(0.52, (N / (N + 3.0)) * 0.52)
        peso_base = max(0.10, 1.0 - peso_mlp - peso_feat)
        p_m_mix = peso_base * prob_m_base + peso_feat * pm_feat + peso_mlp * float(p_mlp_at[0])
        p_e_mix = peso_base * prob_e_base + peso_feat * pe_feat + peso_mlp * float(p_mlp_at[1])
        p_v_mix = peso_base * prob_v_base + peso_feat * pv_feat + peso_mlp * float(p_mlp_at[2])

    # Garante empate em faixa realista (15%..38%) e soma exata 100%
    p_e_cal = float(np.clip(p_e_mix, 0.15, 0.38))
    soma_mv = max(1e-6, p_m_mix + p_v_mix)
    resto_mv = 1.0 - p_e_cal
    p_m_cal = float(np.clip(resto_mv * (p_m_mix / soma_mv), 0.04, 0.85))
    p_v_cal = float(np.clip(resto_mv - p_m_cal, 0.04, 0.85))
    tot_mix = max(1e-6, p_m_cal + p_e_cal + p_v_cal)

    pct_m_pre = float(round(p_m_cal / tot_mix, 4))
    pct_e_pre = float(round(p_e_cal / tot_mix, 4))
    pct_v_pre = float(round(1.0 - pct_m_pre - pct_e_pre, 4))

    # ── 5. Fator Decisivo dos Últimos 5 Jogos Casa/Fora + Regras de Copa/Zebra (>20 pts descarta Zebra) ──
    pm_mando_aj, pe_mando_aj, pv_mando_aj, meta_mando_aj = aplicar_fator_decisivo_ultimos_mando(
        pct_m_pre, pct_e_pre, pct_v_pre,
        ult5_casa_m=ult5_casa_m, ult5_fora_v=ult5_fora_v,
        diff_pts_tabela=diff_pts_tab_at, diff_pts_ia=score_features_at,
    )
    res_cal_aj = aplicar_regras_zebra_calendario(
        pm_mando_aj, pe_mando_aj, pv_mando_aj,
        risco_copa_m=rc_m_ctx, risco_copa_v=rc_v_ctx,
        soberba_m=sob_m_ctx, soberba_v=sob_v_ctx,
        pos_m=pos_m_at, pos_v=pos_v_at, rodada=rod_at,
        eh_copa_jogo=eh_copa_at,
        diff_pts_tabela=diff_pts_tab_at,
        diff_pts_ia=score_features_at,
        ult5_casa_m=ult5_casa_m,
        ult5_fora_v=ult5_fora_v,
    )
    pct_m_aj = float(res_cal_aj['pct_m'])
    pct_e_aj = float(res_cal_aj['pct_e'])
    pct_v_aj = float(res_cal_aj['pct_v'])
    fav_aj = res_cal_aj['favorito']
    zeb_aj = res_cal_aj['zebra']
    idx_z_aj = float(res_cal_aj['indice_zebra'])
    zebra_ativa_confronto = bool(res_cal_aj['zebra_alta'])
    lado_ref = res_cal_aj['lado_zebra']

    taxa_zebra_cond = None
    taxa_emp_cond = None
    if lado_ref in ('M', 'V'):
        mesmo_lado_fav = (fav_base_vec >= 0.08) if lado_ref == 'V' else (fav_base_vec <= -0.08)
        w_cond_z = w_samp * sim_cond_vec * np.where(mesmo_lado_fav, 1.85, 0.55)
        soma_wz = float(np.sum(w_cond_z))
        if soma_wz > 1e-6:
            cls_zebra = 2 if lado_ref == 'V' else 0
            taxa_zebra_cond = float(np.sum(w_cond_z[y_arr == cls_zebra]) / soma_wz)
            taxa_emp_cond = float(np.sum(w_cond_z[y_arr == 1]) / soma_wz)

    # Top features mais valorizadas pelo Perceptron neste confronto específico
    idx_top = np.argsort(pesos_42)[::-1][:5]
    top_features = [
        {'codigo': NOMES_42_FEATURES[int(i)], 'peso': round(float(pesos_42[int(i)]), 2)}
        for i in idx_top
    ]

    # Subtotais ponderados por categoria das 42 features (espelhando avaliar_features_ia)
    meio_42 = 0.5 * (pm_at + pv_at)
    delta_w42 = (pm_at - pv_at) * pesos_42
    teto_42 = np.maximum(5.0, 5.0 * pesos_42)
    pts_m_w42 = np.clip(meio_42 + 0.5 * delta_w42, 0.0, teto_42)
    pts_v_w42 = np.clip(meio_42 - 0.5 * delta_w42, 0.0, teto_42)
    fatias_cats = ((0, 3), (3, 8), (8, 16), (16, 22), (22, 27), (27, 35), (35, 42))
    cats_pts_m = [round(float(np.sum(pts_m_w42[a:b])), 2) for a, b in fatias_cats]
    cats_pts_v = [round(float(np.sum(pts_v_w42[a:b])), 2) for a, b in fatias_cats]
    tot_pts_m_ia = round(float(np.sum(pts_m_w42)), 2)
    tot_pts_v_ia = round(float(np.sum(pts_v_w42)), 2)

    return {
        'tem_historico': True,
        'total_passado': N,
        'acertos_base': acertos_base,
        'acertos_ajustada': acertos_ajustada,
        'acertos_duplo': acertos_duplo,
        'taxa_base': round(acertos_base / N, 4),
        'taxa_ajustada': round(acertos_ajustada / N, 4),
        'taxa_duplo': round(acertos_duplo / N, 4),
        'epocas_perceptron': epocas_perc,
        'pesos_42': [round(float(x), 4) for x in pesos_42],
        'sinais_42': [1.0] * 42,
        'vies_42': vies_42,
        'pct_m': pct_m_aj,
        'pct_e': pct_e_aj,
        'pct_v': pct_v_aj,
        'favorito': fav_aj,
        'zebra': zeb_aj,
        'indice_zebra': idx_z_aj,
        'zebra_alta': zebra_ativa_confronto,
        'lado_zebra': lado_ref,
        'diff_pts_tabela': round(diff_pts_tab_at, 2),
        'diff_pts_ia': round(score_features_at, 2),
        'pts_ia_m': tot_pts_m_ia,
        'pts_ia_v': tot_pts_v_ia,
        'risco_copa_m': round(rc_m_ctx, 3),
        'risco_copa_v': round(rc_v_ctx, 3),
        'etapas_probs': [
            [round(pm_glob, 3), round(pe_glob, 3), round(pv_glob, 3)],
            [round(pct_m_pre, 3), round(pct_e_pre, 3), round(pct_v_pre, 3)],
            [round(pm_mando_aj, 3), round(pe_mando_aj, 3), round(pv_mando_aj, 3)],
            [round(pct_m_aj, 3), round(pct_e_aj, 3), round(pct_v_aj, 3)],
        ],
        'cats_pts_m': cats_pts_m,
        'cats_pts_v': cats_pts_v,
        'peso_zebra_aplicado': round(abs(freio_zebra_at), 4),
        'w_zebra_perceptron': round(w_zebra_perc, 4),
        'taxa_zebra_confronto': round(taxa_zebra_cond, 4) if taxa_zebra_cond is not None else None,
        'taxa_empate_confronto': round(taxa_emp_cond, 4) if taxa_emp_cond is not None else None,
        'top_features': top_features,
    }



