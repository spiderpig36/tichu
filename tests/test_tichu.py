import copy
from unittest.mock import MagicMock, patch

import pytest

from tichu.card import DOG, DRAGON, MAH_JONG, PHOENIX, Card, Color
from tichu.combination import Combination, CombinationType
from tichu.players.greedy_player import GreedyPlayer
from tichu.players.player import Player
from tichu.players.random_player import RandomPlayer
from tichu.states.player_state import Hand
from tichu.states.tichu_state import PlayState
from tichu.tichu import (
    GRAND_TICHU_SCORE,
    HAND_SIZE,
    NUM_PLAYERS,
    TICHU_SCORE,
    InvalidPlayError,
    Tichu,
)


def submit_decision(game, seat, decision):
    """Apply legacy test strategy proposals through the explicit decision API.

    Parameters:
        game: Game under test.
        seat: Acting seat.
        decision: Strategy proposal used by the existing card-rule cases.
    """
    if decision == "pass":
        game.pass_turn(seat)
    elif decision == "tichu":
        game.call_tichu(seat)
    else:
        cards, argument = decision
        game.next_turn(seat, cards)
        if game.state.play_state == PlayState.WISH:
            game.select_wish(seat, argument)


def score_completed_round(game):
    """Place a manually arranged scoring fixture at the round boundary and score it.

    Parameters:
        game: Game whose final hands and rankings were arranged by a scoring test.
    """
    game.state.play_state = PlayState.ROUND_END
    game.end_round_scoring()


@pytest.fixture
def game() -> Tichu:
    """Create a game instance and start a new round."""
    players: list[Player] = [RandomPlayer(f"Player {i}") for i in range(NUM_PLAYERS)]
    game_instance = Tichu(seed=42)
    game_instance.new_game(players)
    with (
        patch(
            "tichu.players.random_player.RandomPlayer.get_grand_tichu_play",
            return_value="pass",
        ),
        patch(
            "tichu.players.random_player.RandomPlayer.get_push_play",
            return_value={0, 1, 2},
        ),
    ):
        game_instance.start_new_round()
        for seat in range(4):
            game_instance.select_grand_tichu(seat, False)
        game_instance.state.play_state = PlayState.CARD_PLAY
    return game_instance


def prepared_game():
    """Create a deterministic small game with four active players.

    Returns:
        Fresh game with one ordinary card per seat.
    """
    game = Tichu()
    game.new_game([RandomPlayer(str(i)) for i in range(4)])
    game.state.play_state = PlayState.CARD_PLAY
    for i, player in enumerate(game.state.player_states):
        player.hand = {Card(Color.JADE, i + 2)}
    return game


class TestStartNewRound:
    def test_grand_tichu_called(self):
        players: list[Player] = [
            RandomPlayer(f"Player {i}") for i in range(NUM_PLAYERS)
        ]
        game = Tichu(seed=42)
        game.new_game(players)
        with (
            patch(
                "tichu.players.random_player.RandomPlayer.get_grand_tichu_play",
                side_effect=["grand_tichu", "pass", "pass", "pass"],
            ),
            patch(
                "tichu.players.random_player.RandomPlayer.get_push_play",
                return_value={0, 1, 2},
            ),
        ):
            game.start_new_round()
            for seat, player in enumerate(game.players):
                game.select_grand_tichu(
                    seat, player.get_grand_tichu_play(game.state) == "grand_tichu"
                )

        assert game.state.get_player_state(0).grand_tichu_called
        assert not game.state.get_player_state(1).grand_tichu_called
        assert not game.state.get_player_state(2).grand_tichu_called
        assert not game.state.get_player_state(3).grand_tichu_called

    def test_cards_are_dealt(self, game: Tichu):
        for player_idx in range(NUM_PLAYERS):
            assert len(game.state.get_player_state(player_idx).hand) == HAND_SIZE


class TestSimulationState:
    """Tests for hand logical length and simulation state setup."""

    def test_hand_tracks_logical_length_separately_from_candidates(self):
        """Test that Hand length changes independently from visible candidate cards."""
        card = Card(Color.JADE, 2)
        extra_card = Card(Color.SWORDS, 3)
        hand = Hand({card, extra_card}, length=1)

        assert len(hand) == 1
        assert card in hand
        hand.remove(card)

        assert len(hand) == 0
        assert extra_card in hand

    def test_from_state_expands_opponent_hands_but_preserves_lengths(self, game: Tichu):
        """Test that simulation state expands opponent candidates without changing lengths."""
        simulated_player_idx = 0
        original_opponent_lengths = [
            len(game.state.get_player_state(idx).hand)
            for idx in range(NUM_PLAYERS)
            if idx != simulated_player_idx
        ]
        opponent_cards = set()
        for idx in range(NUM_PLAYERS):
            if idx != simulated_player_idx:
                opponent_cards.update(game.state.get_player_state(idx).hand)

        simulated_game = Tichu.from_state(
            game.state, simulated_player_idx=simulated_player_idx
        )

        for length_idx, player_idx in enumerate(
            idx for idx in range(NUM_PLAYERS) if idx != simulated_player_idx
        ):
            player_state = simulated_game.state.get_player_state(player_idx)
            assert len(player_state.hand) == original_opponent_lengths[length_idx]
            assert set(player_state.hand) == opponent_cards
        assert simulated_game.state.get_player_state(simulated_player_idx).hand == (
            game.state.get_player_state(simulated_player_idx).hand
        )


