import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / "scripts" / "illegal.lua").read_text()


def extract_function(name, next_name):
    start = SOURCE.index(f"local function {name}(")
    end = SOURCE.index(f"\nlocal function {next_name}(", start)
    return SOURCE[start:end]


def extract_segment(name, next_name):
    shared_name = name.removeprefix("IS_")
    marker = f"IS_Shared.{shared_name} = function"
    start = SOURCE.index(marker)
    if next_name.startswith("IS_Kick") or next_name.startswith("IS_Record"):
        next_shared_name = next_name.removeprefix("IS_")
        end_marker = f"\nIS_Shared.{next_shared_name} = function"
    else:
        end_marker = f"\nlocal function {next_name}"
    end = SOURCE.index(end_marker, start)
    segment = SOURCE[start:end]
    segment = segment.replace(marker, f"local function {name}", 1)
    segment = segment.replace("IS_Shared.KickDirectionArg", "IS_KickDirectionArg")
    segment = segment.replace("IS_Shared.KickKindArg", "IS_KickKindArg")
    segment = segment.replace("IS_Shared.KickPowerArg", "IS_KickPowerArg")
    return segment


sources = {
    "DIRECTION_SOURCE": extract_segment("IS_KickDirectionArg", "IS_KickKindArg"),
    "KIND_SOURCE": extract_segment("IS_KickKindArg", "IS_KickPowerArg"),
    "POWER_SOURCE": extract_segment("IS_KickPowerArg", "IS_RecordKickPacket"),
    "RECORD_SOURCE": extract_segment("IS_RecordKickPacket", "IS_SlideAge"),
    "FLICK_TIMING_SOURCE": extract_function("IS_FlickFlipTiming", "IS_FlickSessionStale"),
    "KICK_THREAT_SOURCE": extract_function("IS_KickThreat", "IS_SlideThreat"),
}

