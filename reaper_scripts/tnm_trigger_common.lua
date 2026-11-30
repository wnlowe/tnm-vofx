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

local url = "http://127.0.0.1:" .. port .. "/trigger"

-- Send the request with curl and return (ok, detail-for-the-error-message).
local function send_trigger()
  if reaper.GetOS():match("Win") then
    -- ExecProcess runs curl without a shell, so no console window flashes.
    -- It returns "<exit code>\n<output>", and waits up to 3 s here.
    local result = reaper.ExecProcess('curl.exe -s -m 2 -X POST "' .. url .. '"', 3000)
    local code = result and tonumber(result:match("^(%-?%d+)"))
    return code == 0, "ExecProcess result: " .. (tostring(result):gsub("%s+", " "))
  end
  -- macOS: a normal shell command with curl's full path (always present on macOS).
  local ok, how, code = os.execute('/usr/bin/curl -s -m 2 -X POST "' .. url .. '" >/dev/null 2>&1')
  return ok == true or ok == 0, "curl " .. tostring(how) .. " " .. tostring(code)
end

local ok, detail = send_trigger()
if not ok then
  show("tnm-vofx didn't respond.\n\n" ..
       "Quit and reopen the tnm-vofx app, then try again. If it keeps happening, " ..
       "use \"Show Log Folder\" in the tnm-vofx menu and send the log to support.\n\n" ..
       "(Details: port " .. port .. ", " .. detail .. ")")
end
