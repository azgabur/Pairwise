"""Tests for excluded pairs"""

import itertools
import random

import pytest
from loguru import logger

from pairwise.cli import main
from pairwise.generator import Pairwise
from pairwise.parameters_check import UnusableValue
from tests.helpers import covered_pairs, expected_pairs, parse_configurations

LARGE = {
    "P1": ["a", "b", "c", "d", "e", "f", "g", "h"],
    "P2": ["1", "2"],
    "P3": ["x", "y"],
    "P4": ["m", "n", "o", "p"],
    "P5": ["r", "s", "t"],
}


@pytest.mark.parametrize(
    "parameters, excluded",
    [
        ({"P1": ["a", "b"], "P2": ["1", "2"], "P3": ["x", "y"]}, [["a", "x"]]),
        ({"P1": ["a", "b"], "P2": ["1", "2"]}, [["a", "1"], ["b", "2"]]),
        ({"P1": ["a", "b", "c"], "P2": ["1", "2", "3"], "P3": ["x", "y", "z"]}, [["a", "1"], ["2", "z"], ["c", "y"]]),
        (LARGE, [["2", "a"], ["2", "b"], ["2", "c"]]),
        (LARGE, [["y", "e"], ["m", "d"], ["o", "a"], ["t", "2"]]),
    ],
)
@pytest.mark.parametrize("file_format", ["json", "yaml"])
def test_excluded_pairs(runner, create_file, parameters, excluded, file_format):
    """Excluded pairs never appear in the configurations, every other pair is covered"""
    filename = create_file({"Parameters": parameters, "ExcludedPairs": excluded}, file_format)
    result = runner.invoke(main, ["--output", "json", filename])
    assert result.exit_code == 0
    configurations = parse_configurations(result.stdout)
    covered = covered_pairs(configurations)
    excluded_set = {frozenset(pair) for pair in excluded}
    assert not covered & excluded_set, f"excluded pairs present: {covered & excluded_set}"
    missing = expected_pairs(parameters) - excluded_set - covered
    assert not missing, f"uncovered pairs: {missing}"


def test_excluded_pairs_with_weights(runner, create_file):
    """Excluded pairs are respected also in the configurations added to meet the weights"""
    data = {
        "Parameters": {"P1": ["a", "b", "c", "d"], "P2": ["1", "2", "3"], "P3": ["x", "y"], "P4": ["m", "n"]},
        "Weights": {"b": 2, "x": 2},
        "ExcludedPairs": [["a", "y"], ["3", "n"]],
    }
    filename = create_file(data)
    result = runner.invoke(main, ["--output", "json", filename])
    assert result.exit_code == 0
    assert "No more unique configuration meeting the requirements" not in result.stderr
    configurations = parse_configurations(result.stdout)
    assert not covered_pairs(configurations) & {frozenset(("a", "y")), frozenset(("3", "n"))}
    assert sum(conf[0] == "b" for conf in configurations) > sum(conf[0] == "a" for conf in configurations)
    assert sum(conf[2] == "x" for conf in configurations) > sum(conf[2] == "y" for conf in configurations)


def test_uncoverable_pair(runner, create_file):
    """Pair that can only be covered together with an excluded pair is reported and left out"""
    parameters = {"P1": ["a", "b"], "P2": ["1", "2"], "P3": ["x", "y"]}
    filename = create_file({"Parameters": parameters, "ExcludedPairs": [["a", "x"], ["1", "y"]]})
    result = runner.invoke(main, ["--output", "json", filename])
    assert result.exit_code == 0
    assert "Pairs [['1', 'a']] cannot be covered without an excluded pair" in result.stderr
    covered = covered_pairs(parse_configurations(result.stdout))
    excluded = {frozenset(("a", "x")), frozenset(("1", "y")), frozenset(("a", "1"))}
    assert not covered & excluded
    assert expected_pairs(parameters) - excluded <= covered


