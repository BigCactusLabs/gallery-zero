import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

from tools import ports
from tools.profiles import (
    _install_rex,
    filter_collections,
    load_repository,
    normalize_app,
    plan_rex_install,
    rex_paths,
    work_of,
)

ROOT = Path(__file__).resolve().parent.parent
RECORDS = load_repository(ROOT)


class RexInstallTests(unittest.TestCase):
    def test_normalize_app_accepts_rex(self) -> None:
        self.assertEqual("rex", normalize_app("rex"))
        self.assertEqual("rex", normalize_app("Rex"))
        self.assertEqual("rex", normalize_app("Rex.app"))

    def test_fresh_install_and_idempotence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"HOME": str(home)}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _install_rex(ROOT, RECORDS, all_collections=True, dry_run=False, prune=False, env=env)
            self.assertEqual(0, rc)
            self.assertIn("THEMES=56 STALE=0 RETIRED=0", buf.getvalue())

            _, themes_dir, lua_path, init_path, bin_path = rex_paths(env)
            self.assertEqual(8, len(list(themes_dir.glob("*.json"))))
            self.assertTrue(lua_path.is_file())
            self.assertTrue(init_path.is_file())
            self.assertTrue(bin_path.is_file())
            self.assertTrue(os.access(bin_path, os.X_OK))
            self.assertIn('require("gallery_zero").setup()', init_path.read_text(encoding="utf-8"))

            # Re-running is a no-op.
            writes, retired = plan_rex_install(ROOT, RECORDS, env, all_collections=True)
            self.assertEqual([], writes)
            self.assertEqual([], retired)

    def test_dry_run_touches_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"HOME": str(home)}
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = _install_rex(ROOT, RECORDS, all_collections=True, dry_run=True, prune=False, env=env)
            self.assertEqual(0, rc)
            self.assertIn("THEMES=56 STALE=11 RETIRED=0", buf.getvalue())
            self.assertFalse((home / ".config").exists())
            self.assertFalse((home / ".local").exists())

    def test_existing_init_lua_is_preserved_and_appended_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"HOME": str(home)}
            _, _, _, init_path, _ = rex_paths(env)
            init_path.parent.mkdir(parents=True, exist_ok=True)
            original = 'rex.bind("cmd+d", "pane.split", { direction = "right" })\n'
            init_path.write_text(original, encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                rc = _install_rex(ROOT, RECORDS, all_collections=True, dry_run=False, prune=False, env=env)
            self.assertEqual(0, rc)
            updated = init_path.read_text(encoding="utf-8")
            self.assertTrue(updated.startswith(original))
            self.assertEqual(1, updated.count('require("gallery_zero")'))

            # A custom init.lua that already loads gallery_zero stays untouched.
            custom = '-- custom\nrequire("gallery_zero").setup()\n'
            init_path.write_text(custom, encoding="utf-8")
            writes, _ = plan_rex_install(ROOT, RECORDS, env, all_collections=True)
            self.assertFalse(any(path == init_path for _, path, _, _ in writes))

    def test_collection_subset_and_xdg_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env = {
                "HOME": str(base / "home"),
                "XDG_CONFIG_HOME": str(base / "xdg"),
                "GALLERY_ZERO_BIN_DIR": str(base / "bin"),
            }
            subset = filter_collections(RECORDS, ["rothko", "demuth"])
            with contextlib.redirect_stdout(io.StringIO()):
                rc = _install_rex(ROOT, subset, all_collections=False, dry_run=False, prune=False, env=env)
            self.assertEqual(0, rc)
            _, themes_dir, _, _, bin_path = rex_paths(env)
            self.assertEqual(base / "xdg" / "rex" / "gallery-zero" / "themes", themes_dir)
            self.assertEqual(base / "bin" / "g0", bin_path)
            self.assertEqual(["demuth.json", "rothko.json"], sorted(p.name for p in themes_dir.glob("*.json")))

    def test_prune_removes_only_retired_gallery_collections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = {"HOME": str(home)}
            _, themes_dir, _, _, _ = rex_paths(env)
            themes_dir.mkdir(parents=True, exist_ok=True)

            retired_spec = themes_dir / "retired.json"
            retired_spec.write_text(
                json.dumps({"collection": "retired", "artist": "Retired", "themes": []}),
                encoding="utf-8",
            )
            user_json = themes_dir / "notes.json"
            user_json.write_text(json.dumps({"note": "keep me"}), encoding="utf-8")

            with contextlib.redirect_stdout(io.StringIO()):
                rc = _install_rex(ROOT, RECORDS, all_collections=True, dry_run=False, prune=True, env=env)
            self.assertEqual(0, rc)
            self.assertFalse(retired_spec.exists())
            self.assertTrue(user_json.exists())


class RexG0CliTests(unittest.TestCase):
    def test_installed_g0_works_standalone_from_xdg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env = {
                **os.environ,
                "HOME": str(base / "home"),
                "XDG_CONFIG_HOME": str(base / "xdg"),
                "GALLERY_ZERO_BIN_DIR": str(base / "bin"),
            }
            env.pop("GALLERY_ZERO_THEMES_DIR", None)
            env.pop("GALLERY_ZERO_DIR", None)

            with contextlib.redirect_stdout(io.StringIO()):
                rc = _install_rex(ROOT, RECORDS, all_collections=True, dry_run=False, prune=False, env=env)
            self.assertEqual(0, rc)
            _, _, _, _, g0 = rex_paths(env)

            # --list finds all 56 works across all 8 artists
            listing = subprocess.run([sys.executable, str(g0), "--list"], env=env, capture_output=True, text=True, check=True)
            plain = ANSI_RE.sub("", listing.stdout)
            self.assertIn("Rothko (7)", plain)
            self.assertIn("Four Darks in Red", plain)
            self.assertIn("My Egypt", plain)

            # --preview renders single theme and artist overview
            preview = subprocess.run(
                [sys.executable, str(g0), "--preview", "rothko/four-darks-in-red"],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("Four Darks in Red", preview.stdout)
            self.assertIn("#34120f", preview.stdout)

            artist_preview = subprocess.run(
                [sys.executable, str(g0), "--preview", "__artist__:demuth"],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("Demuth", artist_preview.stdout)
            self.assertIn("My Egypt", artist_preview.stdout)

            # --toggle-fav persists to g0-state.json and pins Favorites in --list-rows
            subprocess.run([sys.executable, str(g0), "--toggle-fav", "rothko/four-darks-in-red"], env=env, check=True)
            rows = subprocess.run([sys.executable, str(g0), "--list-rows"], env=env, capture_output=True, text=True, check=True)
            self.assertIn("── Favorites (1) ──", rows.stdout)
            self.assertIn("Four Darks in Red ★", rows.stdout)

            # Dark filter excludes light themes like My Egypt
            dark_rows = subprocess.run(
                [sys.executable, str(g0), "--list-rows", "--mode", "dark"],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("Four Darks in Red", dark_rows.stdout)
            self.assertNotIn("My Egypt", dark_rows.stdout)

            # Mode file keeps --set-mode and --list-rows synchronized across filter toggles
            mode_file = base / "mode"
            subprocess.run(
                [sys.executable, str(g0), "--set-mode", "light", "--mode-file", str(mode_file)],
                env=env, check=True,
            )
            light_rows = subprocess.run(
                [sys.executable, str(g0), "--list-rows", "--mode-file", str(mode_file)],
                env=env, capture_output=True, text=True, check=True,
            )
            self.assertIn("My Egypt", light_rows.stdout)
            self.assertNotIn("Four Darks in Red", light_rows.stdout)

    def test_lua_candidates_build_densely_when_override_env_unset(self) -> None:
        lua_src = (ROOT / "tools" / "rex" / "gallery_zero.lua").read_text(encoding="utf-8")
        # Ensure detect_themes_dir appends optional env vars instead of placing nil at index 1
        self.assertIn("local candidates = {}", lua_src)
        self.assertNotIn('{\n    os.getenv("GALLERY_ZERO_THEMES_DIR"),', lua_src)

    def test_g0_ghostty_renderer_matches_ports(self) -> None:
        # Import tools/rex/g0 as a module to compare render_ghostty_theme with ports.ghostty
        import importlib.machinery
        import importlib.util

        g0_path = ROOT / "tools" / "rex" / "g0"
        loader = importlib.machinery.SourceFileLoader("g0_mod", str(g0_path))
        spec = importlib.util.spec_from_loader("g0_mod", loader)
        assert spec is not None and spec.loader is not None
        g0_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g0_mod)

        loaded = {t["title"]: t for t in g0_mod.load_themes(ROOT / "themes")}
        for record in RECORDS:
            work = work_of(record)
            self.assertEqual(ports.ghostty(work), g0_mod.render_ghostty_theme(loaded[work.name]), work.name)


if __name__ == "__main__":
    unittest.main()
