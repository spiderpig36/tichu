import random
from types import ModuleType
from typing import Literal, cast

from tichu import HAND_SIZE, NUM_PLAYERS
from tichu.card import DRAGON, MAH_JONG, NORMAL_CARD_VALUES
from tichu.combination import Combination
from tichu.players.player import Player
from tichu.states.tichu_state import CardPlay, TichuState


class RandomPlayer(Player):
    """Choose every decision uniformly from the legal options.

    Parameters:
        name: Display name of the player.
        rng: Random source used for every draw. Defaults to the module-level
            generator so ``random.seed`` keeps controlling existing games.

    Pass a dedicated ``random.Random`` instance to make one player (or a whole
    simulated match) reproducible without touching global state.
    """

    def __init__(
        self,
        name: str = "Anonymous",
        rng: random.Random | None = None,
        bets: bool = True,
    ):
        super().__init__(name)
        self.rng: random.Random | ModuleType = rng if rng is not None else random
        self.bets = bets

    def get_card_play(self, game_state: TichuState) -> CardPlay:
        player_state = game_state.get_player_state(self.player_idx)
        possible_plays = Combination.possible_plays(
            game_state.current_combination,
            player_state.hand,
            game_state.current_wish,
        )
        if not possible_plays:
            return "pass"
        chosen_play = self.rng.choice(possible_plays)
        argument = None
        if DRAGON in chosen_play:
            argument = self.rng.choice(self.get_opponents())
        if MAH_JONG in chosen_play:
            argument = self.rng.choice(NORMAL_CARD_VALUES)
        return (chosen_play, argument)

    def get_grand_tichu_play(
        self, game_state: TichuState
    ) -> Literal["pass", "grand_tichu"]:
        if not self.bets:
            return "pass"
        return cast(
            "Literal['pass', 'grand_tichu']",
            self.rng.choice(["pass", "grand_tichu"]),
        )

    def get_push_play(self, game_state: TichuState) -> list[int]:
        return self.rng.sample(range(HAND_SIZE), NUM_PLAYERS - 1)

    def get_wish(self, game_state: TichuState) -> int:
        return self.rng.choice(NORMAL_CARD_VALUES)

    def get_dragon_recipient(self, game_state: TichuState) -> int:
        return self.rng.choice(self.get_opponents())
