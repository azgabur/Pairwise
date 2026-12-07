"""Command line interface of pairwise tool"""

import sys
import time

import click
from loguru import logger

from pairwise.file_formats import INPUT_FORMATS, OUTPUT_FORMATS, InvalidInputFile, write_configurations
from pairwise.generator import Pairwise
from pairwise.parameters_check import InvalidParameters, ParametersCheck

LOG_LEVELS = ("WARNING", "INFO", "DEBUG")


@click.command()
@click.argument("parameters", type=click.File("r"))
@click.option(
    "-i",
    "--input-format",
    help="Format of the parameters file, detected from the file extension by default",
    type=click.Choice(INPUT_FORMATS, case_sensitive=False),
)
@click.option(
    "-o",
    "--output",
    help="Format of the generated configurations printed to stdout",
    type=click.Choice(OUTPUT_FORMATS, case_sensitive=False),
    default=OUTPUT_FORMATS[0],
    show_default=True,
)
@click.option(
    "-m",
    "--margin",
    help="Margin of weights, default is 0.05",
    type=click.FLOAT,
)
@click.option("--count", help="Print to stderr how many times was each parameter used", is_flag=True)
@click.option("-v", "--verbose", help="Increase log verbosity, -v for info, -vv for debug", count=True)
# pylint: disable-next=too-many-arguments,too-many-positional-arguments
def main(parameters, input_format, output, count, margin, verbose):
    """Pairwise generates testing environments based on input matrix according to pairwise algorithm."""
    logger.remove()
    logger.add(sys.stderr, level=LOG_LEVELS[min(verbose, len(LOG_LEVELS) - 1)])
    check = ParametersCheck(parameters, input_format)
    try:
        check.check_parameters()
        pairwise = Pairwise(
            {"Parameters": check.parameters, "Weights": check.weights, "ExcludedPairs": check.excluded_pairs}, margin
        )
    except (InvalidInputFile, InvalidParameters) as error:
        logger.error("{}", error)
        sys.exit(1)
    logger.info(
        "Generating configurations for {} parameter kinds with {} values, {} pairs to cover,"
        " {} excluded pairs, weight margin {}",
        len(check.parameters),
        sum(len(values) for values in check.parameters.values()),
        len(pairwise.pairs),
        len(pairwise.excluded_pairs),
        pairwise.margin,
    )
    start = time.perf_counter()
    generated_all = pairwise.generate_configurations()
    logger.info("Generated {} configurations in {:.2f} s", len(pairwise.configurations), time.perf_counter() - start)
    if not generated_all:
        logger.warning(
            "No more unique configuration meeting the requirements, run with -vv to see the values outside the margin"
        )
    write_configurations(pairwise.configurations, sys.stdout, output)
    if count:
        pairwise.print_quantity(sys.stderr)
