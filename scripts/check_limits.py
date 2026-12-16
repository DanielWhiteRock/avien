"""Guard rails: no Python file over the line limit, and enough tests by line count."""

import argparse
from pathlib import Path


def count_lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-lines", type=int, default=400)
    parser.add_argument("--min-test-ratio", type=float, default=0.70)
    parser.add_argument("--report-ratio-only", action="store_true")
    args = parser.parse_args()
    code = {path: count_lines(path) for path in Path("src").rglob("*.py")}
    tests = {path: count_lines(path) for path in Path("tests").rglob("*.py")}
    too_long = [path for path, lines in (code | tests).items() if lines > args.max_lines]
    for path in too_long:
        print(f"FAIL {path} is over {args.max_lines} lines")
    ratio = sum(tests.values()) / max(1, sum(tests.values()) + sum(code.values()))
    low = ratio < args.min_test_ratio
    print(f"{'LOW' if low else 'ok'} test share {ratio:.2f} (minimum {args.min_test_ratio:.2f})")
    return 1 if too_long or (low and not args.report_ratio_only) else 0


if __name__ == "__main__":
    raise SystemExit(main())
