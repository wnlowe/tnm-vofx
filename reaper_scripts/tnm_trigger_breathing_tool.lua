-- tnm-vofx: open the Breathing dialog (breath / effort / transition) for the selected items.
--
-- Registered as a Reaper action by tnm-vofx's "Set up Reaper..."; bind it to a
-- toolbar button or keyboard shortcut. The work happens in the tnm-vofx app;
-- see tnm_trigger_common.lua (must sit in the same folder).

local script_dir = select(2, reaper.get_action_context()):match("^(.*[/\\])")
dofile(script_dir .. "tnm_trigger_common.lua")("breathing")
