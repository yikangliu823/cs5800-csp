import csv
import tempfile
import unittest
from pathlib import Path
from csp.experiments.e1_ablation import instances, run, CSV_FIELDS

class ExperimentTests(unittest.TestCase):
    def test_matrix(self):
        cases=list(instances())
        self.assertEqual(len(cases),14)
        self.assertEqual(len({name for name,_,_ in cases}),14)

    def test_timeout_rows(self):
        with tempfile.TemporaryDirectory() as d:
            run(Path(d),timeout=0,only=['australia'])
            with open(Path(d)/'e1_ablation.csv') as f:
                reader=csv.DictReader(f); rows=list(reader)
                self.assertEqual(reader.fieldnames,CSV_FIELDS)
            self.assertEqual(len(rows),6)
            with open(Path(d)/'e1_status.csv') as f:
                states=list(csv.DictReader(f))
            self.assertTrue(all(x['status']=='timeout' for x in states))
            self.assertTrue(all(x['complete']=='False' for x in states))

if __name__=='__main__': unittest.main()
