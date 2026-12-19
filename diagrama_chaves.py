"""
PROJETO CHRONOS — Diagrama Visual de Chaves do Mata-Mata (Canvas Interativo)
Desenha a árvore real de chaveamento eliminatório (estilo TV / Champions / Copa do Brasil)
com caixas de confrontos, linhas conectoras ortogonais, placares de ida/volta/agregado,
pênaltis, troféu de campeão, modo Bilateral (Esq ➔ Final ⬅ Dir) e Linear (Esq ➔ Dir),
zoom, arraste (pan) e abertura direta do Raio-X de qualquer partida.
"""

import tkinter as tk
from tkinter import ttk
from config import THEME, FONTS
from utils import peso_ordem_fase, normalizar_texto


def _chave_vazia(fase: str, numero: int = 1, rotulo_a: str = "A definir", rotulo_b: str = "A definir") -> dict:
    eh_final = 'final' in str(fase).lower() and not any(
        x in str(fase).lower() for x in ('semi', 'oitav', 'quart', '16-avos')
    )
    return {
        'numero': numero,
        'titulo_chave': "GRANDE FINAL" if eh_final else f"Chave {numero}",
        'fase': fase,
        'eh_final': eh_final,
        'time_a': rotulo_a,
        'time_b': rotulo_b,
        'canon_a': '',
        'canon_b': '',
        'gols_a': 0,
        'gols_b': 0,
        'agregado_str': 'vs',
        'classificado': None,
        'canon_classificado': '',
        'criterio': '',
        'concluida': False,
        'placeholder': True,
        'jogos': [],
    }


def gerar_chaves_projetadas_copa(df_tab_liga: object = None, tabelas_grupos: dict = None) -> dict:
    """
    Gera o esqueleto visual projetado do Mata-Mata quando a copa ainda está na Fase de Liga
    (ex: Champions/Europa League 2026) ou na Fase de Grupos, preenchendo os clubes líderes atuais.
    """
    if df_tab_liga is not None and not df_tab_liga.empty and len(df_tab_liga) >= 24:
        times = [str(t) for t in df_tab_liga['Time'].tolist()]
        # Pareamento estilo UEFA: Playoffs (9º..24º) alimentando Oitavas (1º..8º)
        pares_poff = [(8, 23), (15, 16), (10, 21), (13, 18), (9, 22), (14, 17), (11, 20), (12, 19)]
        seeds_oit = [0, 7, 2, 5, 1, 6, 3, 4]
        playoffs = []
        oitavas = []
        for idx_k, ((i_a, i_b), i_seed) in enumerate(zip(pares_poff, seeds_oit), 1):
            ta = f"{i_a + 1}º {times[i_a]}"
            tb = f"{i_b + 1}º {times[i_b]}"
            ts = f"{i_seed + 1}º {times[i_seed]}"
            playoffs.append(_chave_vazia('Playoffs (Mata-Mata)', idx_k, ta, tb))
            oitavas.append(_chave_vazia('Oitavas de Final', idx_k, ts, f"Venc. Playoff #{idx_k}"))
        return {
            'Playoffs (Mata-Mata)': playoffs,
            'Oitavas de Final': oitavas,
            'Quartas de Final': [_chave_vazia('Quartas de Final', i + 1) for i in range(4)],
            'Semifinais': [_chave_vazia('Semifinais', i + 1) for i in range(2)],
            'Final': [_chave_vazia('Final', 1)],
        }

    if tabelas_grupos and len(tabelas_grupos) >= 4:
        nomes_g = sorted(tabelas_grupos.keys())
        oitavas = []
        for idx_g in range(0, min(8, len(nomes_g) - 1), 2):
            ga, gb = nomes_g[idx_g], nomes_g[idx_g + 1]
            ta_df, tb_df = tabelas_grupos[ga], tabelas_grupos[gb]
            a1 = f"1º {ga[-1]} ({ta_df.iloc[0]['Time']})" if len(ta_df) >= 1 else f"1º {ga}"
            b2 = f"2º {gb[-1]} ({tb_df.iloc[1]['Time']})" if len(tb_df) >= 2 else f"2º {gb}"
            b1 = f"1º {gb[-1]} ({tb_df.iloc[0]['Time']})" if len(tb_df) >= 1 else f"1º {gb}"
            a2 = f"2º {ga[-1]} ({ta_df.iloc[1]['Time']})" if len(ta_df) >= 2 else f"2º {ga}"
            oitavas.append(_chave_vazia('Oitavas de Final', len(oitavas) + 1, a1, b2))
            oitavas.append(_chave_vazia('Oitavas de Final', len(oitavas) + 1, b1, a2))
        while len(oitavas) < 8:
            oitavas.append(_chave_vazia('Oitavas de Final', len(oitavas) + 1))
        return {
            'Oitavas de Final': oitavas[:8],
            'Quartas de Final': [_chave_vazia('Quartas de Final', i + 1) for i in range(4)],
            'Semifinais': [_chave_vazia('Semifinais', i + 1) for i in range(2)],
            'Final': [_chave_vazia('Final', 1)],
        }

    return {
        'Oitavas de Final': [_chave_vazia('Oitavas de Final', i + 1) for i in range(8)],
        'Quartas de Final': [_chave_vazia('Quartas de Final', i + 1) for i in range(4)],
        'Semifinais': [_chave_vazia('Semifinais', i + 1) for i in range(2)],
        'Final': [_chave_vazia('Final', 1)],
    }


def _enriquecer_chave(ch: dict) -> dict:
    """Garante campos canônicos no dicionário da chave retornado pelo GerenciadorDados."""
    c = dict(ch)
    jogos = c.get('jogos', [])
    if 'canon_a' not in c:
        if jogos:
            c['canon_a'] = jogos[0].get('canon_m', c['time_a'])
            c['canon_b'] = jogos[0].get('canon_v', c['time_b'])
        else:
            c['canon_a'] = str(c.get('time_a', ''))
            c['canon_b'] = str(c.get('time_b', ''))
    cls = c.get('classificado')
    if cls == c.get('time_a'):
        c['canon_classificado'] = c['canon_a']
    elif cls == c.get('time_b'):
        c['canon_classificado'] = c['canon_b']
    else:
        c['canon_classificado'] = str(cls or '')
    c['placeholder'] = bool(c.get('placeholder', False))
    return c


