from pathlib import Path
from dataclasses import dataclass
import time
from typing import List, Tuple

from app_comentado import (
    BaseSolver, Peca, Placa, DisplayManager,
    PLACA_LARGURA, PLACA_ALTURA, MARGEM,
    LASER_CUSTO_POR_CM, PLACA_CUSTO,
    DATA_DIR,
    _append_log, _heartbeat
)

# Diretório Skyline
SKYLINE_DIR = DATA_DIR / "skyline"
SKYLINE_DIR.mkdir(parents=True, exist_ok=True)

# ======================================================================
# SKYLINE (HEURÍSTICA)
# ======================================================================

@dataclass
class SkylineNode:
    x: int
    y: int


class SkylinePlaca:
    """
    Estado da placa para o algoritmo Skyline.
    """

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

    # -------------------------------------------------------------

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

    # -------------------------------------------------------------

    def find_position(self, piece: Peca) -> Tuple[int, int] | None:
        usable_left = MARGEM
        usable_right = self.placa.largura - MARGEM
        usable_top = self.placa.altura - MARGEM

        best_pos = None
        best_y = None

        w, h = piece.largura, piece.altura

        for i, node in enumerate(self.nodes):
            x = node.x
            if x + w > usable_right:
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

            if best_pos is None or y < best_y or (y == best_y and x < best_pos[0]):
                best_pos = (x, y)
                best_y = y

        return best_pos

    # -------------------------------------------------------------

    def place_piece(self, piece: Peca, x: int, y: int) -> None:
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
                merged[-1] = SkylineNode(node.x, merged[-1].y)
            else:
                merged.append(node)

        self.nodes = merged


# ======================================================================
# EXECUÇÃO DO SOLVER
# ======================================================================

def solve_skyline(caminho_txt: Path | str, out_dir: Path | None = None) -> None:

    if isinstance(caminho_txt, str):
        caminho_txt = Path(caminho_txt)

    if out_dir is None:
        out_dir = SKYLINE_DIR

    out_dir.mkdir(parents=True, exist_ok=True)

    # Limpa PNGs antigos
    # Remove apenas placas individuais antigas (placa_*.png)
    for f in out_dir.glob("placa_*.png"):
        try:
            f.unlink()
        except:
            pass

    content = caminho_txt.read_text(encoding="utf-8")
    pares = BaseSolver.parse_txt_content(content)
    pecas = [Peca(largura=w, altura=h, id=i + 1) for i, (w, h) in enumerate(pares)]

    pecas_ordenadas = sorted(
        pecas,
        key=lambda p: (max(p.largura, p.altura), p.altura, p.largura),
        reverse=True,
    )

    placas_sky: List[SkylinePlaca] = []
    t0 = time.time()

    for p in pecas_ordenadas:
        colocado = False

        for sky_pl in placas_sky:
            pos = sky_pl.find_position(p)
            if pos:
                x, y = pos
                sky_pl.place_piece(p, x, y)
                colocado = True
                break

        if not colocado:
            sky_pl = SkylinePlaca(len(placas_sky))
            pos = sky_pl.find_position(p)
            if pos is None:
                raise RuntimeError(
                    f"Peça {p.id} ({p.largura}x{p.altura}) não coube na placa inicial."
                )
            x, y = pos
            sky_pl.place_piece(p, x, y)
            placas_sky.append(sky_pl)

    elapsed = time.time() - t0

    placas_reais = [sky_pl.placa for sky_pl in placas_sky]

    custo_total = len(placas_reais) * PLACA_CUSTO + sum(pl.laser_corte for pl in placas_reais)

    # Salva imagens individuais + info.txt
    BaseSolver.salvar_solucao_placas(out_dir, placas_reais, custo_total, elapsed)

    # >>> NOVO: gerar solucao_completa.png <<<
    BaseSolver.montar_imagem_unica(out_dir, placas_reais)

    _append_log("skyline", f"[SKYLINE] Placas: {len(placas_reais)} | R${custo_total:.2f}")
    _heartbeat("skyline", f"placas={len(placas_reais)} custo={custo_total:.2f}")
