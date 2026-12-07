#!/usr/bin/env python3
"""Build the Gallery Zero website (GitHub Pages) from the theme specs and READMEs.

Reads themes/*.json for colors and placards, each collection README for the
wall text, and writes a static site: index.html, the .terminal profiles and the
ports to other terminals (terminals/<app>/), a zip of every theme and a zip per
collection for each terminal, the share image, and the four gilt frames that take
turns around the hero terminal (tools/assets/frame-*.webp).

    python3 tools/build_site.py --out _site
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import zipfile
from pathlib import Path
from urllib.parse import quote

if __package__:
    from . import ports
else:  # run as a script, with tools/ on sys.path
    import ports

ROOT = Path(__file__).resolve().parent.parent
SITE_URL = "https://bigcactuslabs.github.io/gallery-zero/"
REPO_URL = "https://github.com/BigCactusLabs/gallery-zero"
INSTALL_URL = "https://raw.githubusercontent.com/BigCactusLabs/gallery-zero/main/install.sh"
INSTALL_CMD = f"curl -fsSL {INSTALL_URL} | sh"
ZIP_NAME = "gallery-zero.zip"
OG_NAME = "og.png"

# The hero's frames take turns as the palettes rotate, in an order shuffled on each page load.
# Two are original images, generated for the gallery: a Louis XV swept frame whose acanthus runs
# on as gold circuit traces over a black lattice, and one whose pierced rocaille branches like a
# neural network, with a gold bead at each node. Two are CC0 photographs from the Metropolitan
# Museum of Art, cut out of their backdrops: a French ogee frame of about 1720-30 from the
# Robert Lehman Collection (1975.1.2535), and the frame on Sébastien Bourdon's "A Classical
# Landscape" (1985.90). "size" is the cut-out in tools/assets; "sight" is its opening, plus a
# few px tucked under the frame's lip.
OGEE_SOURCE = "https://commons.wikimedia.org/wiki/File:Ogee_frame_MET_SF-1975-1-2535.jpg"
BOURDON_SOURCE = "https://commons.wikimedia.org/wiki/File:A_Classical_Landscape_MET_LC-1985_90-1.jpg"
FRAMES = [
    {"file": "frame-circuit.webp", "size": (1600, 1197), "sight": (206, 214, 1392, 980)},
    {"file": "frame-neural.webp", "size": (1600, 1180), "sight": (208, 216, 1387, 960)},
    {"file": "frame-ogee.webp", "size": (1600, 1167), "sight": (196, 197, 1405, 982)},
    {"file": "frame-bourdon.webp", "size": (1600, 1277), "sight": (174, 174, 1426, 1107)},
]

# Hanging order on the site, matching the top-level README.
COLLECTIONS = ("rothko", "de-amaral", "condo", "monet", "tanaka", "riley", "pelton", "demuth")

ANSI = (
    "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
    "bright_black", "bright_red", "bright_green", "bright_yellow",
    "bright_blue", "bright_magenta", "bright_cyan", "bright_white",
)
EXTRA = ("background", "foreground", "bold", "cursor", "cursor_text", "selection")


def inline_md(text: str) -> str:
    """Escape text and render the inline Markdown the READMEs use."""
    out = html.escape(text, quote=False)
    out = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", out)
    out = re.sub(r"\x60([^\x60]+)\x60", r"<code>\1</code>", out)
    out = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", out)
    return out


def parse_readme(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    head, _, rest = text.partition("\n---\n")
    paras = [p.strip() for p in head.split("\n\n") if p.strip() and not p.startswith("#")]
    works: dict[str, str] = {}
    order: list[str] = []
    for block in re.split(r"^### ", rest, flags=re.M)[1:]:
        title, _, body = block.partition("\n")
        body = body.split("\n---", 1)[0]
        prose = [p.strip() for p in body.split("\n\n") if p.strip() and not p.strip().startswith("<img")]
        works[title.strip()] = " ".join(prose)
        order.append(title.strip())
    return {"lede": paras[0], "intro": paras[1:], "works": works, "order": order}


def profile_path(collection: str, name: str) -> Path:
    matches = [p for p in (ROOT / collection).glob("*.terminal") if p.stem.split(" — ", 1)[-1] == name]
    if len(matches) != 1:
        raise SystemExit(f"expected one profile for {collection}/{name}, found {len(matches)}")
    return matches[0]


def load() -> list[dict]:
    collections = []
    for slug in COLLECTIONS:
        spec = json.loads((ROOT / "themes" / f"{slug}.json").read_text(encoding="utf-8"))
        wall = parse_readme(ROOT / slug / "README.md")
        by_name = {t["name"]: t for t in spec["themes"]}
        if set(by_name) != set(wall["order"]):
            raise SystemExit(f"{slug}: README works {sorted(wall['order'])} != themes {sorted(by_name)}")
        works = []
        for name in wall["order"]:
            theme = by_name[name]
            path = profile_path(slug, name)
            works.append({
                "name": name,
                "profile": f'{spec["artist"]} — {name}',  # the Terminal.app profile name, which the ports share
                "slug": theme["slug"],
                "colors": theme["colors"],
                "placard": theme["depth"].get("window_title", name),
                "alpha": theme["depth"].get("background_alpha", 1.0),
                "text": wall["works"][name],
                "file": f"{slug}/{path.name}",
            })
        collections.append({"slug": slug, "artist": spec["artist"], "lede": wall["lede"],
                            "intro": wall["intro"], "works": works})
    return collections


def href(rel: str) -> str:
    return "/".join(quote(part) for part in rel.split("/"))


def style_vars(colors: dict) -> str:
    keys = ANSI + EXTRA
    return ";".join(f"--{k.replace('_', '-')}:{colors[k]}" for k in keys)


def session(collection: str) -> str:
    """A short shell session that uses every slot of the palette."""
    c = collection
    span = lambda cls, text: f'<span class="{cls}">{text}</span>'
    swatch = lambda keys: "".join(f'<i data-k="{k}" style="background:var(--{k.replace("_", "-")})"></i>' for k in keys)
    chips = [span("chips", swatch(ANSI[:8])), span("chips", swatch(ANSI[8:]))]
    files = [span("c-bright-blue b", "studies/"), span("c-bright-green b", "hang.sh*"),
             span("c-cyan", "notes.md"), span("c-yellow", "palette.json")]
    diff = [f' canvas.txt | 6 {span("c-green", "+++")}{span("c-red", "---")}',
            f' {span("c-bright-yellow", "frame.toml")} | 2 {span("c-bright-green", "+")}{span("c-bright-red", "-")}']
    glyphs = (f'{span("b", "phosphor on glass")} {span("c-bright-magenta", "✦")} {span("c-bright-cyan", "◐")} '
              f'{span("c-white", "░")}{span("c-bright-white", "▓")}')
    cursor = span("cursor", " ")
    prompt = f'{span("c-blue dir", f"~/{c}")} {span("c-magenta", "main")} {span("c-bright-black", "❯")} '
    return "\n".join([
        f'{prompt}ls -F',
        "  ".join(files),
        f'{prompt}git diff --stat',
        *diff,
        f'{prompt}echo "{span("sel", "phosphor on glass")}"',
        glyphs,
        *chips,
        f'{prompt}{cursor}',
    ])


def hang(frames: list[dict]) -> dict:
    """Lay the frames over one easel, scaled so their openings share a top edge and a width.

    Returns the template's easel values: the easel's proportions, the opening's place on it,
    and each frame's box and opening height as CSS and markup.
    """
    boxes = []
    for f in frames:
        (w, h), (left, top, right, bottom) = f["size"], f["sight"]
        k = 1 / (right - left)   # scale: the opening is 1 wide
        boxes.append((-left * k, -top * k, w * k, h * k, (bottom - top) * k))
    x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
    ew = max(b[0] + b[2] for b in boxes) - x0
    eh = max(b[1] + b[3] for b in boxes) - y0
    pct = lambda part, whole: f"{100 * part / whole:.3f}%"
    css, imgs = [], []
    for i, (f, (x, y, w, h, sight_h)) in enumerate(zip(frames, boxes)):
        css.append(
            f'.gilt .f{i} {{ left: {pct(x - x0, ew)}; top: {pct(y - y0, eh)}; width: {pct(w, ew)}; height: {pct(h, eh)}; }}\n'
            f'.gilt[data-frame="{i}"] .f{i} {{ opacity: 1; }}\n'
            f'.gilt[data-frame="{i}"] .hero-term {{ height: {pct(sight_h, eh)}; }}'
        )
        imgs.append(f'<img class="frame f{i}" src="{f["file"]}" width="{f["size"][0]}" height="{f["size"][1]}" alt="">')
    return {
        "easel_w": f"{ew:.4f}", "easel_h": f"{eh:.4f}", "sight_left": pct(-x0, ew), "sight_top": pct(-y0, eh),
        "sight_w": pct(1, ew), "frames_css": "\n".join(css), "frames_html": "".join(imgs),
    }


def window(work: dict, collection: str, extra_class: str = "") -> str:
    return (
        f'<div class="term {extra_class}" style="{style_vars(work["colors"])}">'
        f'<div class="bar"><span class="lights"><i></i><i></i><i></i></span>'
        f'<span class="placard">{html.escape(work["placard"])}</span></div>'
        f'<pre aria-hidden="true">{session(collection)}</pre></div>'
    )


def featured_works(collections: list[dict]) -> list[dict]:
    """The work the top-level README highlights for each collection."""
    picks = re.findall(r"^### (.+)$", (ROOT / "README.md").read_text(encoding="utf-8"), flags=re.M)
    return [next(w for w in c["works"] if w["name"] == pick) for c, pick in zip(collections, picks, strict=True)]


def room_zip(slug: str, app: str = "terminal") -> str:
    return f"gallery-zero-{slug}.zip" if app == "terminal" else f"gallery-zero-{slug}-{app}.zip"


def all_zip(app: str = "terminal") -> str:
    return ZIP_NAME if app == "terminal" else f"gallery-zero-{app}.zip"


def port_work(work: dict, collection: str) -> ports.Work:
    return ports.Work(work["profile"], f'{collection}-{work["slug"]}', work["placard"], work["colors"])


def port_file(work: dict, collection: str, app: str) -> str:
    return f"{ports.PORTS_DIR}/{app}/{ports.BY_APP[app].filename(port_work(work, collection))}"


# The lobby's terminal picker: how to install a downloaded file, and the shell command.
# The first entry is the default. The text is trusted HTML.
INSTALL_HELP = {
    "terminal": "Drag a <code>.terminal</code> file into Terminal &rsaquo; Settings &rsaquo; Profiles "
                "(or use <strong>&hellip; &rsaquo; Import&hellip;</strong>) &mdash; macOS blocks "
                "double-clicking browser downloads.",
    "ghostty": "Put a file in <code>~/.config/ghostty/themes</code>, then name it in your Ghostty "
               "config: <code>theme = Rothko — Four Darks in Red</code>.",
    "iterm2": "In iTerm2 &rsaquo; Settings &rsaquo; Profiles &rsaquo; Colors, open "
              "<strong>Color Presets&hellip; &rsaquo; Import&hellip;</strong> and pick an "
              "<code>.itermcolors</code> file.",
    "kitty": "Put a file in <code>~/.config/kitty/themes</code>, then choose it with "
             "<code>kitten themes</code>.",
    "wezterm": "Put a file in <code>~/.config/wezterm/colors</code>, then set "
               "<code>config.color_scheme</code> to its name in <code>wezterm.lua</code>.",
    "alacritty": "Put a file in <code>~/.config/alacritty/themes</code>, then list its path in "
                 "<code>import</code> under <code>[general]</code> in <code>alacritty.toml</code>.",
    "warp": "Put a file in <code>~/.warp/themes</code> (Linux: <code>~/.local/share/warp-terminal/themes</code>), "
            "then choose it in Warp &rsaquo; Settings "
            "&rsaquo; Appearance &rsaquo; Themes.",
    "rex": "Import any Ghostty theme file in Rex &rsaquo; Settings &rsaquo; Themes &rsaquo; Import Theme, "
           "or run the installer below for per-pane, per-tab and per-session themes "
           "(<code>Option+Cmd+G</code> and <code>g0</code>).",
}
TERMINAL_PORT_ALIAS = {"rex": "ghostty"}
TERMINAL_LABELS = {"terminal": "Terminal"} | {port.app: port.label for port in ports.PORTS} | {"rex": "Rex"}


def install_cmd(app: str, collection: str | None = None) -> str:
    if app == "terminal":
        return INSTALL_CMD if not collection else f"{INSTALL_CMD} -s -- {collection}"
    tail = f" {collection}" if collection else ""
    return f"{INSTALL_CMD} -s -- --terminal {app}{tail}"


def cli_label(app: str, collection: str | None = None) -> str:
    if collection:
        where = "Terminal" if app == "terminal" else "your shell"
        return f"Or install this collection from {where}:"
    if app == "terminal":
        return "Or install from Terminal (add <code>-s -- rothko demuth</code> for specific packs):"
    return "Or install from your shell (add <code>rothko demuth</code> for specific packs):"


def work_ground(work: dict) -> str:
    return "light" if ports.is_light(work["colors"]["background"]) else "dark"


def favicon_for(colors: dict) -> str:
    return quote(
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        f"<rect width='32' height='32' rx='7' fill='{colors['background']}'/>"
        f"<rect x='6' y='6' width='20' height='6' rx='1.5' fill='{colors['red']}'/>"
        f"<rect x='6' y='14' width='20' height='5' rx='1.5' fill='{colors['black']}'/>"
        f"<rect x='6' y='21' width='20' height='5' rx='1.5' fill='{colors['blue']}'/></svg>"
    )


def strip_md(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    return re.sub(r"[`*]", "", text)


def terminals_payload(collection: str | None = None) -> dict[str, dict[str, str]]:
    terminals = {}
    for app, label in TERMINAL_LABELS.items():
        dl_app = TERMINAL_PORT_ALIAS.get(app, app)
        port = ports.BY_APP.get(dl_app)
        terminals[app] = {
            "label": label,
            "port": dl_app,
            "ext": port.extension if port else ".terminal",
            "unsafe": port.unsafe if port else "",
            "help": INSTALL_HELP[app],
            "cliLabel": cli_label(app, collection),
            "cmd": install_cmd(app, collection),
        }
    return terminals


def terminal_pills() -> str:
    return "".join(
        f'<label><input type="radio" name="terminal" value="{app}"{" checked" if i == 0 else ""}>'
        f'<span>{html.escape(label)}</span></label>'
        for i, (app, label) in enumerate(TERMINAL_LABELS.items())
    )


def work_card(c: dict, w: dict, is_pick: bool, prefix: str = "") -> str:
    wid = f'{c["slug"]}-{w["slug"]}'
    name = html.escape(w["name"])
    ground = work_ground(w)
    rel = f"{prefix}{href(w['file'])}"
    return (
        f'<article class="work{" feature" if is_pick else ""}" id="{wid}" data-ground="{ground}">'
        f'{window(w, c["slug"])}'
        f'<div class="caption"><div class="label"><h3><a href="#{wid}">{name}</a></h3>'
        f'<a class="dl" href="{rel}" data-file="{rel}" data-name="{html.escape(w["profile"])}" download>'
        f'Download<span class="vh"> {name}</span></a></div>'
        f'<p>{inline_md(w["text"])}</p></div></article>'
    )


# The share card is the repository's social preview too (GitHub: Settings > General >
# Social preview). Its source is a render of the lobby's own terminal windows.
OG_SOURCE = ROOT / ".github" / "social-preview.png"
OG_SIZE = (2560, 1280)


def render(collections: list[dict]) -> str:
    total = sum(len(c["works"]) for c in collections)
    dark_total = sum(1 for c in collections for w in c["works"] if work_ground(w) == "dark")
    light_total = total - dark_total
    featured = featured_works(collections)
    hero_data = json.dumps([
        {"vars": {f"--{k.replace('_', '-')}": w["colors"][k] for k in ANSI + EXTRA},
         "placard": w["placard"], "file": href(w["file"]), "name": w["name"], "profile": w["profile"], "dir": "~/" + c}
        for w, c in zip(featured, COLLECTIONS)
    ], ensure_ascii=False)
    nav = "".join(f'<a href="#{c["slug"]}" data-room="{c["slug"]}">{html.escape(c["artist"])}</a>' for c in collections)
    rooms = []
    for c, pick in zip(collections, featured, strict=True):
        # The featured work hangs first, full width; the rest keep README order.
        ordered = [pick] + [w for w in c["works"] if w is not pick]
        cards = [work_card(c, w, w is pick) for w in ordered]
        n_light = sum(1 for w in ordered if work_ground(w) == "light")
        n_dark = len(ordered) - n_light
        intro = "".join(f"<p>{inline_md(p)}</p>" for p in c["intro"])
        artist = html.escape(c["artist"])
        rooms.append(
            f'<section class="room" id="{c["slug"]}" data-light="{n_light}" data-dark="{n_dark}" aria-labelledby="{c["slug"]}-h">'
            f'<header class="wall"><h2 id="{c["slug"]}-h">{artist}</h2>'
            f'<p class="lede">{inline_md(c["lede"])}</p>{intro}'
            f'<p class="links"><a class="dl" href="{room_zip(c["slug"])}" data-room="{c["slug"]}" download>Download all {len(c["works"])}'
            f'<span class="vh"> {artist} themes</span></a>'
            f'<a class="src" href="{c["slug"]}/">Room page</a>'
            f'<a class="src" href="{REPO_URL}/tree/main/{c["slug"]}">Collection notes on GitHub</a></p></header>'
            f'<div class="works">{"".join(cards)}</div></section>'
        )
    first = featured[0]
    easel = hang(FRAMES)
    labels = list(TERMINAL_LABELS.values())
    description = (f"{total} color themes for macOS {', '.join(labels[:-1])} and {labels[-1]}, after paintings by "
                   "Mark Rothko, Olga de Amaral, George Condo, Claude Monet, Atsuko Tanaka, Bridget Riley, "
                   "Agnes Pelton and Charles Demuth.")
    terminals = terminals_payload()
    pills = terminal_pills()
    return TEMPLATE.format(
        base_css=BASE_CSS, swatch_js=SWATCH_JS,
        description=html.escape(description), site=SITE_URL, repo=REPO_URL, zip=ZIP_NAME,
        total=total, dark_total=dark_total, light_total=light_total,
        install_cmd=html.escape(INSTALL_CMD), install_help=INSTALL_HELP["terminal"], cli_label=cli_label("terminal"),
        pills=pills, terminals=json.dumps(terminals, ensure_ascii=False).replace("</", "<\\/"),
        nav=nav, rooms="".join(rooms), hero=window(first, COLLECTIONS[0], "hero-term"),
        hero_name=html.escape(first["placard"]), hero_file=href(first["file"]), hero_data=hero_data,
        favicon=FAVICON, og=OG_NAME, og_w=OG_SIZE[0], og_h=OG_SIZE[1],
        frame_count=len(FRAMES), ogee_source=OGEE_SOURCE, bourdon_source=BOURDON_SOURCE, **easel,
    )


def render_room(collection: dict, collections: list[dict], pick: dict) -> str:
    slug = collection["slug"]
    artist = html.escape(collection["artist"])
    count = len(collection["works"])
    ordered = [pick] + [w for w in collection["works"] if w is not pick]
    cards = "".join(work_card(collection, w, w is pick, prefix="../") for w in ordered)
    intro = "".join(f"<p>{inline_md(p)}</p>" for p in collection["intro"])
    labels = list(TERMINAL_LABELS.values())
    lede_plain = strip_md(collection["lede"])
    description = (f"{lede_plain} {count} free color themes for macOS {', '.join(labels[:-1])} and {labels[-1]}.")
    room_url = f"{SITE_URL}{slug}/"
    nav = "".join(
        f'<a href="../{c["slug"]}/"{" aria-current=\"page\"" if c["slug"] == slug else ""}>{html.escape(c["artist"])}</a>'
        for c in collections
    )
    terminals = terminals_payload(slug)
    cmd = install_cmd("terminal", slug)
    return ROOM_TEMPLATE.format(
        base_css=BASE_CSS, swatch_js=SWATCH_JS,
        artist=artist, slug=slug, count=count,
        title=f"{artist} Collection · Gallery Zero",
        description=html.escape(description),
        site=SITE_URL, room_url=room_url, repo=REPO_URL,
        zip=f"../{room_zip(slug)}",
        install_cmd=html.escape(cmd), install_help=INSTALL_HELP["terminal"],
        cli_label=cli_label("terminal", slug),
        pills=terminal_pills(),
        terminals=json.dumps(terminals, ensure_ascii=False).replace("</", "<\\/"),
        nav=nav, lede=inline_md(collection["lede"]), intro=intro, cards=cards,
        favicon=favicon_for(pick["colors"]), og=OG_NAME, og_w=OG_SIZE[0], og_h=OG_SIZE[1],
        ogee_source=OGEE_SOURCE, bourdon_source=BOURDON_SOURCE,
    )


def render_sitemap(collections: list[dict]) -> str:
    urls = [SITE_URL] + [f"{SITE_URL}{c['slug']}/" for c in collections]
    items = "".join(f"  <url><loc>{html.escape(u)}</loc></url>\n" for u in urls)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{items}</urlset>\n"
    )


FAVICON = quote(
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
    "<rect width='32' height='32' rx='7' fill='#34120f'/>"
    "<rect x='6' y='6' width='20' height='6' rx='1.5' fill='#e15a50'/>"
    "<rect x='6' y='14' width='20' height='5' rx='1.5' fill='#240b08'/>"
    "<rect x='6' y='21' width='20' height='5' rx='1.5' fill='#a77971'/></svg>"
)

ANSI_CSS = "\n".join(f".c-{k.replace('_', '-')} {{ color: var(--{k.replace('_', '-')}); }}" for k in ANSI)

BASE_CSS = f"""
:root {{
  --wall: #f3f3f2; --ink: #17171a; --muted: #5f5f66; --rule: #dcdcdc; --card: #ffffff;
  --serif: ui-serif, "New York", "Iowan Old Style", Georgia, serif;
  --sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", system-ui, sans-serif;
  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
  --shadow: 0 1px 1px rgb(0 0 0 / .06), 0 8px 18px -6px rgb(0 0 0 / .18), 0 30px 60px -20px rgb(0 0 0 / .28);
}}
@media (prefers-color-scheme: dark) {{
  :root {{ --wall: #141416; --ink: #ececee; --muted: #9a9aa3; --rule: #2a2a2e; --card: #1c1c1f;
          --shadow: 0 0 0 1px rgb(255 255 255 / .06), 0 20px 50px -18px rgb(0 0 0 / .8); }}
}}
* {{ box-sizing: border-box; }}
html {{ scroll-behavior: smooth; scroll-padding-top: 64px; }}
@media (prefers-reduced-motion: reduce) {{ html {{ scroll-behavior: auto; }} }}
body {{ margin: 0; background: var(--wall); color: var(--ink); font: 16px/1.55 var(--sans);
       -webkit-font-smoothing: antialiased; }}
