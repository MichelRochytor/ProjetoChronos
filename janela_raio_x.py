"""
PROJETO CHRONOS — Janela Modal: Raio-X Completo do Jogo
Análise aprofundada da partida com contexto de copas, força de equipes, H2H bilateral e IA tática.
"""

import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime
import pandas as pd # type: ignore

from config import THEME, FONTS, CORES_COMPETICAO
from barra_h2h import BarraH2HVisual
from diagrama_chaves import DiagramaChavesMataMata
from utils import (
    canonicalizar_nome_time,
    avaliar_features_ia,
    calibrar_ia_confronto_h2h,
    recomendar_palpite_loteca_ia,
    classificar_tipo_fase_copa,
    peso_ordem_fase,
)


class _AutoScrollbar(ttk.Scrollbar):
    """Scrollbar que se oculta automaticamente quando o conteúdo cabe no espaço visível."""
    def set(self, lo, hi):
        if float(lo) <= 0.0 and float(hi) >= 1.0:
            self.grid_remove()
        else:
            self.grid()
        super().set(lo, hi)


class JanelaRaioXJogo(tk.Toplevel):
    """
    Janela modal detalhada com diagnóstico cirúrgico do confronto:
    - Contexto e desgaste de copas (Libertadores, Sul-Americana, Copa do Brasil)
    - Métricas avançadas de força, saldo e sequência recente
    - Histórico H2H completo (geral e com mando de campo)
    - Diagnóstico de IA com comparativo de todas as features, pontuações e alertas táticos
    """

    def __init__(self, parent, jogo: pd.Series, gerenciador, modo_historico: bool = False):
        super().__init__(parent)
        self.gerenciador = gerenciador
        self.jogo = jogo
        self.modo_historico = modo_historico
        self._fechada = False
        self._tarefas_pos_init = []

        m = str(jogo.get('Time da Casa', 'Mandante')).strip()
        v = str(jogo.get('Time Visitante', 'Visitante')).strip()
        placar = str(jogo.get('Placar', '?-?')).strip()
        fase = str(jogo.get('Fase_Formatada', '')).strip()
        comp = str(jogo.get('Competicao', 'Campeonato')).strip()
        dt_txt = str(jogo.get('Data', 'N/D')).strip()

        data_jogo = jogo.get('Data_Datetime')
        self.ctx_m_atual = self.gerenciador.obter_contexto_copa(m, data_jogo)
        self.ctx_v_atual = self.gerenciador.obter_contexto_copa(v, data_jogo)
        self.h2h_ate_jogo = self.gerenciador.obter_h2h_completo(m, v, data_limite=data_jogo)
        self.ult5_casa_m_atual = self.gerenciador.obter_resumo_ultimos_jogos(m, 'casa', data_jogo, 5)
        self.ult5_fora_v_atual = self.gerenciador.obter_resumo_ultimos_jogos(v, 'fora', data_jogo, 5)
        self.prob_global_atual = self.gerenciador.prever_probabilidades_globais(
            self.jogo, ctx_m=self.ctx_m_atual, ctx_v=self.ctx_v_atual
        )
        self.calibracao_ia = calibrar_ia_confronto_h2h(
            self.jogo,
            self.h2h_ate_jogo,
            ctx_m=self.ctx_m_atual,
            ctx_v=self.ctx_v_atual,
            prob_global=self.prob_global_atual,
            ult5_casa_m=self.ult5_casa_m_atual,
            ult5_fora_v=self.ult5_fora_v_atual,
        )

        if self.modo_historico:
            self.title(f"🕰️ Raio-X da Época ({dt_txt}) │ {m} {placar} {v} ({comp})")
        else:
            self.title(f"⚡ Raio-X Esportivo │ {m} x {v} ({comp})")
        self.geometry('1140x830')
        self.minsize(960, 680)
        self.configure(bg=THEME['bg_main'])
        self.bind('<Escape>', lambda e: self.destroy())

        # Se aberto a partir de outro Raio-X (H2H histórico), mantém empilhado por cima
        if self.modo_historico or isinstance(parent, JanelaRaioXJogo):
            try:
                self.transient(parent)
            except Exception:
                pass

        # Centralizar (ou deslocar levemente por cima da janela pai)
        self._centralizar_janela(parent)

        self._build_header(m, v, placar, fase, comp)
        self._build_tabs(m, v)

        for fn_pos in self._tarefas_pos_init:
            try:
                fn_pos()
            except Exception:
                pass

        if self.modo_historico:
            self.lift()
            self.focus_force()

    def destroy(self):
        self._fechada = True
        super().destroy()

    def _centralizar_janela(self, parent):
        try:
            self.update_idletasks()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            w = 1140
            h = 830
            if self.modo_historico or isinstance(parent, JanelaRaioXJogo):
                sw = self.winfo_screenwidth()
                sh = self.winfo_screenheight()
                x = min(max(0, sw - w), px + 28)
                y = min(max(0, sh - h), py + 28)
            else:
                x = px + max(0, (pw - w) // 2)
                y = py + max(0, (ph - h) // 2)
            self.geometry(f"{w}x{h}+{x}+{y}")
        except Exception:
            pass

    def _build_header(self, m: str, v: str, placar: str, fase: str, comp: str):
        hdr = tk.Frame(self, bg=THEME['bg_header'], pady=14, padx=22)
        hdr.pack(fill='x')

        sub_hdr = tk.Frame(hdr, bg=THEME['bg_header'])
        sub_hdr.pack(fill='x')

        cor_comp = CORES_COMPETICAO.get(comp, THEME['accent_blue'])

        badge_comp = tk.Label(
            sub_hdr, text=f"  {comp.upper()}  ",
            bg=cor_comp, fg='#080c14', font=FONTS['badge']
        )
        badge_comp.pack(side='left', padx=(0, 10))

        if self.modo_historico:
            tk.Label(
                sub_hdr,
                text=f"  🕰️ RAIO-X DA ÉPOCA ({self.jogo.get('Data', 'N/D')})  ",
                bg=THEME['accent_amber'], fg='#080c14', font=FONTS['badge']
            ).pack(side='left', padx=(0, 10))

        info_txt = f"{fase}   •   Data: {self.jogo.get('Data', 'N/D')}"
        if self.jogo.get('É_Clássico', 0) == 1:
            info_txt += "   •   ⚡ CLÁSSICO REGIONAL"
        tk.Label(
            sub_hdr, text=info_txt,
            fg=THEME['text_secondary'], bg=THEME['bg_header'], font=FONTS['subtitle']
        ).pack(side='left')

        cal = self.calibracao_ia
        if cal.get('tem_historico'):
            ac_aj = cal['acertos_ajustada']
            tot_p = cal['total_passado']
            tx_aj = cal['taxa_ajustada']
            ac_dp = cal['acertos_duplo']
            cor_bg_ac = '#064e3b' if tx_aj >= 0.80 else THEME['bg_subtle']
            cor_fg_ac = '#34d399' if tx_aj >= 0.80 else THEME['accent_blue']
            txt_ac = f"  🎯 IA no Confronto Passado: {ac_aj}/{tot_p} acertos ({tx_aj:.0%})  •  Duplo: {ac_dp}/{tot_p}  "
        else:
            cor_bg_ac = THEME['bg_subtle']
            cor_fg_ac = THEME['text_secondary']
            txt_ac = "  🎯 Confronto Inédito (0 H2H anteriores)  "

        tk.Label(
            sub_hdr, text=txt_ac,
            bg=cor_bg_ac, fg=cor_fg_ac, font=FONTS['badge'], pady=2
        ).pack(side='right')

        # Placar grande
        scoreboard = tk.Frame(hdr, bg=THEME['bg_header'], pady=8)
        scoreboard.pack()

        tk.Label(
            scoreboard, text=m, font=FONTS['title'],
            fg=THEME['text_primary'], bg=THEME['bg_header'], width=20, anchor='e'
        ).grid(row=0, column=0, padx=10)

        tk.Label(
            scoreboard, text=placar, font=FONTS['score'],
            fg=THEME['accent_blue'], bg=THEME['bg_card'], padx=18, pady=2
        ).grid(row=0, column=1, padx=8)

        tk.Label(
            scoreboard, text=v, font=FONTS['title'],
            fg=THEME['text_primary'], bg=THEME['bg_header'], width=20, anchor='w'
        ).grid(row=0, column=2, padx=10)

    def _build_tabs(self, m: str, v: str):
        style = ttk.Style(self)
        style.configure('RaioX.TNotebook', background=THEME['bg_main'], borderwidth=0)
        style.configure(
            'RaioX.TNotebook.Tab',
            background=THEME['bg_card'], foreground=THEME['text_secondary'],
            font=FONTS['body_b'], padding=[16, 8]
        )
        style.map(
            'RaioX.TNotebook.Tab',
            background=[('selected', THEME['bg_subtle'])],
            foreground=[('selected', THEME['accent_blue'])]
        )

        nb = ttk.Notebook(self, style='RaioX.TNotebook')
        nb.pack(fill='both', expand=True, padx=16, pady=10)

        tab_copas = tk.Frame(nb, bg=THEME['bg_card'], padx=16, pady=14)
        nb.add(tab_copas, text='  🏆 Contexto de Copas & Calendário  ')

        tab_metricas = tk.Frame(nb, bg=THEME['bg_card'], padx=16, pady=14)
        nb.add(tab_metricas, text='  📊 Raio-X & Força  ')

        tab_desempenho = tk.Frame(nb, bg=THEME['bg_card'], padx=16, pady=14)
        nb.add(tab_desempenho, text='  🏟️ Últimos 5 Jogos (Geral / Mando)  ')

        tab_tabela = tk.Frame(nb, bg=THEME['bg_card'], padx=16, pady=14)
        nb.add(tab_tabela, text='  📋 Tabela do Campeonato  ')

        tab_h2h = tk.Frame(nb, bg=THEME['bg_card'], padx=16, pady=14)
        nb.add(tab_h2h, text='  🔁 Confronto Direto (H2H)  ')

        tab_ia = tk.Frame(nb, bg=THEME['bg_card'], padx=16, pady=14)
        nb.add(tab_ia, text='  🧠 Diagnóstico Tático & IA  ')

        self._render_tab_copas(tab_copas, m, v)
        self._render_tab_metricas(tab_metricas, m, v)
        self._render_tab_desempenho(tab_desempenho, m, v)
        self._render_tab_tabela(tab_tabela)
        self._render_tab_h2h(tab_h2h, m, v)
        self._render_tab_ia(tab_ia, m, v)

    # ── TAB 1: COPAS & CALENDÁRIO ─────────────────────────────────────────────
    def _render_tab_copas(self, parent, m: str, v: str):
        data_jogo = self.jogo.get('Data_Datetime')
        ctx_m = self.gerenciador.obter_contexto_copa(m, data_jogo)
        ctx_v = self.gerenciador.obter_contexto_copa(v, data_jogo)

        frame_cards = tk.Frame(parent, bg=THEME['bg_card'])
        frame_cards.pack(fill='x', pady=(0, 14))

        for idx, (time_nome, ctx, cor_time) in enumerate([
            (f"🏠 {m} (Mandante)", ctx_m, THEME['accent_blue']),
            (f"✈️ {v} (Visitante)", ctx_v, THEME['accent_indigo'])
        ]):
            card = tk.Frame(
                frame_cards, bg=THEME['bg_subtle'],
                highlightbackground=THEME['border'], highlightthickness=1, padx=14, pady=10
            )
            card.pack(side='left', fill='both', expand=True, padx=6 if idx > 0 else (0, 6))

            # Header do Card com Tag de Desgaste
            topo_card = tk.Frame(card, bg=THEME['bg_subtle'])
            topo_card.pack(fill='x')
            tk.Label(topo_card, text=time_nome, font=FONTS['header'], fg=cor_time, bg=THEME['bg_subtle']).pack(side='left')

            desgaste = ctx.get('desgaste_fisico', 'Normal')
            cor_desg = THEME['tag_rest_warn'] if 'Crítico' in desgaste or 'Alto' in desgaste else THEME['text_muted']
            tk.Label(topo_card, text=f"[{desgaste}]", font=FONTS['badge'], fg=cor_desg, bg=THEME['bg_subtle']).pack(side='right')

            ult = ctx['ultimo_jogo']
            if ult:
                txt_ult = f"• Último em Copas: {ult['competicao']} ({ult['fase']})\n  {ult['adversario']} [{ult['placar']}] — há {ctx['dias_desde_ultimo']} dias"
            else:
                txt_ult = "• Sem jogo recente de Copa registrado"
            tk.Label(card, text=txt_ult, font=FONTS['body'], fg=THEME['text_primary'], bg=THEME['bg_subtle'], justify='left').pack(anchor='w', pady=3)

            prox = ctx['proximo_jogo']
            if prox:
                alerta_cor = THEME['tag_cup_alert'] if (ctx['dias_ate_proximo'] and ctx['dias_ate_proximo'] <= 5) else THEME['text_secondary']
                txt_prox = f"• Próximo em Copas: {prox['competicao']} ({prox['fase']})\n  vs {prox['adversario']} — em {ctx['dias_ate_proximo']} dias!"
            else:
                txt_prox = "• Sem compromisso próximo em Copas"
                alerta_cor = THEME['text_muted']
            tk.Label(card, text=txt_prox, font=FONTS['body_b'], fg=alerta_cor, bg=THEME['bg_subtle'], justify='left').pack(anchor='w', pady=3)

        tk.Label(
            parent, text="📅 Histórico Recente nas Copas (Copa do Brasil, Libertadores, Sudamericana)",
            font=FONTS['header'], fg=THEME['accent_blue'], bg=THEME['bg_card']
        ).pack(anchor='w', pady=(6, 4))

        tabela_frame = tk.Frame(parent, bg=THEME['bg_card'])
        tabela_frame.pack(fill='both', expand=True)

        cols = ('Time', 'Data', 'Competição', 'Fase', 'Mando', 'Adversário', 'Placar', 'Res')
        tree = ttk.Treeview(tabela_frame, columns=cols, show='headings', height=8)
        for c in cols:
            tree.heading(c, text=c)
            tree.column(c, width=90 if c not in ['Time', 'Adversário', 'Fase'] else 140, anchor='center')

        vsb = ttk.Scrollbar(tabela_frame, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

        for time_nome, _ in [(m, 'mandante'), (v, 'visitante')]:
            t_canon = canonicalizar_nome_time(time_nome)
            jogos = self.gerenciador.timeline_copas_por_time.get(t_canon) or self.gerenciador.timeline_copas_por_time.get(time_nome, [])
            jogos_proximos = [j for j in jogos if data_jogo and abs((j['data'] - data_jogo).days) <= 90]
            for j in sorted(jogos_proximos, key=lambda x: x['data'], reverse=True)[:8]:
                dt_str = j['data'].strftime('%d/%m/%Y') if j['data'] else '-'
                eh_futuro_epoca = bool(self.modo_historico and data_jogo and j.get('data') and j['data'] > data_jogo)
                placar_exib = 'Agendado' if eh_futuro_epoca else j['placar']
                res_exib = '-' if eh_futuro_epoca else j['resultado']
                vals = (time_nome, dt_str, j['competicao'], j['fase'], j['local'], j['adversario'], placar_exib, res_exib)
                tree.insert('', 'end', values=vals, tags=(res_exib,))

        tree.tag_configure('V', foreground=THEME['win'])
        tree.tag_configure('E', foreground=THEME['draw'])
        tree.tag_configure('D', foreground=THEME['loss'])

    # ── TAB 2: RAIO-X & FORÇA (INSPEÇÃO MANUAL DAS 42 FEATURES AJUSTADAS) ────
    def _render_tab_metricas(self, parent, m: str, v: str):
        aval = avaliar_features_ia(
            self.jogo,
            ctx_m=self.ctx_m_atual,
            ctx_v=self.ctx_v_atual,
            h2h=self.h2h_ate_jogo,
            calibracao_h2h=self.calibracao_ia,
        )
        features_ia = aval['features']
        categorias = aval.get('categorias', [])
        cal = self.calibracao_ia

        sec = tk.Frame(parent, bg=THEME['bg_card'])
        sec.pack(fill='both', expand=True)

        # Barra de Topo com Filtro por Categoria e Busca de Feature
        top_bar = tk.Frame(sec, bg=THEME['bg_subtle'], pady=8, padx=12, highlightbackground=THEME['border'], highlightthickness=1)
        top_bar.pack(fill='x', pady=(0, 8))

        if cal.get('tem_historico'):
            tit_m = (
                f"📋 {len(features_ia)} FEATURES AJUSTADAS P/ O CONFRONTO "
                f"(ACERTOS IA NO PASSADO: {cal['acertos_ajustada']}/{cal['total_passado']} • {cal['taxa_ajustada']:.0%})"
            )
        else:
            tit_m = f"📋 INSPEÇÃO MANUAL — TODAS AS {len(features_ia)} FEATURES USADAS (7 CATEGORIAS)"

        tk.Label(
            top_bar,
            text=tit_m,
            font=FONTS['header'], fg=THEME['accent_blue'], bg=THEME['bg_subtle']
        ).pack(side='left')

        box_filtros = tk.Frame(top_bar, bg=THEME['bg_subtle'])
        box_filtros.pack(side='right')

        tk.Label(box_filtros, text="Categoria:", font=FONTS['badge'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']).pack(side='left', padx=(0, 4))
        opcoes_cat = ["Todas as 7 Categorias (42 Features)"] + categorias
        var_cat = tk.StringVar(value=opcoes_cat[0])
        cb_cat = ttk.Combobox(box_filtros, textvariable=var_cat, values=opcoes_cat, state='readonly', width=34, font=FONTS['body'])
        cb_cat.pack(side='left', padx=(0, 10))

        tk.Label(box_filtros, text="🔍 Feature:", font=FONTS['badge'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']).pack(side='left', padx=(0, 4))
        var_busca_f = tk.StringVar()
        ent_busca_f = tk.Entry(
            box_filtros, textvariable=var_busca_f, width=16, font=FONTS['body'],
            bg=THEME['bg_card'], fg=THEME['text_primary'], insertbackground='#ffffff', relief='flat'
        )
        ent_busca_f.pack(side='left')

        # Tabela Treeview com todas as 42 Features
        tbl_frame = tk.Frame(sec, bg=THEME['bg_card'], highlightbackground=THEME['border'], highlightthickness=1)
        tbl_frame.pack(fill='both', expand=True)

        cols = ('num', 'codigo', 'valor_bruto', 'val_m', 'val_v', 'descricao')
        tree_m = ttk.Treeview(tbl_frame, columns=cols, show='headings', height=18)

        m_curto = m[:14]
        v_curto = v[:14]
        col_defs = [
            ('num',         '#',                         42,  'center'),
            ('codigo',      'Feature (Nome Exato)',      215, 'w'),
            ('valor_bruto', 'Valor da Feature',          165, 'center'),
            ('val_m',       f'🏠 {m_curto}',             155, 'center'),
            ('val_v',       f'✈️ {v_curto}',             155, 'center'),
            ('descricao',   'Descrição / Significado',   310, 'w'),
        ]
        for cid, cname, cwidth, calign in col_defs:
            tree_m.heading(cid, text=cname)
            tree_m.column(cid, width=cwidth, anchor=calign, stretch=(cid in ('codigo', 'descricao')))

        tree_m.tag_configure('cat_hdr', background=THEME['bg_subtle'], foreground=THEME['accent_blue'], font=FONTS['body_b'])
        tree_m.tag_configure('par',     background=THEME['bg_card'], foreground=THEME['text_primary'])
        tree_m.tag_configure('impar',   background=THEME['bg_card_alt'], foreground=THEME['text_primary'])

        vsb = ttk.Scrollbar(tbl_frame, orient='vertical', command=tree_m.yview)
        tree_m.configure(yscrollcommand=vsb.set)
        tree_m.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

        def _popular_metricas(*_):
            tree_m.delete(*tree_m.get_children())
            cat_sel = var_cat.get()
            termo = var_busca_f.get().strip().lower()
            cat_atual = None
            row_counter = 0

            for f in features_ia:
                if cat_sel != opcoes_cat[0] and f['categoria'] != cat_sel:
                    continue
                if termo and (termo not in f['codigo'].lower() and termo not in f['descricao'].lower() and termo not in f['categoria'].lower()):
                    continue

                if f['categoria'] != cat_atual:
                    cat_atual = f['categoria']
                    tree_m.insert('', 'end', values=(
                        "━━",
                        f"📂 {cat_atual.upper()}",
                        "━━━",
                        f"🏠 {m_curto}",
                        f"✈️ {v_curto}",
                        "Categoria de Features da IA"
                    ), tags=('cat_hdr',))

                tag_linha = 'impar' if row_counter % 2 == 1 else 'par'
                row_counter += 1
                tree_m.insert('', 'end', values=(
                    f"{f['num']:02d}",
                    f['codigo'],
                    f['valor_bruto'],
                    f['val_m'],
                    f['val_v'],
                    f['descricao']
                ), tags=(tag_linha,))

        cb_cat.bind('<<ComboboxSelected>>', _popular_metricas)
        var_busca_f.trace_add('write', _popular_metricas)
        _popular_metricas()

        # Rodapé de Sequência Recente (Geral em todos os campeonatos + no campeonato)
        box_seq = tk.Frame(sec, bg=THEME['bg_subtle'], pady=8, padx=12)
        box_seq.pack(fill='x', pady=(8, 0))
        dt_ref_seq = self.jogo.get('Data_Datetime')
        if pd.isna(dt_ref_seq):
            dt_ref_seq = pd.Timestamp.now()
        res_g_m = self.gerenciador.obter_resumo_ultimos_jogos(m, 'geral', dt_ref_seq, 5)
        res_g_v = self.gerenciador.obter_resumo_ultimos_jogos(v, 'geral', dt_ref_seq, 5)
        seq_m_val = res_g_m['sequencia'] if res_g_m['jogos'] else self.jogo.get('Sequencia_5_Mandante', self.jogo.get('Seq_5_M', '-'))
        seq_v_val = res_g_v['sequencia'] if res_g_v['jogos'] else self.jogo.get('Sequencia_5_Visitante', self.jogo.get('Seq_5_V', '-'))
        seq_text = (
            f"Últimos 5 Jogos Gerais (Todos os Campeonatos, Casa/Fora):   "
            f"🏠 {m}: {seq_m_val}   │   ✈️ {v}: {seq_v_val}   │   "
            f"Features Ativas: {len(features_ia)}"
        )
        tk.Label(box_seq, text=seq_text, font=FONTS['body_b'], fg=THEME['accent_blue'], bg=THEME['bg_subtle']).pack(anchor='w')


    # ── TAB 2.5: ÚLTIMOS 5 JOGOS (GERAL — TODOS OS CAMPEONATOS / CASA E FORA) ──
    def _render_tab_desempenho(self, parent, m: str, v: str):
        data_jogo = self.jogo.get('Data_Datetime')
        if pd.isna(data_jogo):
            data_jogo = pd.Timestamp.now()

        res_m_geral = self.gerenciador.obter_resumo_ultimos_jogos(m, 'geral', data_jogo, 5)
        res_v_geral = self.gerenciador.obter_resumo_ultimos_jogos(v, 'geral', data_jogo, 5)
        res_m_mando = self.gerenciador.obter_resumo_ultimos_jogos(m, 'casa', data_jogo, 5)
        res_v_mando = self.gerenciador.obter_resumo_ultimos_jogos(v, 'fora', data_jogo, 5)

        previsoes_ia = {}
        fila_pendentes_geral = []
        fila_pendentes_mando = []
        chaves_vistas = set()

        for j in (res_m_geral['jogos'] + res_v_geral['jogos']):
            ch = self.gerenciador.chave_jogo_ia_epoca(j)
            cached = self.gerenciador.obter_previsao_ia_epoca_jogo(j, apenas_cache=True)
            if cached is not None:
                previsoes_ia[ch] = cached
            elif ch not in chaves_vistas:
                chaves_vistas.add(ch)
                fila_pendentes_geral.append((ch, j))

        for j in (res_m_mando['jogos'] + res_v_mando['jogos']):
            ch = self.gerenciador.chave_jogo_ia_epoca(j)
            cached = self.gerenciador.obter_previsao_ia_epoca_jogo(j, apenas_cache=True)
            if cached is not None:
                previsoes_ia[ch] = cached
            elif ch not in chaves_vistas:
                chaves_vistas.add(ch)
                fila_pendentes_mando.append((ch, j))

        modo_atual = tk.StringVar(value='geral')

        # Barra de topo com alternador Geral vs Mando
        top_bar = tk.Frame(parent, bg=THEME['bg_subtle'], padx=12, pady=8, highlightbackground=THEME['border'], highlightthickness=1)
        top_bar.pack(fill='x', pady=(0, 8))

        lbl_tit_aba = tk.Label(
            top_bar,
            text="🌐 Últimos 5 Jogos de Cada Time — Geral (Jogo da Loteca & Resultado)",
            font=FONTS['header'], fg=THEME['accent_blue'], bg=THEME['bg_subtle']
        )
        lbl_tit_aba.pack(side='left')

        box_btns = tk.Frame(top_bar, bg=THEME['bg_subtle'])
        box_btns.pack(side='right')

        btn_geral = tk.Button(
            box_btns, text="🌐 Geral (Casa & Fora)",
            bg=THEME['accent_indigo'], fg='#ffffff', font=FONTS['badge'],
            relief='flat', padx=10, pady=4, cursor='hand2'
        )
        btn_geral.pack(side='left', padx=(0, 6))

        btn_mando = tk.Button(
            box_btns, text="🏟️ Só Mando (Casa vs Fora)",
            bg=THEME['bg_card'], fg=THEME['text_secondary'], font=FONTS['badge'],
            relief='flat', padx=10, pady=4, cursor='hand2'
        )
        btn_mando.pack(side='left')

        # Cards resumo dos dois times
        f_cols = tk.Frame(parent, bg=THEME['bg_card'])
        f_cols.pack(fill='x', pady=(0, 8))

        cards_ui = {}
        for chave, lado_pack, cor_time, pad_x in [
            ('m', 'left', THEME['accent_blue'], (0, 6)),
            ('v', 'right', THEME['accent_indigo'], (6, 0)),
        ]:
            card = tk.Frame(
                f_cols, bg=THEME['bg_subtle'], padx=12, pady=8,
                highlightbackground=THEME['border'], highlightthickness=1
            )
            card.pack(side=lado_pack, fill='both', expand=True, padx=pad_x)

            lbl_nome = tk.Label(card, text="", font=FONTS['header'], fg=cor_time, bg=THEME['bg_subtle'])
            lbl_nome.pack(anchor='w')

            lbl_cap_badges = tk.Label(
                card,
                text="Sequência (antigo → recente — Placar & Jogo da Loteca):",
                font=FONTS['card_lbl'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']
            )
            lbl_cap_badges.pack(anchor='w', pady=(3, 2))

            # Faixa de badges coloridos (V / E / D + Placar + Jogo da Loteca)
            box_badges = tk.Frame(card, bg=THEME['bg_subtle'])
            box_badges.pack(fill='x', pady=(0, 4))

            lbl_resumo = tk.Label(card, text="", font=FONTS['body'], fg=THEME['text_primary'], bg=THEME['bg_subtle'])
            lbl_resumo.pack(anchor='w')

            lbl_aprov = tk.Label(card, text="", font=FONTS['badge'], fg=THEME['win'], bg=THEME['bg_subtle'])
            lbl_aprov.pack(anchor='w', pady=(2, 0))

            cards_ui[chave] = {
                'nome': lbl_nome,
                'badges': box_badges,
                'resumo': lbl_resumo,
                'aprov': lbl_aprov,
            }

        # Cabeçalho da tabela detalhada + Botão de Abrir Raio-X da Época
        bar_lista_hdr = tk.Frame(parent, bg=THEME['bg_card'])
        bar_lista_hdr.pack(fill='x', pady=(2, 4))

        lbl_lista = tk.Label(
            bar_lista_hdr, text="", font=FONTS['header'], fg=THEME['text_primary'], bg=THEME['bg_card']
        )
        lbl_lista.pack(side='left')

        tbl_frame = tk.Frame(parent, bg=THEME['bg_card'], highlightbackground=THEME['border'], highlightthickness=1)
        tbl_frame.pack(fill='both', expand=True)

        cols = ('data', 'mando', 'comp', 'partida', 'probs_ia', 'jogo_loteca', 'resultado_real', 'res', 'status_loteca')
        tree = ttk.Treeview(tbl_frame, columns=cols, show='headings', height=11, selectmode='browse')
        col_defs = [
            ('data',           'Data',                      82,  'center'),
            ('mando',          'Mando',                     68,  'center'),
            ('comp',           'Competição',                122, 'w'),
            ('partida',        'Partida (Casa x Fora)',     182, 'w'),
            ('probs_ia',       'Prob. Época (1 / X / 2)',   152, 'center'),
            ('jogo_loteca',    'Jogo da Loteca',            144, 'center'),
            ('resultado_real', 'Placar & Coluna Real',      150, 'w'),
            ('res',            'Res',                       44,  'center'),
            ('status_loteca',  'Acerto Loteca',             116, 'center'),
        ]
        for cid, cname, cw, ca in col_defs:
            tree.heading(cid, text=cname)
            tree.column(cid, width=cw, anchor=ca, stretch=(cid in ('comp', 'partida', 'jogo_loteca', 'resultado_real')))

        tree.tag_configure('V', background='#0b2219', foreground='#a7f3d0')
        tree.tag_configure('E', background='#1f1c10', foreground='#fde68a')
        tree.tag_configure('D', background='#221115', foreground='#fecdd3')
        tree.tag_configure('sep', background=THEME['bg_subtle'], foreground=THEME['accent_blue'], font=FONTS['body_b'])

        vsb = _AutoScrollbar(tbl_frame, orient='vertical', command=tree.yview)
        hsb = _AutoScrollbar(tbl_frame, orient='horizontal', command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tbl_frame.grid_rowconfigure(0, weight=1)
        tbl_frame.grid_columnconfigure(0, weight=1)
        tree.grid(row=0, column=0, sticky='nsew')
        vsb.grid(row=0, column=1, sticky='ns')
        hsb.grid(row=1, column=0, sticky='ew')

        lbl_detalhe_u5 = tk.Label(
            parent,
            text="💡 Clique em uma partida para ver o jogo da Loteca da época • Duplo clique (ou Enter) abre o Raio-X Esportivo daquela época.",
            font=FONTS['subtitle'], fg=THEME['accent_blue'], bg=THEME['bg_subtle'],
            anchor='w', padx=10, pady=4
        )
        lbl_detalhe_u5.pack(fill='x', pady=(4, 0))

        mapa_jogos_u5 = {}

        def _obter_placar_e_vencedor_real(j: dict) -> tuple[str, str, str, str, str]:
            m_j = canonicalizar_nome_time(str(j.get('mandante', ''))) or str(j.get('mandante', '-'))
            v_j = canonicalizar_nome_time(str(j.get('visitante', ''))) or str(j.get('visitante', '-'))
            gm_j = j.get('gols_m')
            gv_j = j.get('gols_v')
            if gm_j is None or gv_j is None:
                eh_c = (j.get('local') == 'Casa')
                gm_j = int(j.get('gols_pro', 0)) if eh_c else int(j.get('gols_contra', 0))
                gv_j = int(j.get('gols_contra', 0)) if eh_c else int(j.get('gols_pro', 0))
            else:
                gm_j = int(gm_j)
                gv_j = int(gv_j)
            if gm_j > gv_j:
                venc, col_real_j = m_j, '1'
            elif gv_j > gm_j:
                venc, col_real_j = v_j, '2'
            else:
                venc, col_real_j = "Empate", 'X'
            placar_limpo = f"{gm_j}-{gv_j}"
            placar_exib = str(j.get('placar', placar_limpo) or placar_limpo).strip()
            return m_j, v_j, placar_exib, venc, col_real_j

        def _abrir_raio_x_epoca_u5(_=None):
            sel = tree.selection()
            if not sel:
                messagebox.showinfo(
                    "Selecione uma Partida",
                    "Selecione um dos últimos 5 jogos na tabela (ou dê duplo clique nele) para abrir o Raio-X Esportivo daquela época.",
                    parent=self
                )
                return
            j_sel = mapa_jogos_u5.get(sel[0])
            if not j_sel:
                return

            try:
                self.config(cursor='watch')
                self.update_idletasks()
                dt_val = j_sel.get('data')
                dt_py = pd.Timestamp(dt_val).to_pydatetime() if (dt_val is not None and not pd.isna(dt_val)) else None
                jogo_lookup = dict(j_sel)
                jogo_lookup['data'] = dt_py
                with self.gerenciador._lock_ia_epoca:
                    serie_epoca = self.gerenciador.obter_jogo_historico_completo(jogo_lookup)
            except Exception as err:
                messagebox.showerror("Erro ao Abrir Raio-X da Época", str(err), parent=self)
                return
            finally:
                try:
                    self.config(cursor='')
                except Exception:
                    pass

            JanelaRaioXJogo(self, serie_epoca, self.gerenciador, modo_historico=True)

        btn_abrir_epoca_u5 = tk.Button(
            bar_lista_hdr,
            text="🕰️ Abrir Raio-X da Época",
            command=_abrir_raio_x_epoca_u5,
            bg=THEME['accent_indigo'], fg='#ffffff', font=FONTS['badge'],
            relief='flat', padx=10, pady=3, cursor='hand2', activebackground='#4f46e5'
        )
        btn_abrir_epoca_u5.pack(side='right')

        def _atualizar_detalhe_selecionado(_=None):
            sel = tree.selection()
            if not sel or sel[0] not in mapa_jogos_u5:
                return
            j = mapa_jogos_u5[sel[0]]
            dt_str = j['data'].strftime('%d/%m/%Y') if j.get('data') is not None else '-'
            m_j, v_j, placar_exib, venc_real, col_real_j = _obter_placar_e_vencedor_real(j)
            ch = self.gerenciador.chave_jogo_ia_epoca(j)
            ia = previsoes_ia.get(ch)
            if ia is None:
                lbl_detalhe_u5.config(
                    text=(
                        f"🔎 {dt_str} ({j.get('competicao', '-')}) — {m_j} {placar_exib} {v_j} "
                        f"[Coluna {col_real_j} • {venc_real}]   │   ⏳ Calculando jogo da Loteca da época..."
                    )
                )
                return

            cod_lot = ia['codigo_loteca']
            st_lot = f"✅ ({cod_lot}) Acertou" if ia['acertou_loteca'] else f"❌ ({cod_lot}) Errou"
            alerta_z = f"  •  {ia['zebra']}" if ia.get('zebra_alta') else ""
            lbl_detalhe_u5.config(
                text=(
                    f"🔎 Época ({dt_str}):  [1] {ia['mandante']} {ia['pm']:.1%}  │  [X] Empate {ia['pe']:.1%}  │  "
                    f"[2] {ia['visitante']} {ia['pv']:.1%}   •   Jogo da Loteca: {ia['tipo_loteca']} ({cod_lot}) — "
                    f"{ia['descricao_loteca']} ({ia['prob_loteca']:.1%}){alerta_z}   •   "
                    f"Placar: {placar_exib} [Coluna {ia['col_real']}] — {st_lot}"
                )
            )

        tree.bind('<<TreeviewSelect>>', _atualizar_detalhe_selecionado)
        tree.bind('<Double-1>', _abrir_raio_x_epoca_u5)
        tree.bind('<Return>', _abrir_raio_x_epoca_u5)

        def _preencher_badges(container, jogos_lista):
            for w in container.winfo_children():
                w.destroy()
            if not jogos_lista:
                tk.Label(
                    container, text="Sem jogos registrados no período",
                    font=FONTS['subtitle'], fg=THEME['text_muted'], bg=THEME['bg_subtle']
                ).pack(side='left')
                return

            cores_res = {
                'V': ('#065f46', '#6ee7b7'),
                'E': ('#78350f', '#fde68a'),
                'D': ('#881337', '#fecdd3'),
            }
            for j in reversed(jogos_lista):
                r = j.get('resultado', '-')
                bg_c, fg_c = cores_res.get(r, (THEME['bg_card'], THEME['text_primary']))
                mando_ic = 'C' if j.get('local') == 'Casa' else 'F'
                gm_b = j.get('gols_m')
                gv_b = j.get('gols_v')
                if gm_b is None or gv_b is None:
                    eh_c = (j.get('local') == 'Casa')
                    gm_b = int(j.get('gols_pro', 0)) if eh_c else int(j.get('gols_contra', 0))
                    gv_b = int(j.get('gols_contra', 0)) if eh_c else int(j.get('gols_pro', 0))
                placar_curto = f"{int(gm_b)}-{int(gv_b)}"

                ch = self.gerenciador.chave_jogo_ia_epoca(j)
                ia = previsoes_ia.get(ch)
                if ia is not None:
                    cod_lot = ia['codigo_loteca']
                    ic_ok = "✅" if ia['acertou_loteca'] else "❌"
                    txt_ok = "Acertou" if ia['acertou_loteca'] else "Errou"
                    linha_loteca = f"{ic_ok} ({cod_lot}) {txt_ok}"
                else:
                    linha_loteca = "Loteca: ⏳..."

                tk.Label(
                    container,
                    text=f"{r} ({mando_ic}) • {placar_curto}\n{linha_loteca}",
                    font=FONTS['badge'], bg=bg_c, fg=fg_c, padx=5, pady=3, justify='center'
                ).pack(side='left', fill='x', expand=True, padx=2)

        def _resumo_acertos_loteca(jogos_lista) -> tuple[int, int, int, int]:
            prontos = 0
            ac_loteca = 0
            qtd_secos = 0
            qtd_duplos = 0
            for j in jogos_lista:
                ia = previsoes_ia.get(self.gerenciador.chave_jogo_ia_epoca(j))
                if ia is not None:
                    prontos += 1
                    if ia['acertou_loteca']:
                        ac_loteca += 1
                    if ia['tipo_loteca'] == 'DUPLO':
                        qtd_duplos += 1
                    else:
                        qtd_secos += 1
            return prontos, ac_loteca, qtd_secos, qtd_duplos

        def _renderizar_modo(modo: str, preservar_selecao: bool = False):
            sel_anterior = tree.selection()[0] if (preservar_selecao and tree.selection()) else None
            modo_atual.set(modo)
            if modo == 'geral':
                btn_geral.config(bg=THEME['accent_indigo'], fg='#ffffff')
                btn_mando.config(bg=THEME['bg_card'], fg=THEME['text_secondary'])
                lbl_tit_aba.config(text="🌐 Últimos 5 Jogos de Cada Time — Geral (Jogo da Loteca & Resultado)")
                lbl_lista.config(text="📋 Últimos 5 Jogos Gerais — Jogo da Loteca na Época vs Resultado Real:")
                rm, rv = res_m_geral, res_v_geral
                tit_m = f"🏠 {m} — Últimos {len(rm['jogos'])} Jogos Gerais"
                tit_v = f"✈️ {v} — Últimos {len(rv['jogos'])} Jogos Gerais"
                escopo_m, escopo_v = "GERAL", "GERAL"
            else:
                btn_mando.config(bg=THEME['accent_indigo'], fg='#ffffff')
                btn_geral.config(bg=THEME['bg_card'], fg=THEME['text_secondary'])
                lbl_tit_aba.config(text="🏟️ Últimos 5 Jogos por Mando (Jogo da Loteca & Resultado)")
                lbl_lista.config(text="📋 Últimos 5 Jogos no Mando — Jogo da Loteca na Época vs Resultado Real:")
                rm, rv = res_m_mando, res_v_mando
                tit_m = f"🏠 {m} (Em Casa)"
                tit_v = f"✈️ {v} (Fora de Casa)"
                escopo_m, escopo_v = "EM CASA", "FORA"

            for chave, tit, dados in [('m', tit_m, rm), ('v', tit_v, rv)]:
                ui = cards_ui[chave]
                ui['nome'].config(text=tit)
                _preencher_badges(ui['badges'], dados['jogos'])
                sg_str = f"{dados['sg']:+d}"
                ap = dados['aproveitamento']
                ui['resumo'].config(
                    text=(
                        f"{dados['v']}V - {dados['e']}E - {dados['d']}D   │   "
                        f"GP: {dados['gp']}   GC: {dados['gc']}   SG: {sg_str}   │   "
                        f"Aprov.: {ap:.0%} ({dados['sequencia']})"
                    )
                )

                tot_j = len(dados['jogos'])
                prontos, ac_l, qtd_s, qtd_d = _resumo_acertos_loteca(dados['jogos'])
                if tot_j == 0:
                    ui['aprov'].config(text="Sem partidas anteriores registradas", fg=THEME['text_muted'])
                elif prontos < tot_j:
                    ui['aprov'].config(
                        text=f"🔄 Calculando jogo da Loteca da época ({prontos}/{tot_j} jogos prontos)...",
                        fg=THEME['accent_blue']
                    )
                else:
                    tx_l = ac_l / tot_j
                    cor_lot = THEME['win'] if tx_l >= 0.60 else (THEME['accent_blue'] if tx_l >= 0.40 else THEME['draw'])
                    acertados_cods = []
                    for j_it in reversed(dados['jogos']):
                        info_it = previsoes_ia.get(self.gerenciador.chave_jogo_ia_epoca(j_it))
                        if info_it and info_it['acertou_loteca']:
                            acertados_cods.append(f"({info_it['codigo_loteca']})")
                    ac_str = ", ".join(acertados_cods) if acertados_cods else "nenhum"
                    ui['aprov'].config(
                        text=f"🎟️ Loteca: {ac_l}/{tot_j} acertos ({tx_l:.0%})  •  Acertou: {ac_str}  ({qtd_s}S•{qtd_d}D)",
                        fg=cor_lot
                    )

            tree.delete(*tree.get_children())
            mapa_jogos_u5.clear()

            for prefixo_iid, icone_t, nome_t, escopo_t, dados_t in [
                ('m', '🏠', m, escopo_m, rm),
                ('v', '✈️', v, escopo_v, rv),
            ]:
                tot_t = len(dados_t['jogos'])
                pr_t, ac_lt, _, _ = _resumo_acertos_loteca(dados_t['jogos'])
                resumo_loteca_hdr = (
                    f"Loteca: {ac_lt}/{tot_t} ({ac_lt / tot_t:.0%})"
                    if (tot_t > 0 and pr_t == tot_t)
                    else ("⏳ Calculando..." if tot_t > 0 else "-")
                )
                status_hdr = f"{ac_lt}/{tot_t} Acertos" if (tot_t > 0 and pr_t == tot_t) else "🎟️"
                tree.insert('', 'end', iid=f"sep_{prefixo_iid}", values=(
                    "━━━",
                    f"{icone_t} {escopo_t}",
                    f"{icone_t} {nome_t.upper()}",
                    f"ÚLTIMOS {tot_t} JOGOS ({escopo_t})",
                    "Casa% / Emp% / Fora%",
                    resumo_loteca_hdr,
                    f"{dados_t['v']}V - {dados_t['e']}E - {dados_t['d']}D (SG {dados_t['sg']:+d})",
                    f"{dados_t['aproveitamento']:.0%}",
                    status_hdr,
                ), tags=('sep',))

                if dados_t['jogos']:
                    for idx_j, j in enumerate(dados_t['jogos']):
                        res = j.get('resultado') or (
                            'V' if j['gols_pro'] > j['gols_contra']
                            else ('E' if j['gols_pro'] == j['gols_contra'] else 'D')
                        )
                        mando_lbl = "🏠 Casa" if j.get('local') == 'Casa' else "✈️ Fora"
                        dt_str = j['data'].strftime('%d/%m/%Y') if j.get('data') is not None else '-'
                        m_j, v_j, placar_exib, venc_real, col_real_j = _obter_placar_e_vencedor_real(j)
                        partida_lbl = f"{m_j} x {v_j}"
                        resultado_lbl = f"{placar_exib} • {venc_real} [{col_real_j}]"

                        ch = self.gerenciador.chave_jogo_ia_epoca(j)
                        ia = previsoes_ia.get(ch)
                        if ia is not None:
                            probs_lbl = f"{ia['pm']:.1%} / {ia['pe']:.1%} / {ia['pv']:.1%}"
                            tipo_lbl = "Duplo" if ia['tipo_loteca'] == 'DUPLO' else "Seco"
                            alerta_z = " 🚨" if ia.get('zebra_alta') else ""
                            jogo_loteca_lbl = f"{tipo_lbl} ({ia['codigo_loteca']}) • {ia['prob_loteca']:.1%}{alerta_z}"
                            ic_lot = "✅" if ia['acertou_loteca'] else "❌"
                            status_loteca_lbl = f"{ic_lot} {ia['status_loteca_txt']}"
                        else:
                            probs_lbl = "⏳ Calculando..."
                            jogo_loteca_lbl = "⏳ Calculando..."
                            status_loteca_lbl = "⏳"

                        iid_row = f"u5_{prefixo_iid}_{idx_j}"
                        mapa_jogos_u5[iid_row] = j
                        tree.insert('', 'end', iid=iid_row, values=(
                            dt_str,
                            mando_lbl,
                            j.get('competicao', '-'),
                            partida_lbl,
                            probs_lbl,
                            jogo_loteca_lbl,
                            resultado_lbl,
                            res,
                            status_loteca_lbl,
                        ), tags=(res,))
                else:
                    tree.insert('', 'end', values=(
                        "-", "-", nome_t, "Sem jogos anteriores encontrados", "-", "-", "-", "-", "-"
                    ))

            if sel_anterior and tree.exists(sel_anterior):
                tree.selection_set(sel_anterior)
                _atualizar_detalhe_selecionado()
            elif tree.exists('u5_m_0'):
                tree.selection_set('u5_m_0')
                _atualizar_detalhe_selecionado()
            elif tree.exists('u5_v_0'):
                tree.selection_set('u5_v_0')
                _atualizar_detalhe_selecionado()

        btn_geral.config(command=lambda: _renderizar_modo('geral'))
        btn_mando.config(command=lambda: _renderizar_modo('mando'))
        _renderizar_modo('geral')

        if fila_pendentes_geral or fila_pendentes_mando:
            def _agendar_refresh_ui():
                if self._fechada:
                    return
                try:
                    self.after(0, lambda: (
                        not self._fechada
                        and self.winfo_exists()
                        and _renderizar_modo(modo_atual.get(), preservar_selecao=True)
                    ))
                except Exception:
                    pass

            def _worker_ia_ult5():
                for idx_p, (ch, j_item) in enumerate(fila_pendentes_geral, 1):
                    if self._fechada:
                        return
                    try:
                        info = self.gerenciador.obter_previsao_ia_epoca_jogo(j_item)
                        if info is not None:
                            previsoes_ia[ch] = info
                    except Exception:
                        pass
                    if idx_p % 3 == 0 or idx_p == len(fila_pendentes_geral):
                        _agendar_refresh_ui()

                for idx_p, (ch, j_item) in enumerate(fila_pendentes_mando, 1):
                    if self._fechada:
                        return
                    try:
                        info = self.gerenciador.obter_previsao_ia_epoca_jogo(j_item)
                        if info is not None:
                            previsoes_ia[ch] = info
                    except Exception:
                        pass
                    if idx_p % 3 == 0 or idx_p == len(fila_pendentes_mando):
                        _agendar_refresh_ui()

            self._tarefas_pos_init.append(
                lambda: threading.Thread(target=_worker_ia_ult5, daemon=True).start()
            )

    # ── TAB 2.6: TABELA DO CAMPEONATO / GRUPO / FASE DE LIGA / CHAVES ────────
    def _render_tab_tabela(self, parent):
        comp = self.jogo.get('Competicao')
        ano = self.jogo.get('Ano')
        data_jogo = self.jogo.get('Data_Datetime')
        fase_atual = str(self.jogo.get('Fase_Formatada', '') or '').strip()

        if pd.isna(ano) or not comp:
            tk.Label(parent, text="Dados insuficientes para gerar a tabela.", fg=THEME['text_primary'], bg=THEME['bg_card']).pack()
            return

        alvos_destaque = {
            canonicalizar_nome_time(str(self.jogo.get('Time da Casa', ''))),
            canonicalizar_nome_time(str(self.jogo.get('Time Visitante', ''))),
        }

        df_tab = self.gerenciador.obter_tabela_campeonato(comp, int(ano), data_jogo, jogo_ref=self.jogo)
        if df_tab.empty:
            # Torneio 100% eliminatório (ex: Copa do Brasil): desenha a árvore completa de Chaves no Canvas!
            df_comp_ano = self.gerenciador._obter_df_competicao_ano(comp, int(ano))
            if not df_comp_ano.empty:
                fases_ch = sorted(
                    [str(f) for f in df_comp_ano['Fase_Formatada'].dropna().unique() if classificar_tipo_fase_copa(str(f)) == 'chave'],
                    key=peso_ordem_fase
                )
                fases_dict = {}
                for nf in fases_ch:
                    chs = self.gerenciador.montar_chaves_eliminatorias(df_comp_ano[df_comp_ano['Fase_Formatada'] == nf], nome_fase=nf)
                    if chs:
                        fases_dict[nf] = chs
                if fases_dict:
                    def _abrir_rx_interno(oid: int):
                        try:
                            serie_alvo = df_comp_ano.loc[int(oid)]
                            JanelaRaioXJogo(self, serie_alvo, self.gerenciador, modo_historico=True)
                        except Exception:
                            pass

                    diag = DiagramaChavesMataMata(
                        parent,
                        titulo_torneio=f"{comp.upper()} ({int(ano)}) — ÁRVORE DO MATA-MATA",
                        fases_chaves_dict=fases_dict,
                        ao_abrir_raio_x=_abrir_rx_interno,
                    )
                    diag.pack(fill='both', expand=True)
                    return

            tk.Label(parent, text="Tabela não disponível para este campeonato/fase.", fg=THEME['text_primary'], bg=THEME['bg_card']).pack()
            return

        bloco_tit = df_tab.attrs.get('titulo_bloco', '')
        sufixo_bloco = (
            " • Fase de Liga (Pontos Corridos)" if bloco_tit == 'Fase de Liga'
            else (f" • {bloco_tit}" if bloco_tit else "")
        )
        ate_str = f" (até {data_jogo.strftime('%d/%m/%Y')})" if pd.notna(data_jogo) else ""
        tk.Label(
            parent,
            text=f"📋 Classificação — {comp}{sufixo_bloco}{ate_str}",
            font=FONTS['header'], fg=THEME['text_primary'], bg=THEME['bg_card']
        ).pack(pady=(0, 8))

        cols = ('pos', 'time', 'p', 'j', 'v', 'e', 'd', 'gp', 'gc', 'sg')
        tree = ttk.Treeview(parent, columns=cols, show='headings', height=20)

        headers = [
            ('pos', 'Pos', 46, 'center'), ('time', 'Time', 210, 'w'),
            ('p', 'Pts', 48, 'center'), ('j', 'J', 44, 'center'),
            ('v', 'V', 44, 'center'), ('e', 'E', 44, 'center'),
            ('d', 'D', 44, 'center'), ('gp', 'GP', 48, 'center'),
            ('gc', 'GC', 48, 'center'), ('sg', 'SG', 52, 'center')
        ]

        for c, n, w, a in headers:
            tree.heading(c, text=n)
            tree.column(c, width=w, anchor=a)

        for _, r in df_tab.iterrows():
            vals = (r['Pos'], r['Time'], r['P'], r['J'], r['V'], r['E'], r['D'], r['GP'], r['GC'], f"{int(r['SG']):+d}")
            tag = 'destaque' if canonicalizar_nome_time(str(r['Time'])) in alvos_destaque else ''
            tree.insert('', 'end', values=vals, tags=(tag,))

        tree.tag_configure('destaque', background=THEME['bg_subtle'], foreground=THEME['accent_blue'])

        vsb = ttk.Scrollbar(parent, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)
        tree.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

    # ── TAB 3: H2H CONFRONTO DIRETO ───────────────────────────────────────────
    def _render_tab_h2h(self, parent, m: str, v: str):
        dt_jogo_atual = self.jogo.get('Data_Datetime')
        dt_limite_h2h = (
            dt_jogo_atual
            if (self.modo_historico and dt_jogo_atual is not None and not pd.isna(dt_jogo_atual))
            else None
        )
        h2h_geral = self.gerenciador.obter_h2h_completo(m, v, data_limite=dt_limite_h2h)
        tot_geral = h2h_geral['total_geral']

        # Top Frame com Título e Filtro de Competição
        top = tk.Frame(parent, bg=THEME['bg_card'])
        top.pack(fill='x', pady=(0, 6))

        top_left = tk.Frame(top, bg=THEME['bg_card'])
        top_left.pack(side='left', fill='x', expand=True)

        tit_h2h = (
            f"Retrospecto Mútuo até a Época: {tot_geral} confrontos anteriores"
            if dt_limite_h2h is not None
            else f"Histórico Geral Mútuo: {tot_geral} confrontos registrados"
        )
        lbl_tot = tk.Label(
            top_left,
            text=tit_h2h,
            font=FONTS['header'], fg=THEME['text_primary'], bg=THEME['bg_card']
        )
        lbl_tot.pack(anchor='w')

        # Subtítulo com período histórico
        txt_periodo = "Acumulado de todas as competições desde a 1ª edição"
        p_ini = h2h_geral.get('primeiro_jogo')
        p_fim = h2h_geral.get('ultimo_jogo')
        if p_ini and p_fim and p_ini.get('data') and p_fim.get('data'):
            dt_ini_str = p_ini['data'].strftime('%d/%m/%Y')
            dt_fim_str = p_fim['data'].strftime('%d/%m/%Y')
            txt_periodo = f"Histórico desde {dt_ini_str} até {dt_fim_str} ({tot_geral} jogos registrados)"
        elif tot_geral > 0:
            txt_periodo = f"Total de {tot_geral} partidas registradas em todas as competições"

        lbl_periodo = tk.Label(
            top_left, text=txt_periodo,
            font=FONTS['subtitle'], fg=THEME['accent_blue'], bg=THEME['bg_card']
        )
        lbl_periodo.pack(anchor='w')

        # Filtro de Competição à Direita
        top_right = tk.Frame(top, bg=THEME['bg_card'])
        top_right.pack(side='right', padx=(10, 0))

        tk.Label(
            top_right, text="Filtrar Competição:",
            font=FONTS['card_lbl'], fg=THEME['text_secondary'], bg=THEME['bg_card']
        ).pack(anchor='e')

        comps_disponiveis = ['Todas as Competições'] + h2h_geral.get('competicoes', [])
        var_comp_filtro = tk.StringVar(value='Todas as Competições')
        cb_comp_filtro = ttk.Combobox(
            top_right, textvariable=var_comp_filtro, values=comps_disponiveis,
            state='readonly', width=24, font=FONTS['body']
        )
        cb_comp_filtro.pack(anchor='e', pady=(2, 0))

        # Barra H2H (proporções ponderadas pelo sistema de peso contextual)
        barra = BarraH2HVisual(
            parent,
            v_m=h2h_geral['vits_m_geral'],
            emp=h2h_geral['empates_geral'],
            v_v=h2h_geral['vits_v_geral'],
            peso_m=h2h_geral.get('peso_vits_m_geral'),
            peso_e=h2h_geral.get('peso_empates_geral'),
            peso_v=h2h_geral.get('peso_vits_v_geral'),
            altura=32
        )
        barra.pack(fill='x', pady=6)

        # Legenda com Placar Geral e Gols
        legenda = tk.Frame(parent, bg=THEME['bg_card'])
        legenda.pack(fill='x', pady=(0, 8))

        lbl_leg_m = tk.Label(legenda, text="", fg=THEME['win'], bg=THEME['bg_card'], font=FONTS['body_b'])
        lbl_leg_m.pack(side='left', padx=(0, 14))

        lbl_leg_e = tk.Label(legenda, text="", fg=THEME['draw'], bg=THEME['bg_card'], font=FONTS['body_b'])
        lbl_leg_e.pack(side='left', padx=14)

        lbl_leg_v = tk.Label(legenda, text="", fg=THEME['loss'], bg=THEME['bg_card'], font=FONTS['body_b'])
        lbl_leg_v.pack(side='left', padx=14)

        # Resumo com Mando de Campo + Precisão Histórica da IA Ajustada no Confronto
        box_mando = tk.Frame(parent, bg=THEME['bg_subtle'], padx=10, pady=6)
        box_mando.pack(fill='x', pady=(0, 8))
        lbl_mando = tk.Label(box_mando, text="", font=FONTS['body'], fg=THEME['text_secondary'], bg=THEME['bg_subtle'])
        lbl_mando.pack(anchor='w')

        cal_h2h = self.calibracao_ia
        if cal_h2h.get('tem_historico'):
            txt_cal_h2h = (
                f"🧠 Desempenho da IA nos {cal_h2h['total_passado']} confrontos anteriores à partida:  "
                f"Features Ajustadas acertaram {cal_h2h['acertos_ajustada']}/{cal_h2h['total_passado']} ({cal_h2h['taxa_ajustada']:.1%}) no seco  •  "
                f"Duplo: {cal_h2h['acertos_duplo']}/{cal_h2h['total_passado']} ({cal_h2h['taxa_duplo']:.1%})  •  "
                f"IA Base s/ ajuste: {cal_h2h['acertos_base']}/{cal_h2h['total_passado']} ({cal_h2h['taxa_base']:.1%})"
            )
            tk.Label(
                box_mando, text=txt_cal_h2h, font=FONTS['badge'],
                fg=THEME['win'] if cal_h2h['taxa_ajustada'] >= 0.80 else THEME['accent_blue'],
                bg=THEME['bg_subtle']
            ).pack(anchor='w', pady=(2, 0))

        # Barra de Título da Tabela + Ação de Abrir Raio-X da Época
        bar_tbl_hdr = tk.Frame(parent, bg=THEME['bg_card'])
        bar_tbl_hdr.pack(fill='x', pady=(2, 4))

        lbl_tbl_tit = tk.Label(bar_tbl_hdr, text="", font=FONTS['header'], fg=THEME['text_secondary'], bg=THEME['bg_card'])
        lbl_tbl_tit.pack(side='left')

        # Tabela de Confrontos com Scrollbar
        tbl_frame = tk.Frame(parent, bg=THEME['bg_card'])
        tbl_frame.pack(fill='both', expand=True)

        cols = ('Data', 'Competição', 'Fase', 'Mandante', 'Placar', 'Visitante')
        t = ttk.Treeview(tbl_frame, columns=cols, show='headings', height=8, selectmode='browse')

        t.heading('Data', text='Data')
        t.column('Data', width=95, anchor='center')
        t.heading('Competição', text='Competição')
        t.column('Competição', width=180, anchor='w')
        t.heading('Fase', text='Fase / Rodada')
        t.column('Fase', width=120, anchor='center')
        t.heading('Mandante', text='Mandante')
        t.column('Mandante', width=140, anchor='w')
        t.heading('Placar', text='Placar')
        t.column('Placar', width=75, anchor='center')
        t.heading('Visitante', text='Visitante')
        t.column('Visitante', width=140, anchor='w')

        t.tag_configure('vit_m', background='#0b2219', foreground=THEME['text_primary'])
        t.tag_configure('emp',   background='#1f1c10', foreground=THEME['text_primary'])
        t.tag_configure('vit_v', background='#221115', foreground=THEME['text_primary'])

        vsb = ttk.Scrollbar(tbl_frame, orient='vertical', command=t.yview)
        t.configure(yscrollcommand=vsb.set)
        t.pack(side='left', fill='both', expand=True)
        vsb.pack(side='right', fill='y')

        dica_h2h = tk.Label(
            parent,
            text="💡 Duplo clique em qualquer partida acima (ou Enter) para abrir o Raio-X Esportivo daquela época por cima.",
            font=FONTS['subtitle'], fg=THEME['accent_blue'], bg=THEME['bg_card'], anchor='w'
        )
        dica_h2h.pack(fill='x', pady=(4, 0))

        m_canon = canonicalizar_nome_time(m)
        mapa_jogos_h2h = {}

        def _abrir_raio_x_epoca(_=None):
            sel = t.selection()
            if not sel:
                messagebox.showinfo(
                    "Selecione um Confronto",
                    "Selecione uma partida na tabela de Confronto Direto (ou dê duplo clique nela) para abrir o Raio-X da época.",
                    parent=self
                )
                return
            jogo_h2h = mapa_jogos_h2h.get(sel[0])
            if not jogo_h2h:
                return

            try:
                self.config(cursor='watch')
                self.update_idletasks()
                with self.gerenciador._lock_ia_epoca:
                    serie_epoca = self.gerenciador.obter_jogo_historico_completo(jogo_h2h)
            except Exception as err:
                messagebox.showerror("Erro ao Abrir Raio-X da Época", str(err), parent=self)
                return
            finally:
                try:
                    self.config(cursor='')
                except Exception:
                    pass

            JanelaRaioXJogo(self, serie_epoca, self.gerenciador, modo_historico=True)

        btn_abrir_epoca = tk.Button(
            bar_tbl_hdr,
            text="🕰️ Abrir Raio-X da Época",
            command=_abrir_raio_x_epoca,
            bg=THEME['accent_indigo'], fg='#ffffff', font=FONTS['badge'],
            relief='flat', padx=10, pady=3, cursor='hand2', activebackground='#4f46e5'
        )
        btn_abrir_epoca.pack(side='right')

        t.bind('<Double-1>', _abrir_raio_x_epoca)
        t.bind('<Return>', _abrir_raio_x_epoca)

        def _atualizar_visual(comp_sel: str):
            dados = self.gerenciador.obter_h2h_completo(m, v, data_limite=dt_limite_h2h, competicao=comp_sel)
            tot = dados['total_geral']
            vm = dados['vits_m_geral']
            vv = dados['vits_v_geral']
            emp = dados['empates_geral']

            # Atualiza barra com pesos contextuais H2H
            barra.atualizar(
                vm, emp, vv,
                peso_m=dados.get('peso_vits_m_geral'),
                peso_e=dados.get('peso_empates_geral'),
                peso_v=dados.get('peso_vits_v_geral'),
            )

            # Atualiza legendas
            lbl_leg_m.config(text=f"■ Vitórias {m}: {vm} ({dados['gols_m_geral']} gols)")
            lbl_leg_e.config(text=f"■ Empates: {emp}")
            lbl_leg_v.config(text=f"■ Vitórias {v}: {vv} ({dados['gols_v_geral']} gols)")

            # Atualiza texto do mando
            if dados['total_mando'] > 0:
                box_mando.pack(fill='x', pady=(0, 8), before=bar_tbl_hdr)
                txt_mando = (
                    f"🏟️ No mando de {m}: {dados['total_mando']} jogos  •  "
                    f"{dados['vits_m_mando']} vitórias ({dados['taxa_m_mando']:.0%}), "
                    f"{dados['empates_mando']} empates, {dados['vits_v_mando']} vitórias de {v}"
                )
                lbl_mando.config(text=txt_mando)
            elif cal_h2h.get('tem_historico'):
                box_mando.pack(fill='x', pady=(0, 8), before=bar_tbl_hdr)
                lbl_mando.config(text=f"🏟️ Sem jogos registrados no mando exato de {m} para o filtro atual.")
            else:
                box_mando.pack_forget()

            # Título da tabela
            sufixo_comp = f" — {comp_sel}" if comp_sel != 'Todas as Competições' else " — Todas as Competições"
            lbl_tbl_tit.config(text=f"Histórico Completo de Confrontos Diretos ({tot} jogos{sufixo_comp}):")

            # Popula Treeview com TODOS os jogos do confronto (sem truncamento)
            t.delete(*t.get_children())
            mapa_jogos_h2h.clear()
            for idx_row, j in enumerate(dados['jogos']):
                dt_s = j['data'].strftime('%d/%m/%Y') if j.get('data') else '-'
                gm = j.get('gols_m', 0)
                gv = j.get('gols_v', 0)

                # Cor de acordo com o resultado sob a ótica da equipe `m`
                mandante_jogo = canonicalizar_nome_time(j.get('mandante', ''))
                eh_m_mandante = (mandante_jogo == m_canon)
                if gm == gv:
                    tag = 'emp'
                elif (eh_m_mandante and gm > gv) or (not eh_m_mandante and gv > gm):
                    tag = 'vit_m'
                else:
                    tag = 'vit_v'

                iid_row = f"h2h_{idx_row}"
                mapa_jogos_h2h[iid_row] = j
                t.insert('', 'end', iid=iid_row, values=(
                    dt_s, j.get('competicao', '-'), j.get('fase', '-'),
                    j.get('mandante', '-'), j.get('placar', '-'), j.get('visitante', '-')
                ), tags=(tag,))
            if dados['jogos']:
                t.selection_set('h2h_0')

        cb_comp_filtro.bind('<<ComboboxSelected>>', lambda e: _atualizar_visual(var_comp_filtro.get()))
        _atualizar_visual('Todas as Competições')

    # ── TAB 4: IA & DIAGNÓSTICO TÁTICO (42 FEATURES AJUSTADAS P/ O CONFRONTO) ─
    def _render_tab_ia(self, parent, m: str, v: str):
        cal = self.calibracao_ia
        aval = avaliar_features_ia(
            self.jogo,
            ctx_m=self.ctx_m_atual,
            ctx_v=self.ctx_v_atual,
            h2h=self.h2h_ate_jogo,
            calibracao_h2h=cal,
        )
        features_ia = aval['features']
        categorias = aval.get('categorias', [])
        resumo_cats = {r['categoria']: r for r in aval.get('resumo_categorias', [])}
        total_features = aval.get('total_features', len(features_ia))
        total_pts_m = aval['total_pts_m']
        total_pts_v = aval['total_pts_v']
        pct_score_m = aval['pct_score_m']
        pct_score_v = aval['pct_score_v']
        diff_total = aval['diff_total']
        vits_feat_m = aval['vits_feat_m']
        vits_feat_v = aval['vits_feat_v']
        emp_feat = aval['emp_feat']

        des_m = float(self.jogo.get('Desespero_Mandante', 0) or 0)
        des_v = float(self.jogo.get('Desespero_Visitante', 0) or 0)
        soberba = float(self.jogo.get('Risco_Soberba', 0) or 0)
        alerta_copa = str(self.jogo.get('Alerta_Copa', '-') or '-')

        if cal.get('tem_historico') or cal.get('pct_m') is not None:
            prob_m = float(cal['pct_m'])
            prob_e = float(cal['pct_e'])
            prob_v = float(cal['pct_v'])
            favorito = str(cal['favorito'])
            zebra = str(cal['zebra'])
        else:
            prob_m = float(self.jogo.get('Prob_Vit_M', 0.44) or 0.44)
            prob_e = float(self.jogo.get('Prob_Emp', 0.28) or 0.28)
            prob_v = float(self.jogo.get('Prob_Vit_V', 0.28) or 0.28)
            favorito = str(self.jogo.get('Favorito', 'Equilibrado') or 'Equilibrado')
            zebra = str(self.jogo.get('Zebra', 'Normal') or 'Normal')

        # ── 1. Painel Superior: Probabilidades Ajustadas, Acertos no Passado & Placar Geral ──
        box_probs = tk.Frame(parent, bg=THEME['bg_subtle'], padx=14, pady=6, highlightbackground=THEME['border'], highlightthickness=1)
        box_probs.pack(fill='x', pady=(0, 6))

        tit_painel_ia = (
            f"PROBABILIDADES CALIBRADAS & {total_features} FEATURES AJUSTADAS P/ ESTE CONFRONTO "
            f"(ACERTOU {cal['acertos_ajustada']} DE {cal['total_passado']} JOGOS PASSADOS • {cal['taxa_ajustada']:.1%}):"
            if cal.get('tem_historico')
            else f"PROBABILIDADES ESTIMADAS & PONTUAÇÃO CONSOLIDADA DA IA ({total_features} FEATURES EM 7 CATEGORIAS):"
        )
        tk.Label(
            box_probs,
            text=tit_painel_ia,
            font=FONTS['card_lbl'], fg=THEME['accent_blue'], bg=THEME['bg_subtle']
        ).pack(anchor='w')

        barra_prob = tk.Frame(box_probs, bg=THEME['bg_subtle'], pady=2)
        barra_prob.pack(fill='x')

        col_m = tk.Frame(barra_prob, bg=THEME['bg_subtle'])
        col_m.pack(side='left', expand=True, fill='x')
        tk.Label(col_m, text=f"🏠 {m}", font=FONTS['body_b'], fg=THEME['win'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_m, text=f"{prob_m:.1%}", font=FONTS['card_kpi'], fg=THEME['win'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_m, text=f"Score Ajust.: {total_pts_m:.2f} pts ({vits_feat_m}V)", font=FONTS['badge'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']).pack()

        col_e = tk.Frame(barra_prob, bg=THEME['bg_subtle'])
        col_e.pack(side='left', expand=True, fill='x')
        tk.Label(col_e, text="🟡 Empate", font=FONTS['body_b'], fg=THEME['draw'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_e, text=f"{prob_e:.1%}", font=FONTS['card_kpi'], fg=THEME['draw'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_e, text=f"Features Neutras: {emp_feat}", font=FONTS['badge'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']).pack()

        col_v = tk.Frame(barra_prob, bg=THEME['bg_subtle'])
        col_v.pack(side='left', expand=True, fill='x')
        tk.Label(col_v, text=f"✈️ {v}", font=FONTS['body_b'], fg=THEME['loss'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_v, text=f"{prob_v:.1%}", font=FONTS['card_kpi'], fg=THEME['loss'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_v, text=f"Score Ajust.: {total_pts_v:.2f} pts ({vits_feat_v}V)", font=FONTS['badge'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']).pack()

        col_saldo = tk.Frame(barra_prob, bg=THEME['bg_subtle'])
        col_saldo.pack(side='left', expand=True, fill='x')
        cor_saldo = THEME['win'] if diff_total > 0.5 else (THEME['loss'] if diff_total < -0.5 else THEME['draw'])
        lider_nome = m[:14] if diff_total > 0.5 else (v[:14] if diff_total < -0.5 else "Equilíbrio")
        tk.Label(col_saldo, text="⚖️ Saldo Ajustado", font=FONTS['body_b'], fg=THEME['accent_blue'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_saldo, text=f"{diff_total:+.2f} pts", font=FONTS['card_kpi'], fg=cor_saldo, bg=THEME['bg_subtle']).pack()
        tk.Label(col_saldo, text=f"Vantagem: {lider_nome}", font=FONTS['badge'], fg=cor_saldo, bg=THEME['bg_subtle']).pack()

        col_acertos = tk.Frame(barra_prob, bg=THEME['bg_subtle'])
        col_acertos.pack(side='left', expand=True, fill='x')
        if cal.get('tem_historico'):
            ac_aj = cal['acertos_ajustada']
            tot_p = cal['total_passado']
            tx_aj = cal['taxa_ajustada']
            cor_ac = THEME['win'] if tx_aj >= 0.80 else THEME['accent_blue']
            kpi_ac_txt = f"{ac_aj}/{tot_p} ({tx_aj:.0%})"
            sub_ac_txt = f"Duplo: {cal['acertos_duplo']}/{tot_p} • Base: {cal['acertos_base']}/{tot_p}"
        else:
            cor_ac = THEME['text_muted']
            kpi_ac_txt = "0 / 0"
            sub_ac_txt = "Sem confronto anterior"
        tk.Label(col_acertos, text="🎯 Acertos IA Passado", font=FONTS['body_b'], fg=THEME['accent_purple'], bg=THEME['bg_subtle']).pack()
        tk.Label(col_acertos, text=kpi_ac_txt, font=FONTS['card_kpi'], fg=cor_ac, bg=THEME['bg_subtle']).pack()
        tk.Label(col_acertos, text=sub_ac_txt, font=FONTS['badge'], fg=THEME['text_secondary'], bg=THEME['bg_subtle']).pack()

        rec_ia = recomendar_palpite_loteca_ia(
            prob_m, prob_e, prob_v,
            m_nome=m, v_nome=v,
            risco_soberba=soberba,
            zebra_alta=bool(cal.get('zebra_alta', self.jogo.get('Zebra_Alta', False))),
            lado_zebra=cal.get('lado_zebra'),
            ult5_casa_m=self.ult5_casa_m_atual,
            ult5_fora_v=self.ult5_fora_v_atual,
        )

        sub_prob = tk.Frame(box_probs, bg=THEME['bg_subtle'], pady=1)
        sub_prob.pack(fill='x')
        tk.Label(
            sub_prob,
            text=(
                f"Favoritismo: {favorito}   │   Risco de Zebra: {zebra}   │   "
                f"Proporção de Pontos: {m} ({pct_score_m:.1%}) vs {v} ({pct_score_v:.1%})   │   "
                f"Placar de Features: {vits_feat_m} Casa x {emp_feat} Neutras x {vits_feat_v} Fora"
            ),
            font=FONTS['body_b'], fg=THEME['text_primary'], bg=THEME['bg_subtle']
        ).pack(anchor='w')

        cor_palp_bg = '#0c261e' if not rec_ia['quer_duplo'] else '#16233b'
        cor_palp_fg = '#34d399' if not rec_ia['quer_duplo'] else THEME['accent_amber']
        box_palpite_ia = tk.Frame(
            box_probs, bg=cor_palp_bg, padx=10, pady=4,
            highlightbackground=cor_palp_fg, highlightthickness=1
        )
        box_palpite_ia.pack(fill='x', pady=(4, 1))
        tk.Label(
            box_palpite_ia,
            text=f"{rec_ia['resumo_curto']}   │   {rec_ia['complemento']}",
            font=FONTS['body_b'], fg=cor_palp_fg, bg=cor_palp_bg, anchor='w'
        ).pack(fill='x')

        # ── 2. Cabeçalho e Filtros da Tabela de 42 Features ───────────────
        hdr_feat = tk.Frame(parent, bg=THEME['bg_card'])
        hdr_feat.pack(fill='x', pady=(0, 4))
        tk.Label(
            hdr_feat,
            text=f"📊 RAIO-X DAS {total_features} FEATURES AJUSTADAS P/ O CONFRONTO {m.upper()} x {v.upper()}:",
            font=FONTS['header'], fg=THEME['accent_blue'], bg=THEME['bg_card']
        ).pack(side='left')

        ctrl_feat = tk.Frame(hdr_feat, bg=THEME['bg_card'])
        ctrl_feat.pack(side='right')

        tk.Label(
            ctrl_feat, text="Filtrar Grupo:", font=FONTS['badge'],
            fg=THEME['text_secondary'], bg=THEME['bg_card']
        ).pack(side='left', padx=(0, 4))

        opcoes_grupo = [f"Todas as 7 Categorias ({total_features} Features)"] + categorias
        var_grupo_ia = tk.StringVar(value=opcoes_grupo[0])
        cb_grupo_ia = ttk.Combobox(
            ctrl_feat, textvariable=var_grupo_ia, values=opcoes_grupo,
            state='readonly', width=34, font=FONTS['body']
        )
        cb_grupo_ia.pack(side='left', padx=(0, 8))

        tk.Label(
            ctrl_feat, text="🔍", font=FONTS['badge'],
            fg=THEME['text_secondary'], bg=THEME['bg_card']
        ).pack(side='left')
        var_busca_ia = tk.StringVar()
        ent_busca_ia = tk.Entry(
            ctrl_feat, textvariable=var_busca_ia, width=14, font=FONTS['body'],
            bg=THEME['bg_subtle'], fg=THEME['text_primary'], insertbackground='#ffffff', relief='flat'
        )
        ent_busca_ia.pack(side='left', padx=(2, 0))

        # ── 3. Tabela Treeview com Todas as 42 Features ───────────────────
        tbl_feat_frame = tk.Frame(parent, bg=THEME['bg_card'], highlightbackground=THEME['border'], highlightthickness=1)
        tbl_feat_frame.pack(fill='both', expand=True, pady=(0, 4))

        cols_ia = ('feature', 'valor_bruto', 'val_m', 'pts_m', 'pts_v', 'val_v', 'comp')
        tree_ia = ttk.Treeview(tbl_feat_frame, columns=cols_ia, show='headings', height=10)

        m_curto = m[:12]
        v_curto = v[:12]
        col_defs = [
            ('feature',     'Feature Usada (42 Variáveis)',    215, 'w'),
            ('valor_bruto', 'Valor da Feature',                145, 'center'),
            ('val_m',       f'🏠 {m_curto}',                   135, 'center'),
            ('pts_m',       f'🏠 Pts ({m[:8]})',                82,  'center'),
            ('pts_v',       f'✈️ Pts ({v[:8]})',                82,  'center'),
            ('val_v',       f'✈️ {v_curto}',                   135, 'center'),
            ('comp',        '⚖️ Comparativo IA / Leitura',     235, 'w'),
        ]
        for cid, cname, cwidth, calign in col_defs:
            tree_ia.heading(cid, text=cname)
            tree_ia.column(cid, width=cwidth, anchor=calign, stretch=(cid in ('feature', 'comp')))

        tree_ia.tag_configure('cat_ia',   background='#16243b', foreground=THEME['accent_blue'], font=FONTS['body_b'])
        tree_ia.tag_configure('vant_m',   background='#0b2219', foreground=THEME['text_primary'])
        tree_ia.tag_configure('vant_v',   background='#221115', foreground=THEME['text_primary'])
        tree_ia.tag_configure('emp_f',    background=THEME['bg_card'], foreground=THEME['text_secondary'])
        tree_ia.tag_configure('total_ia', background=THEME['bg_subtle'], foreground=THEME['accent_blue'], font=FONTS['body_b'])

        vsb_ia = ttk.Scrollbar(tbl_feat_frame, orient='vertical', command=tree_ia.yview)
        tree_ia.configure(yscrollcommand=vsb_ia.set)
        tree_ia.pack(side='left', fill='both', expand=True)
        vsb_ia.pack(side='right', fill='y')

        if diff_total > 0.05:
            comp_tot_str = f"🟢 +{diff_total:.2f} pts {m_curto}"
        elif diff_total < -0.05:
            comp_tot_str = f"🔴 +{abs(diff_total):.2f} pts {v_curto}"
        else:
            comp_tot_str = "🟡 Empate Técnico (0.00)"

        mapa_iid_feature = {}

        def _popular_tabela_ia(*_):
            tree_ia.delete(*tree_ia.get_children())
            mapa_iid_feature.clear()
            grp_sel = var_grupo_ia.get()
            termo = var_busca_ia.get().strip().lower()
            cat_atual = None

            for f in features_ia:
                if grp_sel != opcoes_grupo[0] and f['categoria'] != grp_sel:
                    continue
                if termo and (
                    termo not in f['codigo'].lower()
                    and termo not in f['descricao'].lower()
                    and termo not in f['categoria'].lower()
                    and termo not in f['valor_bruto'].lower()
                ):
                    continue

                if f['categoria'] != cat_atual:
                    cat_atual = f['categoria']
                    rc = resumo_cats.get(cat_atual, {})
                    pm_c = rc.get('pts_m', 0.0)
                    pv_c = rc.get('pts_v', 0.0)
                    df_c = rc.get('diff', 0.0)
                    qtd_c = rc.get('qtd_features', 0)
                    res_cat_str = (
                        f"Subtotal Grupo: 🟢 +{df_c:.2f} {m_curto}" if df_c > 0.05
                        else (f"Subtotal Grupo: 🔴 +{abs(df_c):.2f} {v_curto}" if df_c < -0.05 else "Subtotal Grupo: 🟡 Equilibrado")
                    )
                    tree_ia.insert('', 'end', values=(
                        f"📂 {cat_atual.upper()}",
                        f"{qtd_c} features",
                        f"Subtotal {m_curto}",
                        f"{pm_c:.2f} pts",
                        f"{pv_c:.2f} pts",
                        f"Subtotal {v_curto}",
                        res_cat_str
                    ), tags=('cat_ia',))

                tag = 'vant_m' if f['vencedor'] == 'M' else ('vant_v' if f['vencedor'] == 'V' else 'emp_f')
                iid_f = f"feat_{f['num']}"
                mapa_iid_feature[iid_f] = f
                tree_ia.insert('', 'end', iid=iid_f, values=(
                    f['nome'],
                    f['valor_bruto'],
                    f['val_m'],
                    f"{f['pts_m']:.2f} pts",
                    f"{f['pts_v']:.2f} pts",
                    f['val_v'],
                    f['comparativo_str']
                ), tags=(tag,))

            tree_ia.insert('', 'end', values=(
                f"🏆 PONTUAÇÃO TOTAL ({total_features} FEATURES)",
                f"{vits_feat_m}M / {emp_feat}E / {vits_feat_v}V",
                f"{vits_feat_m} vencidas ({pct_score_m:.1%})",
                f"{total_pts_m:.2f} pts",
                f"{total_pts_v:.2f} pts",
                f"{vits_feat_v} vencidas ({pct_score_v:.1%})",
                comp_tot_str
            ), tags=('total_ia',))

        # Barra interativa de descrição da feature selecionada
        lbl_detalhe_feat = tk.Label(
            parent,
            text="💡 Clique em qualquer uma das 42 features na tabela acima para ver sua definição exata e valor bruto.",
            font=FONTS['subtitle'], fg=THEME['accent_blue'], bg=THEME['bg_subtle'],
            anchor='w', padx=10, pady=4
        )
        lbl_detalhe_feat.pack(fill='x', pady=(0, 4))

        def _ao_selecionar_feat(_=None):
            sel = tree_ia.selection()
            if sel and sel[0] in mapa_iid_feature:
                f = mapa_iid_feature[sel[0]]
                lbl_detalhe_feat.config(
                    text=(
                        f"🔎 [{f['categoria']}]  {f['codigo']}: {f['descricao']}   │   "
                        f"Valor: {f['valor_bruto']}   │   {m_curto}: {f['pts_m']:.2f} pts vs {v_curto}: {f['pts_v']:.2f} pts"
                    )
                )

        tree_ia.bind('<<TreeviewSelect>>', _ao_selecionar_feat)
        cb_grupo_ia.bind('<<ComboboxSelected>>', _popular_tabela_ia)
        var_busca_ia.trace_add('write', _popular_tabela_ia)
        _popular_tabela_ia()

        # ── 4. Caixa de Texto com Relatório Tático & Recomendação ─────────
        box_txt_frame = tk.Frame(parent, bg=THEME['bg_card'])
        box_txt_frame.pack(fill='x', pady=(0, 4))

        texto_box = tk.Text(
            box_txt_frame, bg=THEME['bg_subtle'], fg=THEME['text_primary'], font=FONTS['body'],
            relief='flat', highlightbackground=THEME['border'], highlightthickness=1,
            padx=12, pady=6, height=5
        )
        vsb_txt = ttk.Scrollbar(box_txt_frame, orient='vertical', command=texto_box.yview)
        texto_box.configure(yscrollcommand=vsb_txt.set)
        texto_box.pack(side='left', fill='x', expand=True)
        vsb_txt.pack(side='right', fill='y')

        linhas_features_txt = [
            f"📊 RAIO-X COMPLETO DE TODAS AS {total_features} FEATURES DA IA ({m} x {v}):",
            "=" * 108,
            f"{'FEATURE (42 VARIÁVEIS)'.ljust(33)} | {'VALOR BRUTO'.ljust(20)} | {('🏠 ' + m[:10]).ljust(18)} | {'PTS M'.rjust(6)} | {'PTS V'.rjust(6)} | {('✈️ ' + v[:10]).ljust(18)} | COMPARATIVO",
            "=" * 108,
        ]
        cat_txt_atual = None
        for f in features_ia:
            if f['categoria'] != cat_txt_atual:
                cat_txt_atual = f['categoria']
                linhas_features_txt.append(f"\n--- [{cat_txt_atual.upper()}] ---")
            linhas_features_txt.append(
                f"{f['nome'].ljust(33)} | {f['valor_bruto'][:20].ljust(20)} | {f['val_m'][:18].ljust(18)} | {f['pts_m']:6.2f} | {f['pts_v']:6.2f} | {f['val_v'][:18].ljust(18)} | {f['comparativo_str']}"
            )
        linhas_features_txt.extend([
            "=" * 108,
            f"{f'🏆 TOTAL GERAL ({total_features} FEATURES)'.ljust(33)} | {(f'{vits_feat_m}M/{emp_feat}E/{vits_feat_v}V').ljust(20)} | {(str(vits_feat_m) + ' vencidas').ljust(18)} | {total_pts_m:6.2f} | {total_pts_v:6.2f} | {(str(vits_feat_v) + ' vencidas').ljust(18)} | {comp_tot_str}",
            ""
        ])

        relatorio_sintese = [
            f"🎯 SÍNTESE ANALÍTICA DA PARTIDA: {m.upper()} x {v.upper()} ({total_features} Features Ajustadas p/ o Confronto)",
            f"• Score Total IA Ajustada: {m} ({total_pts_m:.2f} pts / {pct_score_m:.1%}) x {v} ({total_pts_v:.2f} pts / {pct_score_v:.1%}) — Saldo: {diff_total:+.2f} pts",
        ]
        if cal.get('tem_historico'):
            tops_str = ", ".join(f"{tf['codigo']} ({tf['peso']:.2f}x)" for tf in cal.get('top_features', [])[:4])
            relatorio_sintese.append(
                f"• Acertos da IA no Passado ({m} x {v}): {cal['acertos_ajustada']}/{cal['total_passado']} jogos ({cal['taxa_ajustada']:.1%}) no seco "
                f"│ Duplo: {cal['acertos_duplo']}/{cal['total_passado']} ({cal['taxa_duplo']:.1%}) │ IA Base s/ ajuste: {cal['acertos_base']}/{cal['total_passado']}"
            )
            if tops_str:
                relatorio_sintese.append(f"• Features Mais Valorizadas no Confronto: {tops_str}")
        relatorio_sintese.append(
            f"• Situação de Copa: {alerta_copa} │ Risco de Soberba/Poupar: {'ALTO ⚠️' if soberba > 0.4 else ('MODERADO ⚡' if soberba > 0.1 else 'BAIXO ✅')} │ Clássico: {'SIM ⚡' if self.jogo.get('É_Clássico', 0) == 1 else 'Não'}"
        )

        if soberba > 0.3:
            relatorio_sintese.append("• Diagnóstico: ⚠️ Equipe com foco dividido por compromisso decisivo de Copa ou risco de relaxamento. Atenção à escalação.")
        elif des_m > des_v + 0.3:
            relatorio_sintese.append(f"• Diagnóstico: 🔥 Mandante ({m}) sob pressão de tabela. Fator campo potencializado pela necessidade extrema de vitória.")
        elif des_v > des_m + 0.3:
            relatorio_sintese.append(f"• Diagnóstico: 🛡️ Visitante ({v}) entra com urgência de pontuar fora de casa. Tendência de postura competitiva e transições rápidas.")
        else:
            relatorio_sintese.append("• Diagnóstico: ⚖️ Confronto pautado pelo equilíbrio técnico, retrospecto H2H e aproveitamento recente no mando.")

        if rec_ia['quer_duplo']:
            relatorio_sintese.append(
                f"• Palpite IA (JOGAR DUPLO): {rec_ia['onde_duplo'].upper()} [{rec_ia['codigo_duplo']}] "
                f"— {rec_ia['nomes_duplo']} (Cobertura: {rec_ia['cobertura_duplo']:.1%})   │   {rec_ia['complemento']}"
            )
        else:
            relatorio_sintese.append(
                f"• Palpite IA (SECO): {rec_ia['seco_lider']} ({rec_ia['prob_lider']:.1%})   │   "
                f"Onde jogar Duplo p/ proteção: {rec_ia['onde_duplo']} [{rec_ia['codigo_duplo']}] — {rec_ia['nomes_duplo']} ({rec_ia['cobertura_duplo']:.1%})"
            )

        texto_visivel = "\n".join(relatorio_sintese)
        texto_completo_clipboard = "\n".join(linhas_features_txt + relatorio_sintese)

        texto_box.insert('1.0', texto_visivel)
        texto_box.config(state='disabled')

        # ── 5. Barra de Ações Inferior ────────────────────────────────────
        btn_bar = tk.Frame(parent, bg=THEME['bg_card'], pady=4)
        btn_bar.pack(fill='x')

        def _copiar_analise():
            self.clipboard_clear()
            self.clipboard_append(texto_completo_clipboard)
            messagebox.showinfo("Copiado!", f"Relatório completo com todas as {total_features} features e diagnóstico copiado para a área de transferência!")

        btn_copiar = tk.Button(
            btn_bar, text=f"📋 Copiar Análise + {total_features} Features", command=_copiar_analise,
            bg=THEME['accent_indigo'], fg='#ffffff', font=FONTS['body_b'],
            relief='flat', padx=12, pady=4, cursor='hand2', activebackground='#4f46e5'
        )
        btn_copiar.pack(side='left')

        btn_fechar = tk.Button(
            btn_bar, text="Fechar", command=self.destroy,
            bg=THEME['bg_subtle'], fg=THEME['text_primary'], font=FONTS['body'],
            relief='flat', padx=16, pady=4, cursor='hand2'
        )
        btn_fechar.pack(side='right')

