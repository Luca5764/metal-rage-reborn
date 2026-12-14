# Per-chassis expert imitation (version 2)

## Server-local data contract

Supply one JSONL row per contributor, match and chassis. The adapter assigns
temporary integer contributor and match keys within the private training
snapshot, and maps each chassis to its actual role. The UTC date is canonical
YYYY-MM-DD. Score is an integer in [-1000000, 1000000] representing a
comparable per-match performance measure for that chassis, normalized by the
operator for patch, mode, opposition, play duration and role. For example,
repair contribution is relevant for a repair chassis and objective damage
for a demolition chassis. Define the scoring rule before evaluation.

Set approved to true only for eligible, authorized human-play records from
the selected population and comparable match conditions. Verify record
provenance, permitted data use, and unique contributors upstream. Decisions
are grouped state/action counts for the match. All fields are allowlisted.

Synthetic example:

```json
{"contributor":1,"match":1,"day":"2026-01-01","approved":true,"chassis_id":11,"score":80,"decisions":[{"state":{"role":"assault","health_band":2,"enemy_band":1,"ally_needs_repair":false,"objective_pending":true},"action":"hold","count":20}]}
```

## Cohort selection and fitting

- Use the inclusive 90-day window ending at the explicit as-of date.
- Require at least 30 approved distinct matches per contributor and chassis.
- Rank by mean match score within each chassis. Select floor(N / 10) of
  eligible contributors. When a tie crosses the cutoff, exclude the entire
  boundary tie group. Require at least five selected contributors.
- Pool each expert's actions within each observation. Each expert casts
  exactly one vote for their uniquely most frequent action; tied experts
  abstain. The uniquely winning action must receive at least five distinct
  expert votes. This limits the influence of high-volume contributors.
- Learn a separate policy cell for each chassis and observation. Sparse,
  tied or unfamiliar cells use the existing role rule fallback.

Keep the temporary keys, match records and fitted policy on the server;
the model contains only chassis, discrete state, chosen action and aggregate
support. Minimum support is a data quality safeguard. Review data permissions
and reidentification risk, separate ranking/training from held-out evaluation,
and compare the learned policy to the rule baseline and an all-player
training baseline in separate matches before activation.

## Train and serve

```sh
python -B elite_policy.py approved_matches.jsonl new_elite_policy.json --as-of 2026-01-01
```

The trainer creates a new policy file. Use a separately validated snapshot
for deployment. The version-two request and response both carry the chassis
ID and tick so the host can select the correct policy.

```python
from elite_policy import EliteBrain, load_elite_model, choose_chassis_intent

brain = EliteBrain(load_elite_model("new_elite_policy.json"))

def request(message):
    return brain.handle(message, authorized_practice=True)

state = dict(role="assault", health_band=2, enemy_band=1,
             ally_needs_repair=False, objective_pending=True)
intent = choose_chassis_intent(
    state, chassis_id=11, tick=4, transport=request, practice=True
)
```

Use the host transport and trusted practice-session authorization described
in [SERVER_INTEGRATION.md](SERVER_INTEGRATION.md).
The JSON policy stores a distinct-expert vote count rather than raw event
frequency. The tests use synthetic match summaries to verify eligibility,
cohort size, tied scores, chassis isolation, contributor weighting,
checkpoint round trips, and response validation.