a {{ color: inherit; }}
[hidden] {{ display: none !important; }}
.vh {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }}
.shell {{ max-width: 1240px; margin: 0 auto; padding: 0 clamp(20px, 4vw, 48px); }}

/* Lobby */
.lobby > *, .works > * {{ min-width: 0; }}
.lobby {{ display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: clamp(32px, 5vw, 72px);
          align-items: center; padding: clamp(48px, 9vw, 120px) 0 clamp(40px, 5vw, 72px); }}
.room-head {{ padding: clamp(40px, 6vw, 76px) 0 clamp(28px, 4vw, 44px); max-width: 68ch; }}
.room-head .lede {{ font-size: clamp(18px, 1.7vw, 21px); color: var(--ink); margin: 0 0 14px; }}
.room-head p {{ color: var(--muted); margin: 0 0 14px; }}
h1 {{ font: 500 clamp(44px, 6.4vw, 84px)/0.98 var(--serif); letter-spacing: -0.025em; margin: 0 0 24px; }}
.lobby p {{ font-size: clamp(17px, 1.5vw, 19px); color: var(--muted); max-width: 34ch; margin: 0 0 32px; }}
.actions {{ display: flex; flex-wrap: wrap; gap: 12px; }}
.btn {{ display: inline-flex; align-items: center; gap: 8px; height: 44px; padding: 0 20px; border: 0; border-radius: 999px;
        background: none; color: var(--ink); font: 600 15px var(--sans); text-decoration: none; cursor: pointer;
        transition: transform .15s, background-color .15s; }}