def construir_arvore_mata_mata(fases_chaves_dict: dict) -> dict:
    """
    Recebe `{nome_fase: [lista_de_chaves]}` e reconstrói a árvore alinhada de trás para frente
    (da Final até as Oitavas / 16-avos / Playoffs), garantindo que cada linha conectora ligue
    exatamente os vencedores às suas respectivas chaves da fase seguinte.

    Retorna:
      {
        'colunas': [(nome_fase, [chaves_ordenadas], modo_conexao_para_proxima), ...],
        'fases_preliminares': [(nome_fase, [chaves]), ...],
      }
      onde `modo_conexao_para_proxima` é:
        - '2para1' (árvore binária clássica: pares [2*i, 2*i+1] alimentam [i] da próxima coluna)
        - '1para1' (ex: Playoffs 8 chaves -> Oitavas 8 chaves: [i] alimenta [i])
        - 'raiz'   (última coluna / Final)
    """
    if not fases_chaves_dict:
        return {'colunas': [], 'fases_preliminares': []}

    nomes_ord = sorted(fases_chaves_dict.keys(), key=peso_ordem_fase)
    todas = [(nf, [_enriquecer_chave(c) for c in fases_chaves_dict[nf]]) for nf in nomes_ord if fases_chaves_dict[nf]]
    if not todas:
        return {'colunas': [], 'fases_preliminares': []}

    # Separa fases preliminares/iniciais da espinha principal do mata-mata (até 16 chaves -> 8 -> 4 -> 2 -> 1)
    # Na Libertadores/Sul-Americana, preliminares têm peso < 100. Na Copa do Brasil, fases 1ª..4ª vêm antes da 5ª Fase (16 chaves) / Oitavas (8).
    fases_principais = []
    fases_prelim = []

    tem_pos_grupos = any(peso_ordem_fase(nf) >= 600 for nf, _ in todas)
    if tem_pos_grupos:
        for nf, chs in todas:
            p = peso_ordem_fase(nf)
            if p < 200:
                fases_prelim.append((nf, chs))
            else:
                fases_principais.append((nf, chs))
        # Caso Copa do Brasil: 5ª Fase (16 chaves) alimenta diretamente as Oitavas (8 chaves) sem Fase de Grupos no meio
        if fases_prelim and fases_principais:
            ult_pre_nf, ult_pre_chs = fases_prelim[-1]
            prim_pri_nf, prim_pri_chs = fases_principais[0]
            if len(ult_pre_chs) == 16 and len(prim_pri_chs) == 8:
                venc_pre = {c.get('canon_classificado') for c in ult_pre_chs if c.get('canon_classificado')}
                part_pri = {c.get('canon_a') for c in prim_pri_chs} | {c.get('canon_b') for c in prim_pri_chs}
                if not venc_pre or len(venc_pre & part_pri) >= 12:
                    fases_principais.insert(0, fases_prelim.pop())
    else:
        # Só existem fases preliminares/iniciais até o momento
        fases_principais = list(todas)

    if not fases_principais:
        fases_principais = list(todas)
        fases_prelim = []

    # Completa espinha futura até a Final caso o torneio ainda esteja em andamento (ex: parou nas Oitavas ou Quartas)
    ult_nome, ult_lista = fases_principais[-1]
    qtd_ult = len(ult_lista)
    mapa_proximas = {
        8: [('Quartas de Final', 4), ('Semifinais', 2), ('Final', 1)],
        4: [('Semifinais', 2), ('Final', 1)],
        2: [('Final', 1)],
    }
    if not any(c.get('eh_final') for c in ult_lista) and qtd_ult in mapa_proximas:
        for prox_nome, prox_qtd in mapa_proximas[qtd_ult]:
            if not any(nf == prox_nome for nf, _ in fases_principais):
                fases_principais.append((
                    prox_nome,
                    [_chave_vazia(prox_nome, idx_p + 1) for idx_p in range(prox_qtd)]
                ))

    # Alinhamento reverso (da Final para trás) para não cruzar linhas erradas
    n_fases = len(fases_principais)
    alinhadas = [None] * n_fases
    modos = ['2para1'] * n_fases
    modos[-1] = 'raiz'
    alinhadas[-1] = list(fases_principais[-1][1])

    for idx_f in range(n_fases - 2, -1, -1):
        nome_atual, pool_atual = fases_principais[idx_f]
        proxima_lista = alinhadas[idx_f + 1]
        n_prox = len(proxima_lista)
        n_atual = len(pool_atual)
        usados = set()

        def _buscar_por_clube(canon_clube: str):
            if not canon_clube:
                return None
            # Prioriza chave cujo classificado é o clube; senão chave em que o clube participou
            for k_idx, cand in enumerate(pool_atual):
                if k_idx not in usados and cand.get('canon_classificado') == canon_clube:
                    usados.add(k_idx)
                    return cand
            for k_idx, cand in enumerate(pool_atual):
                if k_idx not in usados and canon_clube in (cand.get('canon_a'), cand.get('canon_b')):
                    usados.add(k_idx)
                    return cand
            return None

        def _proximo_livre(idx_num: int):
            for k_idx, cand in enumerate(pool_atual):
                if k_idx not in usados:
                    usados.add(k_idx)
                    return cand
            return _chave_vazia(nome_atual, idx_num, "Classificado direto", "—")

        # Caso 1-para-1 (ex: Playoffs 8 chaves -> Oitavas 8 chaves)
        if n_atual == n_prox and n_prox >= 2:
            modos[idx_f] = '1para1'
            nova_lista = []
            for slot_i, pai in enumerate(proxima_lista, 1):
                achou = _buscar_por_clube(pai.get('canon_a')) or _buscar_por_clube(pai.get('canon_b'))
                if achou is None:
                    achou = _proximo_livre(slot_i)
                else:
                    # Se o vencedor do playoff está no time_a do pai, mantém; tudo certo para seta 1->1
                    pass
                nova_lista.append(achou)
            alinhadas[idx_f] = nova_lista
        else:
            # Caso árvore binária 2-para-1 (ex: 16 -> 8 -> 4 -> 2 -> 1)
            modos[idx_f] = '2para1'
            nova_lista = []
            for slot_p, pai in enumerate(proxima_lista):
                c_top = _buscar_por_clube(pai.get('canon_a'))
                c_bot = _buscar_por_clube(pai.get('canon_b'))
                if c_top is None and not pai.get('placeholder'):
                    # Pode estar invertido caso time_a tenha vindo de bye
                    pass
                if c_top is None:
                    c_top = _proximo_livre(slot_p * 2 + 1)
                if c_bot is None:
                    c_bot = _proximo_livre(slot_p * 2 + 2)
                nova_lista.append(c_top)
                nova_lista.append(c_bot)
            alinhadas[idx_f] = nova_lista

    colunas = [
        (fases_principais[i][0], alinhadas[i], modos[i])
        for i in range(n_fases)
    ]
    return {
        'colunas': colunas,
        'fases_preliminares': fases_prelim,
    }


