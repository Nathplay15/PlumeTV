-- Up/Down zap on live playlists, and show/raise the seek bar on videos.
local function step(dir)
  if mp.get_property_number("playlist-count", 1) > 1 then
    mp.command(dir == "up" and "playlist-next" or "playlist-prev")
  else
    mp.commandv("add", "volume", dir == "up" and 5 or -5)
    mp.osd_message(string.format("%d %%", mp.get_property_number("volume", 100)))
  end
end
mp.register_script_message("up", function() step("up") end)
mp.register_script_message("down", function() step("down") end)
mp.register_event("file-loaded", function()
  mp.osd_message(mp.get_property("media-title", ""), 4)
end)
