"""Składa tryb-dziecka.sh z head.sh + child_mode.py + tail.sh."""
import pathlib

here = pathlib.Path(__file__).parent
py = (here / "child_mode.py").read_text()
assert "PYEOF" not in py
out = here / "tryb-dziecka.sh"
out.write_text((here / "head.sh").read_text() + py + (here / "tail.sh").read_text())
print(out)