class TestNextTurnPass:
    """Tests for player passing in next_turn."""

    def test_player_passes_single_card(self, game: Tichu):
        """Test a player passing during their turn."""

        game.state.current_combination = Combination(CombinationType.SINGLE, 2)
        game.state.winning_player_idx = 3
        game.state.current_player_idx = 0
        initial_player_id = game.state.current_player_idx

        with patch.object(game.current_player, "get_card_play", return_value="pass"):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, initial_player_id, play)

        assert game.state.get_player_state(initial_player_id).has_passed is True
        assert game.state.current_player_idx == (initial_player_id + 1) % NUM_PLAYERS

    def test_all_players_pass_resets_combination(self, game: Tichu):
        """Test that when all players except winner pass, combination resets."""

        game.state.current_player_idx = 1
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 5

        with patch(
            "tichu.players.random_player.RandomPlayer.get_card_play",
            return_value="pass",
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 1, play)
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, game.state.current_player_idx, play)
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, game.state.current_player_idx, play)

        assert game.state.current_combination is None
        assert game.state.current_player_idx == 0
        assert all(
            not game.state.get_player_state(i).has_passed for i in range(NUM_PLAYERS)
        )

    def test_empty_table_cannot_be_passed(self):
        """Verify that an empty table must receive a lead."""
        game = prepared_game()
        with pytest.raises(InvalidPlayError):
            submit_decision(game, 0, "pass")
        assert game.state.play_log == []

    def test_trick_winner_leads_again(self):
        """Verify that trick settlement returns the turn directly to its winner."""
        game = prepared_game()
        game.state.player_states[0].hand.add(Card(Color.SWORDS, 8))
        submit_decision(game, 0, ({Card(Color.JADE, 2)}, None))
        for seat in (1, 2, 3):
            submit_decision(game, seat, "pass")
        assert game.state.current_player_idx == 0
        assert game.state.current_combination is None


class TestNextTurnTichu:
    """Tests for Tichu call in next_turn."""

    def test_tichu_call_with_full_hand(self, game: Tichu):
        """Test that Tichu can be called with a full hand of 14 cards."""

        player = game.current_player
        initial_hand_size = len(
            game.state.get_player_state(game.state.current_player_idx).hand
        )

        with patch.object(player, "get_card_play", return_value="tichu"):
            play = player.get_card_play(game.state)
            submit_decision(game, game.state.current_player_idx, play)

        assert (
            game.state.get_player_state(game.state.current_player_idx).tichu_called
            is True
        )
        assert (
            len(game.state.get_player_state(game.state.current_player_idx).hand)
            == initial_hand_size
        )

    def test_tichu_call_without_full_hand_raises_error(self, game: Tichu):
        """Test that Tichu cannot be called without a full hand."""

        player_idx = game.state.current_player_idx
        game.state.get_player_state(player_idx).hand.pop()

        with patch.object(game.current_player, "get_card_play", return_value="tichu"):
            play = game.current_player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, player_idx, play)


class TestNextTurnPlayCard:
    """Tests for playing cards in next_turn."""

    def test_play_single_card_not_in_hand(self, game: Tichu):
        """Test playing a single card."""

        game.state.current_player_idx = 0
        player = game.current_player
        initial_hand_size = len(game.state.get_player_state(0).hand)

        with patch.object(
            player,
            "get_card_play",
            return_value=({game.state.get_player_state(1).get_sorted_hand()[0]}, None),
        ):
            play = player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 0, play)

        assert len(game.state.get_player_state(0).hand) == initial_hand_size
        assert game.state.current_combination is None

    def test_play_single_card(self, game: Tichu):
        """Test playing a single card."""

        game.state.current_player_idx = 0
        player = game.current_player
        initial_hand_size = len(game.state.get_player_state(0).hand)

        with patch.object(
            player,
            "get_card_play",
            return_value=({game.state.get_player_state(0).get_sorted_hand()[0]}, None),
        ):
            play = player.get_card_play(game.state)
            submit_decision(game, 0, play)

        assert len(game.state.get_player_state(0).hand) == initial_hand_size - 1
        assert game.state.current_combination is not None
        assert game.state.current_combination.combination_type == CombinationType.SINGLE
        assert game.state.winning_player_idx == 0

    def test_play_pair(self, game: Tichu):
        """Test playing a pair of cards."""

        player_idx = game.state.current_player_idx
        player_state = game.state.get_player_state(player_idx)
        value_counts: dict[int, list[Card]] = {}
        for card in player_state.hand:
            if card.value not in value_counts:
                value_counts[card.value] = []
            value_counts[card.value].append(card)

        pair = next((cards for cards in value_counts.values() if len(cards) >= 2), None)

        assert pair
        play_set = {pair[0], pair[1]}
        initial_hand_size = len(player_state.hand)

        with patch.object(
            game.current_player, "get_card_play", return_value=(play_set, None)
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, player_idx, play)

        assert (
            len(game.state.get_player_state(player_idx).hand) == initial_hand_size - 2
        )
        assert (
            game.state.current_combination
            and game.state.current_combination.combination_type == CombinationType.PAIR
        )

    def test_play_higher_card_after_single(self, game: Tichu):
        """Test playing a higher single card than current combination."""

        game.state.current_player_idx = 1
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 5
        game.state.current_combination.length = 1

        player = game.current_player
        valid_cards = {
            card for card in game.state.get_player_state(1).hand if card.value == 6
        }

        initial_hand_size = len(game.state.get_player_state(1).hand)
        with patch.object(player, "get_card_play", return_value=(valid_cards, None)):
            play = player.get_card_play(game.state)
            submit_decision(game, 1, play)

        assert len(game.state.get_player_state(1).hand) == initial_hand_size - 1
        assert game.state.winning_player_idx == 1

    def test_play_lower_card_raises_error(self, game: Tichu):
        """Test that playing a lower card than current combination raises error."""

        game.state.current_player_idx = 1
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 13
        game.state.current_combination.length = 1

        player = game.current_player
        valid_card = {
            card for card in game.state.get_player_state(1).hand if card.value == 12
        }

        assert valid_card
        with patch.object(player, "get_card_play", return_value=(valid_card, None)):
            play = player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 1, play)

    def test_play_non_matching_combination_type_raises_error(self, game: Tichu):
        """Test that playing non-matching combination type raises error."""

        game.state.current_player_idx = 1
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.PAIR
        game.state.current_combination.value = 5
        game.state.current_combination.length = 2

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=({game.state.get_player_state(1).get_sorted_hand()[0]}, None),
        ):
            play = game.current_player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 1, play)

    def test_bomb_can_always_be_played_over_non_bombs(self, game: Tichu):
        """Test that a bomb can be played over any non-bomb combination."""

        game.state.current_player_idx = 1
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.PAIR
        game.state.current_combination.value = 14
        game.state.current_combination.length = 2

        game.state.get_player_state(1).hand = {
            Card(Color.JADE, 9),
            Card(Color.PAGODE, 9),
            Card(Color.SWORDS, 9),
            Card(Color.STAR, 9),
        }
        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(set(game.state.get_player_state(1).hand), None),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 1, play)
            game.state.winning_player_idx = 1
            game.state.current_combination.type = CombinationType.BOMB

    def test_bomb_can_be_played_out_of_turn(self, game: Tichu):
        """Test that a bomb can be played even if it's not the player's turn."""

        game.state.current_player_idx = 0
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 5
        game.state.current_combination.length = 1

        bomb_cards = {
            Card(Color.JADE, 9),
            Card(Color.PAGODE, 9),
            Card(Color.SWORDS, 9),
            Card(Color.STAR, 9),
        }
        game.state.get_player_state(1).hand = bomb_cards

        with patch.object(
            game.players[1], "get_card_play", return_value=(set(bomb_cards), None)
        ):
            play = game.players[1].get_card_play(game.state)
            submit_decision(game, 1, play)

        assert game.state.current_player_idx == 2
        assert game.state.winning_player_idx == 1
        assert game.state.current_combination.combination_type == CombinationType.BOMB

    def test_non_bomb_cannot_be_played_out_of_turn(self, game: Tichu):
        """Test that a non-bomb combination cannot be played if it's not the player's turn."""

        game.state.current_player_idx = 0
        game.state.winning_player_idx = 0
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 5
        game.state.current_combination.length = 1

        single_card = {Card(Color.JADE, 6)}
        game.state.get_player_state(1).hand = set(single_card)

        with patch.object(
            game.players[1], "get_card_play", return_value=(single_card, None)
        ):
            play = game.players[1].get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 1, play)

        assert game.state.current_player_idx == 0