.btn:active {{ transform: scale(.98); }}
.btn.primary {{ background: var(--ink); color: var(--wall); }}
.btn.ghost {{ box-shadow: inset 0 0 0 1px var(--rule); }}
.btn.ghost:hover {{ background: var(--card); }}
.picker {{ border: 0; padding: 0; margin: -8px 0 24px; min-width: 0; }}
.room-head .picker {{ margin: 24px 0 20px; }}
.picker legend {{ padding: 0; margin-bottom: 8px; font-size: 13px; color: var(--muted); }}
.pills {{ display: flex; flex-wrap: wrap; gap: 2px; margin-left: -8px; }}
.pills label {{ position: relative; }}
.pills input {{ position: absolute; inset: 0; margin: 0; opacity: 0; cursor: pointer; }}
.pills span {{ display: block; padding: 4px 8px; border-radius: 999px; font-size: 13.5px; font-weight: 500; color: var(--muted);
               transition: color .15s, background-color .15s; }}
.pills label:hover span {{ color: var(--ink); background: var(--card); }}
.pills input:checked + span {{ background: var(--ink); color: var(--wall); }}
.pills input:focus-visible + span {{ outline: 2px solid var(--ink); outline-offset: 2px; }}
.lobby .install, .room-head .install {{ margin: 20px 0 0; font-size: 14px; max-width: none; color: var(--muted); }}
.install code {{ font: 13px var(--mono); white-space: nowrap; }}
.cli {{ margin-top: 16px; max-width: 48ch; }}
.cli-label {{ display: block; font-size: 13px; color: var(--muted); margin-bottom: 6px; }}
.cmd {{ display: flex; align-items: flex-start; gap: 10px; padding: 10px 12px; border-radius: 10px;
        background: var(--card); box-shadow: inset 0 0 0 1px var(--rule); }}
