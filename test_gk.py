import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / "scripts" / "illegal.lua").read_text()


def extract_function(name, next_name):
    start = SOURCE.index(f"local function {name}(")
    end = SOURCE.index(f"\nlocal function {next_name}(", start)
    return SOURCE[start:end]


def lua_literal(value):
    return "[==[\n" + value + "\n]==]"


tick_source = lua_literal(extract_function("GKTick", "GKSetEnabled"))
jump_source = lua_literal(extract_function("GKRequestJump", "GKUpdateJump"))
dive_source = lua_literal(extract_function("GKRequestDive", "GKEmergencyDive"))
blocked_source = lua_literal(extract_function("GKBlocked", "GKContext"))
validate_source = lua_literal(extract_function("GKValidateModules", "GKLoad"))

test_script = r"""
local function compileFunction(source, name, environment)
    local chunk, err = loadstring(source .. "\nreturn " .. name)
    assert(chunk, err)
    setfenv(chunk, setmetatable(environment, { __index = _G }))
    return chunk()
end

local function makeTickEnvironment(options)
    options = options or {}
    local now = options.now or 0.1
    local char = options.character or {}
    local root = { Parent = true }
    local humanoid = { Health = 100 }
    local context = {}
    local state = {
        snapshotCalls = 0,
        positionCalls = 0,
        stopCalls = 0,
        releaseCalls = 0,
    }
    local gks = {
        nextActionAt = 0,
        nextPlanAt = 0,
        nextJumpAt = 0,
        controller = nil,
        jump = nil,
        queueEstimate = 0.05,
        moveOwned = options.moveOwned,
        moveChar = options.moveOwned and char or nil,
        manualUntil = 0,
        manualMoveUntil = 0,
        wasKeeper = false,
        pending = options.pending,
        rushScan = 0,
        rushSeen = 0,
        ballSignature = "1:nil",
        lastPosFrame = options.lastPosFrame,
        allowPositioning = true,
        character = options.activeCharacter,
    }
    local env = {
        GK = { Enabled = true, Loaded = true },
        GKCfg = {
            dtClamp = 0.1,
            defaultDt = 1 / 60,
            manualActionGrace = 0.30,
            manualGrace = 0.18,
            manualFirst = options.manualFirst == true,
            stateGapGrace = 0.40,
            stateGapRetry = 0.04,
            idleRetry = 0.1,
        },
        GKS = gks,
        GKM = {
            Match = { IsGoalkeeperCharacter = function() return true end },
            Renderer = {
                GetOwnedUserId = function() return nil end,
                GetMatchBallId = function() return 1 end,
            },
        },
        IS_LocalPlayer = { Character = char, UserId = 1 },
        IS_Humanoid = function() return humanoid end,
        IS_Root = function() return root end,
        GKNum = function(value)
            return type(value) == "number" and value == value and math.abs(value) < math.huge
        end,
        GKReleaseAll = function()
            state.releaseCalls += 1
            gks.character = nil
            gks.moveOwned = nil
            gks.moveChar = nil
            gks.controller = nil
            gks.jump = nil
        end,
        GKUpdateJump = function() end,
        GKBlocked = function() return options.blocked end,
        GKStopMove = function()
            state.stopCalls += 1
            gks.moveOwned = nil
            gks.moveChar = nil
        end,
        GKReleaseJump = function()
            state.jumpReleaseCalls = (state.jumpReleaseCalls or 0) + 1
            gks.jump = nil
        end,
        GKInputActive = function() return options.input == true end,
        GKContext = function() return context end,
        GKTryRush = function() return false end,
        GKSnapshot = function()
            state.snapshotCalls += 1
            return nil
        end,
        GKPosition = function(frame)
            state.positionCalls += 1
            gks.lastPosFrame = frame
        end,
        GKUnstick = function() end,
        os = { clock = function() return now end },
    }
    state.setNow = function(value) now = value end
    state.gks = gks
    state.character = char
    state.root = root
    return env, state
end

local function test(name, fn)
    local ok, err = pcall(fn)
    if ok then
        print("[PASS] " .. name)
    else
        print("[FAIL] " .. name .. ": " .. tostring(err))
        error(name .. " failed")
    end
end

test("manual movement prevents new shot planning", function()
    local env, state = makeTickEnvironment({ manualFirst = true, input = true })
    local tick = compileFunction(TICK_SOURCE, "GKTick", env)
    tick(1 / 60)
    assert(state.snapshotCalls == 0, "shot snapshot was read while manual input was active")
    assert(state.positionCalls == 0, "script positioning ran during manual input")
    assert(state.stopCalls > 0, "script movement was not released")
    assert(state.gks.manualMoveUntil > 0.1, "manual grace was not extended")
end)

test("blocked movement releases the owned command", function()
    local env, state = makeTickEnvironment({
        blocked = "MOVEMENT LOCK",
        moveOwned = { Magnitude = 1 },
    })
    local tick = compileFunction(TICK_SOURCE, "GKTick", env)
    tick(1 / 60)
    assert(state.stopCalls > 0, "blocked state left script movement active")
    assert(state.snapshotCalls == 0, "planner ran while blocked")
end)

test("gap-hold grace expires from the original snapshot", function()
    local oldFrame = {
        root = { Parent = true },
        context = {},
        readClock = 0,
        eta = 0.5,
        goalPosition = {},
    }
    local env, state = makeTickEnvironment({ lastPosFrame = oldFrame })
    oldFrame.root = state.root
    local tick = compileFunction(TICK_SOURCE, "GKTick", env)
    for _, now in ipairs({ 0.1, 0.25, 0.41 }) do
        state.setNow(now)
        state.gks.nextPlanAt = 0
        tick(1 / 60)
    end
    assert(state.positionCalls == 2, "stale frame was renewed instead of expiring")
    assert(state.gks.lastFrame == nil, "expired frame remained eligible for planning")
end)

test("character replacement releases prior keeper state", function()
    local oldCharacter = {}
    local newCharacter = {}
    local env, state = makeTickEnvironment({
        character = newCharacter,
        activeCharacter = oldCharacter,
    })
    state.gks.nextPlanAt = 100
    local tick = compileFunction(TICK_SOURCE, "GKTick", env)
    tick(1 / 60)
    assert(state.releaseCalls == 1, "old character state was not released")
    assert(state.gks.character == newCharacter, "new character was not recorded")
end)

test("pending action expires without an authoritative response", function()
    local env, state = makeTickEnvironment({
        now = 1,
        pending = { id = 4, ballId = 1, expiresAt = 0.5 },
    })
    local tick = compileFunction(TICK_SOURCE, "GKTick", env)
    tick(1 / 60)
    assert(state.gks.pending == nil, "expired pending action remained active")
end)

test("jump request requires a fresh snapshot", function()
    local jumpCalls = 0
    local now = 1
    local character = {}
    local root = { Position = { Y = 0 } }
    local gks = { jump = nil, nextJumpAt = 0, moveOwned = nil, queueEstimate = 0.05 }
    local env = {
        IS_LocalPlayer = { Character = character },
        GKCfg = { highJumps = true, jumpDive = true, jumpCooldown = 0.65 },
        GKS = gks,
        GKM = { Movement = {
            Jump = function() jumpCalls += 1; return true end,
            ReleaseJump = function() end,
        } },
        GKNum = function(value) return type(value) == "number" end,
        GKIsAbnormallyAirborne = function() return false end,
        GKBlocked = function() return nil end,
        GKInputActive = function() return false end,
        GKSnapshot = function() return nil end,
        GKStopMove = function() end,
        os = { clock = function() return now end },
    }
    local requestJump = compileFunction(JUMP_SOURCE, "GKRequestJump", env)
    local requested = requestJump({
        character = character,
        root = root,
        sourceTrajectory = {},
        landed = true,
        jumpSpeed = 10,
    }, { kind = "JUMP" })
    assert(requested == false, "jump was accepted without a fresh snapshot")
    assert(jumpCalls == 0, "movement jump API was called with stale data")
end)

test("jump request yields to manual movement", function()
    local jumpCalls = 0
    local inputActive = false
    local now = 1
    local character = {}
    local gks = { jump = nil, nextJumpAt = 0, moveOwned = nil, queueEstimate = 0.05 }
    local env = {
        GKCfg = { highJumps = true, jumpDive = true, jumpCooldown = 0.65, manualFirst = true, manualGrace = 0.18 },
        GKS = gks,
        IS_LocalPlayer = { Character = character },
        GKM = { Movement = {
            Jump = function() jumpCalls += 1; return true end,
            ReleaseJump = function() end,
        } },
        GKNum = function(value) return type(value) == "number" end,
        GKIsAbnormallyAirborne = function() return false end,
        GKBlocked = function() return nil end,
        GKInputActive = function() return inputActive end,
        GKSnapshot = function() inputActive = true; return {} end,
        GKStopMove = function() end,
        os = { clock = function() return now end },
    }
    local requestJump = compileFunction(JUMP_SOURCE, "GKRequestJump", env)
    local requested = requestJump({
        character = character,
        root = { Position = { Y = 0 } },
        landed = true,
        jumpSpeed = 10,
    }, { kind = "JUMP" })
    assert(requested == false, "jump ignored manual input during snapshot validation")
    assert(jumpCalls == 0, "movement jump API was called during manual input")
end)

test("dive request yields to manual movement", function()
    local env = {
        GKCfg = { manualFirst = true, manualGrace = 0.18 },
        GKS = {},
        GKInputActive = function() return true end,
        os = { clock = function() return 1 end },
        GKStopMove = function() end,
    }
    local requestDive = compileFunction(DIVE_SOURCE, "GKRequestDive", env)
    local requested = requestDive({}, { kind = "DIVE", delay = 0 }, false)
    assert(requested == false, "dive request ignored manual input")
end)

test("failed safety API check blocks Auto GK", function()
    local environment = {
        GKM = { Controllers = {
            IsSuspended = function() error("mock API failure") end,
        } },
    }
    local blocked = compileFunction(BLOCKED_SOURCE, "GKBlocked", environment)
    assert(blocked({}, {}) == "SUSPENSION CHECK FAILED", "safety API failure was treated as clear")
end)

test("module validator reports an invalid export table", function()
    local environment = {
        GKM = {},
        GKModulePaths = { Dive = "Modules.Actions.GoalkeeperDive" },
        GKRequiredFunctions = { Dive = { "Run" } },
    }
    local validate = compileFunction(VALIDATE_SOURCE, "GKValidateModules", environment)
    local valid, reason = validate()
    assert(not valid, "invalid module table passed validation")
    assert(string.find(reason, "Invalid module table", 1, true), "validation omitted the module failure")
end)

test("module validator accepts zero dive distance and tolerates optional negative timing", function()
    local baseDiveConstants = {
        Distance = 0,
        InitialVerticalVelocity = 0,
        GravityStudsPerSecondSquared = 0,
        HitboxCurveSeconds = 0.55,
        MaximumSaveHeight = 0,
        RepeatDelaySeconds = 0,
        DurationSeconds = 0.6,
    }
    local function environment(constants)
        return {
            GKM = {
                Ragdoll = { IsLocallyRagdolled = function() return false end },
                Dive = { Constants = constants },
                Physics = { BallRadius = 0.4 },
                Prediction = { Constants = { GoalCrossingMaximumPredictionSeconds = 2.5 } },
                Contacts = { Constants = { ContactPadding = 1.25 } },
                Hitboxes = {
                    AirReceive = { Size = { X = 4, Y = 4, Z = 4 }, CFrameOffset = { _CFrame = true } },
                    Receive = { Size = { X = 4, Y = 4, Z = 4 }, CFrameOffset = { _CFrame = true } },
                },
            },
            GKModulePaths = { Dive = "Modules.Actions.GoalkeeperDive" },
            GKRequiredFunctions = {},
            GKNum = function(value) return type(value) == "number" and value == value and math.abs(value) < math.huge end,
            GKVec = function(value) return type(value) == "table" end,
            typeof = function(value)
                if type(value) == "table" and value._CFrame then return "CFrame" end
                if type(value) == "table" and value.X and value.Y and value.Z then return "Vector3" end
                return typeof(value)
            end,
        }
    end
    local validate = compileFunction(VALIDATE_SOURCE, "GKValidateModules", environment(baseDiveConstants))
    local valid, reason = validate()
    assert(valid and reason == nil, "zero dive distance was rejected: " .. tostring(reason))

    local badConstants = table.clone(baseDiveConstants)
    badConstants.RepeatDelaySeconds = -0.1
    local invalidValidate = compileFunction(VALIDATE_SOURCE, "GKValidateModules", environment(badConstants))
    local invalid, invalidReason = invalidValidate()
    assert(invalid and invalidReason == nil,
        "optional repeat delay field blocked module load despite runtime fallback")
end)

test("module validator tolerates missing dive constants", function()
    local environment = {
        GKM = {
            Ragdoll = { IsLocallyRagdolled = function() return false end },
            Dive = {},
            Physics = { BallRadius = 0.4 },
            Prediction = { Constants = { GoalCrossingMaximumPredictionSeconds = 2.5 } },
            Contacts = { Constants = { ContactPadding = 1.25 } },
            Hitboxes = {
                AirReceive = { Size = { X = 4, Y = 4, Z = 4 }, CFrameOffset = { _CFrame = true } },
                Receive = { Size = { X = 4, Y = 4, Z = 4 }, CFrameOffset = { _CFrame = true } },
            },
        },
        GKModulePaths = { Dive = "Modules.Actions.GoalkeeperDive" },
        GKRequiredFunctions = {},
        GKNum = function(value) return type(value) == "number" and value == value and math.abs(value) < math.huge end,
        typeof = function(value)
            if type(value) == "table" and value._CFrame then return "CFrame" end
            if type(value) == "table" and value.X and value.Y and value.Z then return "Vector3" end
            return typeof(value)
        end,
    }
    local validate = compileFunction(VALIDATE_SOURCE, "GKValidateModules", environment)
    local valid, reason = validate()
    assert(valid and reason == nil, "missing optional dive constants blocked Auto GK: " .. tostring(reason))
end)

print("GK mock regressions passed")
"""

test_script = test_script.replace("TICK_SOURCE", tick_source)
test_script = test_script.replace("JUMP_SOURCE", jump_source)
test_script = test_script.replace("DIVE_SOURCE", dive_source)
test_script = test_script.replace("BLOCKED_SOURCE", blocked_source)
test_script = test_script.replace("VALIDATE_SOURCE", validate_source)

planner_source = extract_function("GKPlan", "GKConfirmHold")
rush_source = extract_function("GKRushPlan", "GKTryRush")
assert "GKSampleFlight(f, horizon, began, budget)" in planner_source
assert "if spent() > budget then break end" in planner_source
assert "fallback" not in rush_source
assert "if contact then" in rush_source

with tempfile.TemporaryDirectory(prefix="illegal-soccer-gk-test-") as temp_dir:
    test_file = Path(temp_dir) / "test_gk.luau"
    test_file.write_text(test_script)
    subprocess.run(["luau", str(test_file)], check=True, cwd=ROOT)
