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
-- Some films play badly with the direct path of the video chip on the
-- small models: change to the copying one when pictures are lost.
local lost, timer = 0, nil
local function drops()
  return mp.get_property_number("frame-drop-count", 0)
    + mp.get_property_number("decoder-frame-drop-count", 0)
end
local function watch()
  local now, way = drops(), mp.get_property("hwdec-current", "")
  if now - lost > 50 and way == "v4l2m2m"
      and not mp.get_property_bool("pause", false) then
    mp.msg.warn("pictures lost: " .. (now - lost) .. ", copying from now on")
    mp.set_property("hwdec", "v4l2m2m-copy")
  end
  lost = now
end
mp.register_event("file-loaded", function()
  mp.osd_message(mp.get_property("media-title", ""), 4)
  if timer then timer:kill() end
  if not mp.get_property("video-codec") then return end
  timer = mp.add_timeout(6, function()
    -- For the report of the box.
    mp.msg.warn(string.format("video: %s %sx%s %.0f fps, decoder: %s, lost: %d",
      mp.get_property("video-format", "?"), mp.get_property("width", "?"),
      mp.get_property("height", "?"),
      mp.get_property_number("container-fps", 0),
      mp.get_property("hwdec-current", "no"), drops()))
    lost = drops()
    timer = mp.add_periodic_timer(10, watch)
  end)
end)
