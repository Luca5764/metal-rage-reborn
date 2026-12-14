"""Generic offline NPC roster and navigation preview."""
from dataclasses import dataclass
from collections import deque

ROLES = ("light", "heavy", "assault", "sniper", "fire_support",
         "repair", "demolition", "recon")
NAMES = tuple("AI_" + x for x in (
    "Alpha Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett "
    "Kilo Lima Mike November Oscar Papa Quebec Romeo Sierra Tango "
    "Uniform Victor Whiskey Xray Yankee Zulu").split())

@dataclass(frozen=True)
class Bot:
    name: str
    team: str
    role: str
    chassis_id: int | None

class BotPool:
    def __init__(self, catalog=None):
        self._catalog = {}
        for role, ids in (catalog or {}).items():
            if role not in ROLES:
                raise ValueError("unknown role")
            items = tuple(ids)
            if not items or any(type(i) is not int or i < 0 for i in items):
                raise ValueError("invalid chassis catalog")
            if len(set(items)) != len(items):
                raise ValueError("duplicate chassis ID")
            self._catalog[role] = items
        self._bots = []

    @property
    def bots(self):
        return tuple(self._bots)

    def add(self, count=1, team="auto", role="assault", chassis_id=None):
        if type(count) is not int or not 1 <= count <= len(NAMES)-len(self._bots):
            raise ValueError("invalid bot count")
        if team not in ("auto", "red", "blue") or role not in ROLES:
            raise ValueError("invalid team or role")
        choices = self._catalog.get(role, ())
        if chassis_id is not None:
            if type(chassis_id) is not int or chassis_id not in choices:
                raise ValueError("chassis not in role catalog")
        elif choices:
            chassis_id = choices[0]
        used = {b.name for b in self._bots}
        free = [n for n in NAMES if n not in used]
        red = sum(b.team == "red" for b in self._bots)
        blue = len(self._bots)-red
        created = []
        for name in free[:count]:
            side = ("red" if red <= blue else "blue") if team == "auto" else team
            created.append(Bot(name, side, role, chassis_id))
            red += side == "red"
            blue += side == "blue"
        self._bots.extend(created)
        return tuple(created)

    def remove_all(self):
        self._bots.clear()

def route(graph, start, goal, blocked=()):
    if not (0 <= start < len(graph) and 0 <= goal < len(graph)):
        raise ValueError("node range")
    blocked = set(blocked) - {start}
    if goal in blocked:
        return None
    parents = {start: None}
    queue = deque([start])
    while queue:
        u = queue.popleft()
        if u == goal:
            path = [u]
            while parents[path[-1]] is not None:
                path.append(parents[path[-1]])
            return tuple(reversed(path))
        for v in sorted(graph[u]):
            if not 0 <= v < len(graph):
                raise ValueError("edge range")
            if v not in blocked and v not in parents:
                parents[v] = u
                queue.append(v)
    return None

def step_group(graph, positions, goals, tick=0):
    if not positions or len(positions) != len(goals) or len(set(positions)) != len(positions):
        raise ValueError("invalid group")
    if any(not 0 <= v < len(graph) for v in (*positions, *goals)):
        raise ValueError("node range")
    p = list(positions)
    occupied = set(p)
    for j in range(len(p)):
        i = (tick+j) % len(p)
        u = p[i]
        path = route(graph, u, goals[i], occupied-{u})
        if path and len(path) > 1:
            occupied.remove(u)
            p[i] = path[1]
            occupied.add(p[i])
    return tuple(p)
