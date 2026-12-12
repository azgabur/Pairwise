"""
Measure effectiveness of the pairwise generator on random specifications.

The ``Pairwise`` class is called directly (no CLI) on randomly generated specifications. For every specification
the size of the pairwise matrix is compared with the size of the full matrix (Cartesian product of all kinds) and
with the trivial lower bound (product of the sizes of the two largest kinds). The same specifications are also
generated with the generator loaded from another git commit, by default the original implementation, so the effect
of later changes can be quantified. The terms follow the thesis: the pairwise matrix is the result of the pairwise
phase, the final matrix the result of the complete generation including prioritisation.

Usage: python -m perf.measure --diff-commit <git-ref> --output-dir perf/results
"""

import csv
import math
import random
import statistics
import subprocess
import sys
import time
import types
from pathlib import Path

import click
import matplotlib

matplotlib.use("svg")
import matplotlib.pyplot as plt  # noqa: E402  pylint: disable=wrong-import-position
from matplotlib.ticker import NullFormatter, ScalarFormatter  # noqa: E402  pylint: disable=wrong-import-position
from loguru import logger  # noqa: E402  pylint: disable=wrong-import-position

from pairwise.generator import Pairwise  # noqa: E402  pylint: disable=wrong-import-position

# Last commit of the original implementation, compared against by default
DEFAULT_DIFF_COMMIT = "3088ef9"
# Locations of the generator module across the history of the repository, the newest first
GENERATOR_PATHS = ("src/pairwise/generator.py", "main/pairwise.py")
CURRENT = "current implementation"
# Name of the generator from the default compared commit, other commits are named by their reference
ORIGINAL = "original implementation"
FIELDS = [
    "specification",
    "implementation",
    "kinds",
    "values",
    "pairs",
    "full_matrix",
    "lower_bound",
    "pairwise_size",
    "pairwise_time",
    "final_size",
    "final_time",
    "exhausted",
]

# Light-mode categorical slots 1 and 2 (validated pair): the current generator keeps its color and marker
# whether compared or not, the generator from the compared commit takes the other one
STYLES = {CURRENT: ("#eb6834", "^")}
COMPARED_STYLE = ("#2a78d6", "o")
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID = "#e4e3df"
REFERENCE = "#8a8984"


def load_commit(ref):
    """
    Load the ``Pairwise`` class from the generator module at the given git commit
    :param ref: Git revision, e.g. a commit hash or a branch name
    :return: ``Pairwise`` class of the generator at that commit
    """
    for path in GENERATOR_PATHS:
        location = f"{ref}:{path}"
        result = subprocess.run(["git", "show", location], check=False, capture_output=True, text=True)
        if result.returncode == 0:
            module = types.ModuleType(f"pairwise_{ref}")
            exec(compile(result.stdout, location, "exec"), module.__dict__)  # pylint: disable=exec-used
            return module.Pairwise  # pylint: disable=no-member
    raise click.ClickException(f"Generator module not found in commit {ref}, tried: {', '.join(GENERATOR_PATHS)}")


def style(name):
    """
    :param name: Name of the measured implementation
    :return: Color and marker of the implementation in plots
    """
    return STYLES.get(name, COMPARED_STYLE)


def random_parameters(rng, kinds, values):
    """
    :param rng: Random number generator
    :param kinds: Inclusive (min, max) range of the number of kinds
    :param values: Inclusive (min, max) range of the number of values in each kind
    :return: Random kinds with their values, in the format of the ``Parameters`` key of a specification
    """
    return {
        f"K{kind}": [f"k{kind}v{value}" for value in range(rng.randint(*values))] for kind in range(rng.randint(*kinds))
    }


def measure(implementation, parameters):
    """
    Generate the matrix for the given kinds, first only the pairwise phase, which yields the pairwise matrix,
    then the complete generation including prioritisation by weights, which yields the final matrix
    :param implementation: ``Pairwise`` class to measure
    :param parameters: Kinds with their values
    :return: Dictionary with measured values
    """
    # pylint: disable=protected-access
    generator = implementation({"Parameters": parameters}, None)
    start = time.perf_counter()
    while generator.pairs and generator._generate_configuration():
        generator._check_finished_kind()
    pairwise_time = time.perf_counter() - start
    pairwise_size = len(generator.configurations)

    generator = implementation({"Parameters": parameters}, None)
    start = time.perf_counter()
    finished = generator.generate_configurations()
    final_time = time.perf_counter() - start

    sizes = sorted((len(values) for values in parameters.values()), reverse=True)
    return {
        "kinds": len(parameters),
        "values": sum(sizes),
        "pairs": len(generator._generate_pairs()),
        "full_matrix": math.prod(sizes),
        "lower_bound": sizes[0] * sizes[1],
        "pairwise_size": pairwise_size,
        "pairwise_time": pairwise_time,
        "final_size": len(generator.configurations),
        "final_time": final_time,
        "exhausted": not finished,
    }


