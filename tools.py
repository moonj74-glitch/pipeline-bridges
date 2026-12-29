"""The one command for Jason's tools, from any folder:

    py C:\\Users\\jason\\api-programs\\pipeline-bridges\\tools.py list
    py C:\\Users\\jason\\api-programs\\pipeline-bridges\\tools.py <tool> --help

The same as `py -m pipeline_bridges.suite`, which only works inside this folder. Your own folder stays the working folder.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline_bridges.suite import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
