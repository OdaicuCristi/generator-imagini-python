"""Istoricul modificărilor, pentru Anulează (Ctrl+Z) și Refă (Ctrl+Y).

Nu salvăm fiecare apăsare de tastă. Interfața cere un „punct de salvare” la ~0,4 s după ultima
modificare (vezi `App._queue_checkpoint`), iar `History.push` păstrează starea doar dacă diferă
de cea curentă. Așa, scrierea cifrelor „8”, „80”, „800” într-un câmp devine un singur pas.

Starea salvată conține ce poate modifica utilizatorul pe loc: elementele, ajustările, chenarul
și datele din tabel. Template-ul nu intră (imaginile sunt mari); la schimbarea lui istoricul se golește.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Optional

from .model import Adjust, Project


@dataclass
class EditState:
    layers: list
    adjust: Adjust
    border_width: float
    border_color: str
    headers: list
    rows: list


def capture(project: Project) -> EditState:
    """O copie a stării proiectului (copiile nu se schimbă când se modifică proiectul)."""
    return EditState(
        layers=[replace(layer) for layer in project.layers],  # replace() păstrează și id-ul elementului
        adjust=replace(project.adjust),
        border_width=project.border_width,
        border_color=project.border_color,
        headers=list(project.headers),
        rows=[dict(r) for r in project.rows],
    )


def restore(project: Project, state: EditState) -> None:
    """Pune starea înapoi în proiect, tot prin copii, ca istoricul să rămână neatins."""
    project.layers = [replace(layer) for layer in state.layers]
    project.adjust = replace(state.adjust)
    project.border_width = state.border_width
    project.border_color = state.border_color
    project.headers = list(state.headers)
    project.rows = [dict(r) for r in state.rows]


class History:
    """O listă de stări și poziția curentă în ea.

    stări:   [s0, s1, s2, s3]
                       ^ index      -> Anulează merge la s1, Refă la s3.
    O modificare nouă după Anulează șterge stările de după poziția curentă.
    """

    def __init__(self, limit: int = 100):
        self.limit = limit
        self.states: list = []
        self.index = -1

    def reset(self, state: EditState) -> None:
        self.states = [state]
        self.index = 0

    def push(self, state: EditState) -> bool:
        """Adaugă starea dacă e diferită de cea curentă. Întoarce True dacă a adăugat-o."""
        if self.states and state == self.states[self.index]:
            return False
        del self.states[self.index + 1:]
        self.states.append(state)
        if len(self.states) > self.limit:
            del self.states[0]
        self.index = len(self.states) - 1
        return True

    @property
    def can_undo(self) -> bool:
        return self.index > 0

    @property
    def can_redo(self) -> bool:
        return self.index < len(self.states) - 1

    def undo(self) -> Optional[EditState]:
        if not self.can_undo:
            return None
        self.index -= 1
        return self.states[self.index]

    def redo(self) -> Optional[EditState]:
        if not self.can_redo:
            return None
        self.index += 1
        return self.states[self.index]