def summarize(rows, implementations):
    """
    :param rows: Measured rows
    :param implementations: Names of measured implementations
    :return: List of (metric, value per implementation) tuples
    """
    by_impl = {name: [row for row in rows if row["implementation"] == name] for name in implementations}

    def column(metric):
        return [metric[0]] + [metric[1](by_impl[name]) for name in implementations]

    metrics = [
        ("specifications", len),
        ("mean pairwise matrix size", lambda r: f"{statistics.mean(x['pairwise_size'] for x in r):.2f}"),
        (
            "mean reduction against the full matrix",
            lambda r: f"{statistics.mean(1 - x['pairwise_size'] / x['full_matrix'] for x in r):.1%}",
        ),
        (
            "mean pairwise matrix size / lower bound",
            lambda r: f"{statistics.mean(x['pairwise_size'] / x['lower_bound'] for x in r):.3f}",
        ),
        (
            "specifications reaching the lower bound",
            lambda r: f"{sum(x['pairwise_size'] == x['lower_bound'] for x in r)}",
        ),
        ("mean final matrix size", lambda r: f"{statistics.mean(x['final_size'] for x in r):.2f}"),
        ("specifications ending by exhaustion", lambda r: f"{sum(x['exhausted'] for x in r)}"),
        ("total duration of the pairwise phase [s]", lambda r: f"{sum(x['pairwise_time'] for x in r):.2f}"),
        ("total duration of the complete generation [s]", lambda r: f"{sum(x['final_time'] for x in r):.2f}"),
    ]
    summary = [column(metric) for metric in metrics]

    if len(implementations) == 2:
        for phase, matrix in (("pairwise", "pairwise matrix"), ("final", "final matrix")):
            diffs = [cur[f"{phase}_size"] - base[f"{phase}_size"] for base, cur in zip(*by_impl.values())]
            smaller, equal = sum(d < 0 for d in diffs), sum(d == 0 for d in diffs)
            summary.append(
                [
                    f"{matrix}: current smaller / equal / larger",
                    "",
                    f"{smaller} / {equal} / {len(diffs) - smaller - equal}",
                ]
            )
            total = sum(base[f"{phase}_size"] for base in by_impl[implementations[0]])
            summary.append([f"{matrix}: total size change", "", f"{sum(diffs):+d} ({sum(diffs) / total:+.2%})"])
    return summary


def save(figure, path):
    """
    Save the figure as SVG and as PDF, which LaTeX includes without the need of Inkscape, and close it
    :param figure: Figure to save
    :param path: Path of the output files without the suffix
    """
    figure.tight_layout()
    for suffix in (".svg", ".pdf"):
        figure.savefig(path.with_suffix(suffix))
    plt.close(figure)


def style_axes(axes, title, xlabel, ylabel):
    """Apply recessive grid and neutral ink to the axes"""
    axes.set_title(title, color=TEXT_PRIMARY, loc="left", fontsize=11)
    axes.set_xlabel(xlabel, color=TEXT_SECONDARY)
    axes.set_ylabel(ylabel, color=TEXT_SECONDARY)
    axes.grid(True, color=GRID, linewidth=0.6)
    axes.set_axisbelow(True)
    axes.tick_params(colors=TEXT_SECONDARY, labelsize=9)
    for side in ("top", "right"):
        axes.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        axes.spines[side].set_color(GRID)


def plot_reduction(rows, implementations, output_dir):
    """Pairwise matrix size against the full matrix size"""
    figure, axes = plt.subplots(figsize=(6, 4))
    for name in implementations:
        data = [row for row in rows if row["implementation"] == name]
        axes.scatter(
            [row["full_matrix"] for row in data],
            [row["pairwise_size"] for row in data],
            s=28,
            marker=style(name)[1],
            color=style(name)[0],
            edgecolors="white",
            linewidths=0.6,
            alpha=0.75,
            label=name,
        )
    limits = [1, max(row["full_matrix"] for row in rows)]
    axes.plot(limits, limits, color=REFERENCE, linestyle="--", linewidth=1.2, label="full matrix")
    axes.set_xscale("log")
    axes.set_yscale("log")
    style_axes(axes, "Pairwise matrix size vs full matrix size", "full matrix size (log)", "configurations (log)")
    axes.legend(frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY)
    save(figure, output_dir / "reduction")


