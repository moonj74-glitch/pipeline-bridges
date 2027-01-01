# One page

Songs, videos, sales, what is next and what was taken down, on one page Jason can open on his phone.

    python build.py DATA.json PAGE.html

- YouTube fills itself in: `python youtube.py DATA.json YOUTUBE.json --channel UC...`, then `python build.py DATA.json PAGE.html YOUTUBE.json`. It reads YouTube's public feeds (newest 15 videos, newest 15 Shorts, 15 most watched) and checks whether the YouTube links still open. No key and no sign-in. Views of other videos are not in the free feeds.
- `python show.py DATA.json FOLDER --channel UC...` does both and opens the page. In Jason's Tools it is the button "My songs, videos and sales".
- `needs` in the data is the list "What needs you", at the top. Leave it out when nobody has looked; write `[]` when there is nothing.
- Python 3.9 or newer. Nothing to install, no AI. Only `youtube.py` uses the internet.
- `DATA.json` holds real figures, so it never goes in this repository. The tests use invented songs.
- To update: change the data, run the command again. Bad data is refused with the reason, and the old page stays.
- A number nobody has read is left out; the page says so. Never write 0 for it.
- Every number carries where it was read and when. Streams from different companies are not added together.

Tests: `python -m unittest test_build test_youtube`
