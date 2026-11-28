#!/usr/bin/env python3
"""Compile maintained TeX documents without leaving auxiliary files beside them."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys


PROJECT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", type=Path, help="TeX paths relative to the current directory")
    args = parser.parse_args()
    if shutil.which("xelatex") is None:
        parser.error("XeLaTeX is required; install a TeX distribution first.")
    sources = args.sources or sorted(
        path for folder in ("docs", "experiment")
        for path in (PROJECT / folder).glob("*.tex")
    )
    for supplied in sources:
        source = supplied.resolve()
        if source.suffix.lower() != ".tex" or not source.is_file():
            parser.error(f"Not an existing TeX file: {supplied}")
        try:
            relative = source.relative_to(PROJECT)
        except ValueError:
            parser.error(f"TeX sources must be inside this project: {supplied}")
        output = PROJECT / "build" / "latex" / relative.with_suffix("")
        output.mkdir(parents=True, exist_ok=True)
        for pass_number in (1, 2):
            result = subprocess.run(
                ["xelatex", "-interaction=nonstopmode", "-halt-on-error", "-file-line-error",
                 f"-output-directory={output}", source.name],
                cwd=source.parent, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            )
            (output / f"pass-{pass_number}.txt").write_bytes(result.stdout)
            if result.returncode:
                sys.stderr.write(result.stdout.decode(errors="replace"))
                return result.returncode
        (output / source.with_suffix(".pdf").name).replace(source.with_suffix(".pdf"))
        log = (output / source.with_suffix(".log").name).read_text(errors="replace")
        warnings = [line for line in log.splitlines() if any(
            marker in line for marker in ("Overfull", "Underfull", "Missing character", "Warning:")
        )]
        print(f"Built {relative.with_suffix('.pdf')}")
        for warning in warnings:
            print(f"  {warning}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