def quartiles_by_kinds(rows, implementation, key, kinds):
    """
    :param rows: Measured rows
    :param implementation: Name of the implementation whose rows are aggregated
    :param key: Measured value to aggregate
    :param kinds: Sorted numbers of kinds
    :return: Lists of first quartiles, medians and third quartiles of the value for each number of kinds
    """
    lower, medians, upper = [], [], []
    for k in kinds:
        values = [row[key] for row in rows if row["implementation"] == implementation and row["kinds"] == k]
        quartiles = statistics.quantiles(values, n=4) if len(values) > 1 else values * 3
        lower.append(quartiles[0])
        medians.append(quartiles[1])
        upper.append(quartiles[2])
    return lower, medians, upper


def plot_growth(rows, implementations, output_dir):
    """Growth of the full matrix and the pairwise matrix size with the number of kinds"""
    kinds = sorted({row["kinds"] for row in rows})
    # The full matrix size does not depend on the implementation, it is taken from the rows of the first one
    series = [("full matrix", implementations[0], "full_matrix", REFERENCE, "s")] + [
        (f"pairwise, {name}", name, "pairwise_size", *style(name)) for name in implementations
    ]

    figure, axes = plt.subplots(figsize=(6, 4))
    for label, implementation, key, color, marker in series:
        lower, medians, upper = quartiles_by_kinds(rows, implementation, key, kinds)
        axes.fill_between(kinds, lower, upper, color=color, alpha=0.18, linewidth=0)
        axes.plot(kinds, medians, color=color, marker=marker, markersize=6, linewidth=1.5, label=label)
    axes.set_yscale("log")
    axes.set_xticks(kinds, [str(k) for k in kinds])
    style_axes(axes, "Matrix size by number of kinds", "number of kinds", "configurations (log)")
    axes.legend(
        frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY, title="median, band = middle 50 %", title_fontsize=8
    ).get_title().set_color(TEXT_SECONDARY)
    save(figure, output_dir / "growth")


def plot_lower_bound(rows, implementations, output_dir):
    """Ratio of the pairwise matrix size to the lower bound, grouped by the number of kinds"""
    kinds = sorted({row["kinds"] for row in rows})
    width = 0.8 / len(implementations)
    figure, axes = plt.subplots(figsize=(6, 4))
    for index, name in enumerate(implementations):
        ratios = [row for row in rows if row["implementation"] == name]
        data = [[row["pairwise_size"] / row["lower_bound"] for row in ratios if row["kinds"] == k] for k in kinds]
        positions = [k + (index - (len(implementations) - 1) / 2) * width for k in kinds]
        axes.boxplot(
            data,
            positions=positions,
            widths=width * 0.85,
            patch_artist=True,
            boxprops={"facecolor": style(name)[0], "edgecolor": "white", "linewidth": 1},
            medianprops={"color": "white", "linewidth": 1.5},
            whiskerprops={"color": style(name)[0], "linewidth": 1.2},
            capprops={"color": style(name)[0], "linewidth": 1.2},
            flierprops={"marker": style(name)[1], "markerfacecolor": style(name)[0], "markeredgecolor": "white"},
        )
        axes.plot([], [], marker="s", linestyle="", color=style(name)[0], label=name)
    axes.axhline(1, color=REFERENCE, linestyle="--", linewidth=1.2, label="lower bound")
    axes.set_xticks(kinds, [str(k) for k in kinds])
    title = "Pairwise matrix size relative to the lower bound"
    style_axes(axes, title, "number of kinds", "pairwise matrix size / lower bound")
    axes.legend(frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY)
    save(figure, output_dir / "lower_bound")


def plot_difference(rows, implementations, output_dir):
    """Per-specification difference of matrix sizes between the current generator and the compared commit"""
    compared, current = implementations
    base = [row for row in rows if row["implementation"] == compared]
    cur = [row for row in rows if row["implementation"] == current]
    figure, all_axes = plt.subplots(1, 2, figsize=(7, 3.4), sharey=True)
    for axes, phase, title in zip(all_axes, ("pairwise", "final"), ("Pairwise phase", "Complete generation")):
        diffs = [c[f"{phase}_size"] - b[f"{phase}_size"] for b, c in zip(base, cur)]
        values = range(min(diffs), max(diffs) + 1)
        counts = [diffs.count(value) for value in values]
        axes.bar(values, counts, width=0.9, color=style(current)[0], edgecolor="white", linewidth=1)
        axes.set_yscale("log")
        axes.set_ylim(0.8, len(diffs) * 5)
        axes.annotate(
            f"{diffs.count(0) / len(diffs):.0%} unchanged",
            xy=(0, diffs.count(0)),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            fontsize=9,
            color=TEXT_PRIMARY,
        )
        style_axes(axes, title, "", "number of specifications (log)" if phase == "pairwise" else "")
    figure.supxlabel(
        f"difference in the number of configurations ({current} − {compared})", color=TEXT_SECONDARY, fontsize=10
    )
    save(figure, output_dir / "difference")