class TestNextTurnSpecialCards:
    """Tests for special card handling in next_turn."""

    def test_play_dog_passes_turn_to_teammate(self, game: Tichu):
        """Test that playing dog passes turn to teammate."""

        game.state.current_player_idx = 0
        game.state.get_player_state(0).hand = {DOG}
        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(set(game.state.get_player_state(0).hand), None),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 0, play)

        assert game.state.current_player_idx == 2

    def test_play_phoenix_updates_combination_value(self, game: Tichu):
        """Test that playing Phoenix updates combination value."""

        card_value = 5
        game.state.current_player_idx = 0
        game.state.card_stack = [Card(Color.JADE, card_value)]
        game.state.current_combination = Combination(CombinationType.SINGLE, card_value)
        game.state.get_player_state(0).hand = {PHOENIX}

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(set(game.state.get_player_state(0).hand), None),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 0, play)

        assert game.state.current_combination is not None
        assert game.state.current_combination.combination_type == CombinationType.SINGLE
        assert game.state.current_combination.value == card_value + 0.5

    def test_play_mahjong_wish_is_set(self, game: Tichu):
        """Test that playing Mah Jong prompts for wish value."""

        game.state.current_player_idx = 0
        game.state.get_player_state(0).hand = {MAH_JONG}

        with (
            patch.object(
                game.current_player,
                "get_card_play",
                return_value=(set(game.state.get_player_state(0).hand), 7),
            ),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 0, play)

        assert game.state.current_wish == 7

    def test_play_mahjong_wish_invalid_choice(self, game: Tichu):
        """Test that playing Mah Jong with invalid wish raises error."""

        game.state.current_player_idx = 0
        game.state.get_player_state(0).hand = {MAH_JONG}

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(set(game.state.get_player_state(0).hand), 15),
        ):
            play = game.current_player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 0, play)

    def test_play_mahjong_without_wish(self, game: Tichu):
        """Mah Jong pauses for a wish and accepts an explicit no-wish decision."""
        game.state.current_player_idx = 0
        game.state.player_states[0].hand = {MAH_JONG}
        game.next_turn(0, {MAH_JONG})
        assert game.state.play_state == PlayState.WISH
        game.select_wish(0, None)
        assert game.state.current_wish is None
        assert game.state.play_state == PlayState.CARD_PLAY

    def test_play_dragon_triggers_stack_selection(self, game: Tichu):
        """Test that playing dragon and winning triggers stack recipient selection."""

        game.state.current_player_idx = 0
        game.state.get_player_state(0).hand = {Card(Color.JADE, 2), DRAGON}

        with patch(
            "tichu.players.random_player.RandomPlayer.get_card_play",
            side_effect=[
                ({game.state.get_player_state(0).get_sorted_hand()[1]}, 1),
                "pass",
                "pass",
                "pass",
            ],
        ):
            for _ in range(4):
                play = game.current_player.get_card_play(game.state)
                submit_decision(game, game.state.current_player_idx, play)

        assert game.state.play_state == PlayState.DRAGON
        assert game.state.decision_player_idx == 0
        game.select_dragon_recipient(0, 1)
        assert game.state.winning_player_idx == 0
        assert game.state.current_player_idx == 0
        assert game.state.get_player_state(1).card_stack == {DRAGON}

    def test_play_dragon_stack_selection_invalid_player(self, game: Tichu):
        """The Dragon recipient is validated when its completed trick is awarded."""
        game.state.current_player_idx = 0
        game.state.player_states[0].hand = {DRAGON, Card(Color.JADE, 2)}
        game.next_turn(0, {DRAGON})
        for seat in (1, 2, 3):
            game.pass_turn(seat)
        before = copy.deepcopy(game.state)
        with pytest.raises(InvalidPlayError):
            game.select_dragon_recipient(0, 2)
        assert game.state == before

    def test_play_dragon_without_early_recipient(self, game: Tichu):
        """Playing Dragon does not require choosing the trick recipient yet."""
        game.state.current_player_idx = 0
        game.state.player_states[0].hand = {DRAGON}
        game.next_turn(0, {DRAGON})
        assert game.state.play_state == PlayState.CARD_PLAY
        assert game.state.decision_player_idx is None

    @pytest.mark.parametrize("partner_finished", [False, True])
    def test_dog_gives_fresh_lead(self, partner_finished):
        """Verify Dog clears the table and skips an already finished partner.

        Parameters:
            partner_finished: Whether the partner has already emptied their hand.
        """
        game = prepared_game()
        game.state.player_states[0].hand.add(DOG)
        if partner_finished:
            game.state.player_rankings = [2]
            game.state.player_states[2].hand.clear()
        submit_decision(game, 0, ({DOG}, None))
        assert game.state.current_combination is None
        assert game.state.card_stack == []
        assert game.state.current_player_idx == (3 if partner_finished else 2)

    @pytest.mark.parametrize(
        "card,argument", [(DRAGON, None), (DRAGON, 0), (DRAGON, 7), (MAH_JONG, 20)]
    )
    def test_special_argument_rejection_is_atomic(self, card, argument):
        """Reject an invalid pending selection without changing cards or decision state.

        Parameters:
            card: Special card establishing the pending decision.
            argument: Invalid choice for that decision.
        """
        game = prepared_game()
        game.state.player_states[0].hand.add(card)
        game.next_turn(0, {card})
        if card == DRAGON:
            for seat in (1, 2, 3):
                game.pass_turn(seat)
        before = copy.deepcopy(game.state)
        with pytest.raises(InvalidPlayError):
            if card == DRAGON:
                game.select_dragon_recipient(0, argument)
            else:
                game.select_wish(0, argument)
        assert game.state == before


