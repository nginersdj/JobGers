"""Module entrypoint delegating `python -m evals.runner` (`make evals`) to `evals.run_evals`."""

from __future__ import annotations

import sys

from evals.run_evals import main

if __name__ == "__main__":
    sys.exit(main())
