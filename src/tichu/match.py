"""Headless match runner: play complete games without the Textual interface."""

import argparse
import json
import random
import sys
from dataclasses import dataclass, field

from tichu import NUM_PLAYERS
from tichu.players.driver import advance_player
from tichu.players.greedy_player import GreedyPlayer
from tichu.players.minimax_player import MiniMaxPlayer
from tichu.players.player import Player
from tichu.players.random_player import RandomPlayer
from tichu.states.tichu_state import PlayState
from tichu.tichu import Tichu

PLAYER_TYPES = ("random", "greedy", "minimax")
DEFAULT_MAX_ROUNDS = 200
DEFAULT_MAX_DECISIONS_PER_ROUND = 100_000


class MatchError(RuntimeError):
    """Raised when a simulated match cannot make progress."""


@dataclass
class MatchResult:
    """Final state of one simulated match.

    Parameters:
        scores: Accumulated team scores at the end of the match.
        winner: Winning team index, or None for a draw.
        rounds: Number of rounds played.
        round_scores: Score deltas awarded in each round.
    """

    scores: list[int]
    winner: int | None
    rounds: int
    round_scores: list[list[int]] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Return a JSON-serialisable representation."""
        return {
            "scores": list(self.scores),
            "winner": self.winner,
            "rounds": self.rounds,
            "round_scores": [list(scores) for scores in self.round_scores],
        }


def build_players(
    specs: list[str], seed: int | None = None, bets: bool = True
) -> list[Player]:
    """Create one strategy per seat from short type names.

    Parameters:
        specs: Four entries chosen from ``random``, ``greedy`` and ``minimax``.
        seed: Optional base seed for per-seat random sources.
        bets: Whether strategies may call Grand Tichu.
    Returns:
        Strategies in seat order.
    Raises:
        ValueError: The seat count or a type name is invalid.
    """
    if len(specs) != NUM_PLAYERS:
        raise ValueError(f"Exactly {NUM_PLAYERS} seats are required, got {len(specs)}.")
    players: list[Player] = []
    for seat, spec in enumerate(specs):
        kind = spec.strip().lower()
        if kind not in PLAYER_TYPES:
            choices = ", ".join(PLAYER_TYPES)
            raise ValueError(f"Unknown player type {spec!r}; choose from {choices}.")
        rng = random.Random(seed * NUM_PLAYERS + seat) if seed is not None else None
        name = f"{kind}-{seat}"
        if kind == "random":
            players.append(RandomPlayer(name, rng=rng, bets=bets))
        elif kind == "greedy":
            players.append(GreedyPlayer(name, rng=rng, bets=bets))
        else:
            players.append(MiniMaxPlayer(name, rng=rng, bets=bets))
    return players


def play_round(
    game: Tichu, max_decisions: int = DEFAULT_MAX_DECISIONS_PER_ROUND
) -> list[int]:
    """Drive one round to scoring and return the score delta for each team.

    Parameters:
        game: Game whose current round has not started yet.
        max_decisions: Safety bound on engine decisions in this round.
    Returns:
        Points added to team 0 and team 1 in this round.
    Raises:
        MatchError: The round stalls, ends unexpectedly or exceeds the bound.
        InvalidPlayError: A strategy proposes an illegal decision.
    """
    if max_decisions < 1:
        raise ValueError("max_decisions must be at least one.")
    game.start_new_round()
    starting_scores = list(game.state.scores)
    decisions = 0
    while game.state.play_state != PlayState.ROUND_END:
        if game.state.play_state == PlayState.ENDED:
            raise MatchError("Round ended without reaching the scoring state.")
        decisions += 1
        if decisions > max_decisions:
            raise MatchError(
                f"Round {game.state.current_round} did not finish within "
                f"{max_decisions} decisions (state {game.state.play_state})."
            )
        advance_player(game)
    game.end_round_scoring()
    return [
        after - before
        for before, after in zip(starting_scores, game.state.scores, strict=True)
    ]


def play_match(
    players: list[Player],
    goal_score: int = 1000,
    seed: int | None = None,
    max_rounds: int = DEFAULT_MAX_ROUNDS,
    max_decisions_per_round: int = DEFAULT_MAX_DECISIONS_PER_ROUND,
) -> MatchResult:
    """Play rounds until a team reaches ``goal_score`` with a non-tied score.

    Parameters:
        players: Four strategies in seat order.
        goal_score: Score that ends the match when one team leads.
        seed: Shuffle seed for the deck and the base for per-seat RNGs.
        max_rounds: Safety bound on the number of rounds.
        max_decisions_per_round: Safety bound passed to :func:`play_round`.
    Returns:
        The final scores, winner and per-round deltas.
    Raises:
        ValueError: Invalid player count, goal or round bound.
        MatchError: The match cannot finish inside the bounds.
    """
    if len(players) != NUM_PLAYERS:
        raise ValueError(f"Exactly {NUM_PLAYERS} players are required.")
    if goal_score < 1:
        raise ValueError("goal_score must be at least one.")
    if max_rounds < 1:
        raise ValueError("max_rounds must be at least one.")
    game = Tichu(goal_score=goal_score, seed=seed)
    game.new_game(players)
    round_scores: list[list[int]] = []
    while game.state.play_state != PlayState.ENDED:
        if len(round_scores) >= max_rounds:
            raise MatchError(
                f"Match did not reach {goal_score} points within {max_rounds} "
                f"round(s) (scores {game.state.scores})."
            )
        round_scores.append(
            play_round(game, max_decisions=max_decisions_per_round)
        )
    scores = list(game.state.scores)
    if scores[0] == scores[1]:
        winner = None
    else:
        winner = 0 if scores[0] > scores[1] else 1
    return MatchResult(
        scores=scores,
        winner=winner,
        rounds=len(round_scores),
        round_scores=round_scores,
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tichu-sim",
        description=(
            "Play complete Tichu matches headlessly. Useful for strategy "
            "experiments and regression games."
        ),
    )
    parser.add_argument(
        "--games", type=int, default=1, help="number of matches to play (default: 1)"
    )
    parser.add_argument(
        "--players",
        default="random,greedy,random,greedy",
        metavar="SEATS",
        help=(
            "four comma separated strategies from random, greedy, minimax "
            "(default: random,greedy,random,greedy; minimax is experimental and slow)"
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="base seed for reproducible deck order and strategy decisions",
    )
    parser.add_argument(
        "--goal", type=int, default=1000, help="winning score (default: 1000)"
    )
    parser.add_argument(
        "--bets",
        action="store_true",
        help=(
            "allow Grand Tichu calls (random callers lose most bets, so matches "
            "often miss the target score; disabled by default)"
        ),
    )
    parser.add_argument(
        "--json", action="store_true", help="print machine-readable JSON"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the headless match CLI.

    Parameters:
        argv: Command line arguments, defaulting to ``sys.argv[1:]``.
    Returns:
        Process exit status: 0 on success, 2 for invalid arguments or strategies.
    """
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.games < 1:
        parser.error("--games must be at least one.")
    if args.goal < 1:
        parser.error("--goal must be at least one.")
    specs = [part.strip().lower() for part in args.players.split(",")]
    if len(specs) != NUM_PLAYERS:
        parser.error(f"--players needs exactly {NUM_PLAYERS} comma separated seats.")
    unknown = sorted(set(specs) - set(PLAYER_TYPES))
    if unknown:
        parser.error(
            f"unknown player type(s): {', '.join(unknown)}; "
            f"choose from {', '.join(PLAYER_TYPES)}."
        )

    results: list[MatchResult] = []
    for game_number in range(args.games):
        game_seed = None if args.seed is None else args.seed + game_number
        players = build_players(specs, seed=game_seed, bets=args.bets)
        try:
            result = play_match(players, goal_score=args.goal, seed=game_seed)
        except (MatchError, ValueError) as error:
            print(f"game {game_number + 1}: failed: {error}", file=sys.stderr)
            return 1
        results.append(result)
        if not args.json:
            winner = "draw" if result.winner is None else f"team {result.winner}"
            print(
                f"game {game_number + 1}: team 0 {result.scores[0]} - "
                f"team 1 {result.scores[1]} | {result.rounds} rounds | "
                f"winner: {winner}"
            )

    team_wins = [0, 0]
    ties = 0
    for result in results:
        if result.winner is None:
            ties += 1
        else:
            team_wins[result.winner] += 1
    summary = {
        "games": len(results),
        "team_wins": team_wins,
        "ties": ties,
        "average_rounds": (
            sum(result.rounds for result in results) / len(results) if results else 0
        ),
    }
    if args.json:
        print(
            json.dumps(
                {
                    "games": [result.to_dict() for result in results],
                    "summary": summary,
                },
                indent=2,
            )
        )
    else:
        print(
            f"summary: team 0 won {team_wins[0]}, team 1 won {team_wins[1]}, "
            f"{ties} draws; {summary['average_rounds']:.1f} rounds on average"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
