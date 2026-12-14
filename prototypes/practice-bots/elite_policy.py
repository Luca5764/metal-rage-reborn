"""Server-local, per-chassis elite-cohort imitation policy."""
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
from pathlib import Path
import argparse
import json

from brain_bridge import Observation, FIELDS, allowed, fallback, exact, integer, strict_json

VERSION = 2
WINDOW_DAYS = 90
MIN_MATCHES = 30
MIN_EXPERTS = 5
MAX_MATCH_ROWS = 200000
MAX_BYTES = 64 * 1024 * 1024
MAX_ID = 2**53 - 1
MAX_CHASSIS = 2**31 - 1
ROW_FIELDS = ("contributor", "match", "day", "approved", "chassis_id", "score", "decisions")


def parse_day(value):
    if type(value) is not str:
        raise ValueError("date")
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("date format")
    return day


def unique_mode(counts):
    if not counts:
        return None
    ordered = counts.most_common(2)
    if len(ordered) > 1 and ordered[0][1] == ordered[1][1]:
        return None
    return ordered[0]


def read_match(row):
    exact(row, ROW_FIELDS)
    contributor = integer(row["contributor"], 0, MAX_ID)
    match = integer(row["match"], 0, MAX_ID)
    chassis = integer(row["chassis_id"], 0, MAX_CHASSIS)
    day = parse_day(row["day"])
    score = integer(row["score"], -1000000, 1000000)
    if type(row["approved"]) is not bool:
        raise ValueError("approved")
    decisions = row["decisions"]
    if type(decisions) is not list or len(decisions) > 1440:
        raise ValueError("decisions")
    parsed = {}
    roles = set()
    for item in decisions:
        exact(item, ("state", "action", "count"))
        state = Observation.parse(item["state"])
        action = item["action"]
        count = integer(item["count"], 1, 1000000)
        if type(action) is not str or action not in allowed(state):
            raise ValueError("illegal action")
        if (state, action) in parsed:
            raise ValueError("duplicate decision cell")
        parsed[state, action] = count
        roles.add(state.role)
    if len(roles) > 1:
        raise ValueError("mixed chassis roles")
    return contributor, match, day, chassis, score, parsed, roles


class ElitePolicy:
    def __init__(self, rows=()):
        self._cells = {}
        roles = {}
        for i, row in enumerate(rows):
            if i >= MAX_MATCH_ROWS:
                raise ValueError("too many model cells")
            exact(row, ("chassis_id", "state", "action", "support"))
            chassis = integer(row["chassis_id"], 0, MAX_CHASSIS)
            state = Observation.parse(row["state"])
            action = row["action"]
            support = integer(row["support"], MIN_EXPERTS, MAX_MATCH_ROWS)
            if type(action) is not str or action not in allowed(state):
                raise ValueError("invalid model action")
            if roles.setdefault(chassis, state.role) != state.role:
                raise ValueError("chassis role mismatch")
            key = chassis, state
            if key in self._cells:
                raise ValueError("duplicate model cell")
            self._cells[key] = (action, support)

    def choose(self, chassis_id, state):
        integer(chassis_id, 0, MAX_CHASSIS)
        return self._cells.get((chassis_id, state), (fallback(state), 0))[0]

    def document(self):
        rows = [dict(chassis_id=c, state=s.wire(), action=a, support=n)
                for (c, s), (a, n) in self._cells.items()]
        rows.sort(key=lambda r: (r["chassis_id"],) + tuple(r["state"][k] for k in FIELDS))
        return dict(version=VERSION, rows=rows)

    @classmethod
    def from_document(cls, doc):
        exact(doc, ("version", "rows"))
        integer(doc["version"], VERSION, VERSION)
        if type(doc["rows"]) is not list:
            raise ValueError("rows")
        return cls(doc["rows"])


