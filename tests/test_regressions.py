"""Regression tests for equality, probability, deck accounting and human input."""

from unittest.mock import patch

import pytest

from tichu.card import DOG, Card, Color, build_full_deck
from tichu.combination import Combination, CombinationType
from tichu.players.human_player import HumanPlayer
from tichu.players.random_player import RandomPlayer
from tichu.probabilities import (
    get_combined_probability_for_combinations,
    get_probability_for_combination,
    get_probability_for_combination_excluding_others,
)
from tichu.states.tichu_state import PlayState
from tichu.tichu import Tichu


def all_cards(game: Tichu) -> list[Card]:
    """Return every card still held by a hand or a trick pile."""
    cards = [card for player in game.state.player_states for card in player.hand]
    cards += [card for player in game.state.player_states for card in player.card_stack]
    return cards + list(game.state.card_stack)


class TestEquality:
    def test_card_equality_with_foreign_types_is_false(self):
        card = Card(Color.JADE, 5)
        assert (card == None) is False
        assert (card == "Jade 5") is False
        assert (card == 5) is False
        assert (card != None) is True
        assert (card in [None]) is False

    def test_equal_cards_stay_equal_and_hash_together(self):
        first = Card(Color.JADE, 5)
        second = Card(Color.JADE, 5)
        assert first == second
        assert {first, second} == {first}

    def test_combination_equality_with_foreign_types_is_false(self):
        combination = Combination(CombinationType.SINGLE, 5)
        assert (combination == None) is False
        assert (combination == "SINGLE") is False
        assert (combination == 5) is False
        assert combination != object()
        assert combination == Combination(CombinationType.SINGLE, 5)


class TestProbabilityGuards:
    def test_impossible_hand_sizes_return_zero(self):
        target = Card(Color.JADE, 2)
        remaining = {target, Card(Color.SWORDS, 3), Card(Color.PAGODE, 4)}
        play = {target}

        assert get_probability_for_combination(remaining, 4, play) == 0
        assert get_probability_for_combination(remaining, -1, play) == 0
        assert get_probability_for_combination(remaining, 2, play) == pytest.approx(
            2 / 3
        )
        assert get_combined_probability_for_combinations(remaining, 4, [play]) == 0

    def test_excluding_impossible_event_returns_zero(self):
        card = Card(Color.JADE, 2)
        assert (
            get_probability_for_combination_excluding_others(
                {card}, 1, {card}, [{card}]
            )
            == 0
        )

    def test_conditional_probability_matches_the_definition(self):
        target = Card(Color.JADE, 2)
        other = Card(Color.SWORDS, 3)
        remaining = {target, other, Card(Color.PAGODE, 4), Card(Color.STAR, 5)}
        probability = get_probability_for_combination_excluding_others(
            remaining, 2, {target}, [{other}]
        )
        # P(target) = 1/2, P(target and other) = 1/6, P(not other) = 1/2.
        assert probability == pytest.approx((0.5 - 1 / 6) / 0.5)


class TestRulesLookup:
    def test_llm_player_finds_the_rules_from_a_source_checkout(self):
        from tichu.players.llm_player import rules_path

        path = rules_path()
        assert path.is_file()
        assert "Tichu" in path.read_text(encoding="utf-8")


class TestDeckAccounting:
    def test_dog_stays_attached_to_its_owner(self):
        game = Tichu(seed=11)
        game.new_game([RandomPlayer(str(seat)) for seat in range(4)])
        game.start_new_round()
        for seat in range(4):
            game.select_grand_tichu(seat, False)
        game.state.play_state = PlayState.CARD_PLAY
        holder = next(
            seat
            for seat, player in enumerate(game.state.player_states)
            if DOG in player.hand
        )
        game.state.current_player_idx = holder
        game.state.winning_player_idx = holder

        assert len(all_cards(game)) == 56
        game.next_turn(holder, {DOG})

        assert DOG in game.state.player_states[holder].card_stack
        assert len(all_cards(game)) == 56
        assert len(set(all_cards(game))) == 56
        assert game.state.current_player_idx == (holder + 2) % 4


def human_game() -> tuple[Tichu, HumanPlayer]:
    """Create a game with fourteen known cards in seat zero's hand."""
    game = Tichu(seed=2)
    game.new_game([RandomPlayer(str(seat)) for seat in range(4)])
    game.state.play_state = PlayState.CARD_PLAY
    game.state.player_states[0].hand = set(build_full_deck()[:14])
    player = HumanPlayer("human")
    player.set_game(0)
    return game, player


class TestHumanInput:
    def test_out_of_range_index_is_reprompted(self):
        game, player = human_game()
        sorted_hand = game.state.player_states[0].get_sorted_hand()
        with patch.object(HumanPlayer, "_get_input", side_effect=["99", "0"]):
            cards, argument = player.get_card_play(game.state)

        assert cards == {sorted_hand[0]}
        assert argument is None

    def test_negative_index_cannot_select_from_the_end(self):
        game, player = human_game()
        sorted_hand = game.state.player_states[0].get_sorted_hand()
        with patch.object(HumanPlayer, "_get_input", side_effect=["-1", "0"]):
            cards, _ = player.get_card_play(game.state)

        assert cards == {sorted_hand[0]}
        assert sorted_hand[-1] not in cards

    def test_duplicate_indices_are_reprompted(self):
        game, player = human_game()
        with patch.object(HumanPlayer, "_get_input", side_effect=["0,0", "0,1"]):
            cards, _ = player.get_card_play(game.state)

        assert len(cards) == 2

    def test_non_numeric_input_is_reprompted(self):
        game, player = human_game()
        with patch.object(HumanPlayer, "_get_input", side_effect=["nope", "pass"]):
            assert player.get_card_play(game.state) == "pass"

    def test_push_requires_three_distinct_indices(self):
        game, player = human_game()
        with patch.object(HumanPlayer, "_get_input", side_effect=["0,0,1", "0,1,2"]):
            assert player.get_push_play(game.state) == [0, 1, 2]

    def test_dragon_recipient_must_be_an_opponent(self):
        game, player = human_game()
        with patch.object(HumanPlayer, "_get_input", side_effect=["0", "1"]):
            assert player.get_dragon_recipient(game.state) == 1

    def test_empty_wish_means_no_wish(self):
        game, player = human_game()
        with patch.object(HumanPlayer, "_get_input", return_value=""):
            assert player.get_wish(game.state) is None

    def test_wish_rejects_a_special_value(self):
        game, player = human_game()
        with patch.object(HumanPlayer, "_get_input", side_effect=["50", "14"]):
            assert player.get_wish(game.state) == 14