class TestNextTurnWish:
    def test_player_can_play_card_if_wish_is_not_possible(self, game: Tichu):
        game.state.current_wish = 2
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 13
        game.state.current_combination.length = 1

        game.state.current_player_idx = 1
        game.state.get_player_state(1).hand = {Card(Color.PAGODE, 14)}

        with (
            patch.object(
                game.current_player,
                "get_card_play",
                return_value=(set(game.state.get_player_state(1).hand), None),
            ),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 1, play)

    def test_player_can_not_play_card_if_wish_is_possible(self, game: Tichu):
        game.state.current_wish = 2
        game.state.current_combination = MagicMock()
        game.state.current_combination.combination_type = CombinationType.SINGLE
        game.state.current_combination.value = 13
        game.state.current_combination.length = 1

        game.state.current_player_idx = 1
        game.state.get_player_state(1).hand = {
            Card(Color.PAGODE, 14),
            Card(Color.PAGODE, 2),
            Card(Color.SWORDS, 2),
            Card(Color.STAR, 2),
            Card(Color.JADE, 2),
        }

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(set(game.state.get_player_state(1).hand), None),
        ):
            play = game.current_player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 1, play)

    def test_mah_jong_straight_sets_wish(self):
        """Verify Mah Jong also creates its wish when included in a straight."""
        game = prepared_game()
        cards = {MAH_JONG, *(Card(Color.JADE, i) for i in range(2, 6))}
        game.state.player_states[0].hand = cards | {DRAGON}
        submit_decision(game, 0, (cards, 9))
        assert game.state.current_wish == 9


class TestNextTurnEdgeCases:
    """Tests for edge cases in next_turn."""

    def test_player_with_no_cards_is_skipped(self, game: Tichu):
        """Test that a player with no cards is skipped."""

        game.state.current_combination = Combination(CombinationType.SINGLE, 2)
        game.state.winning_player_idx = 3
        game.state.current_player_idx = 0
        game.state.player_rankings = [1]
        initial_player_id = game.state.current_player_idx

        submit_decision(game, initial_player_id, "pass")

        assert game.state.current_player_idx == initial_player_id + 2

    def test_invalid_card_raises_error(self, game: Tichu):
        """Test that invalid card index raises error."""

        game.state.current_player_idx = 0
        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=({Card(Color.JADE, 9)}, None),
        ):
            play = game.current_player.get_card_play(game.state)
            with pytest.raises(InvalidPlayError):
                submit_decision(game, 0, play)

    def test_turn_advances_to_next_player(self, game: Tichu):
        """Test that turn advances to next player after valid play."""

        initial_player_id = game.state.current_player_idx

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(
                {game.state.get_player_state(initial_player_id).get_sorted_hand()[1]},
                None,
            ),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, initial_player_id, play)

        assert game.state.current_player_idx == (initial_player_id + 1) % NUM_PLAYERS

    def test_reproducible_game_with_seed(self):
        """Test that games with same seed produce same hand distributions."""
        players: list[Player] = [
            RandomPlayer(f"Player {i}") for i in range(NUM_PLAYERS)
        ]
        game1 = Tichu(seed=123)
        game1.new_game(players)
        with (
            patch(
                "tichu.players.random_player.RandomPlayer.get_grand_tichu_play",
                return_value="pass",
            ),
            patch(
                "tichu.players.random_player.RandomPlayer.get_push_play",
                return_value={0, 1, 2},
            ),
        ):
            game1.start_new_round()
        hands1 = [
            [
                (card.color, card.value)
                for card in game1.state.get_player_state(i).get_sorted_hand()
            ]
            for i in range(NUM_PLAYERS)
        ]

        players = [RandomPlayer(f"Player {i}") for i in range(NUM_PLAYERS)]
        game2 = Tichu(seed=123)
        game2.new_game(players)
        with (
            patch(
                "tichu.players.random_player.RandomPlayer.get_grand_tichu_play",
                return_value="pass",
            ),
            patch(
                "tichu.players.random_player.RandomPlayer.get_push_play",
                return_value={0, 1, 2},
            ),
        ):
            game2.start_new_round()
        hands2 = [
            [
                (card.color, card.value)
                for card in game2.state.get_player_state(i).get_sorted_hand()
            ]
            for i in range(NUM_PLAYERS)
        ]

        assert hands1 == hands2


