-- tnm-vofx: open the Name Regions dialog for the selected items.
--
-- Registered as a Reaper action by tnm-vofx's "Set up Reaper..."; bind it to a
-- toolbar button or keyboard shortcut.
--
-- It sends a "wake up" request to the tnm-vofx app on this computer, which does
-- all the work through its own connection to Reaper; no project data is sent.
-- The app's port isn't fixed: the app picks a free one on this computer and
-- stores it in Reaper (global ext state "tnm_vofx"/"trigger_port") while it's
-- running and connected.

local TITLE = "tnm-vofx"

local function show(message)
  reaper.ShowMessageBox(message, TITLE, 0)
end

local port = reaper.GetExtState("tnm_vofx", "trigger_port")
if port == "" or not port:match("^%d+$") then
  show("The tnm-vofx app isn't running, or hasn't connected to Reaper yet.\n\n" ..
       "Open tnm-vofx (its icon appears in the menu bar), wait a few seconds, then try again.")
  return
end

-- Run curl directly (no shell, so no console window flashes on Windows) and
-- wait up to 3 s for the reply. ExecProcess returns "<exit code>\n<output>".
local url = "http://127.0.0.1:" .. port .. "/trigger"
local result = reaper.ExecProcess('curl -s -m 2 -X POST "' .. url .. '"', 3000)
local exit_code = result and tonumber(result:match("^(%-?%d+)")) or -1

if exit_code ~= 0 then
  show("tnm-vofx didn't respond.\n\n" ..
       "Quit and reopen the tnm-vofx app, then try again. If it keeps happening, " ..
       "use \"Show Log Folder\" in the tnm-vofx menu and send the log to support.")
end
