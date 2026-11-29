"""A lightweight engine player that favors shedding cards over lookahead."""

import random

from tichu import NUM_PLAYERS
from tichu.card import DRAGON, MAH_JONG, NORMAL_CARD_VALUES, PHOENIX, Card
from tichu.combination import Combination
from tichu.players.player import PlayerType
from tichu.players.random_player import RandomPlayer
from tichu.states.tichu_state import CardPlay, TichuState


class GreedyPlayer(RandomPlayer):
    """Prefer larger plays, then lower ranks, while reusing RandomPlayer's setup decisions."""

    def __init__(
        self,
        name: str = "Anonymous",
        rng: random.Random | None = None,
        bets: bool = True,
    ):
        """Initialize a greedy player with an identifiable strategy type.

        Parameters:
            name: Display name of the player.
            rng: Random source for setup decisions; defaults to module-level random.
            bets: Whether the inherited setup may call Grand Tichu.
        """
        super().__init__(name, rng=rng, bets=bets)
        self.player_type = PlayerType.GREEDY

    @staticmethod
    def _play_priority(cards: set[Card], game_state: TichuState) -> tuple:
        """Rank candidates by cards shed, combination rank and stable card identity.

        Parameters:
            cards: Candidate cards returned by engine move generation.
            game_state: Current table state for contextual Phoenix ranking.
        Returns:
            An ascending sort key, with the preferred play first.
        Raises:
            ValueError: The engine generated an unclassifiable combination.
        """
        combination = Combination.from_cards(list(cards))
        if combination is None:
            raise ValueError("Engine move generation returned an invalid combination.")
        value = combination.value
        if cards == {PHOENIX}:
            previous = game_state.current_combination
            value = previous.value + 0.5 if previous else 1.5
        identity = tuple(sorted((card.value, card.color.value) for card in cards))
        return -len(cards), value, identity

    def get_card_play(self, game_state: TichuState) -> CardPlay:
        """Choose the largest legal play, preferring a lower rank on ties.

        Parameters:
            game_state: Current hands, combination and outstanding wish.
        Returns:
            Selected cards with a wish or Dragon recipient, or pass if no play exists.
        Raises:
            ValueError: The player has no seat or a generated combination is invalid.
        """
        player_state = game_state.get_player_state(self.player_idx)
        possible_plays = Combination.possible_plays(
            game_state.current_combination, player_state.hand, game_state.current_wish
        )
        if not possible_plays:
            return "pass"
        chosen = min(
            possible_plays, key=lambda cards: self._play_priority(cards, game_state)
        )
        argument = None
        if DRAGON in chosen:
            if self.player_idx is None:
                raise ValueError("Player index not set.")
            argument = (self.player_idx + 1) % NUM_PLAYERS
        elif MAH_JONG in chosen:
            argument = max(
                NORMAL_CARD_VALUES,
                key=lambda rank: sum(card.value == rank for card in player_state.hand),
            )
        return chosen, argument

    def get_wish(self, game_state: TichuState) -> int:
        """Wish for the most frequent remaining rank when Mah Jong requests a decision.

        Parameters:
            game_state: State waiting for this player's wish.
        Returns:
            Preferred ordinary card rank.
        """
        hand = game_state.get_player_state(self.player_idx).hand
        return max(
            NORMAL_CARD_VALUES,
            key=lambda rank: sum(card.value == rank for card in hand),
        )

    def get_dragon_recipient(self, game_state: TichuState) -> int:
        """Give the won Dragon trick to the next opposing seat.

        Parameters:
            game_state: State waiting for this player's recipient selection.
        Returns:
            Opponent seat index.
        Raises:
            ValueError: The strategy has not been assigned a seat.
        """
        if self.player_idx is None:
            raise ValueError("Player index not set.")
        return (self.player_idx + 1) % NUM_PLAYERS