class TestNextTurnGameFlow:
    """Tests for overall game flow in next_turn."""

    def test_card_stack_accumulates(self, game: Tichu):
        """Test that played cards accumulate in card stack."""

        game.state.current_player_idx = 0
        initial_stack_size = len(game.state.card_stack)

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=({game.state.get_player_state(0).get_sorted_hand()[1]}, None),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 0, play)

        assert len(game.state.card_stack) > initial_stack_size

    def test_winning_player_is_updated(self, game: Tichu):
        """Test that winning player is updated when cards are played."""

        game.state.current_player_idx = 1
        game.state.winning_player_idx = 1

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=({game.state.get_player_state(1).get_sorted_hand()[1]}, None),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, 1, play)

        assert game.state.winning_player_idx == 1

    def test_current_combination_is_set(self, game: Tichu):
        """Test that current combination is set after valid play."""

        assert game.state.current_combination is None

        with patch.object(
            game.current_player,
            "get_card_play",
            return_value=(
                {
                    game.state.get_player_state(
                        game.state.current_player_idx
                    ).get_sorted_hand()[1]
                },
                None,
            ),
        ):
            play = game.current_player.get_card_play(game.state)
            submit_decision(game, game.state.current_player_idx, play)

        assert game.state.current_combination is not None
        assert game.state.current_combination.combination_type == CombinationType.SINGLE

    @pytest.mark.parametrize(
        "table_value,wish,cards",
        [
            (14, 2, {Card(color, 2) for color in Color if color != Color.SPECIAL}),
            (2.5, 3, {Card(Color.JADE, 3)}),
        ],
    )
    def test_random_player_fulfills_wish_with_legal_move(
        self, table_value, wish, cards
    ):
        """Verify actual RandomPlayer proposals are accepted for both threshold regressions.

        Parameters:
            table_value: Rank currently on the table.
            wish: Compulsory wished rank.
            cards: Hand containing the required legal response.
        """
        game = prepared_game()
        game.state.player_states[0].hand = cards
        game.state.current_combination = Combination(
            CombinationType.SINGLE, table_value
        )
        game.state.current_wish = wish
        move = game.players[0].get_card_play(game.state)
        assert move != "pass"
        assert move[0] == cards
        submit_decision(game, 0, move)
        assert not game.state.player_states[0].hand
        assert game.state.current_wish is None

    def test_minimax_does_not_pass_on_empty_table(self):
        """Verify experimental MiniMax can search a lead without an illegal pass."""
        from tichu.players.minimax_player import MiniMax, MiniMaxPlayer

        game = prepared_game()
        player = MiniMaxPlayer("Test")
        player.set_game(0)
        _, play = player.mini_max(MiniMax.MAX, game, [game.state], depth=1)
        assert play != "pass"


class TestEndRoundScoring:
    """Tests for end_round_scoring function."""

    def test_same_team_finish_first_and_second_bonus(self, game: Tichu):
        """Test that both players from same team finishing first and second grants 200 points."""

        game.state.player_rankings = [0, 2]
        initial_team_score = game.state.scores[0]

        score_completed_round(game)

        assert game.state.scores[0] == initial_team_score + 200
        assert game.state.scores[1] == 0

    def test_tichu_bonus_first_place(self, game: Tichu):
        """Test that Tichu called and finishing first grants 100 point bonus."""

        game.state.get_player_state(0).tichu_called = True
        game.state.player_rankings = [0, 1, 2]
        game.state.get_player_state(3).hand = {
            Card(Color.JADE, 3),
            Card(Color.SWORDS, 4),
        }
        initial_team_score = game.state.scores[0]

        score_completed_round(game)

        assert game.state.scores[0] == initial_team_score + TICHU_SCORE

    def test_grand_tichu_bonus_first_place(self, game: Tichu):
        """Test that Tichu called and finishing first grants 200 point bonus."""

        game.state.get_player_state(0).grand_tichu_called = True
        game.state.player_rankings = [0, 1, 2]
        game.state.get_player_state(3).hand = {
            Card(Color.JADE, 3),
            Card(Color.SWORDS, 4),
        }
        initial_team_score = game.state.scores[0]

        score_completed_round(game)

        assert game.state.scores[0] == initial_team_score + GRAND_TICHU_SCORE

    def test_tichu_penalty_not_first_place(self, game: Tichu):
        """Test that Tichu called but not finishing first incurs 100 point penalty."""

        game.state.get_player_state(1).tichu_called = True
        game.state.player_rankings = [0, 1, 2]
        initial_team_score = game.state.scores[1]

        score_completed_round(game)

        assert game.state.scores[1] <= initial_team_score - TICHU_SCORE

    def test_card_scoring_from_opposing_player(self, game: Tichu):
        """Test that opposing player's hand cards are scored."""

        game.state.player_rankings = [0, 1, 2]
        hand_score = Card.count_card_scores(game.state.get_player_state(3).hand)
        initial_team_score = game.state.scores[0]

        score_completed_round(game)

        assert game.state.scores[0] == initial_team_score + hand_score

    def test_card_scoring_from_losing_player(self, game: Tichu):
        """Test that losing player's hand cards are scored."""

        game.state.player_rankings = [0, 1, 2]
        game.state.get_player_state(3).hand = {
            Card(Color.JADE, 3),
            Card(Color.SWORDS, 4),
        }
        game.state.get_player_state(3).card_stack = {
            Card(Color.JADE, 5),
            Card(Color.SWORDS, 10),
            DRAGON,
        }
        stack_score = Card.count_card_scores(game.state.get_player_state(3).card_stack)
        initial_team_score = game.state.scores[0]

        score_completed_round(game)

        assert game.state.scores[0] == initial_team_score + stack_score

    def test_card_stack_scoring(self, game: Tichu):
        """Test that card stacks are scored properly."""

        game.state.player_rankings = [0, 1, 2]

        test_cards = [Card(Color.PAGODE, 5), Card(Color.JADE, 10)]
        game.state.get_player_state(0).card_stack.update(test_cards)
        game.state.get_player_state(3).hand = {
            Card(Color.JADE, 3),
            Card(Color.SWORDS, 4),
        }

        initial_team_score = game.state.scores[0]
        card_score = Card.count_card_scores(test_cards)
        score_completed_round(game)

        assert game.state.scores[0] == initial_team_score + card_score

    def test_multiple_player_tichu_calls(self, game: Tichu):
        """Test scoring when multiple players called Tichu."""

        game.state.get_player_state(0).tichu_called = True
        game.state.get_player_state(1).tichu_called = True
        game.state.player_rankings = [0, 2, 3]
        game.state.get_player_state(1).hand = {
            Card(Color.JADE, 3),
            Card(Color.SWORDS, 4),
        }

        initial_team_0_score = game.state.scores[0]
        initial_team_1_score = game.state.scores[1]

        score_completed_round(game)

        assert game.state.scores[0] == initial_team_0_score + 100
        assert game.state.scores[1] == initial_team_1_score - 100

    def test_score_accumulation_across_rounds(self, game: Tichu):
        """Test that scores accumulate across multiple calls to end_round_scoring."""
        game.state.player_rankings = [0, 2]
        score_completed_round(game)
        first_round_team_0_score = game.state.scores[0]

        with (
            patch(
                "tichu.players.random_player.RandomPlayer.get_grand_tichu_play",
                return_value="pass",
            ),
            patch(
                "tichu.players.random_player.RandomPlayer.get_push_play",
                return_value={0, 1, 2},
            ),
        ):
            game.start_new_round()
        game.state.player_rankings = [1, 3]
        score_completed_round(game)

        assert (
            game.state.scores[0] == first_round_team_0_score or game.state.scores[1] > 0
        )

    def test_all_players_ranked(self, game: Tichu):
        """Test scoring when all players are ranked (3 finished, 1 remaining)."""

        game.state.player_rankings = [0, 1, 2]

        score_completed_round(game)

        assert len(game.state.scores) == 2
        assert game.state.scores[0] >= 0
        assert game.state.scores[1] >= 0

    def test_dragon_card_in_stack_scores(self, game: Tichu):
        """Test that dragon card in card stack is properly scored."""

        game.state.player_rankings = [0, 1, 2]

        game.state.get_player_state(0).card_stack.add(DRAGON)

        initial_team_score = game.state.scores[0]
        score_completed_round(game)

        assert game.state.scores[0] > initial_team_score

    def test_last_players_captured_points_are_transferred_once(self):
        """Verify last-place captured points do not remain in the original team's score."""
        game = prepared_game()
        game.state.player_rankings = [0, 1, 2]
        game.state.player_states[3].card_stack = {Card(Color.STAR, 10)}
        game.state.player_states[3].hand = {Card(Color.SWORDS, 5)}
        assert game.scoring() == [15, 0]


