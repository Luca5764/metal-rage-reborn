# Practice bot framework

A standalone Python practice NPC toolkit for MetalRage. Python 3.10 or newer.

- Generic AI_Alpha through AI_Zulu roster with bot count and team selection.
- Eight roles and host-supplied chassis IDs.
- Graph routing and discrete occupancy avoidance.
- Server-side tactical intent policy and rule fallback.
- Per-chassis top-ten-percent expert imitation with equal contributor voting.
- Local policy training, versioned model storage, and decision requests.

## Roster example

```python
from mr_ai import BotPool

pool = BotPool({"sniper": (1, 2)})
bots = pool.add(count=2, team="auto", role="sniper", chassis_id=2)
```

The example uses synthetic chassis IDs. Supply the actual chassis catalog
through the host adapter.

## Server learning

See [ELITE_TRAINING.md](ELITE_TRAINING.md) for the per-chassis training
pipeline and version-two decision interface.
[SERVER_INTEGRATION.md](SERVER_INTEGRATION.md) describes the practice
service contract and the version-one role policy.

## Tests

```sh
python -B -m unittest -v
```
