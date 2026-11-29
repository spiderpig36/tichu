from collections import Counter, defaultdict
from enum import Enum
from functools import lru_cache
from itertools import combinations
from math import floor

from tichu.card import DOG, DRAGON, MAH_JONG, PHOENIX, Card, Color


class CombinationType(Enum):
    SINGLE = 0
    PAIR = 1
    TRIPLE = 2
    STAIR = 3
    FULL_HOUSE = 4
    STRAIGHT = 5
    BOMB = 6
    STRAIGHT_BOMB = 7

    def get_bomb_strength(self, length: int) -> int:
        match self:
            case CombinationType.BOMB:
                return 1
            case CombinationType.STRAIGHT_BOMB:
                return 2 + length
            case _:
                return 0


PAIR_SIZE = 2
TRIPLE_SIZE = 3
BOMB_SIZE = 4
STRAIGHT_MIN_SIZE = 5
STAIR_SIZE = 2
FULL_HOUSE_LENGTH_KEY = 3
FULL_HOUSE_LENGTH_1 = 3
FULL_HOUSE_LENGTH_2 = 2


class Combination:
    def __init__(
        self, combination_type: CombinationType, value: float, length: int = 1
    ):
        self.combination_type = combination_type
        self.value = value
        self.length = length

    def __str__(self):
        match self.combination_type:
            case (
                CombinationType.SINGLE
                | CombinationType.PAIR
                | CombinationType.TRIPLE
                | CombinationType.BOMB
                | CombinationType.FULL_HOUSE
            ):
                return f"{self.combination_type.name} (Value: {self.value})"
            case _:
                return f"{self.combination_type.name} (Value: {self.value}, Length: {self.length})"

    def __eq__(self, other):
        if not isinstance(other, Combination):
            return NotImplemented
        return (
            self.combination_type == other.combination_type
            and self.value == other.value
            and self.length == other.length
        )

    def __hash__(self):
        return hash((self.combination_type, self.value, self.length))

    @classmethod
    def from_cards(
        cls, cards: list[Card], previous: "Combination | None" = None
    ) -> "Combination | None":
        """Resolve cards to their strongest valid interpretation without changing their order.

        Parameters:
            cards: Distinct selected cards.
            previous: Previous table combination for a Phoenix single's half-step.
        Returns:
            Strongest interpretation, or None for invalid cards or an invalid Phoenix response.
        """
        if not cards or len(set(cards)) != len(cards):
            return None
        if len(cards) == 1:
            value: float = cards[0].value
            if cards[0] == PHOENIX:
                if previous and (
                    previous.combination_type != CombinationType.SINGLE
                    or previous.value >= 100
                ):
                    return None
                value = previous.value + 0.5 if previous else 1.5
            return cls(CombinationType.SINGLE, value)
        if DOG in cards or DRAGON in cards:
            return None
        phoenix = PHOENIX in cards
        natural = [card.value for card in cards if card != PHOENIX]
        results = set()
        for replacement in range(2, 15) if phoenix else [None]:
            ranks = sorted(natural + ([replacement] if replacement else []))
            counts = Counter(ranks)
            distinct = sorted(counts)
            n = len(ranks)
            candidate = None
            if min(ranks) >= 2 and len(counts) == 1 and n in (2, 3, 4):
                kind = {
                    2: CombinationType.PAIR,
                    3: CombinationType.TRIPLE,
                    4: CombinationType.BOMB,
                }[n]
                if n != 4 or not phoenix:
                    candidate = cls(kind, ranks[0])
            elif n == 5 and sorted(counts.values()) == [2, 3] and min(ranks) >= 2:
                candidate = cls(
                    CombinationType.FULL_HOUSE,
                    next(rank for rank, count in counts.items() if count == 3),
                )
            elif (
                n >= 4
                and n % 2 == 0
                and min(ranks) >= 2
                and all(count == 2 for count in counts.values())
                and distinct[-1] - distinct[0] == len(distinct) - 1
            ):
                candidate = cls(CombinationType.STAIR, ranks[-1], n // 2)
            elif n >= 5 and len(counts) == n and ranks[-1] - ranks[0] == n - 1:
                same_suit = not phoenix and len({card.color for card in cards}) == 1
                candidate = cls(
                    CombinationType.STRAIGHT_BOMB
                    if same_suit
                    else CombinationType.STRAIGHT,
                    ranks[-1],
                    n,
                )
            if candidate:
                results.add(candidate)
        return max(
            results,
            key=lambda item: (item.combination_type.value, item.length, item.value),
            default=None,
        )

    def can_be_played_on(self, other: "Combination") -> bool:
        return (
            other.combination_type == self.combination_type
            and other.length == self.length
            and self.value > other.value
        ) or self.combination_type.get_bomb_strength(
            self.length
        ) > other.combination_type.get_bomb_strength(other.length)

    @staticmethod
    def get_card_count(cards: set[Card]) -> dict[int, int]:
        card_count: dict[int, int] = {}
        for card in cards:
            if card.color != Color.SPECIAL or card == MAH_JONG:
                card_count[card.value] = card_count.get(card.value, 0) + 1
        return card_count

    @staticmethod
    def can_fulfill_wish(
        combination: "Combination | None", wish_value: int, cards: set[Card]
    ) -> bool:
        """Check whether an otherwise legal play contains the actual wished rank.

        Parameters:
            combination: Previous table combination.
            wish_value: Outstanding ordinary rank.
            cards: Available hand.
        Returns:
            Whether the player can fulfill the wish with a legal play.
        """
        if not any(card.value == wish_value for card in cards):
            return False
        return any(
            any(card.value == wish_value for card in play)
            for play in Combination.possible_plays(combination, cards)
        )

    @staticmethod
    @lru_cache(maxsize=256)
    def _hand_plays(hand: tuple[Card, ...]) -> tuple[frozenset[Card], ...]:
        """Cache valid subsets of an ordinary hand or candidates for a simulated expanded hand.

        Parameters:
            hand: Canonically sorted card identities.
        Returns:
            Immutable candidate card sets.
        """
        if len(hand) > 14:
            return tuple(
                frozenset(play)
                for play in Combination._candidate_plays(None, set(hand))
            )
        return tuple(
            frozenset(selected)
            for size in range(1, len(hand) + 1)
            for selected in combinations(hand, size)
            if Combination.from_cards(list(selected)) is not None
        )

    @staticmethod
    def possible_plays(
        combination: "Combination | None",
        cards: set[Card],
        wish_value: int | None = None,
    ) -> list[set[Card]]:
        """Enumerate strongest legal interpretations and enforce a compulsory wish when possible.

        Parameters:
            combination: Previous table combination.
            cards: Available hand.
            wish_value: Optional compulsory rank for an ordinary turn.
        Returns:
            Card sets that can legally beat the table or lead it.
        """
        hand = tuple(sorted(cards, key=lambda card: (card.value, card.color.value)))
        result = []
        for selected in Combination._hand_plays(hand):
            resolved = Combination.from_cards(list(selected), combination)
            if (
                resolved is not None
                and not (DOG in selected and combination is not None)
                and (combination is None or resolved.can_be_played_on(combination))
            ):
                result.append(set(selected))
        matching = (
            [play for play in result if any(card.value == wish_value for card in play)]
            if wish_value is not None
            else []
        )
        return matching or result

    @staticmethod
    def _candidate_plays(
        combination: "Combination | None",
        cards: set[Card],
        wish_value: int | None = None,
    ) -> list[set[Card]]:
        """Enumerate plays above the table, including independently ranked bombs.

        Parameters:
            combination: Current table combination, or None for a fresh lead.
            cards: Cards available in the player's hand.
            wish_value: Optional rank that must be included when playable.
        Returns:
            Candidate card sets satisfying the table and wish constraints.
        """
        min_value = floor(combination.value) + 1 if combination else 0
        card_buckets: dict[int, set[Card]] = defaultdict(set)
        for card in cards:
            if card.color != Color.SPECIAL or card == MAH_JONG:
                card_buckets[card.value].add(card)
        straight_values = sorted(card_buckets.keys())
        has_phoenix = PHOENIX in cards
        has_dragon = DRAGON in cards
        has_dog = DOG in cards
        possible_combinations: list[set[Card]] = []

        if (
            combination is None
            or combination.combination_type == CombinationType.SINGLE
        ):
            for value, bucket in card_buckets.items():
                if value >= min_value:
                    possible_combinations.extend([{card} for card in bucket])
            if has_phoenix and min_value < DRAGON.value:
                possible_combinations.append({PHOENIX})
            if has_dragon:
                possible_combinations.append({DRAGON})
            if has_dog and min_value == 0:
                possible_combinations.append({DOG})

        if combination is None or combination.combination_type == CombinationType.PAIR:
            for value, bucket in card_buckets.items():
                if value >= min_value:
                    if len(bucket) >= 2:
                        possible_combinations.extend(
                            [set(combo) for combo in combinations(bucket, 2)]
                        )
                    elif len(bucket) == 1 and has_phoenix:
                        possible_combinations.extend(
                            [
                                set(combo) | {PHOENIX}
                                for combo in combinations(bucket, 1)
                            ]
                        )
        if (
            combination is None
            or combination.combination_type == CombinationType.TRIPLE
        ):
            for value, bucket in card_buckets.items():
                if value >= min_value:
                    if len(bucket) >= 3:
                        possible_combinations.extend(
                            [set(combo) for combo in combinations(bucket, 3)]
                        )
                    elif len(bucket) == 2 and has_phoenix:
                        possible_combinations.extend(
                            [
                                set(combo) | {PHOENIX}
                                for combo in combinations(bucket, 2)
                            ]
                        )
        for value, bucket in card_buckets.items():
            bomb = Combination(CombinationType.BOMB, value)
            if len(bucket) == BOMB_SIZE and (
                combination is None or bomb.can_be_played_on(combination)
            ):
                possible_combinations.append(set(bucket))
        if (
            combination is None
            or combination.combination_type == CombinationType.STRAIGHT
        ):
            for length in range(
                combination.length if combination else STRAIGHT_MIN_SIZE,
                combination.length + 1 if combination else len(cards) + 1,
            ):
                for i in range(14, max(min_value, length) - 1, -1):
                    window_start = i - (length - 1)
                    window_end = i
                    window = [
                        val
                        for val in straight_values
                        if window_start <= val <= window_end
                    ]
                    if len(window) == length or (
                        len(window) == length - 1 and has_phoenix
                    ):
                        straight_plays: list[set[Card]] = []
                        for val in range(window_start, window_end + 1):
                            new_plays = []
                            for card in card_buckets[val]:
                                new_plays.extend(
                                    [
                                        play | {card}
                                        for play in (
                                            straight_plays
                                            if len(straight_plays) > 0
                                            else [set()]
                                        )
                                    ]
                                )
                                break
                            if len(card_buckets[val]) == 0:
                                new_plays.extend(
                                    [
                                        play | {PHOENIX}
                                        for play in (
                                            straight_plays
                                            if len(straight_plays) > 0
                                            else [set()]
                                        )
                                    ]
                                )
                            if has_phoenix and len(window) == length:
                                new_plays.extend(
                                    [
                                        play | {PHOENIX}
                                        for play in (
                                            straight_plays
                                            if len(straight_plays) > 0
                                            else [set()]
                                        )
                                        if PHOENIX not in play
                                    ]
                                )
                            straight_plays = new_plays
                        possible_combinations.extend(straight_plays)
        for color in Color:
            if color == Color.SPECIAL:
                continue
            suited_cards = {card.value: card for card in cards if card.color == color}
            for length in range(STRAIGHT_MIN_SIZE, len(suited_cards) + 1):
                for high_value in range(length + 1, 15):
                    bomb = Combination(
                        CombinationType.STRAIGHT_BOMB, high_value, length
                    )
                    if combination is not None and not bomb.can_be_played_on(
                        combination
                    ):
                        continue
                    ranks = range(high_value - length + 1, high_value + 1)
                    if all(rank in suited_cards for rank in ranks):
                        play = {suited_cards[rank] for rank in ranks}
                        if play not in possible_combinations:
                            possible_combinations.append(play)
        if (
            combination is None
            or combination.combination_type == CombinationType.FULL_HOUSE
        ):
            triple_combos = {
                val: [set(combo) for combo in combinations(bucket, 3)]
                for val, bucket in card_buckets.items()
                if len(bucket) >= 3 and val >= min_value
            }
            pair_combos = {
                val: [set(combo) for combo in combinations(bucket, 2)]
                for val, bucket in card_buckets.items()
                if len(bucket) >= 2
            }
            single_combos = {
                val: [{card} for card in bucket]
                for val, bucket in card_buckets.items()
                if len(bucket) >= 1
            }

            for triple_val, triple_combo in triple_combos.items():
                for pair_val, pair_combo in pair_combos.items():
                    if triple_val != pair_val:
                        possible_combinations.extend(
                            [
                                triple | pair
                                for triple in triple_combo
                                for pair in pair_combo
                            ]
                        )
                if has_phoenix:
                    for single_val, single_combo in single_combos.items():
                        if triple_val != single_val:
                            possible_combinations.extend(
                                [
                                    triple | single | {PHOENIX}
                                    for triple in triple_combo
                                    for single in single_combo
                                ]
                            )
            if has_phoenix:
                for pair_val, pair_combo in pair_combos.items():
                    for pair_val_2, pair_combo_2 in pair_combos.items():
                        if pair_val > pair_val_2 and (
                            pair_val >= min_value or pair_val_2 >= min_value
                        ):
                            possible_combinations.extend(
                                [
                                    pair | pair_2 | {PHOENIX}
                                    for pair in pair_combo
                                    for pair_2 in pair_combo_2
                                ]
                            )
        if combination is None or combination.combination_type == CombinationType.STAIR:
            stair_plays: list[set[Card]] = []
            for i in range(min_value, 15):
                if len(card_buckets[i]) >= 2 or (
                    has_phoenix and len(card_buckets[i]) >= 1
                ):
                    new_plays = [
                        play | set(pair)
                        for play in stair_plays + [set()]
                        for pair in combinations(card_buckets[i], 2)
                    ]
                    phoenix_plays = []
                    if has_phoenix:
                        phoenix_plays = [
                            play | {card} | {PHOENIX}
                            for play in stair_plays + [set()]
                            if PHOENIX not in play
                            for card in card_buckets[i]
                        ]
                    stair_plays = new_plays + phoenix_plays
                    possible_combinations.extend(
                        [
                            play
                            for play in stair_plays
                            if (combination is None and len(play) >= 4)
                            or (
                                combination is not None
                                and len(play) == combination.length * 2
                            )
                        ]
                    )
                else:
                    stair_plays = []

        if wish_value is not None and Combination.can_fulfill_wish(
            combination, wish_value, cards
        ):
            possible_combinations = [
                combo
                for combo in possible_combinations
                if wish_value in [card.value for card in combo]
            ]
        return possible_combinations
