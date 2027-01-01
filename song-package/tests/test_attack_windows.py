from pathlib import PureWindowsPath

from song_package import cli


def test_reserved_windows_device_before_extension(monkeypatch):
    def inspect(args):
        name = args.file_title + " (LYR).pdf"
        assert PureWindowsPath(name).stem.split(".")[0].upper() != "CON", name
        raise cli.Problem("Stop before making files")

    monkeypatch.setattr(cli, "make", inspect)
    cli.main(["make", "--title", "CON:?.blue", "--song", "x.wav", "--lyrics", "x.txt",
              "--out", "Nest", "--year", "2027", "--by", "Ink"])
