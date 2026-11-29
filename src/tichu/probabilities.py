import math
from functools import reduce
from itertools import combinations
from typing import Literal

from tichu.card import Card


def get_probability_for_combination(
    remaining_cards: set[Card], hand_size: int, play: set[Card]
) -> float | Literal[0]:
    """Return the probability that a random hand of ``hand_size`` contains ``play``.

    Parameters:
        remaining_cards: Cards that may still be in the unknown hand.
        hand_size: Number of cards drawn for that hand.
        play: Cards that must all be present.
    Returns:
        The hypergeometric probability, or 0 when the play cannot fit in the hand.
    Raises:
        None. Impossible combinations are reported as zero probability.
    """
    if (
        hand_size < 0
        or hand_size > len(remaining_cards)
        or len(play) > hand_size
        or not play.issubset(remaining_cards)
    ):
        return 0
    return math.comb(len(remaining_cards) - len(play), hand_size - len(play)) / math.comb(
        len(remaining_cards), hand_size
    )


def get_combined_probability_for_combinations(
    remaining_cards: set[Card], hand_size: int, plays: list[set[Card]]
) -> float:
    """Return the probability that a random hand contains at least one of ``plays``.

    Parameters:
        remaining_cards: Cards that may still be in the unknown hand.
        hand_size: Number of cards drawn for that hand.
        plays: Alternative card sets, any one of which satisfies the event.
    Returns:
        The inclusion-exclusion probability, or 0 for an unsatisfiable hand size.
    Raises:
        None. Impossible combinations are reported as zero probability.
    """
    if hand_size < 0 or hand_size > len(remaining_cards):
        return 0.0
    total_probability = 0.0
    for i in range(1, min(len(plays) + 1, hand_size + 1)):
        for play_combination in combinations(plays, i):
            combined_play = reduce(lambda x, y: x.union(y), play_combination)
            probability = get_probability_for_combination(
                remaining_cards, hand_size, combined_play
            )
            total_probability += probability if i % 2 == 1 else -probability
    return total_probability


def get_probability_for_combination_excluding_others(
    remaining_cards: set[Card],
    hand_size: int,
    play: set[Card],
    impossible_plays: list[set[Card]],
) -> float:
    """Return P(play | none of ``impossible_plays``) for a random hand.

    Parameters:
        remaining_cards: Cards that may still be in the unknown hand.
        hand_size: Number of cards drawn for that hand.
        play: Cards that must all be present.
        impossible_plays: Card sets whose presence rules the hand out.
    Returns:
        The conditional probability, or 0 when the conditioning event is impossible.
    Raises:
        None. Impossible combinations are reported as zero probability.
    """
    if hand_size < 0 or hand_size > len(remaining_cards):
        return 0.0
    probability_impossible_plays = 1.0 - get_combined_probability_for_combinations(
        remaining_cards, hand_size, impossible_plays
    )
    if probability_impossible_plays <= 0:
        return 0.0
    combinations_play = get_probability_for_combination(
        remaining_cards, hand_size, play
    )
    and_impossible_plays = [
        impossible_play.union(play) for impossible_play in impossible_plays
    ]
    combinations_play -= get_combined_probability_for_combinations(
        remaining_cards, hand_size, and_impossible_plays
    )

    return combinations_play / probability_impossible_plays
