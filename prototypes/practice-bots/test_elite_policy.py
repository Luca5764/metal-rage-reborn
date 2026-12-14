import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from brain_bridge import Observation
from elite_policy import (ElitePolicy, EliteBrain, fit_elite, choose_chassis_intent,
                          train_elite_file, load_elite_model)

DAY = "2026-01-01"
STATE = dict(role="assault", health_band=2, enemy_band=1,
             ally_needs_repair=False, objective_pending=True)


def row(user, match, chassis=11, score=None, action="hold", count=1,
        day=DAY, approved=True, state=STATE):
    return dict(contributor=user, match=match, day=day, approved=approved,
                chassis_id=chassis, score=user if score is None else score,
                decisions=[dict(state=dict(state), action=action, count=count)])


def cohort(n=50, chassis=11, elite_action="hold", matches=30):
    return [row(u, m, chassis, action=elite_action if u >= n - n//10 else "engage")
            for u in range(n) for m in range(matches)]


def choice(records, chassis=11, state=STATE):
    return fit_elite(records, DAY).choose(chassis, Observation.parse(state))


class EliteTests(unittest.TestCase):
    def test_top_ten_only(self):
        self.assertEqual(choice(cohort()), "hold")
        self.assertEqual(choice(cohort(59)), "hold")
        self.assertEqual(choice(cohort(49)), "engage")

    def test_separate_chassis(self):
        data = cohort(chassis=11) + cohort(chassis=22, elite_action="retreat")
        model = fit_elite(data, DAY)
        s = Observation.parse(STATE)
        self.assertEqual((model.choose(11, s), model.choose(22, s), model.choose(33, s)),
                         ("hold", "retreat", "engage"))

    def test_mean_not_total(self):
        data = cohort()
        data += [row(0, m, score=0, action="engage") for m in range(30, 100)]
        self.assertEqual(choice(data), "hold")

    def test_insufficient_matches(self):
        self.assertEqual(choice(cohort(matches=29)), "engage")

    def test_approved_and_dates(self):
        valid = cohort()
        for u in range(100, 110):
            for m in range(30):
                valid.append(row(u, m, action="retreat", approved=False))
                valid.append(row(u+100, m, action="retreat", day="2025-10-03"))
                valid.append(row(u+200, m, action="retreat", day="2026-01-02"))
        self.assertEqual(choice(valid), "hold")
        self.assertEqual(choice([dict(r, day="2025-10-04") for r in cohort()]), "hold")

    def test_boundary_tie(self):
        data = cohort()
        for r in data:
            if r["contributor"] == 44:
                r["score"] = 45
        self.assertEqual(choice(data), "engage")

    def test_tie_with_enough_strictly_above(self):
        data = cohort(60)
        for r in data:
            if r["contributor"] == 53:
                r["score"] = 54
        self.assertEqual(choice(data), "hold")

    def test_one_contributor_one_vote(self):
        data = cohort(60)
        for r in data:
            if r["contributor"] == 59:
                r["decisions"][0].update(action="retreat", count=1000000)
        model = fit_elite(data, DAY)
        self.assertEqual(model.document()["rows"][0]["support"], 5)
        self.assertEqual(model.choose(11, Observation.parse(STATE)), "hold")

    def test_low_distinct_support(self):
        data = cohort()
        for r in data:
            if r["contributor"] == 49:
                r["decisions"] = []
        self.assertEqual(choice(data), "engage")

    def test_within_user_tie(self):
        data = cohort()
        for r in data:
            if r["contributor"] == 49:
                r["decisions"].append(dict(state=STATE, action="retreat", count=1))
        self.assertEqual(choice(data), "engage")

    def test_between_user_tie(self):
        data = cohort(100)
        for r in data:
            if r["contributor"] >= 95:
                r["decisions"][0]["action"] = "retreat"
        self.assertEqual(choice(data), "engage")

    def test_order_and_no_identity_in_policy(self):
        data = cohort()
        model = fit_elite(data, DAY)
        doc = model.document()
        self.assertEqual(doc, fit_elite(reversed(data), DAY).document())
        self.assertEqual(doc, ElitePolicy.from_document(doc).document())
        self.assertEqual(set(doc), {"version", "rows"})
        self.assertEqual(set(doc["rows"][0]), {"chassis_id", "state", "action", "support"})

    def test_reject_bad_input(self):
        for records in ([row(1, 1), row(1, 1)],
                        [dict(row(1, 1), contributor=True)],
                        [dict(row(1, 1), day="20260101")],
                        [dict(row(1, 1), approved=1)],
                        [dict(row(1, 1), extra="synthetic")],
                        [row(1, 1, action="support")],
                        [row(1, 1), row(1, 2, state=dict(STATE, role="heavy"))]):
            with self.subTest(records=len(records)), self.assertRaises(ValueError):
                fit_elite(records, DAY)

    def test_server_and_replies(self):
        brain = EliteBrain(fit_elite(cohort(), DAY))
        def transport(r):
            return brain.handle(r, authorized_practice=True)
        self.assertEqual(choose_chassis_intent(STATE, 11, 7, transport, practice=True), "hold")
        for t in (None,
                  lambda r: dict(version=2, tick=6, chassis_id=11, action="hold"),
                  lambda r: dict(version=2, tick=7, chassis_id=22, action="hold"),
                  lambda r: dict(version=1, tick=7, chassis_id=11, action="hold"),
                  lambda r: dict(version=2, tick=7, chassis_id=11, action="support")):
            self.assertEqual(choose_chassis_intent(STATE, 11, 7, t, practice=True), "engage")
        with self.assertRaises(PermissionError):
            choose_chassis_intent(STATE, 11, 7, transport, practice=False)
        with self.assertRaises(PermissionError):
            brain.handle(dict(version=2,tick=7,chassis_id=11,state=STATE), authorized_practice=False)

    def test_model_rejects_invalid_cells(self):
        r = dict(chassis_id=11, state=STATE, action="hold", support=5)
        for rows in ([r,r], [dict(r,support=4)], [dict(r,action="support")],
                     [r,dict(r,state=dict(STATE,role="heavy"))]):
            with self.assertRaises(ValueError):
                ElitePolicy.from_document(dict(version=2,rows=rows))

    def test_file_training_round_trip(self):
        with TemporaryDirectory() as tmp:
            src, dst = Path(tmp)/"matches.jsonl", Path(tmp)/"policy.json"
            src.write_text("\n".join(json.dumps(r) for r in cohort()), encoding="utf-8")
            self.assertEqual(train_elite_file(src, dst, DAY), 1)
            self.assertEqual(load_elite_model(dst).choose(11, Observation.parse(STATE)), "hold")
            with self.assertRaises(FileExistsError):
                train_elite_file(src, dst, DAY)


if __name__ == "__main__":
    unittest.main()
