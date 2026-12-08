"""One misplaced 13C signal in a description that passes the DP5q score."""

import unittest

from rdkit import Chem

from checksi.dp5q.single_signal import (GAIN_MIN_PPM, SingleSignal, carbon_environment, misplaced_signals,
                                           single_signal)

CALCULATED = [14.1, 22.9, 31.5, 60.8, 128.3, 129.6, 130.2, 132.9, 166.4]
REPORTED = [14.3, 22.7, 31.9, 60.9, 128.4, 129.5, 130.5, 132.8, 166.6]


class SingleSignalTests(unittest.TestCase):
    def test_correct_description_has_nothing_to_gain(self):
        item = single_signal(CALCULATED, REPORTED)
        self.assertLess(item.gain, 1.0)
        self.assertEqual(misplaced_signals({1: item}), {})

    def test_shifted_signal_is_found_although_the_ordered_pairing_spreads_it(self):
        # 128.4 typed as 148.4: in shift order every pair between 128 and 148 moves by one
        # place and no single pair is more than 16 ppm off.
        reported = [148.4 if value == 128.4 else value for value in REPORTED]
        pairs = [abs(c - e) for c, e in zip(sorted(CALCULATED), sorted(reported))]
        self.assertLess(max(pairs), 16.0)
        item = single_signal(CALCULATED, reported)
        self.assertEqual(item.experimental, 148.4)
        self.assertGreater(item.gain, GAIN_MIN_PPM)
        self.assertLess(item.rest_rms, 1.0)
        self.assertEqual(list(misplaced_signals({1: item})), [1])

    def test_description_that_is_wrong_everywhere_is_left_to_the_score(self):
        reported = [value + shift for value, shift in zip(REPORTED, (9, -8, 12, -11, 10, -9, 13, -12, 8))]
        self.assertEqual(misplaced_signals({1: single_signal(CALCULATED, reported)}), {})

    def test_lists_of_different_length_or_too_short_are_skipped(self):
        self.assertIsNone(single_signal(CALCULATED, REPORTED[:-1]))
        self.assertIsNone(single_signal([10.0, 20.0, 30.0], [10.0, 20.0, 30.0]))

    def test_environment_of_the_unmatched_carbon_is_returned(self):
        names = [f'c{index}' for index in range(len(CALCULATED))]
        reported = [148.4 if value == 128.4 else value for value in REPORTED]
        self.assertTrue(single_signal(CALCULATED, reported, names).environment.startswith('c'))


class SeriesTests(unittest.TestCase):
    def item(self, experimental, calculated, environment, gain=9.0):
        return SingleSignal(experimental, calculated, gain, 2.0, 20, environment)

    def test_same_carbon_off_by_the_same_amount_in_an_analogue_is_a_model_error(self):
        series = {1: self.item(105.8, 115.3, 'C(N)=C(F)C'), 2: self.item(105.2, 114.2, 'C(N)=C(F)C')}
        self.assertEqual(misplaced_signals(series), {})

    def test_single_compound_or_another_carbon_or_another_deviation_stays(self):
        self.assertEqual(list(misplaced_signals({1: self.item(105.8, 115.3, 'C(N)=C(F)C')})), [1])
        other_carbon = {1: self.item(105.8, 115.3, 'C(N)=C(F)C'), 2: self.item(105.2, 114.2, 'c(c)c')}
        self.assertEqual(sorted(misplaced_signals(other_carbon)), [1, 2])
        other_size = {1: self.item(105.8, 115.3, 'C(N)=C(F)C'), 2: self.item(128.0, 114.2, 'C(N)=C(F)C')}
        self.assertEqual(sorted(misplaced_signals(other_size)), [1, 2])

    def test_analogue_below_the_reporting_limit_still_marks_a_series(self):
        series = {1: self.item(105.8, 115.3, 'C(N)=C(F)C'), 2: self.item(106.9, 114.2, 'C(N)=C(F)C', gain=6.0)}
        self.assertEqual(misplaced_signals(series), {})

    def test_environment_is_the_same_in_analogues_and_differs_between_carbons(self):
        first, second = Chem.MolFromSmiles('CCOC(=O)c1ccc(C)cc1'), Chem.MolFromSmiles('CCOC(=O)c1ccc(Cl)cc1')
        self.assertEqual(carbon_environment(first, 3), carbon_environment(second, 3))      # the ester carbon
        self.assertNotEqual(carbon_environment(first, 3), carbon_environment(first, 0))


if __name__ == '__main__':
    unittest.main()


class ReviewRegressionTests(unittest.TestCase):
    """Shared observations and salts (review of the structure-aware NMR checks)."""

    def test_carbon_of_a_salt_keeps_its_environment(self):
        from rdkit import Chem
        from checksi.dp5q.single_signal import carbon_environment
        salt, amine = Chem.MolFromSmiles('[Cl-].CCCCC[NH3+]'), Chem.MolFromSmiles('CCCCC[NH3+]')
        self.assertEqual([carbon_environment(salt, index) for index in range(1, 6)],
                         [carbon_environment(amine, index) for index in range(5)])

    def test_shared_signal_is_one_measurement(self):
        from checksi.dp5_enrichment import _differences_per_observation, _shares_observations
        atoms = [{'observation_index': 0, 'experimental_shift': 128.0, 'calculated_shift': 127.0},
                 {'observation_index': 0, 'experimental_shift': 128.0, 'calculated_shift': 129.0},
                 {'observation_index': 1, 'experimental_shift': 20.0, 'calculated_shift': 21.0}]
        self.assertTrue(_shares_observations(atoms))
        self.assertEqual(_differences_per_observation(atoms), [0.0, -1.0])
        self.assertFalse(_shares_observations(atoms[1:]))

    def test_no_embedding_starts_after_the_deadline(self):
        from time import perf_counter
        from rdkit import Chem
        from rdkit.Chem import rdDistGeom
        from checksi.dp5q import geometry
        mol = Chem.AddHs(Chem.MolFromSmiles('CCO'))
        parameters = rdDistGeom.ETKDGv3()
        parameters.randomSeed = geometry.EMBEDDING_SEED
        conformer_ids, one_by_one, truncated = geometry._embed(mol, parameters, perf_counter() - 1.0, lambda: None)
        self.assertEqual((tuple(conformer_ids), one_by_one, truncated), ((), False, True))
        self.assertEqual(mol.GetNumConformers(), 0)
