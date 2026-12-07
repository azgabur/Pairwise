"""Parameters check class for pairwise tool"""

from loguru import logger

from pairwise.errors import PairwiseException
from pairwise.file_formats import load_input

ALLOWED_KEYS = ("Parameters", "Weights", "ExcludedPairs")


class ParametersCheck:
    """Parameters check class"""

    def __init__(self, input_file, input_format=None):
        self.weights = None
        self.parameters = None
        self.excluded_pairs = None
        self.file = None
        self.input_file = input_file
        self.input_format = input_format

    def check_parameters(self):
        """Checks if input paramateres are correct"""
        self.try_load()
        self._check_structure()
        self._check_kind_count()
        self._check_empty_kind()
        self._check_duplicate_parameter()
        self._check_nonexistent_weight()
        self._check_negative_weight()
        self._check_single_value_kind()
        self._check_default_weight()
        self._check_excluded_pairs()

    def try_load(self):
        """Try to load input file in JSON or YAML format"""
        self.file = load_input(self.input_file, self.input_format)

    def _check_structure(self):
        """
        Checks that the loaded file has the expected structure:
            Parameters: mapping of kind name (string) to a list of values (strings), mandatory
            Weights: mapping of value (string) to weight (number), optional, may be empty
            ExcludedPairs: list of pairs of values (strings), optional, may be empty
        """
        self._check_top_level()
        self.parameters = self.file["Parameters"]
        self.weights = self.file.get("Weights") or {}
        self.excluded_pairs = self.file.get("ExcludedPairs") or []
        self._check_parameters_structure()
        self._check_weights_structure()
        self._check_excluded_pairs_structure()

    def _check_top_level(self):
        """Checks that the file is a mapping with mandatory 'Parameters' and no unknown keys"""
        if not isinstance(self.file, dict):
            raise InvalidStructure(f"Parameters file must contain a mapping with keys {list(ALLOWED_KEYS)}.")
        if "Parameters" not in self.file:
            raise InvalidStructure("Parameters file is missing the mandatory 'Parameters' key.")
        unknown = [key for key in self.file if key not in ALLOWED_KEYS]
        if unknown:
            raise InvalidStructure(f"Unknown keys {unknown} in parameters file, allowed are {list(ALLOWED_KEYS)}.")

    def _check_parameters_structure(self):
        """Checks that 'Parameters' maps kind names to lists of string values"""
        if not isinstance(self.parameters, dict):
            raise InvalidStructure("'Parameters' must be a mapping of parameter kinds to lists of values.")
        for kind, values in self.parameters.items():
            if not isinstance(kind, str):
                raise InvalidStructure(f"Parameter kind {kind!r} must be a string.")
            if not isinstance(values, list):
                raise InvalidStructure(f"Parameters for {kind} must be a list.")
            for value in values:
                if not isinstance(value, str):
                    raise InvalidStructure(
                        f"Value {value!r} of {kind} must be a string."
                        f'\nIn YAML, quote values that are not read as strings, e.g. "4.20" or "true".'
                    )

    def _check_weights_structure(self):
        """Checks that 'Weights' maps string values to numeric weights"""
        if not isinstance(self.weights, dict):
            raise InvalidStructure("'Weights' must be a mapping of parameter values to numbers.")
        for param, weight in self.weights.items():
            if not isinstance(param, str):
                raise InvalidStructure(f"Weight key {param!r} must be a string.")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)):
                raise InvalidWeight(f"Weight for parameter '{param}' is not a number.")

    def _check_excluded_pairs_structure(self):
        """Checks that 'ExcludedPairs' is a list of pairs of string values"""
        if not isinstance(self.excluded_pairs, list):
            raise InvalidStructure("'ExcludedPairs' must be a list of pairs of parameter values.")
        for pair in self.excluded_pairs:
            if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(value, str) for value in pair):
                raise InvalidExcludedPair(f"Excluded pair {pair!r} must be a list of exactly two string values.")

    def _check_kind_count(self):
        """Checks if there are at least two parameter kinds, otherwise no pairs can be formed"""
        if len(self.parameters) < 2:
            raise InsufficientKinds(
                f"At least two parameter kinds are required for pairwise testing, got {len(self.parameters)}."
            )

    def _check_empty_kind(self):
        """Checks if any parameters list is empty"""
        for kind, parameters in self.parameters.items():
            if not parameters:
                raise EmptyList(f"List of parameters for {kind} is empty.")

    def _check_duplicate_parameter(self):
        """Checks if any parameter is present more tha once"""
        seen = set()
        duplicates = set()
        lst = []
        for params in self.parameters.values():
            lst.extend(params)
        for item in lst:
            if item in seen:
                duplicates.add(item)
            seen.add(item)

        if len(duplicates) != 0:
            raise DuplicateParameter(
                f"Parameters {list(duplicates)} are present more than once."
                f"\nPlease use unique name for each parameter."
            )

    def _check_nonexistent_weight(self):
        """Checks if there is weight set for nonexistent parameter"""
        lst = []
        for params in self.parameters.values():
            lst.extend(params)
        for weight in self.weights.keys():
            if weight not in lst:
                raise InvalidWeight(f"Parameter '{weight}' doesn't exists.")

    def _check_negative_weight(self):
        """Checks if there is negative weight set for any parameter"""
        for k, v in self.weights.items():
            if v < 0:
                raise InvalidWeight(f"Weight for parameter '{k}' is negative.")

    def _check_single_value_kind(self):
        """Reports parameter kinds with a single value, such kind is constant across all configurations"""
        for kind, parameters in self.parameters.items():
            if len(parameters) == 1:
                logger.info("Parameter kind {} has a single value, it will be the same in every configuration", kind)

    def _check_default_weight(self):
        """Reports weights equal to the default weight 1, they have no effect"""
        for param, weight in self.weights.items():
            if weight == 1:
                logger.info("Weight 1 for parameter '{}' has no effect, it is the default weight", param)

    def _check_excluded_pairs(self):
        """Checks that excluded pairs consist of existing values of two different kinds, reports duplicates"""
        kinds = {value: kind for kind, values in self.parameters.items() for value in values}
        seen = set()
        for pair in self.excluded_pairs:
            for value in pair:
                if value not in kinds:
                    raise InvalidExcludedPair(f"Parameter '{value}' of excluded pair {pair} doesn't exists.")
            if kinds[pair[0]] == kinds[pair[1]]:
                raise InvalidExcludedPair(
                    f"Excluded pair {pair} consists of values of the same kind {kinds[pair[0]]},"
                    f" such values never appear together."
                )
            if frozenset(pair) in seen:
                logger.info("Excluded pair {} is listed more than once", pair)
            seen.add(frozenset(pair))


class InvalidParameters(PairwiseException):
    """Base exception class for parameters file with invalid content"""


class InsufficientKinds(InvalidParameters):
    """Exception class for fewer than two parameter kinds"""


class EmptyList(InvalidParameters):
    """Exception class for empty parameters list"""


class DuplicateParameter(InvalidParameters):
    """Exception class for duplicate parameter"""


class InvalidStructure(InvalidParameters):
    """Exception class for parameters file with unexpected structure"""


class InvalidWeight(InvalidParameters):
    """Exception class for invalid parameter weight"""


class InvalidExcludedPair(InvalidParameters):
    """Exception class for invalid excluded pair"""


class UnusableValue(InvalidParameters):
    """Exception class for value that cannot appear in any configuration due to excluded pairs"""