@pytest.mark.parametrize(
    "excluded",
    [
        [["a", "x"], ["a", "y"]],  # excluded with every value of a kind
        [["a", "1"], ["a", "x"], ["2", "y"]],  # a needs 2 and y, which exclude each other
    ],
)
def test_unusable_value(runner, create_file, excluded):
    """Value that cannot appear in any configuration is rejected"""
    data = {"Parameters": {"P1": ["a", "b"], "P2": ["1", "2"], "P3": ["x", "y"]}, "ExcludedPairs": excluded}
    filename = create_file(data)
    result = runner.invoke(main, [filename])
    assert result.exit_code == 1
    assert "cannot appear in any configuration without an excluded pair" in result.stderr


@pytest.mark.parametrize(
    "excluded, message",
    [
        ({"a": "x"}, "'ExcludedPairs' must be a list of pairs"),
        ([["a", "x", "1"]], "must be a list of exactly two string values"),
        ([["a"]], "must be a list of exactly two string values"),
        (["a"], "must be a list of exactly two string values"),
        ([["a", 1]], "must be a list of exactly two string values"),
        ([["a", "z"]], "Parameter 'z' of excluded pair ['a', 'z'] doesn't exists."),
        ([["q", "x"]], "Parameter 'q' of excluded pair ['q', 'x'] doesn't exists."),
        ([["a", "b"]], "consists of values of the same kind P1"),
    ],
)
def test_invalid_excluded_pairs(runner, create_file, excluded, message):
    """Malformed excluded pairs and pairs of unknown values or of a single kind are rejected"""
    data = {"Parameters": {"P1": ["a", "b"], "P2": ["1", "2"], "P3": ["x", "y"]}, "ExcludedPairs": excluded}
    filename = create_file(data)
    result = runner.invoke(main, [filename])
    assert result.exit_code == 1
    assert message in result.stderr


def test_duplicate_excluded_pair(runner, create_file):
    """Excluded pair listed twice, in any order, is reported on info level and has no other effect"""
    data = {"Parameters": {"P1": ["a", "b"], "P2": ["1", "2"]}, "ExcludedPairs": [["a", "1"], ["1", "a"]]}
    filename = create_file(data)
    result = runner.invoke(main, ["-v", "--output", "json", filename])
    assert result.exit_code == 0
    assert "Excluded pair ['1', 'a'] is listed more than once" in result.stderr
    assert frozenset(("a", "1")) not in covered_pairs(parse_configurations(result.stdout))


@pytest.mark.skip("Debug test")
def test_excluded_pairs_random():
    """Random specifications with random excluded pairs: generation terminates, no configuration contains an
    excluded pair and every pair that some valid configuration can contain is covered"""
    logger.disable("pairwise")
    rng = random.Random(0)
    for _ in range(200):
        parameters = {
            f"K{kind}": [f"v{kind}_{index}" for index in range(rng.randint(2, 5))] for kind in range(rng.randint(2, 6))
        }
        all_pairs = sorted(expected_pairs(parameters), key=sorted)
        excluded = {frozenset(pair) for pair in rng.sample(all_pairs, rng.randint(1, len(all_pairs) // 5 + 1))}
        try:
            pairwise = Pairwise({"Parameters": parameters, "ExcludedPairs": [list(p) for p in excluded]}, None)
        except UnusableValue:
            continue
        uncoverable = {frozenset(pair) for pair in pairwise.uncoverable_pairs}
        pairwise.generate_configurations()
        configurations = [list(conf.values()) for conf in pairwise.configurations]
        covered = covered_pairs(configurations)
        assert all(None not in conf for conf in configurations)
        assert not covered & excluded
        assert expected_pairs(parameters) - excluded - uncoverable <= covered
        # An uncoverable pair truly appears in no valid configuration of the full matrix
        for pair in uncoverable:
            assert not any(
                pair <= set(conf) and not any(frozenset(sub) in excluded for sub in itertools.combinations(conf, 2))
                for conf in itertools.product(*parameters.values())
            )
    logger.enable("pairwise")