.cmd code {{ flex: 1; min-width: 0; font: 12px/1.5 var(--mono); color: var(--ink);
             overflow-wrap: anywhere; user-select: all; }}
.copy-btn {{ flex: none; padding: 3px 10px; border: 0; border-radius: 999px; background: var(--wall);
             color: var(--ink); font: 600 12px var(--sans); box-shadow: inset 0 0 0 1px var(--rule);
             cursor: pointer; transition: background-color .15s, color .15s; }}
.copy-btn:hover {{ background: var(--ink); color: var(--wall); }}

/* Index */
.index {{ position: sticky; top: 0; z-index: 5; background: color-mix(in srgb, var(--wall) 82%, transparent);
          backdrop-filter: saturate(1.6) blur(16px); -webkit-backdrop-filter: saturate(1.6) blur(16px);
          border-bottom: 1px solid var(--rule); }}
.index .shell {{ display: flex; gap: 4px; overflow-x: auto; scrollbar-width: none; height: 52px; align-items: center; }}
.index a {{ flex: none; padding: 6px 14px; border-radius: 999px; font-size: 14px; font-weight: 500; text-decoration: none;
            color: var(--muted); transition: color .2s, background-color .2s; }}
.index a:hover {{ color: var(--ink); }}
.index a[aria-current="true"], .index a[aria-current="page"] {{ color: var(--ink); background: var(--card); box-shadow: 0 0 0 1px var(--rule); }}
.index a.back {{ color: var(--ink); font-weight: 600; padding-left: 0; border-radius: 0; margin-right: 8px;
                 padding-right: 16px; border-right: 1px solid var(--rule); }}
