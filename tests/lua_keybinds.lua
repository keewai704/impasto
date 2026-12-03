-- Load the real keybinds.lua against a stub Hyprland, and print what it bound.
--
--   lua lua_keybinds.lua <keys.tsv>
--
-- The file itself is read from the repository: this stub only stands in for
-- `hl` (which Hyprland provides) and `modules.programs` (which is loaded for
-- real). What matters is the combination each bind ends up on, so each
-- recorded bind prints its description and its combination.

local root = os.getenv("PBT_HYPR") or (debug.getinfo(1, "S").source:match("^@(.*)/[^/]*$") or ".") .. "/../home/.config/hypr"
local state = os.getenv("PBT_STATE") or "/tmp"

package.path = root .. "/?.lua;" .. root .. "/?/init.lua;" .. package.path
os.setenv = nil  -- not used; XDG_STATE_HOME is set by the caller

local bound = {}

-- Every dispatcher the file asks for, answering something harmless and being
-- callable itself: only `bind` is looked at afterwards.
local function callable()
    return setmetatable({}, {
        __call = function() return {} end,
        __index = function(itself, key)
            local made = callable()
            rawset(itself, key, made)
            return made
        end,
    })
end
local dispatchers = callable()

hl = {
    bind = function(combination, action, options)
        table.insert(bound, {
            combination = combination,
            description = (options or {}).description or "",
        })
    end,
    unbind = function() end,
    config = function() end,
    on = function() end,
    monitor = function() end,
    dispatch = function() end,
    get_active_monitor = function() return { name = "DP-1" } end,
    get_monitors = function() return { { name = "DP-1" }, { name = "HDMI-A-1" } } end,
    get_active_workspace = function() return { id = 1, name = "1" } end,
    get_workspace = function() return { id = 1, name = "1" } end,
    get_active_window = function() return nil end,
    get_workspace_windows = function() return {} end,
    get_last_workspace = function() return { id = 1, name = "1" } end,
    dsp = dispatchers,
}

dofile(root .. "/modules/keybinds.lua")

local out = {}
for _, one in ipairs(bound) do
    out[#out + 1] = string.format("%s\t%s",
        (one.combination:gsub("\t", " ")), (one.description:gsub("\t", " ")))
end
io.write(table.concat(out, "\n"))
