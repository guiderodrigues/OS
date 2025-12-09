from pathlib import Path
from dataclasses import dataclass
import time
from typing import List, Tuple

import matplotlib
import matplotlib.pyplot as plt
import matplotlib.patches as patches

from app_comentado import (
    BaseSolver, Peca, Placa,
    PLACA_LARGURA, PLACA_ALTURA, MARGEM,
    PLACA_CUSTO, DATA_DIR,
    _append_log, _heartbeat,
)

SKYLINE_DIR = DATA_DIR / "skyline"
SKYLINE_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class SkylineNode:
    x: int
    y: int


class SkylinePlaca:
    def __init__(self, idx: int):
        self.idx = idx
        self.placa = Placa()

        left = MARGEM
        right = self.placa.largura - MARGEM
        base = MARGEM

        self.nodes: List[SkylineNode] = [
            SkylineNode(left, base),
            SkylineNode(right, base),
        ]

    @property
    def pecas(self) -> List[Peca]:
        return self.placa.pecas

    @property
    def laser_corte(self) -> float:
        return self.placa.laser_corte

    def _height_at(self, x: int) -> int:
        nodes = self.nodes
        if x <= nodes[0].x:
            return nodes[0].y
        for i in range(len(nodes) - 1):
            a = nodes[i]
            b = nodes[i + 1]
            if a.x <= x <= b.x:
                return a.y
        return nodes[-1].y

    def find_position(self, piece: Peca) -> Tuple[int, int, bool] | None:
        usable_left = MARGEM
        usable_right = self.placa.largura - MARGEM
        usable_top = self.placa.altura - MARGEM

        best: Tuple[int, int, bool] | None = None
        best_top: int | None = None

        for rotated in (False, True):
            w = piece.altura if rotated else piece.largura
            h = piece.largura if rotated else piece.altura

            for i, node in enumerate(self.nodes):
                x = node.x
                if x < usable_left or x + w > usable_right:
                    continue

                width_end = x + w
                max_y = node.y

                j = i + 1
                while j < len(self.nodes) and self.nodes[j].x < width_end:
                    if self.nodes[j].y > max_y:
                        max_y = self.nodes[j].y
                    j += 1

                y = max_y

                if y + h > usable_top:
                    continue

                if not self.placa.verificar_espaco(x, y, w, h):
                    continue

                top = y + h
                if best is None or top < best_top or (top == best_top and x < best[0]):
                    best = (x, y, rotated)
                    best_top = top

        return best

    def place_piece(self, piece: Peca, x: int, y: int, rotated: bool) -> None:
        if rotated:
            piece.largura, piece.altura = piece.altura, piece.largura

        w, h = piece.largura, piece.altura
        c = self.placa.custo_posicao(x, y, w, h)
        self.placa.colocar(piece, x, y, custo_laser_incremental=c)

        left = x
        right = x + w
        new_h = y + h

        old_nodes = self.nodes
        new_nodes: List[SkylineNode] = []

        i = 0
        while i < len(old_nodes) and old_nodes[i].x < left:
            new_nodes.append(old_nodes[i])
            i += 1

        h_left = self._height_at(left)
        h_right = self._height_at(right)

        if not new_nodes or new_nodes[-1].x != left:
            new_nodes.append(SkylineNode(left, new_h))
        else:
            new_nodes[-1] = SkylineNode(left, new_h)

        while i < len(old_nodes) and old_nodes[i].x <= right:
            i += 1

        new_nodes.append(SkylineNode(right, h_right))

        while i < len(old_nodes):
            new_nodes.append(old_nodes[i])
            i += 1

        merged: List[SkylineNode] = []
        for node in new_nodes:
            if merged and merged[-1].y == node.y:
                continue
            merged.append(node)

        self.nodes = merged


