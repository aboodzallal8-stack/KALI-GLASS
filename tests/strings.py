"""Collects every English string the interface can show, for the translation test."""
import ast
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "kaliglass"
TABLES = {"STYLE_NAMES", "CATS", "POWER"}


def consts(node):
    """String constants a t()/T() argument can evaluate to."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.IfExp):
        yield from consts(node.body)
        yield from consts(node.orelse)


def collect():
    out = set()
    for f in ROOT.rglob("*.py"):
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("t", "T") and n.args:
                out |= set(consts(n.args[0]))
            elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "create" and len(n.args) > 1:
                out |= set(consts(n.args[1]))                      # backup reasons
            elif isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict) and getattr(n.targets[0], "id", "") == "WORDS":
                out |= {v.value for v in n.value.values}
            elif isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and n.exc.args:
                out |= set(consts(n.exc.args[0]))
            elif isinstance(n, ast.Assign):
                names = [x.id for tg in n.targets for x in ast.walk(tg) if isinstance(x, ast.Name)]
                if set(names) & TABLES:
                    out |= {v.value for v in n.value.values}
                elif names == ["EASY"]:
                    out |= {v.value for e in n.value.elts for v in e.elts[4:]}
                elif names == ["OWN"]:
                    out |= {v.value for e in n.value.elts for v in e.elts[1:3]}
                elif names == ["WEAR"]:
                    out |= {e.elts[1].value for e in n.value.elts}
                elif names == ["EXPERT"]:
                    out |= {e.elts[1].value for e in n.value.elts}
                elif names == ["CABLE"]:
                    out.add(n.value.value)
                elif names == ["PAGES"]:
                    out |= {e.elts[1].value for e in n.value.elts if isinstance(e, ast.Tuple)}
                elif names[:1] in (["title"], ["lead"]) and isinstance(n.value, (ast.Tuple, ast.Constant)):
                    vals = n.value.elts[:2] if isinstance(n.value, ast.Tuple) else [n.value]
                    out |= {v.value for v in vals if isinstance(v, ast.Constant) and isinstance(v.value, str)}
    out |= {k.capitalize() for k in "blue teal green yellow orange red pink purple slate".split()}
    out |= {"Applications", "Window frames", "Panel", "Wallpaper", "Manual backup", "Processor", "Memory", "Graphics", "Home disk",
            "Download", "Upload", "Unknown desktop", "Blur strength", "Round window corners", "Unfocused windows", "Shadow strength"}
    out |= {"Glass top panel", "Splits your panel into floating pieces of glass.", "Glass island", "In the middle of the top edge: time, date, weather, the song, and your Roblox ping. Click it for the quick panel, click the song to pause it, turn the mouse wheel on it for the volume.", "All apps", "The first icon of the dock opens every app on one sheet of glass, with a search field.", "Dock", "Your apps along the bottom. Right-click an app to keep or remove it.", "Hide the dock in apps", "It slides away while an app is in front. Touch the bottom edge of the screen with the mouse to bring it back.",
            "Music card", "Shows what is playing in your browser or music app.", "Clock and weather card", "Appears once you save your city below. Drag the cards anywhere you like.",
            "Words of the song", "Shows the words in time with the music. The song's name goes to lrclib.net, a free library, to find them.", "The window you use",
            "Ignored by Roblox: {}", "Not for Linux: {}", "Not in Roblox: {}",
            "Computer card", "Processor, graphics card and memory, with their heat.",
            "Show where the server is", "Sober tells the server's country when you join.", "Sharper picture on 4K screens", "Leave it off on a normal screen.",
            "GameMode", "Gives the game more processor time while it runs.", "OpenGL instead of Vulkan", "Only for crashes or a black screen. Vulkan is faster on NVIDIA."}
    out |= {json.loads(f.read_text("utf-8"))["note"] for f in (ROOT / "assets/flag_presets").glob("*.json")}
    return {s for s in out if any(c.isalpha() for c in s)} - {"bad backup id", "no X display"}


if __name__ == "__main__":
    ar = json.loads((ROOT / "assets/ar.json").read_text("utf-8")) if (ROOT / "assets/ar.json").exists() else {}
    for s in sorted(collect() - ar.keys()):
        print(repr(s))