class DiagramaChavesMataMata(tk.Frame):
    """
    Widget interativo em tk.Canvas que desenha o chaveamento completo de Mata-Mata:
    - Modo 'bilateral': Metade A à esquerda ➔ 🏆 FINAL AO CENTRO ⬅ Metade B à direita (estilo TV/UEFA/Copa do Brasil)
    - Modo 'linear': Colunas da esquerda para a direita (Playoffs/Oitavas ➔ Quartas ➔ Semifinais ➔ Final)
    - Zoom (+ / - / Ajustar), rolagem por mousewheel, arraste com botão esquerdo (pan) e clique para abrir Raio-X.
    """

    def __init__(
        self,
        parent: tk.Widget,
        titulo_torneio: str,
        fases_chaves_dict: dict,
        ao_abrir_raio_x=None,
        filtro_texto: str = "",
    ):
        super().__init__(parent, bg=THEME['bg_main'])
        self.titulo_torneio = titulo_torneio
        self.fases_chaves_dict = fases_chaves_dict
        self.ao_abrir_raio_x = ao_abrir_raio_x
        self.filtro_texto = normalizar_texto(filtro_texto)

        estrutura = construir_arvore_mata_mata(fases_chaves_dict)
        self.colunas_principais = estrutura['colunas']
        self.fases_preliminares = estrutura['fases_preliminares']

        # Escolhe modo bilateral automaticamente se a árvore termina em 1 Final com >= 2 fases
        pode_bilateral = (
            len(self.colunas_principais) >= 2
            and len(self.colunas_principais[-1][1]) == 1
            and all(len(col[1]) % 2 == 0 for col in self.colunas_principais[:-1])
        )
        self._pode_bilateral = pode_bilateral
        self.modo_layout = tk.StringVar(value='bilateral' if pode_bilateral else 'linear')
        self.aba_escopo = tk.StringVar(value='principal')
        self.zoom = 1.0
        self._mapa_hitboxes = []  # [(x1, y1, x2, y2, chave_dict)]

        self._construir_barra_controles()
        self._construir_area_canvas()
        self.after(30, self.ajustar_na_tela)

    def _construir_barra_controles(self):
        bar = tk.Frame(self, bg=THEME['bg_subtle'], padx=12, pady=7, highlightbackground=THEME['border'], highlightthickness=1)
        bar.pack(fill='x')

        tk.Label(
            bar,
            text=f"🏆 {self.titulo_torneio}",
            font=FONTS['header'], fg=THEME['accent_blue'], bg=THEME['bg_subtle']
        ).pack(side='left')

        ctrl = tk.Frame(bar, bg=THEME['bg_subtle'])
        ctrl.pack(side='right')

        # Alternador Mata-Mata Principal vs Fases Preliminares/Iniciais (se houver)
        if self.fases_preliminares:
            self.btn_esc_prin = tk.Button(
                ctrl, text="🏆 Chave Principal",
                command=lambda: self._trocar_escopo('principal'),
                bg=THEME['accent_indigo'], fg='#ffffff', font=FONTS['badge'],
                relief='flat', padx=9, pady=2, cursor='hand2'
            )
            self.btn_esc_prin.pack(side='left', padx=2)

            self.btn_esc_pre = tk.Button(
                ctrl, text=f"⚔️ Fases Iniciais ({len(self.fases_preliminares)})",
                command=lambda: self._trocar_escopo('preliminar'),
                bg=THEME['bg_card'], fg=THEME['text_secondary'], font=FONTS['badge'],
                relief='flat', padx=9, pady=2, cursor='hand2'
            )
            self.btn_esc_pre.pack(side='left', padx=(2, 10))

        # Alternador Bilateral (Copa/TV) vs Linear (Esq -> Dir)
        if self._pode_bilateral:
            self.btn_bilateral = tk.Button(
                ctrl, text="🏟️ Chave Bilateral (Copa)",
                command=lambda: self._trocar_layout('bilateral'),
                bg='#065f46', fg='#6ee7b7', font=FONTS['badge'],
                relief='flat', padx=9, pady=2, cursor='hand2'
            )
            self.btn_bilateral.pack(side='left', padx=2)

            self.btn_linear = tk.Button(
                ctrl, text="📐 Árvore Linear (➔)",
                command=lambda: self._trocar_layout('linear'),
                bg=THEME['bg_card'], fg=THEME['text_secondary'], font=FONTS['badge'],
                relief='flat', padx=9, pady=2, cursor='hand2'
            )
            self.btn_linear.pack(side='left', padx=(2, 10))

        # Controles de Zoom
        btn_z_cfg = {'bg': THEME['bg_card'], 'fg': THEME['text_primary'], 'font': FONTS['badge'], 'relief': 'flat', 'padx': 7, 'pady': 2, 'cursor': 'hand2'}
        tk.Button(ctrl, text="➖", command=lambda: self._alterar_zoom(-0.12), **btn_z_cfg).pack(side='left', padx=1)
        self.lbl_zoom = tk.Label(ctrl, text="100%", font=FONTS['badge'], fg=THEME['accent_blue'], bg=THEME['bg_subtle'], width=5)
        self.lbl_zoom.pack(side='left')
        tk.Button(ctrl, text="➕", command=lambda: self._alterar_zoom(+0.12), **btn_z_cfg).pack(side='left', padx=1)
        tk.Button(ctrl, text="⛶ Ajustar", command=self.ajustar_na_tela, **btn_z_cfg).pack(side='left', padx=(4, 0))

    def _construir_area_canvas(self):
        wrap = tk.Frame(self, bg=THEME['bg_main'])
        wrap.pack(fill='both', expand=True)

        self.canvas = tk.Canvas(wrap, bg='#070b13', highlightthickness=0)
        self.vsb = ttk.Scrollbar(wrap, orient='vertical', command=self.canvas.yview, style='Dark.Vertical.TScrollbar')
        self.hsb = ttk.Scrollbar(wrap, orient='horizontal', command=self.canvas.xview, style='Dark.Horizontal.TScrollbar')
        self.canvas.configure(yscrollcommand=self.vsb.set, xscrollcommand=self.hsb.set)

        self.canvas.grid(row=0, column=0, sticky='nsew')
        self.vsb.grid(row=0, column=1, sticky='ns')
        self.hsb.grid(row=1, column=0, sticky='ew')
        wrap.rowconfigure(0, weight=1)
        wrap.columnconfigure(0, weight=1)

        leg = tk.Frame(self, bg=THEME['bg_header'], padx=12, pady=4)
        leg.pack(fill='x')
        tk.Label(
            leg,
            text="💡 Clique em qualquer caixa da chave para abrir o Raio-X (Ida / Volta)  •  Arraste com o mouse para mover o diagrama  •  Verde = Classificado  •  Dourado = Campeão",
            font=FONTS['subtitle'], fg=THEME['text_secondary'], bg=THEME['bg_header']
        ).pack(side='left')

        # Eventos de interação no Canvas (Clique, Hover, Arraste/Pan e Rolagem)
        self.canvas.bind('<ButtonPress-1>', self._ao_pressionar_mouse)
        self.canvas.bind('<B1-Motion>', self._ao_arrastar_mouse)
        self.canvas.bind('<ButtonRelease-1>', self._ao_soltar_mouse)
        self.canvas.bind('<Motion>', self._ao_mover_mouse)
        self.canvas.bind('<MouseWheel>', self._ao_rolar_mouse)
        self.canvas.bind('<Button-4>', self._ao_rolar_mouse)
        self.canvas.bind('<Button-5>', self._ao_rolar_mouse)

        self._drag_inicio = None
        self._arrastou = False

    def _trocar_escopo(self, novo: str):
        self.aba_escopo.set(novo)
        if hasattr(self, 'btn_esc_prin'):
            if novo == 'principal':
                self.btn_esc_prin.config(bg=THEME['accent_indigo'], fg='#ffffff')
                self.btn_esc_pre.config(bg=THEME['bg_card'], fg=THEME['text_secondary'])
            else:
                self.btn_esc_pre.config(bg=THEME['accent_indigo'], fg='#ffffff')
                self.btn_esc_prin.config(bg=THEME['bg_card'], fg=THEME['text_secondary'])
        self.ajustar_na_tela()

    def _trocar_layout(self, modo: str):
        self.modo_layout.set(modo)
        if hasattr(self, 'btn_bilateral'):
            if modo == 'bilateral':
                self.btn_bilateral.config(bg='#065f46', fg='#6ee7b7')
                self.btn_linear.config(bg=THEME['bg_card'], fg=THEME['text_secondary'])
            else:
                self.btn_linear.config(bg='#065f46', fg='#6ee7b7')
                self.btn_bilateral.config(bg=THEME['bg_card'], fg=THEME['text_secondary'])
        self.ajustar_na_tela()

    def _alterar_zoom(self, delta: float):
        self.zoom = max(0.55, min(1.65, round(self.zoom + delta, 2)))
        self.lbl_zoom.config(text=f"{int(self.zoom * 100)}%")
        self.redesenhar()

    def ajustar_na_tela(self):
        """Calcula o zoom ideal para encaixar o chaveamento visível na área disponível."""
        self.update_idletasks()
        cw = max(600, self.canvas.winfo_width())
        ch = max(360, self.canvas.winfo_height())

        # Mede em zoom=1.0
        larg_base, alt_base = self._calcular_dimensoes_base()
        if larg_base > 0 and alt_base > 0:
            zx = (cw - 24) / larg_base
            zy = (ch - 24) / alt_base
            z_ideal = min(zx, zy)
            self.zoom = max(0.62, min(1.18, round(z_ideal, 2)))
        else:
            self.zoom = 1.0
        self.lbl_zoom.config(text=f"{int(self.zoom * 100)}%")
        self.redesenhar()

    def _calcular_dimensoes_base(self) -> tuple[float, float]:
        if self.aba_escopo.get() == 'preliminar' and self.fases_preliminares:
            n_cols = len(self.fases_preliminares)
            max_rows = max((len(chs) for _, chs in self.fases_preliminares), default=1)
            return (n_cols * 250 + 60, max_rows * 94 + 90)

        if not self.colunas_principais:
            return (800, 450)

        n_fases = len(self.colunas_principais)
        max_jogos = max(len(col[1]) for col in self.colunas_principais)

        if self.modo_layout.get() == 'bilateral' and self._pode_bilateral:
            # (n_fases - 1) colunas à esquerda + 1 Final no centro + (n_fases - 1) à direita
            total_cols = (n_fases - 1) * 2 + 1
            larg_col = 186
            gap_col = 34
            larg = total_cols * larg_col + (total_cols - 1) * gap_col + 64
            linhas_lado = max(1, max_jogos // 2)
            alt = max(430, linhas_lado * 104 + 120)
            return (larg, alt)
        else:
            larg_col = 204
            gap_col = 48
            larg = n_fases * larg_col + (n_fases - 1) * gap_col + 64
            alt = max(420, max_jogos * 96 + 100)
            return (larg, alt)

    @staticmethod
    def _truncar_nome(nome: str, limite: int = 18) -> str:
        s = str(nome or '—').strip()
        return s if len(s) <= limite else (s[:limite - 1] + '…')

    @staticmethod
    def _resumo_parciais(ch: dict) -> str:
        jogos = ch.get('jogos', [])
        if not jogos:
            return "A definir"
        if len(jogos) == 1:
            j = jogos[0]
            return f"{j['data']} • Jogo Único"
        partes = []
        ca = ch.get('canon_a', '')
        for j in jogos[:3]:
            if not j.get('jogado'):
                partes.append(j.get('data', 'vs'))
            else:
                # Exibe sempre na ordem (time_a - time_b) para leitura imediata
                if j.get('canon_m') == ca:
                    partes.append(f"{j['gm']}-{j['gv']}")
                else:
                    partes.append(f"{j['gv']}-{j['gm']}")
        txt = " / ".join(partes)
        if ch.get('criterio') and 'Pênaltis' in ch['criterio']:
            txt += f" • {ch['criterio'].replace('Pênaltis ', 'Pên.')}"
        return txt

    def _desenhar_caixa_chave(self, cx: float, cy: float, w: float, h: float, ch: dict):
        """Desenha um card completo de confronto no Canvas com placares, vencedor e registro de clique."""
        z = self.zoom
        eh_final = bool(ch.get('eh_final'))
        cls = ch.get('classificado')
        placeholder = bool(ch.get('placeholder'))

        texto_busca = normalizar_texto(f"{ch.get('time_a', '')} {ch.get('time_b', '')} {ch.get('fase', '')}")
        destacado_busca = bool(self.filtro_texto and self.filtro_texto in texto_busca)
        esmaecido_busca = bool(self.filtro_texto and not destacado_busca)

        x1 = cx - w / 2
        y1 = cy - h / 2
        x2 = cx + w / 2
        y2 = cy + h / 2

        if destacado_busca:
            cor_borda = '#38bdf8'
            esp_borda = 2.5
        elif eh_final and cls:
            cor_borda = '#fbbf24'
            esp_borda = 2.2
        elif cls:
            cor_borda = '#10b981'
            esp_borda = 1.6
        else:
            cor_borda = '#223049' if not placeholder else '#172133'
            esp_borda = 1.2

        bg_card = '#0d1320' if (placeholder or esmaecido_busca) else '#121a2b'
        tag_box = f"box_{len(self._mapa_hitboxes)}"

        # Sombra sutil de elevação
        self.canvas.create_rectangle(
            x1 + 2 * z, y1 + 3 * z, x2 + 2 * z, y2 + 3 * z,
            fill='#04070d', outline='', tags=(tag_box,)
        )
        # Corpo principal da caixa
        rect_id = self.canvas.create_rectangle(
            x1, y1, x2, y2,
            fill=bg_card, outline=cor_borda, width=esp_borda, tags=(tag_box, 'chave_rect')
        )

        # Faixa superior (subtítulo da chave + parciais Ida/Volta)
        alt_hdr = 17 * z
        bg_hdr = '#261d08' if eh_final else '#172338'
        self.canvas.create_rectangle(
            x1 + 1, y1 + 1, x2 - 1, y1 + alt_hdr,
            fill=bg_hdr, outline='', tags=(tag_box,)
        )

        f_sub = ('Segoe UI', max(7, int(round(7.5 * z))), 'bold')
        f_time_b = ('Segoe UI', max(7, int(round(8.8 * z))), 'bold')
        f_time = ('Segoe UI', max(7, int(round(8.5 * z))))
        f_gols = ('Segoe UI', max(8, int(round(9.2 * z))), 'bold')

        rot_esq = "🏆 FINAL" if eh_final else f"#{ch.get('numero', 1)}"
        cor_hdr_esq = '#fbbf24' if eh_final else '#38bdf8'
        self.canvas.create_text(
            x1 + 6 * z, y1 + alt_hdr / 2,
            text=rot_esq, font=f_sub, fill=cor_hdr_esq, anchor='w', tags=(tag_box,)
        )
        self.canvas.create_text(
            x2 - 6 * z, y1 + alt_hdr / 2,
            text=self._resumo_parciais(ch), font=f_sub,
            fill='#cbd5e1' if not esmaecido_busca else '#475569', anchor='e', tags=(tag_box,)
        )

        # Duas linhas de clubes (Time A em cima, Time B embaixo)
        alt_util = (h - alt_hdr)
        alt_linha = alt_util / 2.0
        ym_a = y1 + alt_hdr + alt_linha / 2.0
        ym_b = y1 + alt_hdr + alt_linha + alt_linha / 2.0
        y_div = y1 + alt_hdr + alt_linha

        venceu_a = (cls is not None and cls == ch.get('time_a'))
        venceu_b = (cls is not None and cls == ch.get('time_b'))
        tem_jogado = any(j.get('jogado') for j in ch.get('jogos', []))

        if venceu_a and not esmaecido_busca:
            self.canvas.create_rectangle(
                x1 + 1, y1 + alt_hdr + 1, x2 - 1, y_div,
                fill='#291f07' if eh_final else '#09291e', outline='', tags=(tag_box,)
            )
        if venceu_b and not esmaecido_busca:
            self.canvas.create_rectangle(
                x1 + 1, y_div, x2 - 1, y2 - 1,
                fill='#291f07' if eh_final else '#09291e', outline='', tags=(tag_box,)
            )

        # Linha divisória entre os dois times
        self.canvas.create_line(x1 + 4 * z, y_div, x2 - 4 * z, y_div, fill='#1e2d45', width=1, tags=(tag_box,))

        lim_chars = max(13, int(w / (8.8 * z)))
        for nome_t, ym, venceu, gols_t in [
            (ch.get('time_a', '—'), ym_a, venceu_a, ch.get('gols_a', 0)),
            (ch.get('time_b', '—'), ym_b, venceu_b, ch.get('gols_b', 0)),
        ]:
            if esmaecido_busca or placeholder:
                cor_txt = '#475569'
            elif venceu:
                cor_txt = '#fde68a' if eh_final else '#6ee7b7'
            elif cls is not None:
                cor_txt = '#94a3b8'
            else:
                cor_txt = '#f8fafc'

            pref = "▸ " if venceu else "  "
            self.canvas.create_text(
                x1 + 6 * z, ym,
                text=pref + self._truncar_nome(nome_t, lim_chars),
                font=f_time_b if venceu else f_time,
                fill=cor_txt, anchor='w', tags=(tag_box,)
            )

            # Caixa do placar agregado à direita
            larg_pl = 26 * z
            self.canvas.create_rectangle(
                x2 - larg_pl - 4 * z, ym - (alt_linha * 0.38),
                x2 - 4 * z, ym + (alt_linha * 0.38),
                fill='#1e293b' if not venceu else ('#422006' if eh_final else '#064e3b'),
                outline='', tags=(tag_box,)
            )
            txt_g = str(gols_t) if tem_jogado else "-"
            self.canvas.create_text(
                x2 - 4 * z - larg_pl / 2, ym,
                text=txt_g, font=f_gols, fill=cor_txt, anchor='center', tags=(tag_box,)
            )

        if not placeholder and ch.get('jogos'):
            self._mapa_hitboxes.append((x1, y1, x2, y2, ch, rect_id, cor_borda, esp_borda))

    def _desenhar_conector_binario(self, x_out: float, y1: float, y2: float, x_in: float, y_dest: float, ativo1: bool, ativo2: bool):
        """Desenha as linhas ortogonais clássicas de chaveamento (───┐ / ├─── / ───┘)."""
        xm = (x_out + x_in) / 2.0
        cor1 = '#10b981' if ativo1 else '#2d3f5e'
        cor2 = '#10b981' if ativo2 else '#2d3f5e'
        cor_saida = '#10b981' if (ativo1 or ativo2) else '#2d3f5e'
        w1 = 2.2 if ativo1 else 1.5
        w2 = 2.2 if ativo2 else 1.5
        ws = 2.2 if (ativo1 or ativo2) else 1.5

        self.canvas.create_line(x_out, y1, xm, y1, xm, y_dest, fill=cor1, width=w1, joinstyle='miter')
        self.canvas.create_line(x_out, y2, xm, y2, xm, y_dest, fill=cor2, width=w2, joinstyle='miter')
        self.canvas.create_line(xm, y_dest, x_in, y_dest, fill=cor_saida, width=ws)
        r_dot = max(2.2, 2.8 * self.zoom)
        self.canvas.create_oval(xm - r_dot, y_dest - r_dot, xm + r_dot, y_dest + r_dot, fill=cor_saida, outline='')

    def _desenhar_conector_direto(self, x_out: float, y_orig: float, x_in: float, y_dest: float, ativo: bool):
        """Desenha conexão 1-para-1 (ex: Playoffs -> Oitavas da Champions/Sul-Americana)."""
        cor = '#10b981' if ativo else '#2d3f5e'
        w = 2.2 if ativo else 1.5
        self.canvas.create_line(x_out, y_orig, x_in, y_dest, fill=cor, width=w, arrow=tk.LAST, arrowshape=(7, 9, 3))

    def _desenhar_cabecalho_coluna(self, cx: float, y_top: float, w: float, titulo: str, destaque_ouro: bool = False):
        z = self.zoom
        h_pill = 24 * z
        bg = '#2b2008' if destaque_ouro else '#131d31'
        fg = '#fbbf24' if destaque_ouro else '#38bdf8'
        bd = '#fbbf24' if destaque_ouro else '#243554'
        self.canvas.create_rectangle(
            cx - w / 2, y_top, cx + w / 2, y_top + h_pill,
            fill=bg, outline=bd, width=1.2
        )
        self.canvas.create_text(
            cx, y_top + h_pill / 2,
            text=titulo.upper(),
            font=('Segoe UI', max(7, int(round(8.5 * z))), 'bold'),
            fill=fg, anchor='center'
        )

    def _desenhar_placa_campeao(self, cx: float, y_top: float, w: float, campeao: str):
        z = self.zoom
        h_p = 54 * z
        self.canvas.create_rectangle(
            cx - w / 2, y_top, cx + w / 2, y_top + h_p,
            fill='#241a06', outline='#fbbf24', width=2.2
        )
        self.canvas.create_text(
            cx, y_top + 15 * z,
            text="🏆 CAMPEÃO",
            font=('Segoe UI', max(8, int(round(8.5 * z))), 'bold'),
            fill='#fbbf24', anchor='center'
        )
        self.canvas.create_text(
            cx, y_top + 36 * z,
            text=self._truncar_nome(campeao, 20),
            font=('Segoe UI', max(9, int(round(11.0 * z))), 'bold'),
            fill='#fef08a', anchor='center'
        )

    def redesenhar(self):
        self.canvas.delete('all')
        self._mapa_hitboxes.clear()

        if self.aba_escopo.get() == 'preliminar' and self.fases_preliminares:
            self._desenhar_fases_preliminares()
        elif self.modo_layout.get() == 'bilateral' and self._pode_bilateral:
            self._desenhar_arvore_bilateral()
        else:
            self._desenhar_arvore_linear()

        bbox = self.canvas.bbox('all')
        if bbox:
            pad = int(28 * self.zoom)
            self.canvas.configure(scrollregion=(bbox[0] - pad, bbox[1] - pad, bbox[2] + pad, bbox[3] + pad))

    def _desenhar_arvore_linear(self):
        """Desenha a árvore clássica da esquerda para a direita (Playoffs/Oitavas ➔ Quartas ➔ Semifinais ➔ Final)."""
        if not self.colunas_principais:
            return
        z = self.zoom
        box_w = 204 * z
        box_h = 72 * z
        gap_x = 48 * z
        margem_x = 32 * z
        y_hdr = 18 * z
        y_ini = 62 * z

        max_n = max(len(col[1]) for col in self.colunas_principais)
        passo_base = 94 * z
        alt_total_jogos = max_n * passo_base

        # Calcula coordenadas Y de cada coluna de forma progressiva (cada pai centralizado entre seus 2 filhos)
        coords_colunas = []
        for idx_c, (nome_f, lista_ch, _modo) in enumerate(self.colunas_principais):
            cx = margem_x + box_w / 2 + idx_c * (box_w + gap_x)
            n_ch = len(lista_ch)
            if idx_c == 0:
                passo = alt_total_jogos / max(1, n_ch)
                ys = [y_ini + (i + 0.5) * passo for i in range(n_ch)]
            else:
                modo_ant = self.colunas_principais[idx_c - 1][2]
                ys_ant = coords_colunas[idx_c - 1][1]
                if modo_ant == '1para1' and len(ys_ant) == n_ch:
                    ys = list(ys_ant)
                elif modo_ant == '2para1' and len(ys_ant) == 2 * n_ch:
                    ys = [(ys_ant[2 * i] + ys_ant[2 * i + 1]) / 2.0 for i in range(n_ch)]
                else:
                    passo = alt_total_jogos / max(1, n_ch)
                    ys = [y_ini + (i + 0.5) * passo for i in range(n_ch)]
            coords_colunas.append((cx, ys))

        # 1. Desenha conectores primeiro (ficam atrás das caixas)
        for idx_c in range(len(self.colunas_principais) - 1):
            _, lista_ch, modo = self.colunas_principais[idx_c]
            cx_atual, ys_atual = coords_colunas[idx_c]
            cx_prox, ys_prox = coords_colunas[idx_c + 1]
            x_out = cx_atual + box_w / 2
            x_in = cx_prox - box_w / 2

            if modo == '1para1' and len(ys_atual) == len(ys_prox):
                for i, y_orig in enumerate(ys_atual):
                    self._desenhar_conector_direto(x_out, y_orig, x_in, ys_prox[i], bool(lista_ch[i].get('classificado')))
            elif modo == '2para1' and len(ys_atual) == 2 * len(ys_prox):
                for i, y_dest in enumerate(ys_prox):
                    a1 = bool(lista_ch[2 * i].get('classificado'))
                    a2 = bool(lista_ch[2 * i + 1].get('classificado'))
                    self._desenhar_conector_binario(x_out, ys_atual[2 * i], ys_atual[2 * i + 1], x_in, y_dest, a1, a2)

        # 2. Desenha cabeçalhos e caixas
        for idx_c, (nome_f, lista_ch, _) in enumerate(self.colunas_principais):
            cx, ys = coords_colunas[idx_c]
            eh_col_final = (idx_c == len(self.colunas_principais) - 1 and len(lista_ch) == 1 and lista_ch[0].get('eh_final'))
            self._desenhar_cabecalho_coluna(cx, y_hdr, box_w, nome_f, destaque_ouro=eh_col_final)
            for ch_item, cy in zip(lista_ch, ys):
                self._desenhar_caixa_chave(cx, cy, box_w, box_h, ch_item)

            if eh_col_final and lista_ch[0].get('classificado'):
                self._desenhar_placa_campeao(cx, ys[0] + box_h / 2 + 16 * z, box_w, lista_ch[0]['classificado'])

    def _desenhar_arvore_bilateral(self):
        """
        Desenha o chaveamento Bilateral estilo Copa / Champions League:
        Lado A (Esquerda ➔ Centro)   │   🏆 GRANDE FINAL NO CENTRO   │   Lado B (Centro ⬅ Direita)
        """
        n_fases = len(self.colunas_principais)
        if n_fases < 2:
            self._desenhar_arvore_linear()
            return

        z = self.zoom
        box_w = 186 * z
        final_w = 212 * z
        box_h = 72 * z
        gap_x = 34 * z
        margem_x = 28 * z
        y_hdr = 18 * z
        y_ini = 62 * z

        n_lados = n_fases - 1  # Quantidade de colunas em cada asa (esquerda e direita)
        max_por_asa = max(1, max(len(col[1]) for col in self.colunas_principais[:-1]) // 2)
        passo_base = 102 * z
        alt_asa = max_por_asa * passo_base

        # Posições X: Asa Esquerda (0 .. n_lados-1), Final Central, Asa Direita (n_lados-1 .. 0 espelhada)
        cxs_esq = [margem_x + box_w / 2 + i * (box_w + gap_x) for i in range(n_lados)]
        cx_final = cxs_esq[-1] + box_w / 2 + gap_x + final_w / 2
        cxs_dir = [0.0] * n_lados
        cxs_dir[n_lados - 1] = cx_final + final_w / 2 + gap_x + box_w / 2
        for i in range(n_lados - 2, -1, -1):
            cxs_dir[i] = cxs_dir[i + 1] + (box_w + gap_x)

        # Coordenadas Y (idênticas para asa esquerda e asa direita!)
        ys_por_nivel = []
        for i in range(n_lados):
            _, lista_ch, _ = self.colunas_principais[i]
            n_asa = len(lista_ch) // 2
            if i == 0:
                passo = alt_asa / max(1, n_asa)
                ys = [y_ini + (k + 0.5) * passo for k in range(n_asa)]
            else:
                modo_ant = self.colunas_principais[i - 1][2]
                ys_ant = ys_por_nivel[i - 1]
                if modo_ant == '1para1' and len(ys_ant) == n_asa:
                    ys = list(ys_ant)
                else:
                    ys = [(ys_ant[2 * k] + ys_ant[2 * k + 1]) / 2.0 for k in range(n_asa)]
            ys_por_nivel.append(ys)

        y_final = ys_por_nivel[-1][0] if ys_por_nivel[-1] else (y_ini + alt_asa / 2.0)

        # 1. Conectores da Asa Esquerda (x_out = cx + w/2 -> x_in = cx_prox - w/2) e Asa Direita espelhada
        for i in range(n_lados - 1):
            _, lista_ch, modo = self.colunas_principais[i]
            meio = len(lista_ch) // 2
            esq_ch = lista_ch[:meio]
            dir_ch = lista_ch[meio:]
            ys_a = ys_por_nivel[i]
            ys_p = ys_por_nivel[i + 1]

            # Asa Esquerda
            xo_e, xi_e = cxs_esq[i] + box_w / 2, cxs_esq[i + 1] - box_w / 2
            # Asa Direita (da direita para a esquerda!)
            xo_d, xi_d = cxs_dir[i] - box_w / 2, cxs_dir[i + 1] + box_w / 2

            if modo == '1para1' and len(ys_a) == len(ys_p):
                for k in range(len(ys_a)):
                    self._desenhar_conector_direto(xo_e, ys_a[k], xi_e, ys_p[k], bool(esq_ch[k].get('classificado')))
                    self._desenhar_conector_direto(xo_d, ys_a[k], xi_d, ys_p[k], bool(dir_ch[k].get('classificado')))
            else:
                for k, yd in enumerate(ys_p):
                    self._desenhar_conector_binario(
                        xo_e, ys_a[2 * k], ys_a[2 * k + 1], xi_e, yd,
                        bool(esq_ch[2 * k].get('classificado')), bool(esq_ch[2 * k + 1].get('classificado'))
                    )
                    self._desenhar_conector_binario(
                        xo_d, ys_a[2 * k], ys_a[2 * k + 1], xi_d, yd,
                        bool(dir_ch[2 * k].get('classificado')), bool(dir_ch[2 * k + 1].get('classificado'))
                    )

        # Conectores das duas Semifinais (ou penúltima fase) até a GRANDE FINAL central
        _, penult_lista, _ = self.colunas_principais[n_lados - 1]
        semi_esq = penult_lista[0]
        semi_dir = penult_lista[1]
        self._desenhar_conector_direto(
            cxs_esq[-1] + box_w / 2, ys_por_nivel[-1][0],
            cx_final - final_w / 2, y_final, bool(semi_esq.get('classificado'))
        )
        self._desenhar_conector_direto(
            cxs_dir[-1] - box_w / 2, ys_por_nivel[-1][0],
            cx_final + final_w / 2, y_final, bool(semi_dir.get('classificado'))
        )

        # 2. Cabeçalhos e Caixas das duas asas
        for i in range(n_lados):
            nome_f, lista_ch, _ = self.colunas_principais[i]
            meio = len(lista_ch) // 2
            esq_ch = lista_ch[:meio]
            dir_ch = lista_ch[meio:]
            ys = ys_por_nivel[i]

            rot_curto = nome_f.replace(' (Mata-Mata)', '').replace(' de Final', '')
            self._desenhar_cabecalho_coluna(cxs_esq[i], y_hdr, box_w, f"{rot_curto} (A)")
            self._desenhar_cabecalho_coluna(cxs_dir[i], y_hdr, box_w, f"{rot_curto} (B)")

            for ch_e, cy in zip(esq_ch, ys):
                self._desenhar_caixa_chave(cxs_esq[i], cy, box_w, box_h, ch_e)
            for ch_d, cy in zip(dir_ch, ys):
                self._desenhar_caixa_chave(cxs_dir[i], cy, box_w, box_h, ch_d)

        # 3. Grande Final no Centro + Placa Dourada de Campeão
        nome_fin, lista_fin, _ = self.colunas_principais[-1]
        ch_final = lista_fin[0]
        self._desenhar_cabecalho_coluna(cx_final, y_hdr, final_w, f"🏆 {nome_fin}", destaque_ouro=True)
        self._desenhar_caixa_chave(cx_final, y_final, final_w, box_h + 6 * z, ch_final)

        if ch_final.get('classificado'):
            self._desenhar_placa_campeao(cx_final, y_final + (box_h + 6 * z) / 2 + 18 * z, final_w, ch_final['classificado'])

    def _desenhar_fases_preliminares(self):
        """Desenha as fases iniciais/preliminares em colunas conectadas quando aplicável."""
        z = self.zoom
        box_w = 210 * z
        box_h = 70 * z
        gap_x = 46 * z
        margem_x = 32 * z
        y_hdr = 18 * z
        y_ini = 60 * z
        passo_y = 88 * z

        coords_pre = []
        for idx_c, (nome_f, lista_ch) in enumerate(self.fases_preliminares):
            cx = margem_x + box_w / 2 + idx_c * (box_w + gap_x)
            ys = [y_ini + (i + 0.5) * passo_y for i in range(len(lista_ch))]
            coords_pre.append((cx, ys))

        # Conecta chaves cujo vencedor aparece na fase preliminar seguinte
        for idx_c in range(len(self.fases_preliminares) - 1):
            _, chs_atu = self.fases_preliminares[idx_c]
            _, chs_prx = self.fases_preliminares[idx_c + 1]
            cx_a, ys_a = coords_pre[idx_c]
            cx_p, ys_p = coords_pre[idx_c + 1]
            for i_a, ch_a in enumerate(chs_atu):
                cc = ch_a.get('canon_classificado')
                if not cc:
                    continue
                for i_p, ch_p in enumerate(chs_prx):
                    if cc in (ch_p.get('canon_a'), ch_p.get('canon_b')):
                        self._desenhar_conector_direto(cx_a + box_w / 2, ys_a[i_a], cx_p - box_w / 2, ys_p[i_p], True)
                        break

        for idx_c, (nome_f, lista_ch) in enumerate(self.fases_preliminares):
            cx, ys = coords_pre[idx_c]
            self._desenhar_cabecalho_coluna(cx, y_hdr, box_w, nome_f)
            for ch_item, cy in zip(lista_ch, ys):
                self._desenhar_caixa_chave(cx, cy, box_w, box_h, ch_item)

    # ── INTERATIVIDADE (HOVER, CLIQUE P/ RAIO-X, PAN E SCROLL) ────────────
    def _chave_sob_ponto(self, x_win: int, y_win: int):
        cx = self.canvas.canvasx(x_win)
        cy = self.canvas.canvasy(y_win)
        for item in self._mapa_hitboxes:
            x1, y1, x2, y2, ch, rect_id, cor_b, esp_b = item
            if x1 <= cx <= x2 and y1 <= cy <= y2:
                return item
        return None

    def _ao_mover_mouse(self, event):
        hit = self._chave_sob_ponto(event.x, event.y)
        self.canvas.config(cursor='hand2' if hit else '')
        for _x1, _y1, _x2, _y2, _ch, rect_id, cor_b, esp_b in self._mapa_hitboxes:
            if hit and rect_id == hit[5]:
                self.canvas.itemconfigure(rect_id, outline='#38bdf8', width=2.4)
            else:
                self.canvas.itemconfigure(rect_id, outline=cor_b, width=esp_b)

    def _ao_pressionar_mouse(self, event):
        self._drag_inicio = (event.x, event.y)
        self._arrastou = False
        self.canvas.scan_mark(event.x, event.y)

    def _ao_arrastar_mouse(self, event):
        if self._drag_inicio is None:
            return
        dx = abs(event.x - self._drag_inicio[0])
        dy = abs(event.y - self._drag_inicio[1])
        if dx > 5 or dy > 5:
            self._arrastou = True
            self.canvas.scan_dragto(event.x, event.y, gain=1)

    def _ao_soltar_mouse(self, event):
        era_arraste = self._arrastou
        self._drag_inicio = None
        self._arrastou = False
        if era_arraste or not self.ao_abrir_raio_x:
            return

        hit = self._chave_sob_ponto(event.x, event.y)
        if not hit:
            return
        ch = hit[4]
        jogos = ch.get('jogos', [])
        if not jogos:
            return
        if len(jogos) == 1:
            self.ao_abrir_raio_x(jogos[0]['orig_idx'])
            return

        # Menu contextual elegante para escolher Jogo de Ida ou Jogo de Volta
        menu = tk.Menu(
            self, tearoff=0,
            bg=THEME['bg_header'], fg=THEME['text_primary'],
            activebackground=THEME['accent_indigo'], activeforeground='#ffffff',
            font=FONTS['body_b'], bd=1
        )
        menu.add_command(
            label=f"🏆 {ch['fase']} — {ch['time_a']} x {ch['time_b']} (Agr.: {ch['agregado_str']})",
            state='disabled'
        )
        menu.add_separator()
        for idx_j, j_leg in enumerate(jogos, 1):
            rot = "Jogo de Ida" if idx_j == 1 else ("Jogo de Volta" if idx_j == 2 else f"Jogo {idx_j}")
            menu.add_command(
                label=f"🔍 Abrir Raio-X — {rot} ({j_leg['data']}: {j_leg['mandante']} {j_leg['placar']} {j_leg['visitante']})",
                command=lambda oid=j_leg['orig_idx']: self.ao_abrir_raio_x(oid)
            )
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _ao_rolar_mouse(self, event):
        shift = bool(event.state & 0x0001)
        if getattr(event, 'num', None) == 4 or getattr(event, 'delta', 0) > 0:
            if shift:
                self.canvas.xview_scroll(-2, 'units')
            else:
                self.canvas.yview_scroll(-2, 'units')
        elif getattr(event, 'num', None) == 5 or getattr(event, 'delta', 0) < 0:
            if shift:
                self.canvas.xview_scroll(2, 'units')
            else:
                self.canvas.yview_scroll(2, 'units')
