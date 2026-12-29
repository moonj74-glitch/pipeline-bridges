# One page

Songs, videos, sales, what is next and what was taken down, on one page Jason can open on his phone.

    python build.py DATA.json PAGE.html

- Python 3.9 or newer. Nothing to install, no internet, no AI.
- `DATA.json` holds real figures, so it never goes in this repository. The tests use invented songs.
- To update: change the data, run the command again. Bad data is refused with the reason, and the old page stays.
- A number nobody has read is left out; the page says so. Never write 0 for it.
- Every number carries where it was read and when. Streams from different companies are not added together.

Tests: `python -m unittest test_build`