class TestPushCards:
    """Tests for push_cards function."""

    def test_pushed_cards_in_someone_elses_hand(self, game: Tichu):
        """Test that pushed cards are in someone else's hand."""

        original_hand_size = len(game.state.get_player_state(0).hand)

        for player_idx in range(NUM_PLAYERS):
            assert (
                len(game.state.get_player_state(player_idx).hand) == original_hand_size
            )

    def test_pushed_cards_are_valid_cards(self, game: Tichu):
        """Test that pushed cards are actual cards from the hand."""

        original_hands = [
            game.state.get_player_state(i).hand.copy() for i in range(NUM_PLAYERS)
        ]

        all_cards_before: list[Card] = []
        for hand in original_hands:
            all_cards_before.extend(hand)

        all_cards_after: list[Card] = []
        for player_idx in range(NUM_PLAYERS):
            all_cards_after.extend(game.state.get_player_state(player_idx).hand)

        assert len(all_cards_before) == len(all_cards_after)

    def test_push_rotation_player_0_to_3(self, game: Tichu):
        """Test push from player 0 goes to player 3 (left), player 2 (partner), player 1 (right)."""

        game.state.play_state = PlayState.PUSH
        card_0 = game.state.get_player_state(0).get_sorted_hand()[0]
        card_1 = game.state.get_player_state(0).get_sorted_hand()[1]
        card_2 = game.state.get_player_state(0).get_sorted_hand()[2]

        with (
            patch(
                "tichu.players.random_player.RandomPlayer.get_push_play",
                side_effect=[{0, 1, 2}, {10, 11, 12}, {10, 11, 12}, {10, 11, 12}],
            ),
        ):
            for player_idx, player in enumerate(game.players):
                card_indices = player.get_push_play(game.state)
                game.push_cards(player_idx, list(card_indices))

        player_1_received = card_2 in game.state.get_player_state(1).hand
        player_2_received = card_1 in game.state.get_player_state(2).hand
        player_3_received = card_0 in game.state.get_player_state(3).hand

        assert player_1_received
        assert player_2_received
        assert player_3_received

    def test_sequential_push_from_all_players(self, game: Tichu):
        """Test that push_cards only executes exchange when all players have selected."""
        game.state.play_state = PlayState.PUSH
        result_1 = game.push_cards(0, list({0, 1, 2}))
        assert result_1 is False

        result_2 = game.push_cards(1, list({0, 1, 2}))
        assert result_2 is False

        result_3 = game.push_cards(2, list({0, 1, 2}))
        assert result_3 is False

        result_4 = game.push_cards(3, list({0, 1, 2}))
        assert result_4 is True


class TestGreedyPlayer:
    """Verify the reusable greedy strategy independently of the web adapter."""

    @pytest.mark.parametrize(
        "cards,expected",
        [
            (
                {Card(Color.JADE, 2), Card(Color.JADE, 9), Card(Color.STAR, 9)},
                {Card(Color.JADE, 9), Card(Color.STAR, 9)},
            ),
            (
                {
                    Card(Color.JADE, 2),
                    Card(Color.STAR, 2),
                    Card(Color.JADE, 9),
                    Card(Color.STAR, 9),
                },
                {Card(Color.JADE, 2), Card(Color.STAR, 2)},
            ),
            ({PHOENIX, Card(Color.JADE, 2)}, {PHOENIX, Card(Color.JADE, 2)}),
        ],
    )
    def test_prefers_more_cards_then_lower_rank(self, cards, expected):
        """Choose the largest combination and break equal-size ties by rank.

        Parameters:
            cards: Available hand.
            expected: Preferred combination.
        """
        game = prepared_game()
        game.state.player_states[0].hand = cards
        player = GreedyPlayer()
        player.set_game(0)
        move = player.get_card_play(game.state)
        assert move[0] == expected
        submit_decision(game, 0, move)

    def test_passes_when_no_move_exists(self):
        """Pass against an unbeatable ordinary single with no bomb available."""
        game = prepared_game()
        game.state.current_combination = Combination(CombinationType.SINGLE, 14)
        player = GreedyPlayer()
        player.set_game(0)
        assert player.get_card_play(game.state) == "pass"

    def test_fulfills_a_wish_before_greedy_preference(self):
        """Respect the engine's compulsory wish instead of shedding an unrelated pair."""
        game = prepared_game()
        game.state.player_states[0].hand = {
            Card(Color.JADE, 3),
            Card(Color.JADE, 9),
            Card(Color.STAR, 9),
        }
        game.state.current_wish = 3
        player = GreedyPlayer()
        player.set_game(0)
        move = player.get_card_play(game.state)
        assert move[0] == {Card(Color.JADE, 3)}
        submit_decision(game, 0, move)

    @pytest.mark.parametrize(
        "special,table,argument",
        [
            (DRAGON, Combination(CombinationType.SINGLE, 14), 1),
            (MAH_JONG, None, 2),
        ],
    )
    def test_supplies_special_card_arguments(self, special, table, argument):
        """Supply valid decisions for Dragon and Mah Jong plays.

        Parameters:
            special: Only card in hand.
            table: Previous combination.
            argument: Expected special decision.
        """
        game = prepared_game()
        game.state.player_states[0].hand = {special}
        game.state.current_combination = table
        player = GreedyPlayer()
        player.set_game(0)
        move = player.get_card_play(game.state)
        assert move == ({special}, argument)
        submit_decision(game, 0, move)


