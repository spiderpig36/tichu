# tichu

[![PyPI - Version](https://img.shields.io/pypi/v/tichu.svg)](https://pypi.org/project/tichu)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/tichu.svg)](https://pypi.org/project/tichu)

-----

## Table of Contents

- [Installation](#installation)
- [License](#license)

## Installation

```console
pip install tichu
```

## Computer players

`RandomPlayer` chooses from the engine's generated moves at random.
`GreedyPlayer` chooses the move that sheds the most cards, preferring a lower
combination rank when sizes match. It inherits RandomPlayer's Grand Tichu and
exchange setup decisions. Both expose the same `get_card_play(state)` interface.

```python
from tichu.players.greedy_player import GreedyPlayer

player = GreedyPlayer("Greedy")
player.set_game(0)
```

## License

`tichu` is distributed under the terms of the [MIT](https://spdx.org/licenses/MIT.html) license.

## Explicit play states

The engine never prompts for input. `game.state.play_state` identifies the next
accepted decision, and `decision_player_idx` identifies the owner of a pending
wish or Dragon decision. All action methods reject the wrong state before
changing the game.

| State | Accepted decisions |
| --- | --- |
| `READY` | `start_new_round()` |
| `GRAND_TICHU` | `select_grand_tichu(player_idx, call: bool)` for each seat |
| `PUSH` | `push_cards(player_idx, [left_index, partner_index, right_index])`; `call_tichu(player_idx)` |
| `CARD_PLAY` | `next_turn(player_idx, cards: set[Card])`, `pass_turn(player_idx)`, `call_tichu(player_idx)` |
| `WISH` | `select_wish(player_idx, rank)`; `None` means no wish |
| `DRAGON` | `select_dragon_recipient(player_idx, opponent_idx)` |
| `ROUND_END` | `end_round_scoring()` once, then `start_new_round()` |
| `ENDED` | Start another game with `new_game(players)` |

A new round deals eight cards to each player and waits for all four Grand Tichu
decisions before dealing the remaining six. Exchanges preserve the submitted
left/partner/right order and do not change anyone's hand until all four have
submitted. Indices refer to each player's sorted hand.

Playing Mah Jong, including within a straight, enters `WISH` before the next
turn. Playing Dragon does not request a recipient immediately: `DRAGON` is
entered only if that Dragon wins the trick. A bomb that beats it wins normally.
An out-of-turn bomb is exempt from compulsory wish enforcement; ordinary turns
still must fulfill a playable wish. Pending wish and Dragon decisions must be
resolved before further card actions.

`next_turn()` no longer accepts the old `(cards, argument)` tuples or the strings
`"pass"` and `"tichu"`. Existing strategy proposals are translated by
`players.driver.apply_card_decision()`. `players.driver.advance_player()` drives
one state-specific decision for synchronous clients, asking `get_wish()` and
`get_dragon_recipient()` only in their respective states. Human exchanges now
return ordered lists rather than sets. The web backend delegates its gameplay lifecycle to this API.


### Legal move queries and Phoenix resolution

`game.legal_plays(player_idx)` returns card sets accepted on the ordinary turn or
as out-of-turn bombs. `game.available_actions(player_idx)` returns the decisions
available in the current state. These queries do not mutate the game.

`Combination.from_cards(cards, previous=None)` automatically selects the strongest
valid interpretation. For `3, 4, 5, 6, Phoenix`, Phoenix represents seven; no
interpretation argument or selection UI is required. Phoenix singles use the
previous combination's value plus one half, or 1.5 on an empty table, and cannot
beat Dragon. `Combination.possible_plays()` shares this classifier with engine
validation and computer players. Normal hands use cached subset enumeration;
expanded simulation hands retain the existing structured candidate generator.

## Python package releases

Push a stable tag such as `v0.0.1` to publish Python package version `0.0.1`.
`.github/workflows/release.yml` builds and tests the installed wheel, publishes
the wheel and source distribution in a GitHub Release, and deploys the complete
package index to <https://spiderpig36.github.io/tichu/simple/> using GitHub Pages.
The release contains checksums and `release.json` metadata. Published package
files are immutable; fixes use a new tag. Branch pushes and pull requests run
checks without publishing a release.

The web app consumes the package through a normal Python version requirement
and its lockfile. Engine releases do not modify the web repository or trigger a
web deployment. Publishing uses short-lived GitHub Actions credentials and Pages
OIDC; no cross-repository SSH key is required. Release workflow generation is
maintained in the private infrastructure repository.