.ground-filter {{ flex: none; display: inline-flex; align-items: center; gap: 2px; margin-left: auto;
                  padding-left: 14px; border-left: 1px solid var(--rule); }}
.ground-filter button {{ border: 0; background: none; color: var(--muted); font: 500 13.5px var(--sans);
                         padding: 5px 10px; border-radius: 999px; cursor: pointer;
                         transition: color .15s, background-color .15s; }}
.ground-filter button:hover {{ color: var(--ink); background: var(--card); }}
.ground-filter button[aria-pressed="true"] {{ background: var(--ink); color: var(--wall); }}
.ground-filter button span {{ font-size: 12px; font-variant-numeric: tabular-nums; opacity: .68; margin-left: 2px; }}

/* Rooms */
.room {{ padding: clamp(56px, 8vw, 104px) 0 0; }}
.wall {{ max-width: 68ch; margin-bottom: clamp(32px, 4vw, 52px); }}
h2 {{ font: 500 clamp(36px, 4.4vw, 56px)/1 var(--serif); letter-spacing: -0.02em; margin: 0 0 16px; }}
.wall .lede {{ font-size: 19px; color: var(--ink); margin: 0 0 12px; }}
.wall p {{ color: var(--muted); margin: 0 0 12px; }}
.wall .links {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px 18px; margin: 22px 0 0; }}
.src {{ font-size: 14px; color: var(--muted); }}
.works {{ display: grid; grid-template-columns: minmax(0, 1fr); gap: 52px 32px; }}
.work .label {{ display: flex; justify-content: space-between; align-items: baseline; gap: 12px; margin: 20px 0 6px; }}
h3 {{ font: 500 22px/1.2 var(--serif); margin: 0; letter-spacing: -0.01em; }}
h3 a {{ text-decoration: none; }}
h3 a::after {{ content: "#"; margin-left: .35em; color: var(--muted); opacity: 0; transition: opacity .15s; }}
h3 a:hover::after, h3 a:focus-visible::after {{ opacity: 1; }}
.work p {{ margin: 0; font-size: 14.5px; color: var(--muted); }}
.dl {{ flex: none; color: var(--ink); font-size: 14px; font-weight: 600; text-decoration: none; padding: 4px 12px; border-radius: 999px;
       box-shadow: inset 0 0 0 1px var(--rule); transition: background-color .15s; }}
.dl:hover {{ background: var(--card); }}
@media (min-width: 800px) {{
  .works {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .feature {{ grid-column: 1 / -1; display: grid; grid-template-columns: minmax(0, 7fr) minmax(0, 5fr);
              gap: clamp(32px, 4vw, 56px); align-items: center; }}
  .feature .label {{ margin-top: 0; }}
  .feature h3 {{ font-size: 30px; }}
  .feature p {{ font-size: 16px; margin-top: 10px; }}
  .feature .term pre {{ font-size: min(clamp(12px, 1.15vw, 14.5px), calc((100cqi - 44px) / 26.4)); padding: 20px 22px 24px; }}
  .feature .bar {{ height: 34px; }}
}}
@media (min-width: 1200px) {{ .works {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }} }}
code {{ font-family: var(--mono); font-size: .9em; }}

/* Terminal window */
.term {{ container-type: inline-size; border-radius: 12px; overflow: hidden; background: var(--background); color: var(--foreground);
         box-shadow: var(--shadow); transition: transform .35s cubic-bezier(.2,.7,.2,1), box-shadow .35s; }}
.works .term:hover {{ transform: translateY(-3px); }}
.term, .term * {{ transition-property: background-color, color, transform; transition-duration: .7s; }}
.bar {{ position: relative; display: flex; align-items: center; justify-content: center; height: 30px; padding: 0 74px;
        background: color-mix(in srgb, var(--background) 86%, var(--foreground)); }}