class TestExplicitPlayStates:
    """Exercise decision ownership, phase boundaries and atomic rejection directly."""

    def test_deal_waits_for_all_four_decisions(self):
        """Keep eight-card hands until the final Grand Tichu selection arrives."""
        game = Tichu(seed=123)
        game.new_game([RandomPlayer(str(i)) for i in range(4)])
        game.start_new_round()
        assert game.state.play_state == PlayState.GRAND_TICHU
        assert [len(ps.hand) for ps in game.state.player_states] == [8] * 4
        for seat in (2, 0, 3):
            game.select_grand_tichu(seat, seat == 2)
        assert [len(ps.hand) for ps in game.state.player_states] == [8] * 4
        before = copy.deepcopy(game.state)
        with pytest.raises(InvalidPlayError):
            game.select_grand_tichu(2, False)
        assert game.state == before
        game.select_grand_tichu(1, False)
        assert game.state.play_state == PlayState.PUSH
        assert [len(ps.hand) for ps in game.state.player_states] == [14] * 4
        assert game.state.player_states[2].grand_tichu_called

    def test_ordered_exchange_is_simultaneous(self):
        """Preserve left/partner/right submission order and keep outgoing hands until all commit."""
        game = Tichu(seed=91)
        game.new_game([RandomPlayer(str(i)) for i in range(4)])
        game.start_new_round()
        for seat in range(4):
            game.select_grand_tichu(seat, False)
        before = [ps.get_sorted_hand() for ps in game.state.player_states]
        for seat in range(3):
            assert not game.push_cards(seat, [5, 1, 3])
        assert [ps.get_sorted_hand() for ps in game.state.player_states] == before
        with pytest.raises(InvalidPlayError):
            game.push_cards(0, [0, 1, 2])
        assert game.push_cards(3, [5, 1, 3])
        for sender in range(4):
            for offset, index in zip((-1, 2, 1), (5, 1, 3)):
                assert (
                    before[sender][index]
                    in game.state.player_states[(sender + offset) % 4].hand
                )
        assert game.state.play_state == PlayState.CARD_PLAY
        assert MAH_JONG in game.state.player_states[game.state.current_player_idx].hand

    @pytest.mark.parametrize(
        "method,args",
        [
            ("next_turn", (0, {MAH_JONG})),
            ("pass_turn", (0,)),
            ("call_tichu", (0,)),
            ("select_grand_tichu", (0, False)),
            ("push_cards", (0, [0, 1, 2])),
            ("select_wish", (0, None)),
            ("select_dragon_recipient", (0, 1)),
            ("end_round_scoring", ()),
        ],
    )
    def test_wrong_phase_is_atomic(self, method, args):
        """Reject every player decision before a round begins.

        Parameters:
            method: State-specific method under test.
            args: Otherwise plausible action arguments.
        """
        game = Tichu()
        game.new_game([RandomPlayer(str(i)) for i in range(4)])
        before = copy.deepcopy(game.state)
        with pytest.raises(InvalidPlayError):
            getattr(game, method)(*args)
        assert game.state == before

    def test_wish_blocks_card_actions_and_belongs_to_mahjong_player(self):
        """Do not advance the turn or allow interruptions during a pending wish."""
        game = prepared_game()
        game.state.player_states[0].hand.add(MAH_JONG)
        game.next_turn(0, {MAH_JONG})
        before = copy.deepcopy(game.state)
        for method, args in [
            ("select_wish", (1, 8)),
            ("next_turn", (1, {Card(Color.JADE, 3)})),
            ("pass_turn", (0,)),
            ("start_new_round", ()),
        ]:
            with pytest.raises(InvalidPlayError):
                getattr(game, method)(*args)
            assert game.state == before
        game.select_wish(0, None)
        assert game.state.current_player_idx == 1
        with pytest.raises(InvalidPlayError):
            game.select_wish(0, 8)

    def test_out_of_turn_bomb_ignores_unfulfilled_wish(self):
        """An interrupting bomb is legal despite another playable wished card in the hand."""
        game = prepared_game()
        bomb = {Card(color, 4) for color in Color if color != Color.SPECIAL}
        game.state.current_combination = Combination(CombinationType.SINGLE, 2)
        game.state.current_wish = 9
        game.state.current_player_idx = 1
        game.state.player_states[2].hand = bomb | {Card(Color.JADE, 9)}
        game.next_turn(2, bomb)
        assert game.state.current_wish == 9
        assert game.state.winning_player_idx == 2
        assert game.state.current_player_idx == 3

    def test_ordinary_turn_bomb_still_obeys_wish(self):
        """Keep compulsory wish enforcement for the same bomb on an ordinary turn."""
        game = prepared_game()
        bomb = {Card(color, 4) for color in Color if color != Color.SPECIAL}
        game.state.current_combination = Combination(CombinationType.SINGLE, 2)
        game.state.current_wish = 9
        game.state.player_states[0].hand = bomb | {Card(Color.JADE, 9)}
        before = copy.deepcopy(game.state)
        with pytest.raises(InvalidPlayError):
            game.next_turn(0, bomb)
        assert game.state == before

    def test_phoenix_uses_previous_combination_not_card_stack(self):
        """A stale or differently ordered trick stack cannot change the Phoenix half-step."""
        game = prepared_game()
        game.state.player_states[0].hand.add(PHOENIX)
        game.state.current_combination = Combination(CombinationType.SINGLE, 9)
        game.state.card_stack = [Card(Color.JADE, 3)]
        game.next_turn(0, {PHOENIX})
        assert game.state.current_combination.value == 9.5

    def test_bomb_beating_dragon_does_not_request_recipient(self):
        """Only a Dragon that wins the trick triggers the recipient state."""
        game = prepared_game()
        game.state.player_states[0].hand.add(DRAGON)
        bomb = {Card(color, 4) for color in Color if color != Color.SPECIAL}
        game.state.player_states[2].hand = bomb | {Card(Color.JADE, 9)}
        game.next_turn(0, {DRAGON})
        game.next_turn(2, bomb)
        for seat in (3, 0, 1):
            game.pass_turn(seat)
        assert game.state.play_state == PlayState.CARD_PLAY
        assert DRAGON in game.state.player_states[2].card_stack

    def test_last_play_dragon_waits_before_scoring(self):
        """A third-place Dragon is awarded before the completed round can be scored."""
        game = prepared_game()
        game.state.player_rankings = [0, 1]
        game.state.player_states[0].hand.clear()
        game.state.player_states[1].hand.clear()
        game.state.player_states[2].hand = {DRAGON}
        game.state.current_player_idx = 2
        game.next_turn(2, {DRAGON})
        assert game.state.play_state == PlayState.DRAGON
        with pytest.raises(InvalidPlayError):
            game.end_round_scoring()
        with pytest.raises(InvalidPlayError):
            game.select_dragon_recipient(0, 3)
        game.select_dragon_recipient(2, 3)
        assert game.state.play_state == PlayState.ROUND_END
        assert DRAGON in game.state.player_states[3].card_stack
        game.end_round_scoring()
        before = game.state.scores[:]
        with pytest.raises(InvalidPlayError):
            game.end_round_scoring()
        assert game.state.scores == before
        game.start_new_round()
        assert game.state.play_state == PlayState.GRAND_TICHU
        assert game.state.scores == before

    def test_driver_completes_setup_without_blocking(self):
        """The synchronous strategy driver submits one explicit decision per call."""
        from tichu.players.driver import advance_player

        game = Tichu(seed=41)
        game.new_game([RandomPlayer(str(i)) for i in range(4)])
        game.start_new_round()
        for _ in range(8):
            advance_player(game)
        assert game.state.play_state == PlayState.CARD_PLAY

    @pytest.mark.parametrize("legacy", ["pass", "tichu", ({MAH_JONG}, None), set()])
    def test_next_turn_accepts_only_nonempty_card_sets(self, legacy):
        """Reject old overloaded commands at the new card-only entry point.

        Parameters:
            legacy: Invalid string, tuple or empty play.
        """
        game = prepared_game()
        before = copy.deepcopy(game.state)
        with pytest.raises(InvalidPlayError):
            game.next_turn(0, legacy)
        assert game.state == before


