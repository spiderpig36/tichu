"""Interactive strategy that reads every decision from standard input."""

import logging

from tichu import HAND_SIZE, NUM_PLAYERS
from tichu.card import NORMAL_CARD_VALUES
from tichu.players.player import Player
from tichu.states.tichu_state import TichuState

logger = logging.getLogger(__name__)


class HumanPlayer(Player):
    """Prompt for each decision and never act on malformed input."""

    def _prompt_until_valid(self, prompt: str, parse):
        """Repeat a prompt until the supplied parser accepts the answer.

        Parameters:
            prompt: Text shown to the player.
            parse: Callable converting the raw answer, raising ValueError when invalid.
        Returns:
            Whatever the parser returns for the first accepted answer.
        Raises:
            None.
        """
        while True:
            try:
                return parse(self._get_input(prompt))
            except ValueError as error:
                logger.error("%s Try again.", error)

    @staticmethod
    def _parse_card_indices(raw: str, upper_bound: int) -> list[int]:
        """Parse distinct, in-range hand indices from a comma separated answer.

        Parameters:
            raw: Player input such as ``"0, 3, 4"``.
            upper_bound: Number of cards currently in the sorted hand.
        Returns:
            The selected indices in the order the player entered them.
        Raises:
            ValueError: The input is unparsable, empty, repeated or out of range.
        """
        parts = [part.strip() for part in raw.split(",") if part.strip()]
        if not parts:
            raise ValueError("Enter at least one card index.")
        try:
            indices = [int(part) for part in parts]
        except ValueError as error:
            raise ValueError("Card indices must be whole numbers.") from error
        if any(not 0 <= index < upper_bound for index in indices):
            raise ValueError(f"Card indices must be between 0 and {upper_bound - 1}.")
        if len(set(indices)) != len(indices):
            raise ValueError("Each card index may be used only once.")
        return indices

    def get_dragon_stack_recipient(self) -> int:
        """Ask which opponent receives a trick won by the Dragon."""

        def parse(raw: str) -> int:
            try:
                recipient = int(raw)
            except ValueError as error:
                raise ValueError("Enter a numeric player index.") from error
            opponents = self.get_opponents()
            if recipient not in opponents:
                seats = ", ".join(str(seat) for seat in opponents)
                raise ValueError(f"The Dragon trick goes to an opponent ({seats}).")
            return recipient

        return self._prompt_until_valid(
            "Enter the index of the opponent who will receive the dragon "
            "stack: ",
            parse,
        )

    def get_mahjong_wish(self) -> int | None:
        """Ask for an ordinary rank, treating an empty answer as no wish."""

        def parse(raw: str) -> int | None:
            if not raw.strip():
                return None
            try:
                value = int(raw)
            except ValueError as error:
                raise ValueError("Enter a number between 2 and 14.") from error
            if value not in NORMAL_CARD_VALUES:
                raise ValueError("The wish must be a value between 2 and 14.")
            return value

        return self._prompt_until_valid(
            "Enter a wish (2-14), or press Enter for no wish: ", parse
        )

    def get_card_play(self, game_state: TichuState):
        player_state = game_state.get_player_state(self.player_idx)
        sorted_hand = player_state.get_sorted_hand()

        def parse(raw: str):
            command = raw.strip().lower()
            if command in ("pass", "tichu"):
                return command
            indices = self._parse_card_indices(raw, len(sorted_hand))
            cards = {sorted_hand[index] for index in indices}
            return (cards, None)

        return self._prompt_until_valid(
            "Enter the index of the card to play separated by a comma, "
            "'pass' or 'tichu': ",
            parse,
        )

    def get_grand_tichu_play(self, game_state: TichuState):
        def parse(raw: str):
            command = raw.strip().lower()
            if command not in ("pass", "grand_tichu"):
                raise ValueError("Enter 'pass' or 'grand_tichu'.")
            return command

        return self._prompt_until_valid(
            "Enter 'grand_tichu' to call a grand tichu or 'pass': ", parse
        )

    def get_push_play(self, game_state: TichuState) -> list[int]:
        def parse(raw: str) -> list[int]:
            indices = self._parse_card_indices(raw, HAND_SIZE)
            if len(indices) != NUM_PLAYERS - 1:
                raise ValueError("Enter exactly three card indices.")
            return indices

        return self._prompt_until_valid(
            "Enter cards to push, first player to the left, next partner "
            "player and last player to the right, separated by commas: ",
            parse,
        )

    def get_wish(self, game_state: TichuState) -> int | None:
        """Prompt for the pending wish.

        Parameters:
            game_state: State waiting for a wish.
        Returns:
            Selected rank or None.
        """
        return self.get_mahjong_wish()

    def get_dragon_recipient(self, game_state: TichuState) -> int:
        """Prompt after the Dragon wins a trick.

        Parameters:
            game_state: State waiting for a recipient.
        Returns:
            Opposing seat index.
        """
        return self.get_dragon_stack_recipient()
