import copy
import itertools
import unittest
from csp.csp import CSP
from csp.problems import australia, nqueens, triangle2, k4_3color, random_graph, sudoku, sudoku4, usa48
from csp.solver import backtrack, ac3, CONFIGS


class CoreTests(unittest.TestCase):
    def test_known_counts_all_configs(self):
        for config in CONFIGS.values():
            for factory, expected in [(lambda: nqueens(8),92),(australia,18),(triangle2,0),(k4_3color,0)]:
                with self.subTest(config=config, expected=expected, factory=factory):
                    result=backtrack(factory(),count_all=True,**config)
                    self.assertEqual(result.solution_count,expected)
                    self.assertTrue(result.complete)
                    self.assertEqual(result.solved,expected>0)

    def test_sudoku_unique(self):
        for level in ['easy','hard']:
            for index in range(3):
                c=sudoku(level,index=index)
                r=backtrack(c,count_all=True,**CONFIGS['C5'])
                self.assertEqual(r.solution_count,1)
                for row in range(9):
                    self.assertEqual({r.solution[f'r{row}c{col}'] for col in range(9)},set(range(1,10)))
                for col in range(9):
                    self.assertEqual({r.solution[f'r{row}c{col}'] for row in range(9)},set(range(1,10)))
                for row,col in itertools.product(range(0,9,3),repeat=2):
                    self.assertEqual({r.solution[f'r{rr}c{cc}'] for rr in range(row,row+3) for cc in range(col,col+3)},set(range(1,10)))

    def test_restoration(self):
        c=nqueens(5); before=copy.deepcopy(c.domains)
        for cfg in CONFIGS.values():
            a=backtrack(c,count_all=True,**cfg); b=backtrack(c,count_all=True,**cfg)
            self.assertEqual(a.solution_count,10)
            self.assertEqual(c.domains,before)
            for key in ['solution','backtracks','assignments','constraint_checks','values_pruned']:
                self.assertEqual(getattr(a,key),getattr(b,key))

    def test_ac3_independent(self):
        c=triangle2(); result=ac3(c)
        self.assertTrue(result.consistent)
        self.assertEqual(result.values_pruned,0)
        self.assertEqual(backtrack(c).solution_count,0)
        c=CSP(['a','b','c'],{'a':{1},'b':{1,2},'c':{1,2}}, {'a':{'b'},'b':{'a','c'},'c':{'b'}})
        r=ac3(c)
        self.assertEqual(r.domains,{'a':{1},'b':{2},'c':{1}})
        self.assertEqual(r.values_pruned,2)
        self.assertEqual(c.domains['b'],{1,2})

    def test_callback_guard(self):
        def reverse(var, assignment, domains, candidates):
            with self.assertRaises(TypeError): assignment['bad']=1
            with self.assertRaises(TypeError): domains[var]=frozenset()
            return tuple(reversed(candidates))
        for order in ['random','static','lcv']:
            self.assertEqual(backtrack(nqueens(4),order=order,count_all=True).solution_count,2)
        self.assertEqual(backtrack(nqueens(4),value_orderer=reverse,count_all=True).solution_count,2)
        for fn in [lambda *a: [],lambda *a: [0,0,0,0],lambda *a: [0,1,2,9]]:
            with self.assertRaises(ValueError): backtrack(nqueens(4),value_orderer=fn)

    def test_random_local_and_reproducible(self):
        import random
        random.seed(53); state=random.getstate()
        a=backtrack(nqueens(8),order='random',seed=7)
        b=backtrack(nqueens(8),order='random',seed=7)
        self.assertEqual(a.solution,b.solution)
        self.assertEqual(a.assignments,b.assignments)
        self.assertEqual(random.getstate(),state)
        self.assertEqual(random_graph(8,12,3,4).neighbors,random_graph(8,12,3,4).neighbors)

    def test_empty_and_timeout(self):
        self.assertEqual(backtrack(CSP([],{},{}),count_all=True).solution_count,1)
        c=CSP(['x'],{'x':set()},{'x':set()})
        self.assertEqual(backtrack(c).status,'unsatisfiable')
        r=backtrack(nqueens(8),timeout=0)
        self.assertEqual(r.status,'timeout'); self.assertFalse(r.complete)
        self.assertEqual(r.solution_count,0)

    def test_small_random_bruteforce(self):
        for seed in range(5):
            c=random_graph(5,6,3,seed)
            expected=sum(all(vals[int(u[1:])]!=vals[int(v[1:])] for u in c.variables for v in c.neighbors[u]) for vals in itertools.product(range(3),repeat=5))
            for cfg in CONFIGS.values():
                self.assertEqual(backtrack(c,count_all=True,**cfg).solution_count,expected)

    def test_generators_and_validation(self):
        c=usa48(); self.assertEqual(len(c.variables),48)
        self.assertNotIn('CA',c.neighbors['NY'])
        self.assertIn('CT',c.neighbors['NY'])
        self.assertNotIn('CO',c.neighbors['AZ'])
        self.assertTrue(backtrack(c,**CONFIGS['C5']).solved)
        self.assertTrue(backtrack(sudoku4(),**CONFIGS['C5']).solved)
        for args in [(3,4,2,0),(-1,0,2,0),(3,1,0,0)]:
            with self.assertRaises(ValueError): random_graph(*args)
        with self.assertRaises(ValueError): nqueens(0)
        with self.assertRaises(ValueError): backtrack(australia(),select='bogus')
        with self.assertRaises(ValueError): CSP(['x','y'],{'x':{1},'y':{1}},{'x':{'y'},'y':set()})

if __name__=='__main__': unittest.main()
