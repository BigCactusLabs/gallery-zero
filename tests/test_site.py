import html
import struct
import tempfile
import unittest
import zipfile
from pathlib import Path

from tools import ports
from tools.build_site import (
    FRAMES, INSTALL_CMD, OG_NAME, OG_SIZE, SITE_URL, ZIP_NAME,
    all_zip, build, install_cmd, load, port_file, room_zip, work_ground,
)


class SiteTest(unittest.TestCase):
    def test_every_profile_is_hung_and_zipped(self):
        collections = load()
        works = [w for c in collections for w in c["works"]]
        self.assertEqual(len(works), 56)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build(out)
            page = (out / "index.html").read_text(encoding="utf-8")
            self.assertEqual(page.count('<article class="work'), len(works))
            self.assertEqual(page.count('<article class="work feature"'), len(collections))
            n_light = sum(1 for w in works if work_ground(w) == "light")
            n_dark = len(works) - n_light
            self.assertEqual(page.count('data-ground="light"'), n_light + 1)  # works + filter button
            self.assertEqual(page.count('data-ground="dark"'), n_dark + 1)
            self.assertIn(f"Dark <span>{n_dark}</span>", page)
            self.assertIn(f"Light <span>{n_light}</span>", page)
            self.assertIn("new URLSearchParams(location.search).get('ground')", page)
            for w in works:
                self.assertTrue((out / w["file"]).is_file(), w["file"])
                self.assertTrue(w["text"], w["name"])
            with zipfile.ZipFile(out / ZIP_NAME) as zf:
                self.assertEqual(len(zf.namelist()), len(works))
            for c in collections:
                self.assertIn(f'href="{room_zip(c["slug"])}"', page)
                self.assertIn(f'href="{c["slug"]}/"', page)
                with zipfile.ZipFile(out / room_zip(c["slug"])) as zf:
                    self.assertEqual(sorted(zf.namelist()), sorted(f"gallery-zero/{w['file']}" for w in c["works"]))
            og = (out / OG_NAME).read_bytes()
            self.assertEqual(og[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", og[16:24]), OG_SIZE)
            self.assertIn(f'{OG_NAME}"', page)
            self.assertIn(f'<meta name="twitter:image" content="https://bigcactuslabs.github.io/gallery-zero/{OG_NAME}">', page)
            for i, frame in enumerate(FRAMES):
                self.assertEqual((out / frame["file"]).read_bytes()[8:12], b"WEBP")
                self.assertIn(f'<img class="frame f{i}" src="{frame["file"]}"', page)
                self.assertIn(f'.gilt[data-frame="{i}"] .hero-term', page)
            self.assertIn("Import&hellip;", page)
            self.assertIn(html.escape(INSTALL_CMD), page)
            self.assertNotIn("Double-click a", page)
            self.assertTrue((out / "install.sh").is_file())

            # The terminal picker, and the same downloads for every port.
            self.assertEqual(page.count('name="terminal"'), 2 + len(ports.PORTS))
            self.assertIn("Ghostty, iTerm2, kitty, WezTerm, Alacritty, Warp and Rex", page)
            self.assertIn("Object.hasOwn(TERMINALS, app)", page)  # ?terminal=__proto__ falls back
            self.assertIn("~/.local/share/warp-terminal/themes", page)  # Warp's Linux folder
            self.assertIn(html.escape(install_cmd("ghostty")), page.replace("\\/", "/"))
            self.assertIn(html.escape(install_cmd("rex")), page.replace("\\/", "/"))
            for port in ports.PORTS:
                with zipfile.ZipFile(out / all_zip(port.app)) as zf:
                    names = zf.namelist()
                self.assertEqual(len(names), len(works), port.app)
                self.assertTrue(all(n.startswith(f"gallery-zero-{port.app}/") for n in names), port.app)
                for c in collections:
                    with zipfile.ZipFile(out / room_zip(c["slug"], port.app)) as zf:
                        self.assertEqual(len(zf.namelist()), len(c["works"]))
                    for w in c["works"]:
                        self.assertTrue((out / port_file(w, c["slug"], port.app)).is_file())

            # Dedicated per-collection share pages and sitemap.
            sitemap = (out / "sitemap.xml").read_text(encoding="utf-8")
            self.assertIn(f"<loc>{SITE_URL}</loc>", sitemap)
            robots = (out / "robots.txt").read_text(encoding="utf-8")
            self.assertIn(f"Sitemap: {SITE_URL}sitemap.xml", robots)
            for c in collections:
                slug = c["slug"]
                room_url = f"{SITE_URL}{slug}/"
                self.assertIn(f"<loc>{room_url}</loc>", sitemap)
                room_page = (out / slug / "index.html").read_text(encoding="utf-8")
                self.assertEqual(room_page.count('<article class="work'), len(c["works"]))
                self.assertEqual(room_page.count('<article class="work feature"'), 1)
                self.assertIn(f'<link rel="canonical" href="{room_url}">', room_page)
                self.assertIn(f'<meta property="og:url" content="{room_url}">', room_page)
                self.assertIn(f'<meta name="twitter:title" content="{html.escape(c["artist"])} Collection · Gallery Zero">', room_page)
                self.assertIn(f'href="../{room_zip(slug)}"', room_page)
                self.assertIn(f'data-copy="{room_url}"', room_page)
                self.assertIn(html.escape(install_cmd("terminal", slug)), room_page)
                self.assertIn(html.escape(install_cmd("ghostty", slug)), room_page.replace("\\/", "/"))
                self.assertEqual(room_page.count('name="terminal"'), 2 + len(ports.PORTS))
                self.assertIn('aria-current="page"', room_page)


if __name__ == "__main__":
    unittest.main()
