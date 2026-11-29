"""Validate explicit player decisions and advance the game without requesting input."""

import copy
import random

from tichu import (
    GRAND_TICHU_HAND_SIZE,
    GRAND_TICHU_SCORE,
    HAND_SIZE,
    MATCH_SCORE,
    NUM_PLAYERS,
    TICHU_SCORE,
)
from tichu.card import (
    DOG,
    DRAGON,
    MAH_JONG,
    NORMAL_CARD_VALUES,
    Card,
    build_full_deck,
)
from tichu.combination import Combination, CombinationType
from tichu.players.player import Player
from tichu.states.player_state import Hand, PlayerState
from tichu.states.tichu_state import PlayState, TichuState


class TichuError(Exception):
    """Base class for Tichu-related exceptions."""


class InvalidPlayError(TichuError):
    """Raised when a decision is invalid or submitted in the wrong state."""


class Tichu:
    """Own the rules and explicit decision states of a four-player Tichu game."""

    def __init__(self, goal_score: int = 1000, seed: int | None = None):
        """Configure a game.

        Parameters:
            goal_score: Score required to win a non-tied game.
            seed: Optional reproducible shuffle seed.
        """
        self.goal_score = goal_score
        self.random = random.Random(seed)

    def new_game(self, players: list[Player]):
        """Initialize four seats and enter the ready state.

        Parameters:
            players: Strategies assigned to each seat.
        Raises:
            ValueError: The number of players is not four.
        """
        if len(players) != NUM_PLAYERS:
            raise ValueError("Number of players must match NUM_PLAYERS")
        self.state = TichuState(
            player_states=[PlayerState() for _ in range(NUM_PLAYERS)]
        )
        self.players = players
        for idx, player in enumerate(players):
            player.set_game(idx)

    @classmethod
    def from_state(
        cls, state: TichuState, simulated_player_idx: int | None = None
    ) -> "Tichu":
        """Copy a state, optionally expanding hidden hands for simulation.

        Parameters:
            state: State to copy.
            simulated_player_idx: Seat whose exact hand remains fixed.
        Returns:
            Independent game containing the copied state.
        """
        game = cls()
        game.state = copy.deepcopy(state)
        if simulated_player_idx is not None:
            opponents = set().union(
                *(
                    ps.hand
                    for i, ps in enumerate(game.state.player_states)
                    if i != simulated_player_idx
                )
            )
            for i, ps in enumerate(game.state.player_states):
                if i != simulated_player_idx:
                    ps.hand = Hand(opponents, len(ps.hand))
        return game

    def _expect(self, *states: PlayState):
        """Reject actions outside their allowed states.

        Parameters:
            states: Accepted play states.
        Raises:
            InvalidPlayError: The current state does not accept this action.
        """
        if self.state.play_state not in states:
            raise InvalidPlayError(
                f"Action unavailable during {self.state.play_state}."
            )

    def _player(self, player_idx: int) -> PlayerState:
        """Validate and retrieve a seat.

        Parameters:
            player_idx: Acting seat index.
        Returns:
            Seat state.
        Raises:
            InvalidPlayError: The seat index is invalid.
        """
        if type(player_idx) is not int or not 0 <= player_idx < NUM_PLAYERS:
            raise InvalidPlayError("Invalid player index.")
        return self.state.player_states[player_idx]

    def start_new_round(self):
        """Deal eight cards per seat and wait for four Grand Tichu decisions.

        Raises:
            InvalidPlayError: The previous round is active or has not been scored.
        """
        self._expect(PlayState.READY, PlayState.ROUND_END)
        if self.state.play_state == PlayState.ROUND_END and not self.state.round_scored:
            raise InvalidPlayError("Score the completed round before dealing again.")
        scores, round_number = self.state.scores[:], self.state.current_round + 1
        self.state = TichuState(
            scores=scores,
            current_round=round_number,
            player_states=[PlayerState() for _ in range(NUM_PLAYERS)],
            play_state=PlayState.GRAND_TICHU,
        )
        deck = build_full_deck()
        self.random.shuffle(deck)
        for i, card in enumerate(deck[: NUM_PLAYERS * GRAND_TICHU_HAND_SIZE]):
            self.state.player_states[i % NUM_PLAYERS].hand.add(card)
        self.state.undealt_cards = deck[NUM_PLAYERS * GRAND_TICHU_HAND_SIZE :]

    def select_grand_tichu(self, player_idx: int, call: bool):
        """Record a Grand Tichu decision and finish dealing after all seats decide.

        Parameters:
            player_idx: Deciding seat.
            call: Whether to call Grand Tichu.
        Raises:
            InvalidPlayError: Wrong state, invalid decision or duplicate submission.
        """
        self._expect(PlayState.GRAND_TICHU)
        ps = self._player(player_idx)
        if type(call) is not bool or player_idx in self.state.grand_decisions:
            raise InvalidPlayError(
                "A seat must submit exactly one boolean Grand Tichu decision."
            )
        ps.grand_tichu_called = call
        self.state.grand_decisions.add(player_idx)
        if len(self.state.grand_decisions) == NUM_PLAYERS:
            for i, card in enumerate(self.state.undealt_cards):
                self.state.player_states[i % NUM_PLAYERS].hand.add(card)
            self.state.undealt_cards.clear()
            self.state.play_state = PlayState.PUSH

    def push_cards(self, player_idx: int, card_indices: list[int]) -> bool:
        """Reserve ordered cards for left, partner and right, then exchange simultaneously.

        Parameters:
            player_idx: Sending seat.
            card_indices: Three distinct sorted-hand indices in recipient order.
        Returns:
            Whether all four submissions completed the exchange.
        Raises:
            InvalidPlayError: Wrong phase, duplicate submission or invalid indices.
        """
        self._expect(PlayState.PUSH)
        ps = self._player(player_idx)
        hand = ps.get_sorted_hand()
        if (
            not isinstance(card_indices, list)
            or len(card_indices) != 3
            or any(type(i) is not int or not 0 <= i < len(hand) for i in card_indices)
            or len(set(card_indices)) != 3
            or player_idx in self.state.exchanges
        ):
            raise InvalidPlayError(
                "Submit three distinct indices in left, partner, right order once."
            )
        self.state.exchanges[player_idx] = [hand[i] for i in card_indices]
        if len(self.state.exchanges) < NUM_PLAYERS:
            return False
        for sender, cards in self.state.exchanges.items():
            for card in cards:
                self.state.player_states[sender].hand.remove(card)
        for sender, cards in self.state.exchanges.items():
            for offset, card in zip((-1, 2, 1), cards):
                self.state.player_states[(sender + offset) % NUM_PLAYERS].hand.add(card)
        self.state.exchanges.clear()
        self.state.current_player_idx = next(
            i for i, ps in enumerate(self.state.player_states) if MAH_JONG in ps.hand
        )
        self.state.winning_player_idx = self.state.current_player_idx
        self.state.play_state = PlayState.CARD_PLAY
        return True

    @property
    def current_player(self) -> Player:
        """Return the strategy for the current ordinary turn."""
        return self.players[self.state.current_player_idx]

    @property
    def end_of_round(self) -> bool:
        """Return whether three seats finished or partners achieved a double victory."""
        rankings = self.state.player_rankings
        return len(rankings) == NUM_PLAYERS - 1 or (
            len(rankings) == 2 and rankings[0] % 2 == rankings[1] % 2
        )

    def _next_active(self, after: int) -> int:
        """Find the next seat still holding cards.

        Parameters:
            after: Seat immediately before the search.
        Returns:
            Next active seat clockwise.
        """
        return next(
            (after + step) % NUM_PLAYERS
            for step in range(1, NUM_PLAYERS + 1)
            if self.state.player_states[(after + step) % NUM_PLAYERS].hand
            and (after + step) % NUM_PLAYERS not in self.state.player_rankings
        )

    def legal_plays(self, player_idx: int) -> list[set[Card]]:
        """Return legal card sets for an ordinary turn or an out-of-turn bomb.

        Parameters:
            player_idx: Seat to inspect.
        Returns:
            Playable card sets, empty outside the card-play state.
        Raises:
            InvalidPlayError: The seat index is invalid.
        """
        ps = self._player(player_idx)
        if self.state.play_state != PlayState.CARD_PLAY or not ps.hand:
            return []
        ordinary = player_idx == self.state.current_player_idx
        plays = Combination.possible_plays(
            self.state.current_combination,
            ps.hand,
            self.state.current_wish if ordinary else None,
        )
        if ordinary:
            return plays
        bombs = []
        for cards in plays:
            resolved = Combination.from_cards(
                list(cards), self.state.current_combination
            )
            if resolved is not None and resolved.combination_type in (
                CombinationType.BOMB,
                CombinationType.STRAIGHT_BOMB,
            ):
                bombs.append(cards)
        return bombs

    def available_actions(self, player_idx: int) -> list[str]:
        """Describe accepted decisions using the same legal-move rules as action validation.

        Parameters:
            player_idx: Seat to inspect.
        Returns:
            Action names for that seat in the current engine state.
        Raises:
            InvalidPlayError: The seat index is invalid.
        """
        ps = self._player(player_idx)
        phase = self.state.play_state
        if phase == PlayState.GRAND_TICHU:
            return (
                []
                if player_idx in self.state.grand_decisions
                else ["grand_tichu", "decline_grand"]
            )
        if phase in (PlayState.WISH, PlayState.DRAGON):
            return [phase.value] if player_idx == self.state.decision_player_idx else []
        if phase == PlayState.ROUND_END:
            return ["next_round"] if self.state.round_scored else ["score_round"]
        if phase not in (PlayState.PUSH, PlayState.CARD_PLAY):
            return []
        if phase == PlayState.PUSH:
            actions = [] if player_idx in self.state.exchanges else ["push"]
        else:
            actions = ["play"] if self.legal_plays(player_idx) else []
            if (
                player_idx == self.state.current_player_idx
                and self.state.current_combination is not None
                and not (
                    self.state.current_wish is not None
                    and Combination.can_fulfill_wish(
                        self.state.current_combination, self.state.current_wish, ps.hand
                    )
                )
            ):
                actions.append("pass")
        if (
            len(ps.hand) == HAND_SIZE
            and not ps.tichu_called
            and not ps.grand_tichu_called
        ):
            actions.append("tichu")
        return actions

    def call_tichu(self, player_idx: int):
        """Call ordinary Tichu before this seat plays its first card.

        Parameters:
            player_idx: Calling seat, not necessarily the current player.
        Raises:
            InvalidPlayError: Wrong phase, previous call or incomplete hand.
        """
        self._expect(PlayState.PUSH, PlayState.CARD_PLAY)
        ps = self._player(player_idx)
        if len(ps.hand) != HAND_SIZE or ps.tichu_called or ps.grand_tichu_called:
            raise InvalidPlayError("Tichu requires a full hand and no previous call.")
        ps.tichu_called = True
        self.state.play_log.append((player_idx, "tichu"))

    def pass_turn(self, player_idx: int):
        """Pass the ordinary turn and resolve the trick when all opponents passed.

        Parameters:
            player_idx: Acting seat.
        Raises:
            InvalidPlayError: Wrong state, wrong seat, empty lead or compulsory wish.
        """
        self._expect(PlayState.CARD_PLAY)
        ps = self._player(player_idx)
        if (
            player_idx != self.state.current_player_idx
            or self.state.current_combination is None
        ):
            raise InvalidPlayError(
                "Only the current player can pass on a nonempty table."
            )
        if self.state.current_wish is not None and Combination.can_fulfill_wish(
            self.state.current_combination, self.state.current_wish, ps.hand
        ):
            raise InvalidPlayError("The outstanding wish must be fulfilled.")
        ps.has_passed = True
        self.state.play_log.append((player_idx, "pass"))
        if all(
            p.has_passed or not p.hand
            for i, p in enumerate(self.state.player_states)
            if i != self.state.winning_player_idx
        ):
            self._finish_trick()
        else:
            self.state.current_player_idx = self._next_active(player_idx)

    def next_turn(self, player_idx: int, cards: set[Card]):
        """Play only cards, pausing separately for a Mah Jong wish or winning Dragon.

        Parameters:
            player_idx: Acting seat; another seat may interrupt with a bomb.
            cards: Nonempty set of cards from that seat's hand.
        Raises:
            InvalidPlayError: Wrong state, illegal cards, turn or unmet ordinary-turn wish.
        """
        self._expect(PlayState.CARD_PLAY)
        ps = self._player(player_idx)
        if not isinstance(cards, set) or not cards or not cards.issubset(ps.hand):
            raise InvalidPlayError("Play a nonempty set of cards held by this player.")
        previous = self.state.current_combination
        combo = Combination.from_cards(list(cards), previous)
        if (
            combo is None
            or (previous and not combo.can_be_played_on(previous))
            or (DOG in cards and previous)
        ):
            raise InvalidPlayError(
                "These cards cannot be played on the current combination."
            )
        ordinary_turn = player_idx == self.state.current_player_idx
        if not ordinary_turn and combo.combination_type not in (
            CombinationType.BOMB,
            CombinationType.STRAIGHT_BOMB,
        ):
            raise InvalidPlayError("Only a bomb can interrupt another player's turn.")
        wish = self.state.current_wish
        fulfills = wish is not None and any(card.value == wish for card in cards)
        if (
            ordinary_turn
            and wish is not None
            and not fulfills
            and Combination.can_fulfill_wish(previous, wish, ps.hand)
        ):
            raise InvalidPlayError("The outstanding wish must be fulfilled.")
        if fulfills:
            self.state.current_wish = None
        for player in self.state.player_states:
            player.has_passed = False
        for card in cards:
            ps.hand.remove(card)
        if not ps.hand:
            self.state.player_rankings.append(player_idx)
        self.state.current_combination = combo
        self.state.winning_player_idx = player_idx
        self.state.card_stack.extend(
            sorted(cards, key=lambda card: (card.value, card.color.value))
        )
        self.state.play_log.append((player_idx, (cards.copy(), None)))
        if MAH_JONG in cards:
            self.state.play_state = PlayState.WISH
            self.state.decision_player_idx = player_idx
        else:
            self._after_play(player_idx, DOG in cards)

    def select_wish(self, player_idx: int, rank: int | None):
        """Resolve the Mah Jong decision, allowing no wish.

        Parameters:
            player_idx: Seat that played Mah Jong.
            rank: Requested rank from two to ace, or None to decline.
        Raises:
            InvalidPlayError: Wrong phase, wrong seat or invalid rank.
        """
        self._expect(PlayState.WISH)
        self._player(player_idx)
        if player_idx != self.state.decision_player_idx or (
            rank is not None
            and (type(rank) is not int or rank not in NORMAL_CARD_VALUES)
        ):
            raise InvalidPlayError(
                "Only the Mah Jong player may choose a rank from 2 to 14 or no wish."
            )
        self.state.current_wish = rank
        seat, logged_play = self.state.play_log[-1]
        assert not isinstance(logged_play, str)
        cards, _ = logged_play
        self.state.play_log[-1] = (seat, (cards, rank))
        self.state.decision_player_idx = None
        self.state.play_state = PlayState.CARD_PLAY
        self._after_play(player_idx)

    def _after_play(self, player_idx: int, dog: bool = False):
        """Continue after all decisions belonging to a card play are complete.

        Parameters:
            player_idx: Seat that played the cards.
            dog: Whether the Dog transfers a clean lead to the partner.
        """
        if self.end_of_round:
            if len(self.state.player_rankings) == 2:
                self.state.play_state = PlayState.ROUND_END
            else:
                self._finish_trick()
        elif dog:
            # The Dog has no trick value: it is discarded while the partner leads.
            # Keep it with its owner so all 56 cards remain accounted for.
            self.state.player_states[player_idx].card_stack.add(DOG)
            self.state.card_stack.clear()
            self.state.current_combination = None
            partner = (player_idx + 2) % NUM_PLAYERS
            self.state.current_player_idx = (
                partner
                if self.state.player_states[partner].hand
                else self._next_active(partner)
            )
        else:
            self.state.current_player_idx = self._next_active(player_idx)

    def _finish_trick(self):
        """Pause for a winning Dragon or award the completed trick directly."""
        combo = self.state.current_combination
        if (
            combo
            and combo.combination_type == CombinationType.SINGLE
            and combo.value == DRAGON.value
        ):
            self.state.play_state = PlayState.DRAGON
            self.state.decision_player_idx = self.state.winning_player_idx
        else:
            self._collect(self.state.winning_player_idx)

    def select_dragon_recipient(self, player_idx: int, recipient: int):
        """Give a winning Dragon trick to an opposing seat.

        Parameters:
            player_idx: Dragon winner making the decision.
            recipient: Opponent receiving the trick.
        Raises:
            InvalidPlayError: Wrong state, wrong decision maker or non-opponent recipient.
        """
        self._expect(PlayState.DRAGON)
        self._player(player_idx)
        self._player(recipient)
        if (
            player_idx != self.state.decision_player_idx
            or recipient % 2 == player_idx % 2
        ):
            raise InvalidPlayError(
                "The Dragon winner must give the trick to an opponent."
            )
        self.state.dragon_stack_recipient_id = recipient
        self._collect(recipient)

    def _collect(self, recipient: int):
        """Award the trick, clear pass flags and restore the winner's lead.

        Parameters:
            recipient: Seat receiving the captured cards.
        """
        self.state.player_states[recipient].card_stack.update(self.state.card_stack)
        self.state.card_stack.clear()
        self.state.current_combination = None
        self.state.decision_player_idx = None
        for ps in self.state.player_states:
            ps.has_passed = False
        if self.end_of_round:
            self.state.play_state = PlayState.ROUND_END
        else:
            winner = self.state.winning_player_idx
            self.state.current_player_idx = (
                winner
                if self.state.player_states[winner].hand
                else self._next_active(winner)
            )
            self.state.play_state = PlayState.CARD_PLAY

    def scoring(self) -> list[int]:
        """Calculate team scores without mutating accumulated totals.

        Returns:
            Points earned by the two teams in the current round.
        """
        team_scores = [0, 0]
        if len(self.state.player_rankings) > 0:
            for i, player_state in enumerate(self.state.player_states):
                if player_state.tichu_called or player_state.grand_tichu_called:
                    if self.state.player_rankings[0] == i:
                        team_scores[i % 2] += (
                            GRAND_TICHU_SCORE
                            if player_state.grand_tichu_called
                            else TICHU_SCORE
                        )
                    else:
                        team_scores[i % 2] -= (
                            GRAND_TICHU_SCORE
                            if player_state.grand_tichu_called
                            else TICHU_SCORE
                        )
        if (
            len(self.state.player_rankings) == NUM_PLAYERS / 2
            and self.state.player_rankings[0] % 2 == self.state.player_rankings[1] % 2
        ):
            team_scores[self.state.player_rankings[0] % 2] += MATCH_SCORE
        else:
            if self.end_of_round:
                loosing_player = next(
                    i for i in range(NUM_PLAYERS) if i not in self.state.player_rankings
                )
                team_scores[self.state.player_rankings[0] % 2] += (
                    Card.count_card_scores(
                        self.state.get_player_state(loosing_player).card_stack
                    )
                )
                team_scores[(loosing_player + 1) % 2] += Card.count_card_scores(
                    self.state.get_player_state(loosing_player).hand
                )
            for i, player_state in enumerate(self.state.player_states):
                if self.end_of_round and i == loosing_player:
                    continue
                team_id = i % 2
                team_scores[team_id] += Card.count_card_scores(player_state.card_stack)
        return team_scores

    def end_round_scoring(self):
        """Apply completed-round scores once and detect a non-tied game victory.

        Raises:
            InvalidPlayError: The round is unfinished or already scored.
        """
        self._expect(PlayState.ROUND_END)
        if self.state.round_scored:
            raise InvalidPlayError("This round has already been scored.")
        scores = self.scoring()
        self.state.scores = [
            old + delta for old, delta in zip(self.state.scores, scores)
        ]
        self.state.round_scored = True
        if (
            max(self.state.scores) >= self.goal_score
            and self.state.scores[0] != self.state.scores[1]
        ):
            self.state.play_state = PlayState.ENDED
