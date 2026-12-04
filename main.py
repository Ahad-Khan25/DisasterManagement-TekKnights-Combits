"""Single CLI entry point: `python main.py <file>` (no flags, no hints, no edits).
Handles both the initial message pack and every subsequent follow-up message identically."""
import sys
from src.core import orchestrator
from src.relief import report


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python main.py <path-to-messages-file>")
    st = orchestrator.run_file(sys.argv[1])
    report.render_all(st, print_stdout=True)


if __name__ == "__main__":
    main()
