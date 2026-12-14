# Practice server integration

The practice host provides the authorized game observation, chassis catalog,
navigation graph, session state, and execution adapter. The policy service
returns one of five abstract tactical intents: advance, engage, hold, retreat,
or support. The host translates the intent into permitted game behavior.

The server keeps approved match summaries and policy files in private storage.
The version-two per-chassis pipeline is documented in
[ELITE_TRAINING.md](ELITE_TRAINING.md).

## Version-one role policy

Use the role-level count-based policy when a host explicitly selects that
protocol. Each JSONL training row contains state, action, and count:

```json
{"state":{"role":"assault","health_band":2,"enemy_band":1,"ally_needs_repair":false,"objective_pending":true},"action":"hold","count":20}
```

The state uses one of eight roles, health bands 0 through 2, enemy bands
0 (none visible), 1 (close), or 2 (far), and two boolean fields.
The host defines health/distance thresholds consistently across collection
and serving. Engage requires a visible enemy. Support requires a repair
role and a nearby ally needing repair.

```sh
python -B train_server.py approved_aggregates.jsonl new_policy.json
```

```python
from brain_bridge import ServerBrain, choose_intent
from train_server import load_model

brain = ServerBrain(load_model("new_policy.json"))

def request(message):
    return brain.handle(message, authorized_practice=True)

state = dict(role="assault", health_band=2, enemy_band=1,
             ally_needs_repair=False, objective_pending=True)
intent = choose_intent(state, tick=4, transport=request, practice=True)
```

This example uses an in-process transport. Supply an authenticated,
deadline-bounded transport from the host service. Derive practice
authorization from trusted session state, bind replies to the correct
bot/session, enforce observation validity and rate limits, and map game
time to a monotonic tick. Invalid, stale or unavailable replies use the
rule policy. Use pooled approved data, keep models and datasets server-local,
and evaluate on disjoint held-out matches before deployment.
