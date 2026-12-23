-- Title, time and options: drawn by system/panel.py, shown here.
local panel = mp.create_osd_overlay("ass-events")
panel.res_x, panel.res_y = 1280, 720
mp.register_script_message("panel", function(drawing)
  panel.data = drawing
  if drawing == "" then panel:remove() else panel:update() end
end)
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