class TestEngineMoveQueries:
    """Keep UI choices, bot candidates and authoritative rules consistent."""

    def test_phoenix_always_uses_strongest_straight(self):
        """Resolve the ambiguous example as a seven-high straight without a choice prompt."""
        game = prepared_game()
        cards = {PHOENIX, *(Card(Color.JADE, rank) for rank in range(3, 7))}
        game.state.player_states[0].hand = cards | {DRAGON}
        self_options = game.legal_plays(0)
        assert cards in self_options
        game.next_turn(0, cards)
        assert game.state.current_combination.value == 7
        assert (
            game.state.current_combination.combination_type == CombinationType.STRAIGHT
        )
        assert game.state.play_state == PlayState.CARD_PLAY

    def test_phoenix_never_uses_its_sentinel_rank_for_straights(self):
        """An extended straight resolves to its strongest ordinary high card."""
        cards = [PHOENIX, *(Card(Color.JADE, rank) for rank in range(3, 8))]
        assert Combination.from_cards(cards).value == 8

    @pytest.mark.parametrize(
        "cards",
        [
            [MAH_JONG, PHOENIX],
            [DOG, PHOENIX],
            [DRAGON, PHOENIX],
            [PHOENIX, Card(Color.JADE, 2), Card(Color.STAR, 2), Card(Color.SWORDS, 2)],
        ],
    )
    def test_phoenix_cannot_substitute_specials_or_form_bombs(self, cards):
        """Disallow special-card pairs and Phoenix-assisted bombs.

        Parameters:
            cards: Invalid special-card combination.
        """
        assert Combination.from_cards(cards) is None

    def test_phoenix_contextual_single(self):
        """Use contextual half-ranks and never allow Phoenix above Dragon."""
        assert Combination.from_cards([PHOENIX]).value == 1.5
        assert (
            Combination.from_cards(
                [PHOENIX], Combination(CombinationType.SINGLE, 9)
            ).value
            == 9.5
        )
        assert (
            Combination.from_cards([PHOENIX], Combination(CombinationType.SINGLE, 100))
            is None
        )

    def test_longer_straight_bomb_beats_higher_shorter_one(self):
        """Query engine bomb interruptions using length before high-card rank."""
        game = prepared_game()
        cards = {Card(Color.JADE, rank) for rank in range(2, 8)}
        game.state.player_states[2].hand = cards
        game.state.current_combination = Combination(
            CombinationType.STRAIGHT_BOMB, 14, 5
        )
        assert cards in game.legal_plays(2)
        game.next_turn(2, cards)

    def test_actions_follow_pending_decision_ownership(self):
        """Expose wish decisions only to their owner and forbid all other plays meanwhile."""
        game = prepared_game()
        game.state.player_states[0].hand.add(MAH_JONG)
        assert game.available_actions(0) == ["play"]
        assert game.available_actions(1) == []
        game.next_turn(0, {MAH_JONG})
        assert game.available_actions(0) == ["wish"]
        for seat in (1, 2, 3):
            assert game.available_actions(seat) == []
            assert game.legal_plays(seat) == []
        game.select_wish(0, None)
        assert "play" in game.available_actions(1)
        assert "pass" in game.available_actions(1)

    def test_actions_and_moves_share_wish_enforcement(self):
        """Never offer passing or a non-wish ordinary play when the wish is playable."""
        game = prepared_game()
        wished = Card(Color.JADE, 9)
        game.state.player_states[0].hand = {wished, Card(Color.STAR, 10)}
        game.state.current_combination = Combination(CombinationType.SINGLE, 8)
        game.state.current_wish = 9
        before = copy.deepcopy(game.state)
        assert game.legal_plays(0) == [{wished}]
        assert "pass" not in game.available_actions(0)
        assert game.state == before

    def test_every_queried_small_hand_play_is_accepted(self):
        """The same canonical classifier validates each returned card set."""
        game = prepared_game()
        game.state.player_states[0].hand = {
            PHOENIX,
            *(Card(Color.JADE, rank) for rank in range(3, 9)),
        }
        for cards in game.legal_plays(0):
            candidate = Tichu.from_state(game.state)
            candidate.next_turn(0, cards)
            assert candidate.state.current_combination == Combination.from_cards(
                list(cards)
            )
