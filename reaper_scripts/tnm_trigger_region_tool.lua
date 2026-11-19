-- Install as a Reaper action (Actions > Show action list > New action... >
-- Load ReaScript...) and bind it to a toolbar button / keyboard shortcut.
--
-- Select the media items you want named, then run this action. It fires a
-- fire-and-forget curl POST to the tnm-vofx Python app (must already be
-- running -- see the app's system tray icon), which does all the actual work
-- via its own live reapy connection: this script carries no project data,
-- it's purely a "wake up and show the dialog" signal.

local PORT = 8765
local URL = "http://127.0.0.1:" .. PORT .. "/trigger"

local function is_windows()
  return reaper.GetOS():match("Win") ~= nil
end

local function run_detached(cmd)
  if is_windows() then
    -- `start /B` detaches so this call returns immediately and doesn't block
    -- Reaper's UI thread while curl runs.
    os.execute('start /B "" ' .. cmd)
  else
    os.execute(cmd .. " &")
  end
end

local curl_cmd = string.format('curl -s -m 5 -X POST "%s"', URL)
run_detached(curl_cmd)
