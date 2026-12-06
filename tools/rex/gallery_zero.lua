-- Gallery Zero per-instance (pane / tab / session) theme support for Rex.
-- Installed by: curl -fsSL https://raw.githubusercontent.com/BigCactusLabs/gallery-zero/main/install.sh | sh -s -- --terminal rex
--
-- Reads collection specs from $GALLERY_ZERO_THEMES_DIR or
-- $XDG_CONFIG_HOME/rex/gallery-zero/themes (~/.config/rex/gallery-zero/themes),
-- shares active/recents/favorites state with `g0` in g0-state.json, and opens a
-- centered floating truecolor picker on desktop when fzf + g0 are available
-- (falling back automatically to Rex's native Command Palette on iOS or without fzf).

local M = {}

local HOME = os.getenv("HOME") or ""
local CONFIG_HOME = os.getenv("XDG_CONFIG_HOME")
if not CONFIG_HOME or CONFIG_HOME == "" then
  CONFIG_HOME = HOME .. "/.config"
end

local STATE_FILE = CONFIG_HOME .. "/rex/g0-state.json"
local FLOAT_LABEL = "Gallery Zero"
local MAX_RECENTS = 5

local ANSI_KEYS = {
  "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
  "bright_black", "bright_red", "bright_green", "bright_yellow",
  "bright_blue", "bright_magenta", "bright_cyan", "bright_white",
}

local RESET_SEQ = "\27]104\7\27]110\7\27]111\7\27]112\7\27]117\7"

local function file_exists(path)
  if type(path) ~= "string" or path == "" then return false end
  local f = io.open(path, "rb")
  if f then
    f:close()
    return true
  end
  return false
end

local function dir_has_json(dir)
  if type(dir) ~= "string" or dir == "" then return false end
  local res = rex.exec({ "ls", "-1", dir })
  if not res or not res.ok then return false end
  for line in (res.stdout or ""):gmatch("[^\r\n]+") do
    if line:match("%.json$") then return true end
  end
  return false
end

local function detect_themes_dir()
  local candidates = {}
  local env_themes = os.getenv("GALLERY_ZERO_THEMES_DIR")
  if env_themes and env_themes ~= "" then
    candidates[#candidates + 1] = env_themes
  end
  candidates[#candidates + 1] = CONFIG_HOME .. "/rex/gallery-zero/themes"
  local repo_dir = os.getenv("GALLERY_ZERO_DIR")
  if repo_dir and repo_dir ~= "" then
    candidates[#candidates + 1] = repo_dir .. "/themes"
  end
  for _, dir in ipairs(candidates) do
    if dir_has_json(dir) then
      return dir
    end
  end
  return CONFIG_HOME .. "/rex/gallery-zero/themes"
end

local function detect_bin(env_var, candidates)
  local from_env = env_var and os.getenv(env_var) or nil
  if from_env and from_env ~= "" and file_exists(from_env) then
    return from_env
  end
  for _, path in ipairs(candidates) do
    if file_exists(path) then
      return path
    end
  end
  return nil
end

local THEMES_DIR = detect_themes_dir()
local PYTHON_BIN = detect_bin(nil, {
  "/opt/homebrew/bin/python3",
  "/usr/local/bin/python3",
  "/usr/bin/python3",
}) or "python3"

local G0_BIN_DIR = os.getenv("GALLERY_ZERO_BIN_DIR")
local G0_SCRIPT = detect_bin("GALLERY_ZERO_BIN", {
  (G0_BIN_DIR and G0_BIN_DIR ~= "" and (G0_BIN_DIR .. "/g0")) or "",
  HOME .. "/.local/bin/g0",
  "/opt/homebrew/bin/g0",
  "/usr/local/bin/g0",
})

local FZF_BIN = detect_bin(nil, {
  "/opt/homebrew/bin/fzf",
  "/usr/local/bin/fzf",
  "/usr/bin/fzf",
  HOME .. "/.local/bin/fzf",
})

local function parse_rgb(hex)
  if type(hex) ~= "string" then return 0, 0, 0 end
  local r, g, b = hex:match("^#?(%x%x)(%x%x)(%x%x)$")
  if not r then return 0, 0, 0 end
  return tonumber(r, 16) / 255.0, tonumber(g, 16) / 255.0, tonumber(b, 16) / 255.0
end

local function hex_luminance(hex)
  local r, g, b = parse_rgb(hex)
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
end

local function color_swatch(hex)
  local r, g, b = parse_rgb(hex)
  local maxc = math.max(r, g, b)
  local minc = math.min(r, g, b)
  local l = (maxc + minc) / 2.0
  local d = maxc - minc

  if d < 0.015 then
    return l >= 0.65 and "⬜" or "⬛"
  end

  local s = l > 0.5 and (d / (2.0 - maxc - minc)) or (d / (maxc + minc))
  local h
  if maxc == r then
    h = ((g - b) / d) + (g < b and 6 or 0)
  elseif maxc == g then
    h = ((b - r) / d) + 2
  else
    h = ((r - g) / d) + 4
  end
  local deg = h * 60.0

  if l >= 0.90 then return "⬜" end
  if l <= 0.04 then return "⬛" end
  if s < 0.16 then return l >= 0.55 and "⬜" or "⬛" end
  if l < 0.22 and s < 0.28 then return "⬛" end

  if deg < 15 or deg >= 338 then
    return "🟥"
  elseif deg < 42 then
    if l < 0.36 then return "🟫" end
    return "🟧"
  elseif deg < 68 then
    if l < 0.28 then return "🟫" end
    return "🟨"
  elseif deg < 168 then
    return "🟩"
  elseif deg < 252 then
    return "🟦"
  else
    return "🟪"
  end
end

local function build_osc_sequence(colors)
  local parts = {}
  for i = 1, 16 do
    local c = colors[ANSI_KEYS[i]]
    if c then
      parts[#parts + 1] = string.format("\27]4;%d;%s\7", i - 1, c)
    end
  end
  if colors.foreground then
    parts[#parts + 1] = "\27]10;" .. colors.foreground .. "\7"
  end
  if colors.background then
    parts[#parts + 1] = "\27]11;" .. colors.background .. "\7"
  end
  if colors.cursor then
    parts[#parts + 1] = "\27]12;" .. colors.cursor .. "\7"
  end
  if colors.selection then
    parts[#parts + 1] = "\27]17;" .. colors.selection .. "\7"
  end
  return table.concat(parts)
end

local function load_themes()
  local themes = {}
  local by_id = {}
  local groups = {}
  local group_by_coll = {}

  local res = rex.exec({ "ls", "-1", THEMES_DIR })
  if not res or not res.ok then
    return themes, by_id, groups, group_by_coll
  end

  local files = {}
  for line in (res.stdout or ""):gmatch("[^\r\n]+") do
    if line:match("%.json$") then
      files[#files + 1] = line
    end
  end
  table.sort(files)

  for _, filename in ipairs(files) do
    local f = io.open(THEMES_DIR .. "/" .. filename, "rb")
    if f then
      local raw = f:read("*a")
      f:close()
      local doc = rex.json.decode(raw)
      if type(doc) == "table" and type(doc.themes) == "table" then
        local artist = doc.artist or doc.collection or ""
        local collection = doc.collection or ""
        local grp = { artist = artist, collection = collection, themes = {} }
        for _, entry in ipairs(doc.themes) do
          if type(entry) == "table" and type(entry.colors) == "table" then
            local id = collection .. "/" .. (entry.slug or entry.name)
            local bg = entry.colors.background or ""
            local cur = entry.colors.cursor or ""
            local lum = hex_luminance(bg)
            local mode = lum >= 0.35 and "Light" or "Dark"
            local title = artist .. " — " .. (entry.name or entry.slug)
            local item = {
              id = id,
              collection = collection,
              artist = artist,
              name = entry.name or entry.slug,
              slug = entry.slug or "",
              title = title,
              mode = mode,
              background = bg,
              cursor = cur,
              swatch = color_swatch(bg),
              osc = build_osc_sequence(entry.colors),
              search = (title .. " " .. collection .. " " .. (entry.slug or "") .. " " .. mode):lower(),
            }
            themes[#themes + 1] = item
            by_id[id] = item
            grp.themes[#grp.themes + 1] = item
          end
        end
        table.sort(grp.themes, function(a, b) return a.name < b.name end)
        groups[#groups + 1] = grp
        group_by_coll[collection] = grp
      end
    end
  end

  table.sort(groups, function(a, b) return a.artist < b.artist end)
  table.sort(themes, function(a, b)
    if a.artist ~= b.artist then return a.artist < b.artist end
    return a.name < b.name
  end)

  return themes, by_id, groups, group_by_coll
end

local THEMES, THEMES_BY_ID, ARTIST_GROUPS, GROUP_BY_COLL = load_themes()
local RAND_COUNTER = 0
math.randomseed(os.time())

local function load_state()
  local f = io.open(STATE_FILE, "rb")
  if not f then
    return { panes = {}, recents = {}, favorites = {} }
  end
  local raw = f:read("*a")
  f:close()
  local data = rex.json.decode(raw)
  if type(data) ~= "table" then
    return { panes = {}, recents = {}, favorites = {} }
  end
  return {
    panes = type(data.panes) == "table" and data.panes or {},
    recents = type(data.recents) == "table" and data.recents or {},
    favorites = type(data.favorites) == "table" and data.favorites or {},
  }
end

local function save_state(state)
  local encoded = rex.json.encode(state, { indent = true })
  if not encoded then return end
  local f = io.open(STATE_FILE, "wb")
  if not f then return end
  f:write(encoded .. "\n")
  f:close()
end

local function record_applied(block_ids, theme_id)
  local state = load_state()
  if theme_id == nil then
    for _, bid in ipairs(block_ids) do
      state.panes[bid] = nil
    end
  else
    for _, bid in ipairs(block_ids) do
      state.panes[bid] = theme_id
    end
    local recents = { theme_id }
    for _, r in ipairs(state.recents) do
      if r ~= theme_id and #recents < MAX_RECENTS then
        recents[#recents + 1] = r
      end
    end
    state.recents = recents
  end
  save_state(state)
end

local function find_theme(query)
  if type(query) ~= "string" or query == "" then return nil end
  if THEMES_BY_ID[query] then return THEMES_BY_ID[query] end
  local q = query:lower()
  if q == "reset" or q == "default" then return "__reset__" end
  for _, t in ipairs(THEMES) do
    if t.slug:lower() == q or t.name:lower() == q or t.title:lower() == q then
      return t
    end
  end
  for _, t in ipairs(THEMES) do
    if t.search:find(q, 1, true) then
      return t
    end
  end
  return nil
end

local function resolve_block_tty(block_id)
  local proc, err = rex.block.call("com.superlogical.terminal", "process", { block_id = block_id })
  if not proc then return nil, err end

  local pids = {}
  local seen = {}
  local function add_pid(p)
    if type(p) == "number" and p > 0 and not seen[p] then
      seen[p] = true
      pids[#pids + 1] = tostring(math.floor(p))
    end
  end

  if type(proc.foreground) == "table" then add_pid(proc.foreground.pid) end
  if type(proc.ancestors) == "table" then
    for _, anc in ipairs(proc.ancestors) do
      if type(anc) == "table" then add_pid(anc.pid) end
    end
  end
  if type(proc.child) == "table" then add_pid(proc.child.pid) end

  if #pids == 0 then return nil, "no process pid for block" end

  local res = rex.exec({ "ps", "-o", "tty=", "-p", table.concat(pids, ",") })
  if not res or not res.ok then return nil, "ps failed" end

  for line in (res.stdout or ""):gmatch("[^\r\n]+") do
    local tty = line:gsub("^%s+", ""):gsub("%s+$", "")
    if tty ~= "" and tty ~= "??" and tty ~= "?" then
      if tty:sub(1, 5) == "/dev/" then
        return tty
      end
      return "/dev/" .. tty
    end
  end

  return nil, "no tty device found"
end

local function apply_osc_to_block(block_id, osc)
  local tty, err = resolve_block_tty(block_id)
  if not tty then return false, err end
  local f, ferr = io.open(tty, "wb")
  if not f then return false, ferr end
  f:write(osc)
  f:flush()
  f:close()
  return true
end

local function collect_window_terminal_blocks(win)
  local ids = {}
  if type(win) ~= "table" or type(win.layers) ~= "table" then return ids end
  for _, layer in ipairs(win.layers) do
    if type(layer.blocks) == "table" then
      for _, b in ipairs(layer.blocks) do
        if b.creator_name == "com.superlogical.terminal" and b.block_id and b.label ~= FLOAT_LABEL then
          ids[#ids + 1] = b.block_id
        end
      end
    end
  end
  return ids
end

local function find_existing_float_block(view)
  if type(view) ~= "table" or type(view.windows) ~= "table" then return nil end
  for _, w in ipairs(view.windows) do
    if w.window_id == view.active_window_id and type(w.layers) == "table" then
      for _, layer in ipairs(w.layers) do
        if layer.kind == "floating" and type(layer.blocks) == "table" then
          for _, b in ipairs(layer.blocks) do
            if b.label == FLOAT_LABEL and b.block_id then
              return b.block_id
            end
          end
        end
      end
    end
  end
  return nil
end

local function get_target_blocks(ctx, scope, view)
  if scope == "pane" then
    if ctx and ctx.block_id then return { ctx.block_id } end
  end

  view = view or rex.session.view{}
  if type(view) ~= "table" or type(view.windows) ~= "table" then
    return {}
  end

  if scope == "pane" then
    for _, w in ipairs(view.windows) do
      if w.window_id == view.active_window_id and w.focused_block_id then
        return { w.focused_block_id }
      end
    end
    return {}
  end

  if scope == "tab" then
    for _, w in ipairs(view.windows) do
      if w.window_id == view.active_window_id then
        return collect_window_terminal_blocks(w)
      end
    end
    return {}
  end

  local ids = {}
  for _, w in ipairs(view.windows) do
    for _, bid in ipairs(collect_window_terminal_blocks(w)) do
      ids[#ids + 1] = bid
    end
  end
  return ids
end

local function resolve_pairs(block_ids)
  local blocks, ttys = {}, {}
  for _, bid in ipairs(block_ids) do
    local tty = resolve_block_tty(bid)
    if tty then
      blocks[#blocks + 1] = bid
      ttys[#ttys + 1] = tty
    end
  end
  return blocks, ttys
end

local function should_use_palette(ctx, args)
  if args and args.ui == "palette" then return true end
  if not G0_SCRIPT or not FZF_BIN then return true end
  if args and args.ui == "float" then return false end
  if ctx and ctx.client_id then
    local info = rex.call("client.inspect", { client_id = ctx.client_id })
    local platform = info and info.client and info.client.info and info.client.info.platform
    if platform == "ios" or platform == "ipados" then
      return true
    end
  end
  return false
end

local function build_palette_items(mode_filter, active_id, has_tab)
  local state = load_state()
  local fav_set = {}
  for _, fid in ipairs(state.favorites) do fav_set[fid] = true end

  local function matches_mode(t)
    if mode_filter == "dark" then return t.mode == "Dark" end
    if mode_filter == "light" then return t.mode == "Light" end
    return true
  end

  local function fmt_item(t, prefix, show_artist)
    local marks = ""
    if t.id == active_id then marks = marks .. " ✓" end
    if fav_set[t.id] then marks = marks .. " ★" end
    local detail = show_artist and (t.artist .. " · " .. t.background) or (t.background .. " · " .. t.mode)
    return {
      id = t.id,
      title = (prefix or "") .. t.swatch .. " " .. t.name .. marks,
      detail = detail,
    }
  end

  local items = {
    { id = "__reset__", title = "↺  Reset to Default Theme", detail = "Default" },
  }

  if has_tab and active_id and THEMES_BY_ID[active_id] then
    local cur = THEMES_BY_ID[active_id]
    items[#items + 1] = {
      id = "__apply_tab__",
      title = cur.swatch .. "  Apply " .. cur.name .. " to Whole Tab",
      detail = "Tab",
    }
  end

  if mode_filter == "all" then
    items[#items + 1] = { id = "__mode__:dark", title = "◐  Filter: Dark Themes Only", detail = "Dark" }
    items[#items + 1] = { id = "__mode__:light", title = "○  Filter: Light Themes Only", detail = "Light" }
  else
    items[#items + 1] = { id = "__mode__:all", title = "◉  Show All Themes", detail = "Clear filter" }
  end

  local fav_rows = {}
  for _, fid in ipairs(state.favorites) do
    local t = THEMES_BY_ID[fid]
    if t and matches_mode(t) then
      fav_rows[#fav_rows + 1] = t
    end
  end
  if #fav_rows > 0 then
    items[#items + 1] = { id = "__hdr__:fav", title = "── Favorites ──", detail = tostring(#fav_rows) }
    for _, t in ipairs(fav_rows) do
      items[#items + 1] = fmt_item(t, "  ", true)
    end
  end

  local recent_rows = {}
  for _, rid in ipairs(state.recents) do
    local t = THEMES_BY_ID[rid]
    if t and not fav_set[rid] and matches_mode(t) and #recent_rows < 4 then
      recent_rows[#recent_rows + 1] = t
    end
  end
  if #recent_rows > 0 then
    items[#items + 1] = { id = "__hdr__:recent", title = "── Recent ──", detail = tostring(#recent_rows) }
    for _, t in ipairs(recent_rows) do
      items[#items + 1] = fmt_item(t, "  ", true)
    end
  end

  for _, grp in ipairs(ARTIST_GROUPS) do
    local group_matches = {}
    for _, t in ipairs(grp.themes) do
      if matches_mode(t) then group_matches[#group_matches + 1] = t end
    end
    if #group_matches > 0 then
      items[#items + 1] = {
        id = "__artist__:" .. grp.collection,
        title = "── " .. grp.artist .. " ──",
        detail = tostring(#group_matches) .. " works ›",
      }
      for _, t in ipairs(group_matches) do
        items[#items + 1] = fmt_item(t, "  ", true)
      end
    end
  end

  return items
end

local function build_artist_palette_items(grp, mode_filter, active_id)
  local state = load_state()
  local fav_set = {}
  for _, fid in ipairs(state.favorites) do fav_set[fid] = true end

  local items = {
    { id = "__back__", title = "‹  All Artists", detail = "Back" },
  }
  for _, t in ipairs(grp.themes) do
    if mode_filter == "all" or t.mode:lower() == mode_filter then
      local marks = ""
      if t.id == active_id then marks = marks .. " ✓" end
      if fav_set[t.id] then marks = marks .. " ★" end
      items[#items + 1] = {
        id = t.id,
        title = t.swatch .. " " .. t.name .. marks,
        detail = t.background .. " · " .. t.mode,
      }
    end
  end
  return items
end

local function pick_via_palette(picker_title, active_id, has_tab)
  local mode_filter = "all"
  while true do
    local tag = mode_filter == "all" and "" or (" (" .. mode_filter .. ")")
    local pick_id, why = rex.ui.pick{
      title = picker_title .. tag,
      placeholder = "Filter by artist or painting…",
      items = build_palette_items(mode_filter, active_id, has_tab),
    }
    if pick_id == nil then return nil, why end

    local new_mode = pick_id:match("^__mode__:(.+)$")
    if new_mode then
      mode_filter = new_mode
    elseif pick_id:match("^__hdr__:") then
      -- Re-open on section header click
    else
      local coll = pick_id:match("^__artist__:(.+)$")
      if coll then
        local grp = GROUP_BY_COLL[coll]
        if grp then
          local sub_id, sub_why = rex.ui.pick{
            title = grp.artist .. " — " .. picker_title,
            placeholder = "Filter " .. grp.artist .. "…",
            items = build_artist_palette_items(grp, mode_filter, active_id),
          }
          if sub_id == nil then return nil, sub_why end
          if sub_id ~= "__back__" then return sub_id, nil end
        end
      else
        return pick_id, nil
      end
    end
  end
end

local function open_floating_picker(ctx, scope)
  local view = rex.session.view{}
  local existing = find_existing_float_block(view)
  if existing then
    rex.session.focus_block{ block_id = existing }
    return { ok = true, reused = true, block_id = existing }
  end

  local target_ids = get_target_blocks(ctx, scope, view)
  local tab_ids = get_target_blocks(ctx, "tab", view)
  local target_blocks, target_ttys = resolve_pairs(target_ids)
  local tab_blocks, tab_ttys = resolve_pairs(tab_ids)

  if #target_ttys == 0 then
    return { ok = false, error = "No terminal TTY found for target " .. scope }
  end

  local cmd = {
    PYTHON_BIN,
    G0_SCRIPT,
    "--float",
    "--scope", scope,
    "--themes-dir", THEMES_DIR,
    "--target-blocks", table.concat(target_blocks, ","),
    "--target-ttys", table.concat(target_ttys, ","),
  }
  if #tab_ttys > 0 then
    cmd[#cmd + 1] = "--tab-blocks"
    cmd[#cmd + 1] = table.concat(tab_blocks, ",")
    cmd[#cmd + 1] = "--tab-ttys"
    cmd[#cmd + 1] = table.concat(tab_ttys, ",")
  end

  local res, err = rex.session.new_layer{
    window_id = view and view.active_window_id or nil,
    bounds = { 0.22, 0.14, 0.56, 0.66 },
    focus = true,
    layout = {
      block = {
        flavor = "com.superlogical.terminal.shell",
        label = FLOAT_LABEL,
        options = {
          shell = "none",
          command = cmd,
          exit = {
            on_completion = true,
            quick_exit_threshold_ms = 0,
          },
        },
      },
    },
  }
  if not res then
    return { ok = false, error = tostring(err) }
  end
  return { ok = true, mode = "float", scope = scope, layer_id = res.layer_id }
end

local function choose_and_apply(ctx, args, scope, picker_title)
  if args and type(args.theme) == "string" and args.theme ~= "" then
    local found = find_theme(args.theme)
    if not found then
      return { ok = false, error = "Theme not found: " .. args.theme }
    end
    local blocks = get_target_blocks(ctx, scope)
    local osc = found == "__reset__" and RESET_SEQ or found.osc
    local applied = 0
    for _, bid in ipairs(blocks) do
      if apply_osc_to_block(bid, osc) then applied = applied + 1 end
    end
    record_applied(blocks, found == "__reset__" and nil or found.id)
    return {
      ok = applied > 0,
      theme = found == "__reset__" and "Default" or found.title,
      scope = scope,
      panes = applied,
    }
  end

  if not should_use_palette(ctx, args) then
    return open_floating_picker(ctx, scope)
  end

  local view = rex.session.view{}
  local pane_blocks = get_target_blocks(ctx, "pane", view)
  local tab_blocks = get_target_blocks(ctx, "tab", view)
  local primary_bid = pane_blocks[1]
  local active_id = primary_bid and load_state().panes[primary_bid] or nil

  local pick_id, why = pick_via_palette(picker_title, active_id, #tab_blocks > 1)
  if pick_id == nil then
    return { ok = false, cancelled = (why == "cancelled"), reason = why }
  end

  local final_scope = scope
  if pick_id == "__apply_tab__" then
    if not active_id then return { ok = false, error = "No active theme on pane" } end
    pick_id = active_id
    final_scope = "tab"
  end

  local blocks = get_target_blocks(ctx, final_scope, view)
  local osc = RESET_SEQ
  local label = "Default"
  local state_id = nil
  if pick_id ~= "__reset__" then
    local theme = THEMES_BY_ID[pick_id]
    if not theme then return { ok = false, error = "Unknown theme id: " .. tostring(pick_id) } end
    osc = theme.osc
    label = theme.title
    state_id = theme.id
  end

  local applied = 0
  for _, bid in ipairs(blocks) do
    if apply_osc_to_block(bid, osc) then applied = applied + 1 end
  end
  record_applied(blocks, state_id)
  return { ok = applied > 0, theme = label, scope = final_scope, panes = applied }
end

function M.setup()
  rex.action{
    name = "gallery_zero_pane",
    title = "Gallery Zero: Theme Pane…",
    description = "Pick a Gallery Zero theme for the focused terminal pane only.",
    category = "Gallery Zero",
    keywords = "gallery zero theme color palette pane instance float rothko monet demuth condo riley pelton tanaka amaral",
    args = { theme = "string?", ui = "string?" },
    run = function(ctx, args)
      return choose_and_apply(ctx, args, "pane", "Theme Pane")
    end,
  }

  rex.action{
    name = "gallery_zero_tab",
    title = "Gallery Zero: Theme Tab…",
    description = "Pick a Gallery Zero theme for every pane in the current tab.",
    category = "Gallery Zero",
    keywords = "gallery zero theme color palette tab window",
    args = { theme = "string?", ui = "string?" },
    run = function(ctx, args)
      return choose_and_apply(ctx, args, "tab", "Theme Tab")
    end,
  }

  rex.action{
    name = "gallery_zero_session",
    title = "Gallery Zero: Theme Session…",
    description = "Pick a Gallery Zero theme for every pane in the current session.",
    category = "Gallery Zero",
    keywords = "gallery zero theme color palette session workspace",
    args = { theme = "string?", ui = "string?" },
    run = function(ctx, args)
      return choose_and_apply(ctx, args, "session", "Theme Session")
    end,
  }

  rex.action{
    name = "gallery_zero_palette",
    title = "Gallery Zero: Theme Pane (Command Palette)…",
    description = "Pick a Gallery Zero theme using Rex's native Command Palette.",
    category = "Gallery Zero",
    keywords = "gallery zero theme palette command picker",
    run = function(ctx, _)
      return choose_and_apply(ctx, { ui = "palette" }, "pane", "Theme Pane")
    end,
  }

  rex.action{
    name = "gallery_zero_apply_to_tab",
    title = "Gallery Zero: Apply Pane Theme to Tab",
    description = "Copy the focused pane's current Gallery Zero theme to every pane in the active tab.",
    category = "Gallery Zero",
    keywords = "gallery zero theme copy tab match sync",
    run = function(ctx, _)
      local view = rex.session.view{}
      local pane_blocks = get_target_blocks(ctx, "pane", view)
      local primary_bid = pane_blocks[1]
      local active_id = primary_bid and load_state().panes[primary_bid] or nil
      if not active_id or not THEMES_BY_ID[active_id] then
        return { ok = false, error = "Focused pane is on the default Rex theme" }
      end
      local theme = THEMES_BY_ID[active_id]
      local tab_blocks = get_target_blocks(ctx, "tab", view)
      local applied = 0
      for _, bid in ipairs(tab_blocks) do
        if apply_osc_to_block(bid, theme.osc) then applied = applied + 1 end
      end
      record_applied(tab_blocks, theme.id)
      return { ok = applied > 0, theme = theme.title, scope = "tab", panes = applied }
    end,
  }

  rex.action{
    name = "gallery_zero_random",
    title = "Gallery Zero: Random Pane Theme",
    description = "Apply a random Gallery Zero theme to the focused pane.",
    category = "Gallery Zero",
    keywords = "gallery zero theme random shuffle surprise",
    args = { mode = "string?" },
    run = function(ctx, args)
      local pool = THEMES
      if args and type(args.mode) == "string" and args.mode ~= "" then
        local want = args.mode:lower()
        pool = {}
        for _, t in ipairs(THEMES) do
          if t.mode:lower() == want then pool[#pool + 1] = t end
        end
      end
      if #pool == 0 then return { ok = false, error = "No matching themes loaded" } end
      RAND_COUNTER = RAND_COUNTER + 1
      local idx = ((math.random(1, #pool) + RAND_COUNTER) % #pool) + 1
      local theme = pool[idx]
      local blocks = get_target_blocks(ctx, "pane")
      local applied = 0
      for _, bid in ipairs(blocks) do
        if apply_osc_to_block(bid, theme.osc) then applied = applied + 1 end
      end
      record_applied(blocks, theme.id)
      return { ok = applied > 0, theme = theme.title, panes = applied }
    end,
  }

  rex.action{
    name = "gallery_zero_reset",
    title = "Gallery Zero: Reset Pane Theme",
    description = "Restore the focused pane back to Rex's default theme.",
    category = "Gallery Zero",
    keywords = "gallery zero theme reset default restore clear",
    run = function(ctx, _)
      local blocks = get_target_blocks(ctx, "pane")
      local applied = 0
      for _, bid in ipairs(blocks) do
        if apply_osc_to_block(bid, RESET_SEQ) then applied = applied + 1 end
      end
      record_applied(blocks, nil)
      return { ok = applied > 0, theme = "Default", panes = applied }
    end,
  }
end

return M
