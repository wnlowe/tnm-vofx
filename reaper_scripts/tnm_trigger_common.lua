-- tnm-vofx: shared code for the trigger actions (not an action itself).
--
-- Each action script (tnm_trigger_region_tool.lua, tnm_trigger_breathing_tool.lua)
-- loads this file and calls the function it returns with the action's name.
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

-- Send the request with curl and return (ok, detail-for-the-error-message).
local function send_trigger(url)
  if reaper.GetOS():match("Win") then
    -- ExecProcess runs curl without a shell, so no console window flashes.
    -- It returns "<exit code>\n<output>", and waits up to 3 s here.
    local result = reaper.ExecProcess('curl.exe -s -f -m 2 -X POST "' .. url .. '"', 3000)
    local code = result and tonumber(result:match("^(%-?%d+)"))
    return code == 0, "ExecProcess result: " .. (tostring(result):gsub("%s+", " "))
  end
  -- macOS: a normal shell command with curl's full path (always present on macOS).
  local ok, how, code = os.execute('/usr/bin/curl -s -f -m 2 -X POST "' .. url .. '" >/dev/null 2>&1')
  return ok == true or ok == 0, "curl " .. tostring(how) .. " " .. tostring(code)
end

return function(action)
  local port = reaper.GetExtState("tnm_vofx", "trigger_port")
  if port == "" or not port:match("^%d+$") then
    show("The tnm-vofx app isn't running, or hasn't connected to Reaper yet.\n\n" ..
         "Open tnm-vofx (its icon appears in the menu bar on Mac, the system tray on Windows), " ..
         "wait a few seconds, then try again.")
    return
  end

  local ok, detail = send_trigger("http://127.0.0.1:" .. port .. "/trigger/" .. action)
  if not ok then
    show("tnm-vofx didn't respond.\n\n" ..
         "Quit and reopen the tnm-vofx app, then try again. If it keeps happening, " ..
         "use \"Show Log Folder\" in the tnm-vofx menu and send the log to support.\n\n" ..
         "(Details: action " .. action .. ", port " .. port .. ", " .. detail .. ")")
  end
end
