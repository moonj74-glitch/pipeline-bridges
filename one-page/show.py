"""Read YouTube, make the page, open it. One step for Jason.

    python show.py DATA.json FOLDER --channel UC...

FOLDER keeps the page and the YouTube numbers. Without internet the page shows the last numbers and their day.
"""
import os
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402
import youtube  # noqa: E402


def main(argv):
    if len(argv) != 4 or argv[2] != "--channel":
        print(__doc__)
        return 2
    folder = Path(argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    numbers, page = folder / "youtube.json", folder / "Songs, videos and sales.html"
    youtube.main([argv[0], str(numbers), *argv[2:]])  # it says itself when it could not read
    done = build.main(["build.py", argv[0], str(page), *([str(numbers)] if numbers.exists() else [])])
    if done == 0:
        webbrowser.open(page.resolve().as_uri())
    return done


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
