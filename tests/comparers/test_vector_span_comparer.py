from mitxgraders import MatrixGrader
from mitxgraders.comparers import vector_span_comparer


def span_grader(vectors, tolerance='5%'):
    return MatrixGrader(
        answers={'comparer': vector_span_comparer, 'comparer_params': vectors},
        tolerance=tolerance,
    )


def test_redundant_vector_does_not_expand_span():
    grader = span_grader(['[1, 0, 0]', '[2, 0, 0]'])
    assert not grader(None, '[0, 1, 0]')['ok']
    assert grader(None, '[3*i, 0, 0]')['ok']
    assert not grader(None, '[0, 0, 0]')['ok']


def test_more_vectors_than_components():
    grader = span_grader(['[1, 0]', '[2, 0]', '[3, 0]'], tolerance=0.01)
    assert not grader(None, '[1, 0.02]')['ok']
    assert grader(None, '[1, 0.005]')['ok']


def test_dependent_vectors_use_relative_tolerance():
    grader = span_grader(['[1, 0]', '[1, 0]'], tolerance='5%')
    assert not grader(None, '[10, 1]')['ok']
    assert grader(None, '[100, 1]')['ok']


def test_full_span_with_zero_tolerance():
    grader = span_grader(['[1, 2]', '[3, 4]'], tolerance=0)
    assert grader(None, '[1, 0]')['ok']
