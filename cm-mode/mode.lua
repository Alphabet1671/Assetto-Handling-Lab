-- The Python worker owns controls. This mode displays telemetry and reports completion.
local ink = rgbm(0.024, 0.060, 0.090, 0.94)
local paper = rgbm(0.94, 0.97, 1, 1)
local quiet = rgbm(0.58, 0.72, 0.79, 1)
local grid = rgbm(0.22, 0.36, 0.44, 1)
local cyan = rgbm(0.32, 0.88, 0.89, 1)
local amber = rgbm(1, 0.70, 0.22, 1)
local active = false
local result, reported, checked = nil, false, false
local peak, logged = 0, false
local function label(x, y, text, size, color)
  ui.dwriteDrawText(text, size, vec2(x, y), color)
end

function script.update(dt)
  local sim = ac.getSim()
  active = not sim.isOnlineRace and not sim.isInMainMenu and ac.getTrackID() == 'flat_test_ground'
  if not active then peak = 0 return end
  if not checked then
    checked = true
    local ok, data = pcall(ac.readMemoryMappedFile, 'ACRobot.CM.Result.v2', 'int state; int hud; float wheelbase; float ratio;')
    if ok then result = data end
  end
  if result ~= nil and result.state == 2 and not reported then
    reported = true
    local message = string.format('Maneuver complete. Wheelbase %.3f m, steering ratio %.4g:1. Recording saved in Handling Lab / runs.', result.wheelbase, result.ratio)
    local accepted = ac.endSession(message, true, { cancelled = false, summary = 'Test complete', message = message })
    ac.log('Handling Lab result accepted: ' .. tostring(accepted))
  end
  local car = ac.getCar(0)
  if car.speedKmh < 1 then peak = 0
  elseif car.speedKmh > 5 then peak = math.max(peak, math.abs(car.acceleration.x)) end
end

function script.drawUI()
  if not active or (result ~= nil and result.state > 0 and result.hud == 0) then return end
  local c = ac.getCar(0)
  local ay, ax = c.acceleration.x, c.acceleration.z
  local remaining = 1000 - math.max(math.abs(c.position.x), math.abs(c.position.z))
  local size = ac.getUI().windowSize
  ui.beginTransparentWindow('handling_lab_hud', vec2(16, size.y - 184), vec2(320, 168), true, false)
  ui.drawRectFilled(vec2(0,0), vec2(320,168), ink, 8)
  label(14, 9, 'HANDLING LAB', 13, cyan)
  label(208, 9, string.format('ROAD   %.2f', c.wheels[0].surfaceGrip), 13, quiet)
  ui.drawLine(vec2(14,31), vec2(306,31), grid, 1)
  local origin = vec2(66,94)
  for i=1,2 do ui.drawCircle(origin, 24*i, grid, 64, 1) end
  ui.drawLine(vec2(13,94), vec2(119,94), grid, 1)
  ui.drawLine(vec2(66,41), vec2(66,147), grid, 1)
  local k = 48 / math.max(1, math.sqrt(ax*ax+ay*ay))
  ui.drawCircleFilled(origin + vec2(ay*k,-ax*k), 4, cyan, 18)
  label(45, 147, '1.0 g', 12, quiet)
  label(134, 35, string.format('%.1f km/h', c.speedKmh), 22, paper)
  label(134, 65, string.format('Lat  %+.2f     Long  %+.2f g', ay, ax), 13, paper)
  label(134, 86, string.format('Yaw  %+.1f deg/s', math.deg(c.localAngularVelocity.y)), 13, paper)
  label(134, 105, string.format('Steer  %+.1f deg', -c.steer), 13, paper)
  label(134, 124, string.format('Peak lateral  %.2f g', peak), 13, quiet)
  label(134, 145, string.format('Nearest edge  %.0f m', remaining), 13, remaining < 80 and amber or cyan)
  ui.endTransparentWindow()
  if not logged then
    ac.log('Handling Lab dashboard ready')
    logged = true
  end
end
