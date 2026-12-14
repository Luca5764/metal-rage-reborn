"""Original, transport-neutral practice NPC policy interface."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import json
from mr_ai import ROLES

VERSION = 1
ACTIONS = ("advance", "engage", "hold", "retreat", "support")
FIELDS = ("role", "health_band", "enemy_band", "ally_needs_repair", "objective_pending")
MIN_SUPPORT = 10
MAX_ROWS = 50000


def exact(obj, fields):
    if type(obj) is not dict or set(obj) != set(fields):
        raise ValueError("unexpected fields")


def integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("integer range")
    return value


@dataclass(frozen=True)
class Observation:
    role: str
    health_band: int
    enemy_band: int
    ally_needs_repair: bool
    objective_pending: bool

    @classmethod
    def parse(cls, obj):
        exact(obj, FIELDS)
        if type(obj["role"]) is not str or obj["role"] not in ROLES:
            raise ValueError("role")
        integer(obj["health_band"], 0, 2)
        integer(obj["enemy_band"], 0, 2)
        if any(type(obj[k]) is not bool for k in FIELDS[3:]):
            raise ValueError("boolean fields")
        return cls(**obj)

    def wire(self):
        return {k: getattr(self, k) for k in FIELDS}


def allowed(state):
    actions = {"hold", "advance", "retreat"}
    if state.enemy_band != 0:
        actions.add("engage")
    if state.role == "repair" and state.ally_needs_repair:
        actions.add("support")
    return actions


def fallback(state):
    """Abstract tactical intent only; host controls physics and legal targets."""
    if state.health_band == 0 and state.enemy_band:
        return "retreat"
    if state.role == "repair" and state.ally_needs_repair:
        return "support"
    if state.enemy_band:
        if state.role == "sniper" and state.enemy_band == 1:
            return "retreat"
        return "engage"
    return "advance" if state.objective_pending else "hold"


class Policy:
    def __init__(self, rows=()):
        self._rows = {}
        for i, row in enumerate(rows):
            if i >= MAX_ROWS:
                raise ValueError("too many policy rows")
            exact(row, ("state", "action", "support"))
            s = Observation.parse(row["state"])
            a = row["action"]
            n = integer(row["support"], MIN_SUPPORT, 10**12)
            if type(a) is not str or a not in allowed(s) or s in self._rows:
                raise ValueError("invalid policy row")
            self._rows[s] = (a, n)

    def choose(self, state):
        return self._rows.get(state, (fallback(state), 0))[0]

    def document(self):
        rows = [{"state": s.wire(), "action": a, "support": n}
                for s, (a, n) in self._rows.items()]
        rows.sort(key=lambda r: tuple(r["state"][k] for k in FIELDS))
        return {"version": VERSION, "rows": rows}

    @classmethod
    def from_document(cls, doc):
        exact(doc, ("version", "rows"))
        integer(doc["version"], VERSION, VERSION)
        if type(doc["rows"]) is not list:
            raise ValueError("rows")
        return cls(doc["rows"])


def train(records, min_support=MIN_SUPPORT):
    """Count-based behavior cloning from approved server-local aggregates."""
    integer(min_support, MIN_SUPPORT, 10**12)
    counts = defaultdict(Counter)
    for i, row in enumerate(records):
        if i >= MAX_ROWS:
            raise ValueError("too many records")
        exact(row, ("state", "action", "count"))
        s = Observation.parse(row["state"])
        a = row["action"]
        n = integer(row["count"], 1, 10**6)
        if type(a) is not str or a not in allowed(s):
            raise ValueError("invalid action")
        counts[s][a] += n
    rows = []
    for s, c in counts.items():
        a, n = min(c.items(), key=lambda x: (-x[1], x[0]))
        if n >= min_support:
            rows.append({"state": s.wire(), "action": a, "support": n})
    return Policy(rows)


def strict_json(text):
    def pairs(items):
        obj = {}
        for k, v in items:
            if k in obj:
                raise ValueError("duplicate JSON key")
            obj[k] = v
        return obj
    def bad_constant(value):
        raise ValueError("non-finite JSON constant")
    return json.loads(text, object_pairs_hook=pairs, parse_constant=bad_constant)


class ServerBrain:
    """Call only from the host's authenticated, authorized practice service."""
    def __init__(self, policy=None):
        self.policy = Policy() if policy is None else policy

    def handle(self, request, *, authorized_practice):
        if authorized_practice is not True:
            raise PermissionError("practice authorization required")
        exact(request, ("version", "tick", "state"))
        integer(request["version"], VERSION, VERSION)
        tick = integer(request["tick"], 0, 2**53 - 1)
        state = Observation.parse(request["state"])
        return {"version": VERSION, "tick": tick,
                "action": self.policy.choose(state)}


def choose_intent(state, tick, transport, *, practice):
    """Host supplies a deadline-bounded authenticated transport callable."""
    if practice is not True:
        raise PermissionError("practice authorization required")
    s = Observation.parse(state)
    integer(tick, 0, 2**53 - 1)
    if transport is None:
        return fallback(s)
    try:
        reply = transport({"version": VERSION, "tick": tick, "state": s.wire()})
        exact(reply, ("version", "tick", "action"))
        integer(reply["version"], VERSION, VERSION)
        if integer(reply["tick"], 0, 2**53 - 1) != tick:
            raise ValueError("stale response")
        action = reply["action"]
        if type(action) is not str or action not in allowed(s):
            raise ValueError("invalid response action")
        return action
    except (OSError, ValueError, TypeError, KeyError):
        return fallback(s)