def sky_draw_stage(placas_sky: List[SkylinePlaca], step: int, out_dir: Path) -> None:
    if not placas_sky:
        return

    placas = [sp.placa for sp in placas_sky]
    cols = len(placas)

    fig, axes = plt.subplots(1, cols, figsize=(8 * cols, 6))
    if cols == 1:
        axes = [axes]

    cmap = matplotlib.colormaps["Set3"].colors

    for i, (pl, ax) in enumerate(zip(placas, axes)):
        ax.set_xlim(0, PLACA_LARGURA)
        ax.set_ylim(0, PLACA_ALTURA)
        ax.set_aspect("equal")
        ax.grid(True, alpha=0.25)

        ax.set_title(f"Placa {i+1} — passo {step}", fontsize=12, fontweight="bold")
        ax.set_xlabel("Largura (cm)")
        ax.set_ylabel("Altura (cm)")

        ax.add_patch(
            patches.Rectangle(
                (0, 0),
                PLACA_LARGURA,
                PLACA_ALTURA,
                linewidth=2.5,
                edgecolor="black",
                facecolor="lightgray",
                alpha=0.25,
            )
        )
        ax.add_patch(
            patches.Rectangle(
                (MARGEM, MARGEM),
                PLACA_LARGURA - 2 * MARGEM,
                PLACA_ALTURA - 2 * MARGEM,
                linewidth=1.5,
                edgecolor="#6b7280",
                facecolor="none",
                linestyle="--",
            )
        )

        for p in pl.pecas:
            color = cmap[(p.id) % len(cmap)]
            ax.add_patch(
                patches.Rectangle(
                    (p.col, p.lin),
                    p.larg,
                    p.alt,
                    linewidth=2,
                    edgecolor="black",
                    facecolor=color,
                    alpha=0.8,
                )
            )
            ax.text(
                p.col + p.larg / 2,
                p.lin + p.alt / 2,
                f"P{p.id}\n{p.larg}×{p.alt}",
                ha="center",
                va="center",
                fontsize=10,
                fontweight="bold",
                color="#111827",
            )

    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(str(out_dir / f"step_{step:03d}.png"), dpi=150, bbox_inches="tight")
    plt.tight_layout()
    plt.close(fig)


def solve_skyline(caminho_txt: Path | str, out_dir: Path | None = None) -> None:
    if isinstance(caminho_txt, str):
        caminho_txt = Path(caminho_txt)

    if out_dir is None:
        out_dir = SKYLINE_DIR

    out_dir.mkdir(parents=True, exist_ok=True)

    for f in out_dir.glob("*.png"):
        try:
            f.unlink()
        except:
            pass

    content = caminho_txt.read_text(encoding="utf-8")
    pares = BaseSolver.parse_txt_content(content)
    pecas = [Peca(largura=w, altura=h, id=i + 1) for i, (w, h) in enumerate(pares)]

    pecas_ordenadas = sorted(
        pecas,
        key=lambda p: (p.largura * p.altura, min(p.largura, p.altura)),
        reverse=True,
    )

    placas_sky: List[SkylinePlaca] = []
    t0 = time.time()
    step = 0

    for p in pecas_ordenadas:
        colocado = False

        for sky_pl in placas_sky:
            pos = sky_pl.find_position(p)
            if pos:
                x, y, rot = pos
                sky_pl.place_piece(p, x, y, rot)
                colocado = True
                break

        if not colocado:
            sky_pl = SkylinePlaca(len(placas_sky))
            pos = sky_pl.find_position(p)
            if pos is None:
                raise RuntimeError(
                    f"Peça {p.id} ({p.largura}x{p.altura}) não coube na placa inicial."
                )
            x, y, rot = pos
            sky_pl.place_piece(p, x, y, rot)
            placas_sky.append(sky_pl)

        sky_draw_stage(placas_sky, step, out_dir)
        step += 1

    elapsed = time.time() - t0

    placas_reais = [sky_pl.placa for sky_pl in placas_sky]
    custo_total = len(placas_reais) * PLACA_CUSTO + sum(pl.laser_corte for pl in placas_reais)

    BaseSolver.salvar_solucao_placas(out_dir, placas_reais, custo_total, elapsed)
    BaseSolver.montar_imagem_unica(out_dir, placas_reais)

    _append_log("skyline", f"[SKYLINE] Placas: {len(placas_reais)} | R${custo_total:.2f}")
    _heartbeat("skyline", f"placas={len(placas_reais)} custo={custo_total:.2f}")
