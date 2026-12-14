import unittest
from mr_ai import BotPool, NAMES, ROLES, route, step_group

class Tests(unittest.TestCase):
    def test_roster(self):
        pool = BotPool()
        bots = pool.add(26)
        self.assertEqual(tuple(b.name for b in bots), NAMES)
        self.assertEqual(len(set(NAMES)), 26)
        self.assertEqual(NAMES[0], "AI_Alpha")
        self.assertEqual(NAMES[-1], "AI_Zulu")
        self.assertEqual(sum(b.team == "red" for b in bots), 13)
        with self.assertRaises(ValueError):
            pool.add()
        pool.remove_all()
        self.assertEqual(pool.bots, ())

    def test_roles_and_chassis(self):
        catalog = {r: (10+i*2, 11+i*2) for i,r in enumerate(ROLES)}
        pool = BotPool(catalog)
        for role, ids in catalog.items():
            bot, = pool.add(team="blue", role=role, chassis_id=ids[1])
            self.assertEqual((bot.team, bot.role, bot.chassis_id),
                             ("blue", role, ids[1]))
        self.assertEqual(pool.add(role="light")[0].chassis_id, 10)

    def test_invalid_atomic(self):
        pool = BotPool({"sniper": (1,2)})
        for kw in ({"count":0}, {"count":27}, {"count":True},
                   {"role":"unknown"}, {"team":"other"},
                   {"role":"sniper","chassis_id":3},
                   {"role":"sniper","chassis_id":True},
                   {"chassis_id":1}):
            with self.assertRaises(ValueError):
                pool.add(**kw)
            self.assertEqual(pool.bots, ())

    def test_route(self):
        graph = ((1,2),(0,3),(0,3),(1,2),())
        self.assertEqual(route(graph,0,3,{1}), (0,2,3))
        self.assertIsNone(route(graph,0,3,{1,2}))
        self.assertIsNone(route(graph,0,4))
        self.assertEqual(route(graph,0,0), (0,))

    def test_occupancy(self):
        graph = ((1,),(0,2),(1,3),(2,))
        p = (0,3)
        for tick in range(20):
            q = step_group(graph,p,(3,0),tick)
            self.assertEqual(len(set(q)),len(q))
            self.assertTrue(all(v == u or v in graph[u] for u,v in zip(p,q)))
            p = q

if __name__ == "__main__":
    unittest.main()