test_script = r"""
local VectorMT = {}
VectorMT.__add = function(a, b) return Vector3.new(a.X + b.X, a.Y + b.Y, a.Z + b.Z) end
VectorMT.__type = "Vector3"
VectorMT.__sub = function(a, b) return Vector3.new(a.X - b.X, a.Y - b.Y, a.Z - b.Z) end
VectorMT.__mul = function(a, b)
    if type(a) == "number" then return Vector3.new(a * b.X, a * b.Y, a * b.Z) end
    return Vector3.new(a.X * b, a.Y * b, a.Z * b)
end
VectorMT.__index = function(v, key)
    if key == "Magnitude" then return math.sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z) end
    if key == "Unit" then
        local m = math.sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z)
        if m == 0 then return Vector3.zero end
        return Vector3.new(v.X / m, v.Y / m, v.Z / m)
    end
    if key == "Dot" then
        return function(a, b) return a.X * b.X + a.Y * b.Y + a.Z * b.Z end
    end
    return rawget(v, key)
end
Vector3 = {
    new = function(x, y, z) return setmetatable({ X = x, Y = y, Z = z }, VectorMT) end,
}
Vector3.zero = Vector3.new(0, 0, 0)
Vector3.yAxis = Vector3.new(0, 1, 0)

typeof = function(value)
    local meta = type(value) == "table" and getmetatable(value)
    if meta and meta.__type == "Vector3" then return "Vector3" end
    return type(value)
end

local function compileFunction(source, name, environment)
    local chunk, err = loadstring(source .. "\nreturn " .. name)
    assert(chunk, err)
    setfenv(chunk, setmetatable(environment, { __index = _G }))
    return chunk()
end

local function test(name, fn)
    local ok, err = pcall(fn)
    if ok then print("[PASS] " .. name)
    else print("[FAIL] " .. name .. ": " .. tostring(err)); error(name .. " failed") end
end

local envBase = {
    IS_Flat = function(v) return Vector3.new(v.X, 0, v.Z) end,
    IS_Finite = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
    typeof = typeof,
}

test("kick packet direction extraction accepts flat Vector3 and table direction", function()
    local direction = compileFunction(DIRECTION_SOURCE, "IS_KickDirectionArg", envBase)
    local flat = direction(Vector3.new(3, 0, 4))
    assert(flat and math.abs(flat.Magnitude - 1) < 0.001,
        "flat Vector3 direction was not normalized")
    local tableDirection = direction({ Direction = Vector3.new(-4, 0, 3) })
    assert(tableDirection and tableDirection.X < 0 and tableDirection.Z > 0,
        "table packet direction was not preserved")
end)

test("kick packet kind extraction recognizes only known shot categories", function()
    local kind = compileFunction(KIND_SOURCE, "IS_KickKindArg", {})
    assert(kind("Shot") == "Shot", "Shot kind was not recognized")
    assert(kind({ Kind = "Volley" }) == "Volley", "Volley kind was not recognized")
    assert(kind("Unknown") == nil, "unknown kick category was accepted")
    assert(kind("Pass") == "Pass", "Pass kind was not recognized")
    assert(kind("Pass", "Shot") == "Shot", "Shot label was not prioritized over Pass")
end)

test("kick packet power stays in 0-1 and rejects invalid values", function()
    local power = compileFunction(POWER_SOURCE, "IS_KickPowerArg", envBase)
    assert(power({ ChargeFraction = 0.65 }) == 0.65,
        "charge fraction was not preserved")
    assert(power({ ShotPower = 1.5 }) == nil,
        "out-of-range shot power was accepted")
    assert(power(0.25) == 0.25,
        "normalized numeric power was not preserved")
end)

test("kick record preserves packet direction, kind, and power", function()
    local recordEnv = table.clone(envBase)
    recordEnv.IS_KickDirectionArg = compileFunction(DIRECTION_SOURCE, "IS_KickDirectionArg", envBase)
    recordEnv.IS_KickKindArg = compileFunction(KIND_SOURCE, "IS_KickKindArg", {})
    recordEnv.IS_KickPowerArg = compileFunction(POWER_SOURCE, "IS_KickPowerArg", envBase)
    local record = compileFunction(RECORD_SOURCE, "IS_RecordKickPacket", recordEnv)
    local result = record({ direction = Vector3.new(1, 0, 0) },
        { Direction = Vector3.new(0, 0, -1), Kind = "Shot", ShotPower = 0.8 })
    assert(result.direction.Z < 0 and result.kind == "Shot" and result.power == 0.8,
        "kick record did not merge packet metadata")
end)

test("flick flip timing uses game charge constants", function()
    local env = {
        IS_Tune = { FlickSnapFraction = 0.60, FlickFlipLead = 0.04 },
        IS_Finite = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
        IS_M = { KickCore = { Constants = {
            MinimumChargeSeconds = 0.20,
            MaximumChargeSeconds = 1.00,
            AimLockSeconds = 0.15,
            FullChargeGraceSeconds = 0.10,
        } } },
        math = math,
    }
    local timing = compileFunction(FLICK_TIMING_SOURCE, "IS_FlickFlipTiming", env)
    local flipAt, progress = timing()
    assert(flipAt and progress and flipAt > 0.20 and flipAt < 1.0,
        "flip timing did not derive a valid charge window")
    assert(math.abs(progress - flipAt / 0.90) < 0.001,
        "flip progress did not use fullAt calculation")
end)

test("kick threat rejects stale, distant, and invalid ball-contact states", function()
    local env = {
        IS_M = {
            KickCore = {},
            Renderer = { GetPosition = function() return Vector3.new(30, 2, 30) end },
        },
        IS_Kicks = setmetatable({}, { __mode = "k" }),
        IS_Tune = {
            KickRecordLife = 1.4,
            KickRange = 24,
            KickAim = 0.45,
            KickFlight = 0.40,
        },
        IS_Flat = function(v) return Vector3.new(v.X, 0, v.Z) end,
        IS_Finite = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
        Vector3 = Vector3,
        typeof = typeof,
    }
    local character = {}
    env.IS_Kicks[character] = { seen = 100, releasedAt = 100, direction = Vector3.new(0, 0, -1) }
    env.pcall = pcall
    local threat = compileFunction(KICK_THREAT_SOURCE, "IS_KickThreat", env)
    local hrp = { Position = Vector3.new(0, 2, 0) }
    local root = setmetatable({ Position = Vector3.new(2, 2, 2), Parent = {}, CFrame = { LookVector = Vector3.new(0, 0, -1) } }, {})
    root.CFrame.LookVector = Vector3.new(0, 0, -1)
    local entry = { character = character, root = root }
    local result = threat(hrp, entry, 100)
    assert(result == nil, "kick threat accepted a ball outside valid contact range")
end)

test("kick threat accepts release with packet direction and expires flight", function()
    local env = {
        IS_M = {
            KickCore = {},
            Renderer = { GetPosition = function() return Vector3.new(1, 2, 1) end },
        },
        IS_Kicks = setmetatable({}, { __mode = "k" }),
        IS_Tune = {
            KickRecordLife = 1.4,
            KickRange = 24,
            KickAim = 0.45,
            KickFlight = 0.40,
        },
        IS_Flat = function(v) return Vector3.new(v.X, 0, v.Z) end,
        IS_Finite = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
    }
    local character = {}
    env.IS_Kicks[character] = { seen = 100, releasedAt = 100, direction = Vector3.new(0, 0, -1) }
    local threat = compileFunction(KICK_THREAT_SOURCE, "IS_KickThreat", env)
    local hrp = { Position = Vector3.new(0, 2, 0) }
    local root = { Parent = {}, Position = Vector3.new(0, 2, 2), CFrame = { LookVector = Vector3.new(0, 0, -1) } }
    local result = threat(hrp, { character = character, root = root }, 100.2)
    assert(result and result.kind == "KICK",
        "valid released kick was not detected")
    assert(not threat(hrp, { character = character, root = root }, 100.5),
        "release threat remained beyond KickFlight")
end)

print("Deterministic shot/kick suite passed")
"""

for token, source in sources.items():
    test_script = test_script.replace(token, "[==[\n" + source + "\n]==]")

with tempfile.TemporaryDirectory(prefix="illegal-soccer-shot-kick-") as temp_dir:
    test_file = Path(temp_dir) / "test_shot_kick.luau"
    test_file.write_text(test_script)
    subprocess.run(["luau", str(test_file)], check=True, cwd=ROOT)
