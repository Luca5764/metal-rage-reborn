import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from brain_bridge import Observation, ServerBrain, train, choose_intent, fallback, Policy, ROLES, allowed, strict_json
from train_server import train_file, load_model


def obs(role="assault", health=2, enemy=1, ally=False, objective=True):
    return dict(role=role, health_band=health, enemy_band=enemy,
                ally_needs_repair=ally, objective_pending=objective)


class BrainTests(unittest.TestCase):
    def test_all_states_legal(self):
        for role in ROLES:
            for hp in range(3):
                for enemy in range(3):
                    for ally in (False, True):
                        for objective in (False, True):
                            s = Observation.parse(obs(role, hp, enemy, ally, objective))
                            self.assertIn(fallback(s), allowed(s))

    def test_roles(self):
        self.assertEqual(fallback(Observation.parse(obs("repair", ally=True))), "support")
        self.assertEqual(fallback(Observation.parse(obs("sniper"))), "retreat")
        self.assertEqual(fallback(Observation.parse(obs(health=0))), "retreat")
        self.assertEqual(fallback(Observation.parse(obs(enemy=0))), "advance")

    def test_learning(self):
        s = obs()
        p = train([dict(state=s, action="retreat", count=12),
                   dict(state=s, action="engage", count=11)])
        self.assertEqual(p.choose(Observation.parse(s)), "retreat")
        self.assertEqual(p.choose(Observation.parse(obs("heavy"))), "engage")
        self.assertEqual(Policy.from_document(p.document()).document(), p.document())

    def test_aggregation_order_and_threshold(self):
        s = obs()
        rows = [dict(state=s, action="hold", count=5), dict(state=s, action="hold", count=5)]
        self.assertEqual(train(rows).document(), train(reversed(rows)).document())
        self.assertEqual(train(rows).choose(Observation.parse(s)), "hold")
        self.assertEqual(train(rows[:1]).choose(Observation.parse(s)), "engage")

    def test_server_round_trip(self):
        s = obs()
        server = ServerBrain(train([dict(state=s, action="hold", count=10)]))
        def transport(req):
            self.assertEqual(set(req), {"version", "tick", "state"})
            return server.handle(req, authorized_practice=True)
        self.assertEqual(choose_intent(s, 4, transport, practice=True), "hold")

    def test_unavailable_invalid_stale(self):
        s = obs()
        def down(req):
            raise TimeoutError()
        for t in (None, down,
                  lambda req: dict(version=1, tick=3, action="hold"),
                  lambda req: dict(version=2, tick=4, action="hold"),
                  lambda req: dict(version=1, tick=4, action="support"),
                  lambda req: dict(version=1, tick=4, action="hold", extra="x"),
                  lambda req: []):
            self.assertEqual(choose_intent(s, 4, t, practice=True), "engage")

    def test_practice_only(self):
        with self.assertRaises(PermissionError):
            choose_intent(obs(), 4, None, practice=False)
        with self.assertRaises(PermissionError):
            ServerBrain().handle(dict(version=1,tick=4,state=obs()), authorized_practice=False)

    def test_strict_schema(self):
        for s in (dict(obs(), extra="x"), dict(obs(), health_band=True),
                  dict(obs(), role="other"), dict(obs(), enemy_band=3)):
            with self.assertRaises(ValueError):
                Observation.parse(s)
        for r in (dict(state=obs(), action="engage", count=True),
                  dict(state=obs(), action="support", count=10),
                  dict(state=obs(), action="hold", count=10, extra="x")):
            with self.assertRaises(ValueError):
                train([r])
        with self.assertRaises(ValueError):
            strict_json('{"x":1,"x":2}')

    def test_checkpoint(self):
        with TemporaryDirectory() as tmp:
            source, model = Path(tmp)/"aggregate.jsonl", Path(tmp)/"policy.json"
            source.write_text(json.dumps(dict(state=obs(), action="hold", count=20)), encoding="utf-8")
            self.assertEqual(train_file(source, model), 1)
            self.assertEqual(load_model(model).choose(Observation.parse(obs())), "hold")
            with self.assertRaises(FileExistsError):
                train_file(source, model)
            self.assertEqual(load_model(model).choose(Observation.parse(obs())), "hold")

    def test_bad_checkpoint(self):
        row = dict(state=obs(), action="support", support=10)
        with self.assertRaises(ValueError):
            Policy.from_document(dict(version=1, rows=[row]))


if __name__ == "__main__":
    unittest.main()
