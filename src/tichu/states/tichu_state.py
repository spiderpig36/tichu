from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from tichu.card import Card
from tichu.combination import Combination
from tichu.states.player_state import PlayerState

type CardPlay = tuple[set[Card], int | None] | Literal["pass", "tichu"]


class PlayState(StrEnum):
    """Identify the decision the engine currently accepts."""

    READY = "ready"
    GRAND_TICHU = "grand_tichu"
    PUSH = "push"
    CARD_PLAY = "card_play"
    WISH = "wish"
    DRAGON = "dragon"
    ROUND_END = "round_end"
    ENDED = "ended"


@dataclass
class TichuState:
    """Store cards, scores and pending decisions independently of any user interface."""

    play_state: PlayState = PlayState.READY
    decision_player_idx: int | None = None
    grand_decisions: set[int] = field(default_factory=set)
    exchanges: dict[int, list[Card]] = field(default_factory=dict)
    undealt_cards: list[Card] = field(default_factory=list)
    round_scored: bool = False
    scores: list[int] = field(default_factory=lambda: [0, 0])
    current_round: int = 0
    current_player_idx: int = 0
    winning_player_idx: int = 0
    current_combination: Combination | None = None
    current_wish: int | None = None
    dragon_stack_recipient_id: int | None = None
    card_stack: list[Card] = field(default_factory=list)
    player_rankings: list[int] = field(default_factory=list)
    play_log: list[tuple[int, CardPlay]] = field(default_factory=list)
    player_states: list[PlayerState] = field(default_factory=list)

    def get_player_state(self, player_idx: int | None) -> PlayerState:
        """Retrieve a player's state by index."""
        if player_idx is None:
            raise ValueError("Player index cannot be None.")
        return self.player_states[player_idx]

    def __str__(self):
        card_stack = ", ".join(str(card) for card in self.card_stack)
        return f"""Current Game State:
- Scores: {self.scores}
- Current combination: {self.current_combination}
- Winning Player Index: {self.winning_player_idx}
- Current wish: {self.current_wish}
- Card stack: {card_stack}
- Player rankings: {self.player_rankings}"""
