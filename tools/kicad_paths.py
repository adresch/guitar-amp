"""KiCad install paths (macOS or Windows) and the design module to build."""
import importlib.util, os, sys

_MAC = "/Applications/KiCad/KiCad.app/Contents/"
_WIN = "C:/Program Files/KiCad/10.0/"
if os.path.isdir(_MAC):
    KLIB, KFP, KICAD_CLI = _MAC + "SharedSupport/symbols/", _MAC + "SharedSupport/footprints/", _MAC + "MacOS/kicad-cli"
else:
    KLIB, KFP, KICAD_CLI = _WIN + "share/kicad/symbols/", _WIN + "share/kicad/footprints/", _WIN + "bin/kicad-cli.exe"


def load_design():
    """design.py from AMP_DESIGN_DIR (another board), else the one next to this file (Proto 1)."""
    d = os.environ.get("AMP_DESIGN_DIR") or os.path.dirname(os.path.abspath(__file__))
    if "design" in sys.modules and os.path.dirname(os.path.abspath(sys.modules["design"].__file__)) == os.path.abspath(d):
        return sys.modules["design"]
    spec = importlib.util.spec_from_file_location("design", os.path.join(d, "design.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["design"] = mod
    spec.loader.exec_module(mod)
    return mod