def fit_elite(records, as_of):
    """Rank approved contributors by mean score within each chassis."""
    end = parse_day(as_of)
    seen = set()
    games = Counter()
    scores = Counter()
    decisions = defaultdict(Counter)
    roles = {}
    for i, row in enumerate(records):
        if i >= MAX_MATCH_ROWS:
            raise ValueError("too many match rows")
        user, match, day, chassis, score, cells, role_set = read_match(row)
        key = user, match, chassis
        if key in seen:
            raise ValueError("duplicate contributor-match-chassis")
        seen.add(key)
        if not row["approved"] or not 0 <= (end - day).days < WINDOW_DAYS:
            continue
        for role in role_set:
            if roles.setdefault(chassis, role) != role:
                raise ValueError("chassis role mismatch")
        group = chassis, user
        games[group] += 1
        scores[group] += score
        for (state, action), count in cells.items():
            decisions[chassis, user, state][action] += count

    rankings = defaultdict(list)
    for (chassis, user), n in games.items():
        if n >= MIN_MATCHES:
            rankings[chassis].append((Fraction(scores[chassis, user], n), user))

    selected = set()
    for chassis, entries in rankings.items():
        entries.sort(key=lambda x: x[0], reverse=True)
        k = len(entries) // 10
        if k < MIN_EXPERTS:
            continue
        cutoff = entries[k - 1][0]
        if k < len(entries) and entries[k][0] == cutoff:
            elite = [user for score, user in entries[:k] if score > cutoff]
        else:
            elite = [user for score, user in entries[:k]]
        if len(elite) >= MIN_EXPERTS:
            selected.update((chassis, user) for user in elite)

    # One vote per expert and state, regardless of number of recorded frames.
    votes = defaultdict(Counter)
    for (chassis, user, state), counts in decisions.items():
        if (chassis, user) in selected:
            mode = unique_mode(counts)
            if mode is not None:
                votes[chassis, state][mode[0]] += 1
    rows = []
    for (chassis, state), counts in votes.items():
        mode = unique_mode(counts)
        if mode is not None and mode[1] >= MIN_EXPERTS:
            rows.append(dict(chassis_id=chassis, state=state.wire(),
                             action=mode[0], support=mode[1]))
    return ElitePolicy(rows)


class EliteBrain:
    """Version-two practice service with chassis-specific intent selection."""
    def __init__(self, policy=None):
        self.policy = ElitePolicy() if policy is None else policy

    def handle(self, request, *, authorized_practice):
        if authorized_practice is not True:
            raise PermissionError("practice authorization required")
        exact(request, ("version", "tick", "chassis_id", "state"))
        integer(request["version"], VERSION, VERSION)
        tick = integer(request["tick"], 0, MAX_ID)
        chassis = integer(request["chassis_id"], 0, MAX_CHASSIS)
        state = Observation.parse(request["state"])
        return dict(version=VERSION, tick=tick, chassis_id=chassis,
                    action=self.policy.choose(chassis, state))


def choose_chassis_intent(state, chassis_id, tick, transport, *, practice):
    if practice is not True:
        raise PermissionError("practice authorization required")
    state = Observation.parse(state)
    integer(chassis_id, 0, MAX_CHASSIS)
    integer(tick, 0, MAX_ID)
    if transport is None:
        return fallback(state)
    try:
        reply = transport(dict(version=VERSION, tick=tick,
                               chassis_id=chassis_id, state=state.wire()))
        exact(reply, ("version", "tick", "chassis_id", "action"))
        integer(reply["version"], VERSION, VERSION)
        if integer(reply["tick"], 0, MAX_ID) != tick:
            raise ValueError("stale tick")
        if integer(reply["chassis_id"], 0, MAX_CHASSIS) != chassis_id:
            raise ValueError("wrong chassis")
        action = reply["action"]
        if type(action) is not str or action not in allowed(state):
            raise ValueError("illegal response")
        return action
    except (OSError, ValueError, TypeError, KeyError):
        return fallback(state)


def read_bounded(path):
    with Path(path).open("rb") as f:
        raw = f.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("file too large")
    return raw.decode("utf-8")


def train_elite_file(source, destination, as_of):
    lines = read_bounded(source).splitlines()
    policy = fit_elite((strict_json(line) for line in lines if line.strip()), as_of)
    doc = policy.document()
    payload = json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n"
    if len(payload.encode("utf-8")) > MAX_BYTES:
        raise ValueError("model too large")
    with Path(destination).open("x", encoding="utf-8", newline="\n") as f:
        f.write(payload)
    return len(doc["rows"])


def load_elite_model(path):
    return ElitePolicy.from_document(strict_json(read_bounded(path)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approved_matches", type=Path)
    parser.add_argument("new_policy", type=Path)
    parser.add_argument("--as-of", required=True, help="Inclusive UTC date YYYY-MM-DD")
    args = parser.parse_args()
    print("Policy cells:", train_elite_file(args.approved_matches, args.new_policy, args.as_of))


if __name__ == "__main__":
    main()
