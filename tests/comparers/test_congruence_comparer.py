import pytest

from mitxgraders import FormulaGrader
from mitxgraders.comparers import congruence_comparer


@pytest.mark.parametrize('expected, submitted, correct', [
    ('0', '-0.005', True),
    ('359.997', '0.002', True),
    ('0.002', '359.997', True),
    ('0', '359.98', False),
    ('10', '730', True),
    ('10', '190', False),
])
def test_angle_tolerance_across_zero(expected, submitted, correct):
    grader = FormulaGrader(
        answers={
            'comparer': congruence_comparer,
            'comparer_params': [expected, '360'],
        },
        tolerance=0.01,
    )
    assert grader(None, submitted)['ok'] == correct
