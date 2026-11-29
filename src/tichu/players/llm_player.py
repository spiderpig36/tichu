import os
import random
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel

from tichu import HAND_SIZE, NUM_PLAYERS
from tichu.players.player import Player
from tichu.states.tichu_state import CardPlay, TichuState


class InvalidLLMResponse(Exception):
    """Raised when the LLM returns an invalid response."""


def rules_path() -> Path:
    """Locate the rules document used to build the LLM prompt.

    Returns:
        The first existing ``rules.md``: the repository root of a source
        checkout, the installed package directory, or the working directory.
    Raises:
        FileNotFoundError: No candidate contains ``rules.md``.
    """
    candidates = [
        Path(__file__).resolve().parents[3] / "rules.md",
        Path(__file__).resolve().parent / "rules.md",
        Path.cwd() / "rules.md",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    searched = ", ".join(str(candidate) for candidate in candidates)
    raise FileNotFoundError(f"Could not find rules.md (searched: {searched}).")


class LLMPlay(BaseModel):
    play: Literal["pass", "tichu"] | list[int]
    argument: int | None


class LLMPlayer(Player):
    def __init__(self, name: str = "Anonymous"):
        super().__init__(name)
        load_dotenv()
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise ValueError("OPENAI_API_KEY not found in environment variables.")
        self.client = OpenAI(api_key=api_key)

    def get_card_play(self, game_state: TichuState) -> CardPlay:
        player_state = game_state.get_player_state(self.player_idx)
        with rules_path().open(encoding="utf-8") as rules_file:
            rules = rules_file.read()

        prompt = f"""
Game Rules:
{rules}

{game_state}
{player_state}

Instructions: Decide what to play based on the rules and state. Respond with exactly one of:
- 'pass' to pass your turn
- 'tichu' to call Tichu (only if you have a full hand and haven't called Grand Tichu)
- Tuple of 
    - List of card indices (0-based) to play those cards from your hand
    - Integer argument (for Dragon card recipient or Mah Jong wish) if applicable, else None.

Ensure the play is valid according to the rules.
"""

        response = self.client.responses.parse(
            text_format=LLMPlay,
            model="gpt-4o-2024-08-06",
            input=[{"role": "user", "content": prompt}],
        )

        if not response or not response.output_parsed:
            raise InvalidLLMResponse("No response from LLM")
        play = response.output_parsed.play
        sorted_hand = player_state.get_sorted_hand()
        if play == "pass":
            return "pass"
        if play == "tichu":
            return "tichu"
        if play and all(0 <= idx < len(sorted_hand) for idx in play):
            argument = response.output_parsed.argument
            return {sorted_hand[idx] for idx in play}, argument
        raise InvalidLLMResponse(f"Invalid card indices: {play}")

    def get_grand_tichu_play(self, game_state: TichuState):
        # TODO: Implement LLM grand tichu play
        return "pass"

    def get_push_play(self, game_state: TichuState) -> list[int]:
        # TODO: Implement LLM push play
        return random.sample(range(HAND_SIZE), NUM_PLAYERS - 1)
