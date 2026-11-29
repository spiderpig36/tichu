"""Tests for the headless match runner."""

import json
from unittest.mock import patch

import pytest

from tichu import NUM_PLAYERS
from tichu.match import MatchError, build_players, main, play_match, play_round
from tichu.players.greedy_player import GreedyPlayer
from tichu.players.random_player import RandomPlayer
from tichu.tichu import InvalidPlayError, Tichu


def make_game(seed: int = 1, goal: int = 100) -> Tichu:
    """Create a scored game whose players never call Grand Tichu."""
    game = Tichu(goal_score=goal, seed=seed)
    game.new_game(build_players(["random"] * NUM_PLAYERS, seed=seed, bets=False))
    return game


class TestBuildPlayers:
    def test_builds_one_strategy_per_seat(self):
        players = build_players(["random", "greedy", " Random ", "greedy"], seed=3)
        assert [type(player) for player in players] == [
            RandomPlayer,
            GreedyPlayer,
            RandomPlayer,
            GreedyPlayer,
        ]
        assert [player.name for player in players] == [
            "random-0",
            "greedy-1",
            "random-2",
            "greedy-3",
        ]

    def test_rejects_wrong_seat_count(self):
        with pytest.raises(ValueError, match="Exactly 4 seats"):
            build_players(["random", "greedy"])

    def test_rejects_unknown_strategy(self):
        with pytest.raises(ValueError, match="Unknown player type 'wizard'"):
            build_players(["random", "greedy", "random", "wizard"])


class TestPlayRound:
    def test_returns_delta_and_scores_the_round_once(self):
        game = make_game(seed=4)
        delta = play_round(game)

        assert game.state.scores == delta
        assert len(delta) == 2
        assert game.state.round_scored is True
        with pytest.raises(InvalidPlayError):
            game.end_round_scoring()

    def test_rejects_a_non_positive_decision_budget(self):
        with pytest.raises(ValueError, match="max_decisions"):
            play_round(make_game(), max_decisions=0)

    def test_raises_when_a_round_makes_no_progress(self):
        game = make_game(seed=5)
        with (
            patch("tichu.match.advance_player", return_value=None),
            pytest.raises(MatchError, match="did not finish"),
        ):
            play_round(game, max_decisions=3)


class TestPlayMatch:
    def test_reaches_the_goal_and_matches_round_deltas(self):
        players = build_players(["greedy"] * NUM_PLAYERS, seed=8, bets=False)
        result = play_match(players, goal_score=100, seed=8)

        assert max(result.scores) >= 100
        assert result.scores[0] != result.scores[1]
        assert result.winner == (0 if result.scores[0] > result.scores[1] else 1)
        assert result.rounds == len(result.round_scores)
        totals = [sum(delta[team] for delta in result.round_scores) for team in (0, 1)]
        assert totals == result.scores

    def test_same_seed_replays_the_same_match(self):
        first = play_match(
            build_players(["random"] * NUM_PLAYERS, seed=21, bets=False),
            goal_score=100,
            seed=21,
        )
        second = play_match(
            build_players(["random"] * NUM_PLAYERS, seed=21, bets=False),
            goal_score=100,
            seed=21,
        )
        assert first.to_dict() == second.to_dict()

    def test_different_seeds_produce_different_matches(self):
        first = play_match(
            build_players(["random"] * NUM_PLAYERS, seed=21, bets=False),
            goal_score=100,
            seed=21,
        )
        second = play_match(
            build_players(["random"] * NUM_PLAYERS, seed=22, bets=False),
            goal_score=100,
            seed=22,
        )
        assert first.to_dict() != second.to_dict()

    def test_rejects_invalid_settings(self):
        players = build_players(["random"] * NUM_PLAYERS, seed=1)
        with pytest.raises(ValueError, match="Exactly 4 players"):
            play_match(players[:3])
        with pytest.raises(ValueError, match="goal_score"):
            play_match(players, goal_score=0)
        with pytest.raises(ValueError, match="max_rounds"):
            play_match(players, max_rounds=0)

    def test_reports_a_match_that_cannot_finish(self):
        players = build_players(["greedy"] * NUM_PLAYERS, seed=9, bets=False)
        with pytest.raises(MatchError, match="within 1 round"):
            play_match(players, goal_score=1000, seed=9, max_rounds=1)


class TestCli:
    def test_json_output_is_machine_readable(self, capsys):
        status = main(
            [
                "--games",
                "1",
                "--goal",
                "100",
                "--seed",
                "3",
                "--players",
                "greedy,greedy,greedy,greedy",
                "--json",
            ]
        )
        payload = json.loads(capsys.readouterr().out)

        assert status == 0
        assert payload["summary"]["games"] == 1
        assert len(payload["games"]) == 1
        game = payload["games"][0]
        assert set(game) == {"scores", "winner", "rounds", "round_scores"}
        assert sum(payload["summary"]["team_wins"]) + payload["summary"]["ties"] == 1

    def test_human_readable_output_names_the_winner(self, capsys):
        status = main(
            ["--games", "1", "--goal", "100", "--seed", "4",
             "--players", "greedy,greedy,greedy,greedy"]
        )
        output = capsys.readouterr().out

        assert status == 0
        assert "winner: team" in output
        assert "summary:" in output

    @pytest.mark.parametrize(
        "args",
        [
            ["--games", "0"],
            ["--goal", "0"],
            ["--players", "random,greedy"],
            ["--players", "random,random,random,wizard"],
        ],
    )
    def test_invalid_arguments_exit_with_a_usage_error(self, args):
        with pytest.raises(SystemExit) as error:
            main(args)
        assert error.value.code == 2