def plot_runtime(rows, implementations, output_dir):
    """Duration of the complete generation against the number of required pairs"""
    figure, axes = plt.subplots(figsize=(6, 4))
    for name in implementations:
        data = [row for row in rows if row["implementation"] == name]
        axes.scatter(
            [row["pairs"] for row in data],
            [row["final_time"] * 1000 for row in data],
            s=28,
            marker=style(name)[1],
            color=style(name)[0],
            edgecolors="white",
            linewidths=0.6,
            alpha=0.75,
            label=name,
        )
    axes.set_xscale("log")
    axes.set_yscale("log")
    pairs = [row["pairs"] for row in rows]
    axes.set_xticks([tick for tick in (10, 20, 50, 100, 200, 500, 1000, 2000) if min(pairs) <= tick <= max(pairs)])
    axes.xaxis.set_major_formatter(ScalarFormatter())
    axes.xaxis.set_minor_formatter(NullFormatter())
    style_axes(axes, "Duration of the complete generation", "number of required pairs (log)", "duration [ms] (log)")
    axes.legend(frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY)
    save(figure, output_dir / "runtime")


# pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
@click.command()
@click.option("--samples", default=300, show_default=True, help="Number of random specifications")
@click.option("--seed", default=0, show_default=True, help="Seed of the random input generator")
@click.option("--kinds", nargs=2, type=int, default=(3, 8), show_default=True, help="Range of number of kinds")
@click.option("--values", nargs=2, type=int, default=(2, 6), show_default=True, help="Range of values per kind")
@click.option(
    "--diff-commit",
    default=DEFAULT_DIFF_COMMIT,
    show_default=True,
    help="Git commit of the generator to compare against (default is the original implementation), "
    "empty to measure only the current generator",
)
@click.option(
    "--output-dir", type=click.Path(file_okay=False, path_type=Path), default=Path("perf/results"), show_default=True
)
def main(samples, seed, kinds, values, diff_commit, output_dir):
    """Measure effectiveness of the pairwise generator on random specifications and plot the results"""
    if kinds[0] < 2 or values[0] < 1:
        raise click.BadParameter("at least two kinds with at least one value are required")
    logger.remove()
    implementations = {CURRENT: Pairwise}
    if diff_commit:
        compared = ORIGINAL if diff_commit == DEFAULT_DIFF_COMMIT else f"commit {diff_commit}"
        implementations = {compared: load_commit(diff_commit), CURRENT: Pairwise}

    rng = random.Random(seed)
    rows = []
    with click.progressbar(range(samples), label="Measuring", file=sys.stderr) as specifications:
        for index in specifications:
            parameters = random_parameters(rng, kinds, values)
            for name, implementation in implementations.items():
                rows.append({"specification": index, "implementation": name, **measure(implementation, parameters)})

    output_dir.mkdir(parents=True, exist_ok=True)
    with open(output_dir / "results.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)

    summary = summarize(rows, list(implementations))
    with open(output_dir / "summary.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerow(["metric", *implementations])
        writer.writerows(summary)
    width = max(len(line[0]) for line in summary)
    cell_width = max(16, *(len(name) for name in implementations))
    click.echo(f"{'metric':<{width}}  " + "  ".join(f"{name:>{cell_width}}" for name in implementations))
    for metric, *cells in summary:
        click.echo(f"{metric:<{width}}  " + "  ".join(f"{cell:>{cell_width}}" for cell in cells))

    plt.rcParams.update({"svg.fonttype": "none", "pdf.fonttype": 42, "font.family": "sans-serif"})
    plot_reduction(rows, list(implementations), output_dir)
    plot_growth(rows, list(implementations), output_dir)
    plot_lower_bound(rows, list(implementations), output_dir)
    plot_runtime(rows, list(implementations), output_dir)
    if diff_commit:
        plot_difference(rows, list(implementations), output_dir)
    click.echo(f"Results and plots written to {output_dir}", err=True)


if __name__ == "__main__":
    main()  # pylint: disable=no-value-for-parameter