.lights {{ position: absolute; left: 12px; display: flex; gap: 8px; }}
.lights i {{ width: 12px; height: 12px; border-radius: 50%; background: #ff5f57; }}
.lights i:nth-child(2) {{ background: #febc2e; }} .lights i:nth-child(3) {{ background: #28c840; }}
.placard {{ font: 600 12px var(--sans); opacity: .62; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
/* The session's longest line is 43 characters, about 26.4em wide, so the type shrinks before the window clips it. */
.term pre {{ margin: 0; padding: 14px 16px 16px; font: 12.5px/1.5 var(--mono); white-space: pre; overflow: hidden;
             font-size: min(12.5px, calc((100cqi - 32px) / 26.4)); }}
.b {{ color: var(--bold); font-weight: 700; }}
.sel {{ background: var(--selection); }}
.cursor {{ background: var(--cursor); color: var(--cursor-text); animation: blink 1.1s steps(1) infinite; }}
@keyframes blink {{ 50% {{ background: transparent; }} }}
@media (prefers-reduced-motion: reduce) {{ .cursor {{ animation: none; }} .term, .term *, .gilt .frame {{ transition: none; }} }}
.chips {{ display: inline-flex; gap: 0; vertical-align: middle; }}
.chips i {{ display: inline-block; width: 3ch; height: 1.2em; cursor: pointer; }}
.chips i:hover {{ position: relative; box-shadow: 0 0 0 1.5px var(--foreground); }}
.tip {{ position: fixed; z-index: 10; transform: translate(-50%, calc(-100% - 8px)); padding: 5px 9px; border-radius: 6px;
        background: var(--ink); color: var(--wall); font: 500 12px var(--mono); white-space: nowrap; pointer-events: none;
        opacity: 0; transition: opacity .12s; }}
.tip.on {{ opacity: 1; }}
{ANSI_CSS}

footer {{ margin-top: clamp(80px, 10vw, 140px); border-top: 1px solid var(--rule); padding: 40px 0 56px; font-size: 14px; color: var(--muted); }}
footer .shell {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 16px; }}

@media (max-width: 860px) {{
  .lobby {{ grid-template-columns: 1fr; }}
  .lobby p {{ max-width: 46ch; }}
}}
@media (max-width: 520px) {{
  .works .term pre {{ padding: 12px 14px 14px; }}
  .gilt {{ margin: 0 -14px; }}
}}
"""

SWATCH_JS = """
const tip = document.createElement('div');
tip.className = 'tip'; tip.setAttribute('role', 'status');
document.body.append(tip);
let tipTimer;
const chipOf = e => e.target instanceof Element ? e.target.closest('.chips i') : null;
function hexOf(chip) {
  const slot = '--' + chip.dataset.k.replace('_', '-');
  return getComputedStyle(chip.closest('.term')).getPropertyValue(slot).trim();
}
function tipAt(chip, text, ms) {
  const r = chip.getBoundingClientRect();
  tip.textContent = text;
  tip.style.left = r.left + r.width / 2 + 'px';
  tip.style.top = r.top + 'px';
  tip.classList.add('on');
  clearTimeout(tipTimer);
  if (ms) tipTimer = setTimeout(() => tip.classList.remove('on'), ms);
}
document.addEventListener('pointerover', e => {
  const chip = chipOf(e);
  if (chip) tipAt(chip, chip.dataset.k.replace('_', ' ') + ' ' + hexOf(chip));
});
document.addEventListener('pointerout', e => {
  if (chipOf(e)) tipTimer = setTimeout(() => tip.classList.remove('on'), 80);
});
document.addEventListener('click', async e => {
  const copyBtn = e.target instanceof Element ? e.target.closest('[data-copy]') : null;
  if (copyBtn) {
    const label = copyBtn.dataset.label || (copyBtn.dataset.label = copyBtn.textContent);
    try {
      await navigator.clipboard.writeText(copyBtn.dataset.copy);
      copyBtn.textContent = 'Copied';
      clearTimeout(copyBtn._t);
      copyBtn._t = setTimeout(() => copyBtn.textContent = label, 1600);
    } catch {}
    return;
  }
  const chip = chipOf(e);
  if (!chip) return;
  const hex = hexOf(chip);
  try { await navigator.clipboard.writeText(hex); tipAt(chip, 'Copied ' + hex, 1400); }
  catch { tipAt(chip, hex, 1400); }
});
addEventListener('scroll', () => tip.classList.remove('on'), { passive: true });
"""

TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gallery Zero · Terminal color themes after eight painters</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{site}">
<meta property="og:type" content="website">
<meta property="og:title" content="Gallery Zero">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{site}">
<meta property="og:image" content="{site}{og}">
<meta property="og:image:width" content="{og_w}">
<meta property="og:image:height" content="{og_h}">
<meta property="og:image:alt" content="Gallery Zero: eight terminal windows, each in a theme after a different painter, stacked beside the title.">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="Gallery Zero">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{site}{og}">
<meta name="twitter:image:alt" content="Gallery Zero: eight terminal windows, each in a theme after a different painter, stacked beside the title.">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="data:image/svg+xml,{favicon}">
<style>
{base_css}
.easel {{ margin: 0; justify-self: center; width: min(100%, 700px); }}
.easel figcaption {{ display: flex; justify-content: space-between; align-items: center; gap: 16px; margin-top: 18px; font-size: 14px; color: var(--muted); }}
.easel figcaption a {{ color: var(--ink); font-weight: 600; text-decoration: none; }}
.easel figcaption a:hover {{ text-decoration: underline; }}
.controls {{ display: flex; align-items: center; gap: 4px; margin-right: -6px; }}
.dots {{ display: flex; align-items: center; }}
.toggle {{ width: 28px; height: 28px; padding: 0; border: 0; border-radius: 50%; background: none; color: var(--muted);
           cursor: pointer; display: grid; place-items: center; transition: color .15s, background-color .15s; }}
.toggle:hover {{ color: var(--ink); background: var(--card); }}
.toggle svg {{ width: 12px; height: 12px; fill: currentColor; }}
.toggle .play, .toggle[data-state="paused"] .pause {{ display: none; }}
.toggle[data-state="paused"] .play {{ display: block; }}
.dots button {{ width: 20px; height: 20px; padding: 0; border: 0; background: none; cursor: pointer; display: grid; place-items: center; }}
.dots button::after {{ content: ""; width: 7px; height: 7px; border-radius: 50%; background: color-mix(in srgb, var(--muted) 55%, var(--wall)); transition: background-color .3s, transform .3s; }}
.dots button:hover::after {{ background: var(--muted); }}
.dots button[aria-current="true"]::after {{ background: var(--ink); transform: scale(1.3); }}
/* The easel: a terminal behind frames that take turns. The frames are laid so their
   openings share a top edge and a width; the terminal fills the opening of the one on show
   and tucks under its lip, and its type scales with the opening. */
.gilt {{ position: relative; aspect-ratio: {easel_w} / {easel_h}; }}
.gilt .frame {{ position: absolute; pointer-events: none; user-select: none; opacity: 0; transition: opacity .7s;
                filter: drop-shadow(0 1px 1px rgb(0 0 0 / .45)) drop-shadow(0 14px 16px rgb(0 0 0 / .32)); }}
.hero-term {{ position: absolute; left: {sight_left}; top: {sight_top}; width: {sight_w};
              border-radius: 0; box-shadow: none; }}
.term.hero-term {{ transition-property: background-color, color, height; }}
{frames_css}
.hero-term .bar {{ display: none; }}
.hero-term pre {{ height: 100%; padding: 4.2cqi 5cqi 0; font-size: calc(88cqi / 26.4); line-height: 1.46; }}
</style>
</head>
<body>
<main>
<div class="shell">
  <section class="lobby">
    <div>
      <h1>Gallery Zero</h1>
      <p>{total} color themes for your terminal. Each one takes the colors of a single painting and maps them onto the sixteen ANSI slots.</p>
      <fieldset class="picker" id="picker" hidden><legend>Your terminal</legend><div class="pills">{pills}</div></fieldset>
      <script>
      // Pick the terminal before the first paint: ?terminal=, then the last choice, then a guess.
      const TERMINALS = {terminals};
      let app = (new URLSearchParams(location.search).get('terminal') || '').toLowerCase().replace(/^iterm$/, 'iterm2');
      if (!Object.hasOwn(TERMINALS, app)) {{ try {{ app = localStorage.getItem('gallery-zero-terminal'); }} catch {{}} }}
      if (!Object.hasOwn(TERMINALS, app)) app = /Linux/.test(navigator.userAgent) && !/Android/.test(navigator.userAgent) ? 'ghostty' : 'terminal';
      document.getElementById('picker').hidden = false;
      document.querySelector('#picker input[value="' + app + '"]').checked = true;
      </script>
      <div class="actions">
        <a class="btn primary" id="dl-all" href="{zip}" download>Download all {total}</a>
        <a class="btn ghost" href="{repo}">View on GitHub</a>
      </div>
      <p class="install"><span id="install-help">{install_help}</span> Click any swatch to copy its hex.</p>
      <div class="cli">
        <span class="cli-label" id="cli-label">{cli_label}</span>
        <div class="cmd"><code id="install-cmd">{install_cmd}</code><button type="button" class="copy-btn" id="install-copy" data-copy="{install_cmd}">Copy</button></div>
      </div>
    </div>
    <figure class="easel" id="easel">
      <div class="gilt" id="gilt" data-frame="0">{hero}{frames_html}</div>
      <script>
      // The frames hang in a new order on each visit; this runs before the first paint.
      const frameOrder = Array.from({{length: {frame_count}}}, (_, i) => i);
      for (let i = frameOrder.length - 1; i > 0; i--) {{
        const j = Math.floor(Math.random() * (i + 1));
        [frameOrder[i], frameOrder[j]] = [frameOrder[j], frameOrder[i]];
      }}
      document.getElementById('gilt').dataset.frame = frameOrder[0];
      </script>
      <figcaption><a id="easel-file" href="{hero_file}" download>{hero_name}</a><span class="controls"><span class="dots" id="easel-dots"></span><button type="button" class="toggle" id="easel-toggle" aria-label="Pause rotation"><svg viewBox="0 0 12 12" aria-hidden="true"><path class="pause" d="M3 2h2.2v8H3zM6.8 2H9v8H6.8z"/><path class="play" d="M3.5 1.8 10 6l-6.5 4.2z"/></svg></button></span></figcaption>
    </figure>
  </section>
</div>
<nav class="index" aria-label="Collections"><div class="shell">{nav}<div class="ground-filter" id="ground-filter" role="group" aria-label="Filter by background" hidden><button type="button" data-ground="all" aria-pressed="true">All <span>{total}</span></button><button type="button" data-ground="dark" aria-pressed="false">Dark <span>{dark_total}</span></button><button type="button" data-ground="light" aria-pressed="false">Light <span>{light_total}</span></button></div></div></nav>
<div class="shell">{rooms}</div>
</main>
<footer><div class="shell"><span>Gallery Zero. Palettes sampled from images of each painting. Themes licensed <a href="{repo}/blob/main/LICENSE">CC BY 4.0</a>.
Two of the frames are generated images. The other two are at The Met: a French ogee frame of about 1720&ndash;30 (<a href="{ogee_source}">CC0</a>) and the frame on Sébastien Bourdon&rsquo;s <cite>A Classical Landscape</cite> (<a href="{bourdon_source}">CC0</a>).</span>
<span><a href="{repo}/blob/main/TECHNIQUES.md">How the profiles are built</a> · <a href="{repo}">Source</a></span></div></footer>
<script>
// A work's file for the picked terminal; port names drop the characters that terminal can't take.
function fileOf(name, terminalFile) {{
  if (app === 'terminal') return terminalFile;
  const t = TERMINALS[app], dl = t.port || app;
  return 'terminals/' + dl + '/' + encodeURIComponent([...name].filter(ch => !t.unsafe.includes(ch)).join('') + t.ext);
}}
const works = {hero_data};
const term = document.querySelector('.hero-term');
const link = document.getElementById('easel-file');
const dots = document.getElementById('easel-dots');
const toggle = document.getElementById('easel-toggle');
const easel = document.getElementById('easel');
const gilt = document.getElementById('gilt');
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const holds = new Set();
let at = 0, timer, stopped = still;
function show(i) {{
  at = (i + works.length) % works.length;
  const w = works[at];
  for (const [k, v] of Object.entries(w.vars)) term.style.setProperty(k, v);
  term.querySelector('.placard').textContent = w.placard;
  term.querySelectorAll('.dir').forEach(d => d.textContent = w.dir);
  link.textContent = w.placard; link.href = fileOf(w.profile, w.file);
  gilt.dataset.frame = frameOrder[at % frameOrder.length];
  dots.querySelectorAll('button').forEach((b, j) => b.setAttribute('aria-current', j === at));
}}
// The rotation runs unless the visitor stopped it, or is hovering or tabbing through the easel.
function run() {{
  clearInterval(timer);
  if (!stopped && !holds.size) timer = setInterval(() => show(at + 1), 4200);
}}
function hold(why, on) {{ on ? holds.add(why) : holds.delete(why); run(); }}
works.forEach((w, i) => {{
  const b = document.createElement('button');
  b.type = 'button'; b.setAttribute('aria-label', w.name);
  b.onclick = () => {{ show(i); run(); }};
  dots.append(b);
}});
easel.addEventListener('mouseenter', () => hold('hover', true));
easel.addEventListener('mouseleave', () => hold('hover', false));
easel.addEventListener('focusin', e => hold('focus', e.target.matches(':focus-visible')));
easel.addEventListener('focusout', () => hold('focus', false));
toggle.hidden = still;
toggle.onclick = () => {{
  stopped = !stopped;
  toggle.dataset.state = stopped ? 'paused' : 'playing';
  toggle.setAttribute('aria-label', stopped ? 'Play rotation' : 'Pause rotation');
  run();
}};
show(0); run();

function pick(next, remember) {{
  app = next;
  const t = TERMINALS[app], dl = t.port || app, suffix = dl === 'terminal' ? '' : '-' + dl;
  document.querySelectorAll('a.dl[data-name]').forEach(a => a.href = fileOf(a.dataset.name, a.dataset.file));
  document.querySelectorAll('a.dl[data-room]').forEach(a => a.href = 'gallery-zero-' + a.dataset.room + suffix + '.zip');
  document.getElementById('dl-all').href = 'gallery-zero' + suffix + '.zip';
  document.getElementById('install-help').innerHTML = t.help;
  document.getElementById('cli-label').innerHTML = t.cliLabel;
  document.getElementById('install-cmd').textContent = t.cmd;
  document.getElementById('install-copy').dataset.copy = t.cmd;
  link.href = fileOf(works[at].profile, works[at].file);
  if (!remember) return;
  try {{ localStorage.setItem('gallery-zero-terminal', app); }} catch {{}}
  const url = new URL(location.href);
  app === 'terminal' ? url.searchParams.delete('terminal') : url.searchParams.set('terminal', app);
  history.replaceState(history.state, '', url);
}}
document.getElementById('picker').addEventListener('change', e => pick(e.target.value, true));
pick(app, false);

const strip = document.querySelector('.index .shell');
const links = [...strip.querySelectorAll('a[data-room]')];
const rooms = [...document.querySelectorAll('.room')];
const filterBox = document.getElementById('ground-filter');
const filterBtns = [...filterBox.querySelectorAll('button[data-ground]')];
const inBand = new Set();
let current;
function syncCurrent() {{
  const id = rooms.find(r => !r.hidden && inBand.has(r.id))?.id ?? null;
  if (id === current) return;
  current = id;
  let left = 0;
  for (const a of links) {{
    const on = !a.hidden && a.hash === '#' + id;
    a.setAttribute('aria-current', on);
    if (on) left = a.offsetLeft - strip.offsetLeft - (strip.clientWidth - a.offsetWidth) / 2;
  }}
  strip.scrollTo({{ left, behavior: still ? 'auto' : 'smooth' }});
}}
const io = new IntersectionObserver(entries => {{
  for (const e of entries) e.isIntersecting ? inBand.add(e.target.id) : inBand.delete(e.target.id);
  syncCurrent();
}}, {{ rootMargin: '-45% 0px -50% 0px' }});
rooms.forEach(r => io.observe(r));

function setGround(mode, remember) {{
  const ground = mode === 'light' || mode === 'dark' ? mode : 'all';
  filterBtns.forEach(b => b.setAttribute('aria-pressed', b.dataset.ground === ground));
  for (const r of rooms) {{
    let shown = 0;
    for (const w of r.querySelectorAll('.work')) {{
      const match = ground === 'all' || w.dataset.ground === ground;
      w.hidden = !match;
      if (match) shown++;
    }}
    r.hidden = shown === 0;
    const navLink = links.find(a => a.dataset.room === r.id);
    if (navLink) navLink.hidden = shown === 0;
  }}
  syncCurrent();
  if (!remember) return;
  const url = new URL(location.href);
  ground === 'all' ? url.searchParams.delete('ground') : url.searchParams.set('ground', ground);
  history.replaceState(history.state, '', url);
}}
filterBox.hidden = false;
filterBox.addEventListener('click', e => {{
  const btn = e.target instanceof Element ? e.target.closest('button[data-ground]') : null;
  if (btn) setGround(btn.dataset.ground, true);
}});
const initGround = (new URLSearchParams(location.search).get('ground') || '').toLowerCase();
if (initGround === 'light' || initGround === 'dark') setGround(initGround, false);
{swatch_js}
</script>
</body>
</html>
"""

ROOM_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{room_url}">
<meta property="og:type" content="website">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{room_url}">
<meta property="og:image" content="{site}{og}">
<meta property="og:image:width" content="{og_w}">
<meta property="og:image:height" content="{og_h}">
<meta property="og:image:alt" content="Gallery Zero: terminal color themes from the {artist} collection.">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{title}">
<meta name="twitter:description" content="{description}">
<meta name="twitter:image" content="{site}{og}">
<meta name="twitter:image:alt" content="Gallery Zero: terminal color themes from the {artist} collection.">
<meta name="color-scheme" content="light dark">
<link rel="icon" href="data:image/svg+xml,{favicon}">
<style>
{base_css}
</style>
</head>
<body>
<nav class="index" aria-label="Collections"><div class="shell"><a class="back" href="../">&larr; Gallery Zero</a>{nav}</div></nav>
<main>
<div class="shell">
  <header class="room-head">
    <h1>{artist}</h1>
    <p class="lede">{lede}</p>
    {intro}
    <fieldset class="picker" id="picker" hidden><legend>Your terminal</legend><div class="pills">{pills}</div></fieldset>
    <script>
    const TERMINALS = {terminals};
    let app = (new URLSearchParams(location.search).get('terminal') || '').toLowerCase().replace(/^iterm$/, 'iterm2');
    if (!Object.hasOwn(TERMINALS, app)) {{ try {{ app = localStorage.getItem('gallery-zero-terminal'); }} catch {{}} }}
    if (!Object.hasOwn(TERMINALS, app)) app = /Linux/.test(navigator.userAgent) && !/Android/.test(navigator.userAgent) ? 'ghostty' : 'terminal';
    document.getElementById('picker').hidden = false;
    document.querySelector('#picker input[value="' + app + '"]').checked = true;
    </script>
    <div class="actions">
      <a class="btn primary dl" id="dl-room" href="{zip}" data-room="{slug}" download>Download all {count}</a>
      <button type="button" class="btn ghost" data-copy="{room_url}">Copy room link</button>
      <a class="btn ghost" href="{repo}/tree/main/{slug}">Collection notes</a>
    </div>
    <p class="install"><span id="install-help">{install_help}</span> Click any swatch to copy its hex.</p>
    <div class="cli">
      <span class="cli-label" id="cli-label">{cli_label}</span>
      <div class="cmd"><code id="install-cmd">{install_cmd}</code><button type="button" class="copy-btn" id="install-copy" data-copy="{install_cmd}">Copy</button></div>
    </div>
  </header>
  <section class="works" aria-label="{artist} themes">{cards}</section>
</div>
</main>
<footer><div class="shell"><span>Gallery Zero · <a href="../">All collections</a>. Palettes sampled from images of each painting. Themes licensed <a href="{repo}/blob/main/LICENSE">CC BY 4.0</a>.</span>
<span><a href="{repo}/blob/main/TECHNIQUES.md">How the profiles are built</a> · <a href="{repo}">Source</a></span></div></footer>
<script>
function fileOf(name, terminalFile) {{
  if (app === 'terminal') return terminalFile;
  const t = TERMINALS[app], dl = t.port || app;
  return '../terminals/' + dl + '/' + encodeURIComponent([...name].filter(ch => !t.unsafe.includes(ch)).join('') + t.ext);
}}
function pick(next, remember) {{
  app = next;
  const t = TERMINALS[app], dl = t.port || app, suffix = dl === 'terminal' ? '' : '-' + dl;
  document.querySelectorAll('a.dl[data-name]').forEach(a => a.href = fileOf(a.dataset.name, a.dataset.file));
  document.getElementById('dl-room').href = '../gallery-zero-' + '{slug}' + suffix + '.zip';
  document.getElementById('install-help').innerHTML = t.help;
  document.getElementById('cli-label').innerHTML = t.cliLabel;
  document.getElementById('install-cmd').textContent = t.cmd;
  document.getElementById('install-copy').dataset.copy = t.cmd;
  if (!remember) return;
  try {{ localStorage.setItem('gallery-zero-terminal', app); }} catch {{}}
  const url = new URL(location.href);
  app === 'terminal' ? url.searchParams.delete('terminal') : url.searchParams.set('terminal', app);
  history.replaceState(history.state, '', url);
}}
document.getElementById('picker').addEventListener('change', e => pick(e.target.value, true));
pick(app, false);
{swatch_js}
</script>
</body>
</html>
"""


def build(out: Path) -> None:
    collections = load()
    featured = featured_works(collections)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / "index.html").write_text(render(collections), encoding="utf-8")
    (out / ".nojekyll").write_text("")
    (out / "sitemap.xml").write_text(render_sitemap(collections), encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n", encoding="utf-8")
    shutil.copy2(OG_SOURCE, out / OG_NAME)
    shutil.copy2(ROOT / "install.sh", out / "install.sh")
    for frame in FRAMES:
        shutil.copy2(ROOT / "tools" / "assets" / frame["file"], out / frame["file"])
    for c, pick in zip(collections, featured, strict=True):
        room_dir = out / c["slug"]
        room_dir.mkdir(exist_ok=True)
        (room_dir / "index.html").write_text(render_room(c, collections, pick), encoding="utf-8")
    with zipfile.ZipFile(out / ZIP_NAME, "w", zipfile.ZIP_DEFLATED) as zf:
        for c in collections:
            with zipfile.ZipFile(out / room_zip(c["slug"]), "w", zipfile.ZIP_DEFLATED) as room:
                for w in c["works"]:
                    src = ROOT / w["file"]
                    dest = out / w["file"]
                    dest.parent.mkdir(exist_ok=True)
                    shutil.copy2(src, dest)
                    for archive in (zf, room):
                        archive.write(src, f"gallery-zero/{w['file']}")
    # Each port gets the same downloads, flat in one folder to drop into the terminal's themes folder.
    for port in ports.PORTS:
        folder = f"gallery-zero-{port.app}"
        with zipfile.ZipFile(out / all_zip(port.app), "w", zipfile.ZIP_DEFLATED) as zf:
            for c in collections:
                with zipfile.ZipFile(out / room_zip(c["slug"], port.app), "w", zipfile.ZIP_DEFLATED) as room:
                    for w in c["works"]:
                        rel = port_file(w, c["slug"], port.app)
                        src, dest = ROOT / rel, out / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src, dest)
                        for archive in (zf, room):
                            archive.write(src, f"{folder}/{src.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the Gallery Zero website.")
    parser.add_argument("--out", type=Path, default=ROOT / "_site")
    build(parser.parse_args().out)


if __name__ == "__main__":
    main()
