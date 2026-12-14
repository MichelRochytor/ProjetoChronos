"""
LOTECA ANALYTICS PRO — Widget Visual: Barra H2H Segmentada
Canvas personalizado com proporções dinâmicas, percentuais e estética dark moderna.
"""

import tkinter as tk
from config import THEME, FONTS


class BarraH2HVisual(tk.Canvas):
    """
    Barra visual interativa dividida proporcionalmente em 3 blocos:
    - Vitórias do Mandante (Verde)
    - Empates (Âmbar / Laranja)
    - Vitórias do Visitante (Vermelho / Rose)
    """
    def __init__(
        self,
        parent,
        v_m: int = 1,
        emp: int = 1,
        v_v: int = 1,
        altura: int = 30,
        peso_m: float = None,
        peso_e: float = None,
        peso_v: float = None,
        **kw,
    ):
        kw.setdefault('height', altura)
        kw.setdefault('bg', THEME['bg_card'])
        kw.setdefault('highlightthickness', 0)
        kw.setdefault('relief', 'flat')
        super().__init__(parent, **kw)

        self.v_m = max(0, int(v_m))
        self.emp = max(0, int(emp))
        self.v_v = max(0, int(v_v))
        self.peso_m = max(0.0, float(peso_m)) if peso_m is not None else None
        self.peso_e = max(0.0, float(peso_e)) if peso_e is not None else None
        self.peso_v = max(0.0, float(peso_v)) if peso_v is not None else None

        self.bind('<Configure>', lambda e: self.redesenhar())

    def atualizar(
        self,
        v_m: int,
        emp: int,
        v_v: int,
        peso_m: float = None,
        peso_e: float = None,
        peso_v: float = None,
    ):
        """Atualiza os valores brutos e pesos contextuais e solicita redesenho imediato."""
        self.v_m = max(0, int(v_m))
        self.emp = max(0, int(emp))
        self.v_v = max(0, int(v_v))
        self.peso_m = max(0.0, float(peso_m)) if peso_m is not None else None
        self.peso_e = max(0.0, float(peso_e)) if peso_e is not None else None
        self.peso_v = max(0.0, float(peso_v)) if peso_v is not None else None
        self.redesenhar()

    def redesenhar(self):
        """Desenha a barra proporcional (ponderada por contexto H2H quando disponível)."""
        self.delete('all')
        W = self.winfo_width()
        H = self.winfo_height()
        if W < 30 or H < 10:
            return

        tot_bruto = self.v_m + self.emp + self.v_v
        usa_pesos = (
            self.peso_m is not None
            and self.peso_e is not None
            and self.peso_v is not None
            and (self.peso_m + self.peso_e + self.peso_v) > 0
        )

        if tot_bruto == 0:
            pct_m, pct_e, pct_v = 0.333, 0.334, 0.333
            tem_dados = False
        elif usa_pesos:
            tot_peso = self.peso_m + self.peso_e + self.peso_v
            pct_m = self.peso_m / tot_peso
            pct_e = self.peso_e / tot_peso
            pct_v = self.peso_v / tot_peso
            tem_dados = True
        else:
            pct_m = self.v_m / tot_bruto
            pct_e = self.emp / tot_bruto
            pct_v = self.v_v / tot_bruto
            tem_dados = True

        wm = int(round(pct_m * W))
        we = int(round(pct_e * W))
        if wm + we > W:
            we = max(0, W - wm)
        wv = max(0, W - wm - we)

        pad_y = 3
        y1, y2 = pad_y, H - pad_y

        # Segmento Mandante (Verde)
        if wm > 0:
            self.create_rectangle(0, y1, wm, y2, fill=THEME['win'], outline=THEME['bg_main'], width=1)
        # Segmento Empate (Âmbar)
        if we > 0:
            self.create_rectangle(wm, y1, wm + we, y2, fill=THEME['draw'], outline=THEME['bg_main'], width=1)
        # Segmento Visitante (Vermelho)
        if wv > 0:
            self.create_rectangle(wm + we, y1, W, y2, fill=THEME['loss'], outline=THEME['bg_main'], width=1)

        # Textos com porcentagens e quantidades
        font_txt = FONTS['mono_b']
        cor_txt = '#ffffff'

        if tem_dados:
            if wm >= 55:
                txt_m = f"{pct_m:.0%}" + (f" ({self.v_m})" if wm >= 80 else "")
                self.create_text(wm // 2, H // 2, text=txt_m, fill=cor_txt, font=font_txt)
            elif wm >= 35:
                self.create_text(wm // 2, H // 2, text=f"{pct_m:.0%}", fill=cor_txt, font=FONTS['badge'])

            if we >= 55:
                txt_e = f"{pct_e:.0%}" + (f" ({self.emp})" if we >= 80 else "")
                self.create_text(wm + (we // 2), H // 2, text=txt_e, fill=cor_txt, font=font_txt)
            elif we >= 35:
                self.create_text(wm + (we // 2), H // 2, text=f"{pct_e:.0%}", fill=cor_txt, font=FONTS['badge'])

            if wv >= 55:
                txt_v = f"{pct_v:.0%}" + (f" ({self.v_v})" if wv >= 80 else "")
                self.create_text(wm + we + (wv // 2), H // 2, text=txt_v, fill=cor_txt, font=font_txt)
            elif wv >= 35:
                self.create_text(wm + we + (wv // 2), H // 2, text=f"{pct_v:.0%}", fill=cor_txt, font=FONTS['badge'])
        else:
            self.create_text(W // 2, H // 2, text="Sem confrontos diretos anteriores registrados",
                             fill=THEME['text_muted'], font=FONTS['subtitle'])
