import subprocess
import tempfile
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SOURCE = (ROOT / "scripts" / "illegal.lua").read_text()


def extract_function(name, next_name):
    start = SOURCE.index(f"local function {name}(")
    end = SOURCE.index(f"\nlocal function {next_name}(", start)
    return SOURCE[start:end]


def extract_gk_shared(property_name, next_property):
    marker = f"GK.{property_name} = function"
    start = SOURCE.index(marker)
    if next_property.startswith("GK."):
        end = SOURCE.index("\n" + next_property, start)
    elif next_property.startswith("local function"):
        end = SOURCE.index("\n" + next_property, start)
    else:
        end = SOURCE.index(f"\nlocal function {next_property}", start)
    segment = SOURCE[start:end]
    return segment.replace(marker, f"local function GK{property_name}", 1)


def extract_gk_choose():
    start = SOURCE.index("local function GKChoose(")
    end = SOURCE.index("\nGK.ActionName = function", start)
    return SOURCE[start:end]


def extract_config():
    start = SOURCE.index("local GKCfg = {")
    opening = SOURCE.index("{", start)
    depth = 0
    for index in range(opening, len(SOURCE)):
        if SOURCE[index] == "{":
            depth += 1
        elif SOURCE[index] == "}":
            depth -= 1
            if depth == 0:
                return SOURCE[start : index + 1]
    raise AssertionError("GKCfg table has no closing brace")


def lua_literal(value):
    return "[==[\n" + value + "\n]==]"


sources = {
    "TRAJECTORY_SOURCE": extract_function("GKTrajectory", "GKSameTrajectory"),
    "OWN_CROSSING_SOURCE": extract_function("GKOwnCrossing", "GKSnapshot"),
    "SNAPSHOT_SOURCE": extract_function("GKSnapshot", "GKPlannerDeadline"),
    "DEADLINE_SOURCE": extract_function("GKPlannerDeadline", "GKSampleFlight"),
    "SAMPLE_SOURCE": extract_function("GKSampleFlight", "GKLandingTime"),
    "COST_SOURCE": extract_function("GKCost", "GKEvaluateDive"),
    "EVALUATE_SOURCE": extract_function("GKEvaluateDive", "GKChoose"),
    "CHOOSE_SOURCE": extract_gk_choose(),
    "ACTION_SOURCE": extract_gk_shared("ActionName", "GK.Curvature"),
    "CURVATURE_SOURCE": extract_gk_shared("Curvature", "GK.KeeperAssessment"),
    "KEEPER_SOURCE": extract_gk_shared("KeeperAssessment", "GK.Assess"),
    "ASSESS_SOURCE": extract_gk_shared("Assess", "GK.StabilizePlan"),
    "STABILIZE_SOURCE": extract_gk_shared("StabilizePlan", "GK.DebugClear"),
    "PLACEMENT_SOURCE": extract_gk_shared("Placement", "local function GKBarricadeDepth"),
    "PLAN_SOURCE": extract_function("GKPlan", "GKConfirmHold"),
    "DIVE_REQUEST_SOURCE": extract_function("GKRequestDive", "GKEmergencyDive"),
    "JUMP_REQUEST_SOURCE": extract_function("GKRequestJump", "GKRequestJumpFollowup"),
    "JUMP_FOLLOWUP_SOURCE": extract_function("GKRequestJumpFollowup", "GKUpdateJump"),
    "POSITION_SOURCE": extract_function("GKPosition", "GKRushContact"),
    "OBSERVER_SOURCE": extract_function("GKConnectObservers", "GKReapplyMove"),
}
assert "if GKRequestJumpFollowup(f) then return end" in extract_function("GKTick", "GKSetEnabled")
GKCfgDeclaration = extract_config()

test_script = r"""
local VectorMT = {}
VectorMT.__type = "Vector3"
VectorMT.__index = function(v, key)
    if key == "Magnitude" then return math.sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z) end
    if key == "Unit" then
        local magnitude = math.sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z)
        if magnitude == 0 then return setmetatable({ X = 0, Y = 0, Z = 0 }, VectorMT) end
        return setmetatable({ X = v.X / magnitude, Y = v.Y / magnitude, Z = v.Z / magnitude }, VectorMT)
    end
    return rawget(v, key)
end
VectorMT.__add = function(a, b) return Vector3.new(a.X + b.X, a.Y + b.Y, a.Z + b.Z) end
VectorMT.__sub = function(a, b) return Vector3.new(a.X - b.X, a.Y - b.Y, a.Z - b.Z) end
VectorMT.__unm = function(a) return Vector3.new(-a.X, -a.Y, -a.Z) end
VectorMT.__mul = function(a, b)
    if type(a) == "number" then return Vector3.new(a * b.X, a * b.Y, a * b.Z) end
    return Vector3.new(a.X * b, a.Y * b, a.Z * b)
end
VectorMT.__div = function(a, b) return Vector3.new(a.X / b, a.Y / b, a.Z / b) end

Vector3 = {
    new = function(x, y, z) return setmetatable({ X = x, Y = y, Z = z }, VectorMT) end,
}
Vector3.zero = Vector3.new(0, 0, 0)
Vector3.yAxis = Vector3.new(0, 1, 0)
VectorMT.__index = function(v, key)
    if key == "Magnitude" then return math.sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z) end
    if key == "Unit" then
        local magnitude = math.sqrt(v.X * v.X + v.Y * v.Y + v.Z * v.Z)
        if magnitude == 0 then return Vector3.zero end
        return Vector3.new(v.X / magnitude, v.Y / magnitude, v.Z / magnitude)
    end
    if key == "Dot" then return function(a, b) return a.X * b.X + a.Y * b.Y + a.Z * b.Z end end
    if key == "Lerp" then
        return function(a, b, alpha) return a + (b - a) * alpha end
    end
    return rawget(v, key)
end

local nativeTypeof = typeof
typeof = function(value)
    local meta = type(value) == "table" and getmetatable(value)
    if meta and meta.__type then return meta.__type end
    return nativeTypeof(value)
end

local function compileFunction(source, name, environment)
    local chunk, err = loadstring(source .. "\nreturn " .. name)
    assert(chunk, err)
    setfenv(chunk, setmetatable(environment, { __index = _G }))
    return chunk()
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

local function makeFixture(options)
    local startTime = 100
    local function positionAt(t)
        return options.path(t)
    end
    local function velocityAt(t)
        local before = math.max(0, t - 0.0005)
        local after = t + 0.0005
        return (positionAt(after) - positionAt(before)) / (after - before)
    end
    local source = {
        Position = positionAt(0),
        Velocity = velocityAt(0),
        Radius = 0.4,
        MovementSequence = options.sequence or 1,
        ActionId = options.actionId or 1,
        StartedAt = startTime,
        UpdatedAt = startTime,
        BlockedGoalTeamName = options.blockedTeam,
        Fixture = options,
    }
    return {
        state = source,
        world = options,
        startTime = startTime,
        positionAt = positionAt,
        velocityAt = velocityAt,
        ballId = options.ballId or 9,
        owner = options.owner,
        ownGoalsEnabled = options.ownGoalsEnabled ~= false,
    }
end

local goal = {
    Position = Vector3.new(0, 2, 0),
    Size = Vector3.new(8, 6, 1),
    CFrame = { UpVector = Vector3.new(0, 1, 0) },
}
local context = {
    goal = goal,
    team = "Home",
    mode = "MATCH",
    forward = Vector3.new(0, 0, 1),
    right = Vector3.new(1, 0, 0),
}

local function makeSnapshot(fixture)
    local counts = { physics = 0, predictionSamples = 0 }
    local env = {
        GK = {},
        GKS = { ownerReadWarning = false, postDiveRoot = nil, postDiveUntil = 0 },
        GKCfg = {
            volleyAllowDepth = 24,
            stateFutureTolerance = 0.1,
            tiny = 0.0001,
            ownCrossingHorizon = 1.6,
            ownCrossingStep = 0.03,
            ownCrossingPreferDepth = 14,
            ownCrossingLead = 0.1,
            tinyTime = 0.000001,
            diveWindow = 1.1,
            half = 0.5,
            tiny = 0.0001,
            placementLeftThreshold = 1 / 3,
            placementTopThreshold = 1 / 3,
            placementDifficultyCorner = 45,
            placementDifficultyPost = 25,
            placementDifficultyCrossbar = 20,
            placementDifficultyGround = 15,
            approachMaxDepth = 18,
            approachSpeed = 2,
            antiFlyVelocityY = 12,
            antiFlyHeight = 6,
        },
        IS_LocalPlayer = { Character = {}, UserId = 1 },
        IS_Workspace = { Gravity = 196.2 },
        IS_Finite = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
        GKNum = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
        GKVec = function(v)
            return typeof(v) == "Vector3"
                and type(v.X) == "number" and type(v.Y) == "number" and type(v.Z) == "number"
        end,
        GKContext = function() return context end,
        GKIsAbnormallyAirborne = function() return false end,
        GKFlat = function(v) return Vector3.new(v.X, 0, v.Z) end,
        GKGoalHalfWidth = function() return 4 end,
        GKClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
        os = { clock = function() return 1 end },
        Enum = { HumanoidStateType = { Jumping = "Jumping", Freefall = "Freefall" } },
    }
    env.GK.IsGoalCrossing = function(ctx, position, radius)
        if not position then return false end
        local delta = position - ctx.goal.Position
        local margin = (radius or 0.4) + 0.75
        return math.abs(delta:Dot(ctx.right)) <= ctx.goal.Size.X * 0.5 + margin
            and math.abs(delta.Y) <= ctx.goal.Size.Y * 0.5 + margin
            and math.abs(delta:Dot(ctx.forward)) <= ctx.goal.Size.Z * 0.5 + margin
    end
    env.GK.GoalHalfHeight = function() return 3 end
    env.GK.ClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end
    env.GK.Placement = compileFunction(PLACEMENT_SOURCE, "GKPlacement", env)
    local function stateAt(timestamp)
        local t = timestamp - fixture.startTime
        counts.physics += 1
        return {
            Position = fixture.positionAt(t),
            Velocity = fixture.velocityAt(t),
            Radius = 0.4,
            Mode = "Free",
            Fixture = fixture.state.Fixture,
        }
    end
    env.GKM = {
        Renderer = {
            GetOwnedUserId = function() return fixture.owner end,
            GetAuthoritativeMovementState = function() return fixture.state, fixture.world end,
            GetMatchBallId = function() return fixture.ballId end,
        },
        Clock = { GetSmoothedServerTime = function() return fixture.startTime end },
        Physics = {
            BallRadius = 0.4,
            GetStateAtTime = function(_, timestamp) return stateAt(timestamp) end,
        },
        Prediction = {
            Constants = { GoalCrossingMaximumPredictionSeconds = 2.5 },
            GetGoalCrossing = function(state, _, _, timestamp, maximum)
                local previous = state.Position
                local previousDepth = (previous - goal.Position):Dot(context.forward)
                local elapsed = 0
                local step = 0.005
                while elapsed < maximum do
                    elapsed = math.min(maximum, elapsed + step)
                    counts.predictionSamples += 1
                    local current = stateAt(timestamp + elapsed)
                    local depth = (current.Position - goal.Position):Dot(context.forward)
                    if previousDepth > 0 and depth <= 0 then
                        local alpha = previousDepth / (previousDepth - depth)
                        return previous:Lerp(current.Position, alpha), timestamp + elapsed - step + step * alpha
                    end
                    if current.Mode == "Resting" then break end
                    previous, previousDepth = current.Position, depth
                end
                return nil, nil
            end,
        },
        Match = { AreOwnGoalsEnabled = function() return fixture.ownGoalsEnabled end },
        Grounding = { GetStandingY = function() return 0 end },
        Controllers = {
            GetHumanoidState = function() return "Running" end,
            IsLanded = function() return true end,
            GetLocomotionVelocity = function() return Vector3.zero end,
        },
    }
    env.GKTrajectory = compileFunction(TRAJECTORY_SOURCE, "GKTrajectory", env)
    env.GKOwnCrossing = compileFunction(OWN_CROSSING_SOURCE, "GKOwnCrossing", env)
    local snapshot = compileFunction(SNAPSHOT_SOURCE, "GKSnapshot", env)
    local root = {
        Position = Vector3.new(0, 2, 2),
        CFrame = { Position = Vector3.new(0, 2, 2) },
        AssemblyLinearVelocity = Vector3.zero,
    }
    local humanoid = {
        UseJumpPower = true,
        JumpPower = 15,
        JumpHeight = 7,
    }
    local result = snapshot(env.IS_LocalPlayer.Character, root, humanoid)
    return result, counts
end

local function straightShot(seconds, crossingX, crossingY, options)
    options = options or {}
    return makeFixture({
        owner = options.owner,
        blockedTeam = options.blockedTeam,
        ownGoalsEnabled = options.ownGoalsEnabled,
        sequence = options.sequence,
        ballId = options.ballId,
        path = function(t)
            local alpha = math.clamp(t / seconds, 0, 1)
            local z = 10 * (1 - t / seconds)
            return Vector3.new(crossingX * alpha, 2 + crossingY, z)
        end,
    })
end

local function fastRisingShot(seconds, crossingX, crossingHeight)
    return makeFixture({
        path = function(t)
            local alpha = math.clamp(t / seconds, 0, 1)
            local y = 2 + 0.3 + (crossingHeight - 0.3) * alpha
            return Vector3.new(crossingX * alpha, y, 10 * (1 - t / seconds))
        end,
    })
end

test("placement divides the actual goal into nine calibrated zones", function()
    local goal = {
        Position = Vector3.new(0, 2, 0),
        Size = Vector3.new(8, 6, 1),
        CFrame = { UpVector = Vector3.new(0, 1, 0) },
    }
    local context = {
        goal = goal,
        right = Vector3.new(1, 0, 0),
        forward = Vector3.new(0, 0, 1),
    }
    local env = {
        GKCfg = GKCfg,
        GKM = { Physics = { BallRadius = 0.4 } },
        GKNum = function(value) return type(value) == "number" and value == value end,
        GKVec = function(value)
            return typeof(value) == "Vector3"
        end,
        GKFlat = function(value) return Vector3.new(value.X, 0, value.Z) end,
        GK = {
            ClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
            Curvature = function() return 10 end,
            ActionName = function(plan) return plan and plan.kind or "NONE" end,
            KeeperAssessment = function()
                return {
                    Exists = true,
                    State = "STANDING",
                    MovementDirection = "STILL",
                    Position = Vector3.new(0, 2, 2),
                    DistanceFromBall = 10,
                }
            end,
        },
        GK = {
            ClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
            Curvature = function() return 10 end,
            ActionName = function(plan) return plan and plan.kind or "NONE" end,
            KeeperAssessment = function()
                return {
                    Exists = true,
                    State = "STANDING",
                    MovementDirection = "STILL",
                    Position = Vector3.new(0, 2, 2),
                    DistanceFromBall = 10,
                }
            end,
        },
        GKClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
        GKGoalHalfWidth = function() return 4 end,
        GK = { GoalHalfHeight = function() return 3 end },
        Vector3 = Vector3,
    }
    env.GK = {
        GoalHalfHeight = function() return 3 end,
        ClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
    }
    local placement = compileFunction(PLACEMENT_SOURCE, "GKPlacement", env)
    local targets = {
        { x = -3, y = 2, zone = "TOP_LEFT" },
        { x = 0, y = 2, zone = "TOP_CENTER" },
        { x = 3, y = 2, zone = "TOP_RIGHT" },
        { x = -3, y = 0, zone = "MIDDLE_LEFT" },
        { x = 0, y = 0, zone = "CENTER" },
        { x = 3, y = 0, zone = "MIDDLE_RIGHT" },
        { x = -3, y = -2, zone = "BOTTOM_LEFT" },
        { x = 0, y = -2, zone = "BOTTOM_CENTER" },
        { x = 3, y = -2, zone = "BOTTOM_RIGHT" },
    }
    for _, target in ipairs(targets) do
        local result = placement(context, Vector3.new(target.x, target.y + 2, 0), 0.4)
        assert(result and result.Zone == target.zone,
            "placement zone mismatch: expected " .. target.zone .. ", got " .. tostring(result and result.Zone))
        assert(result.HorizontalNormalized >= -1 and result.HorizontalNormalized <= 1,
            "horizontal placement was outside the normalized goal")
        assert(result.VerticalNormalized >= -1 and result.VerticalNormalized <= 1,
            "vertical placement was outside the normalized goal")
    end
end)

test("danger and feasibility metrics distinguish placement, urgency, and save feasibility", function()
    local env = {
        GKCfg = GKCfg,
        GKS = { controller = nil, jump = nil, postDiveRoot = nil },
        GKM = { Hitboxes = { AirReceive = { Size = Vector3.new(4, 4, 4) } } },
        GK = {
            ClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
            Curvature = function() return 10 end,
            ActionName = function(plan) return plan and plan.kind or "NONE" end,
            KeeperAssessment = function()
                return {
                    Exists = true,
                    State = "STANDING",
                    MovementDirection = "STILL",
                    Position = Vector3.new(0, 2, 2),
                    DistanceFromBall = 10,
                }
            end,
        },
        GKNum = function(value) return type(value) == "number" and value == value end,
        GKVec = function(value)
            return typeof(value) == "Vector3"
        end,
        GKFlat = function(value) return Vector3.new(value.X, 0, value.Z) end,
        GKClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
        GKCurvature = function() return 10 end,
        GKActionName = function(plan) return plan and plan.kind or "NONE" end,
        GKKeeperAssessment = function()
            return {
                Exists = true,
                State = "STANDING",
                MovementDirection = "STILL",
                Position = Vector3.new(0, 2, 2),
                DistanceFromBall = 10,
            }
        end,
    }
    local assess = compileFunction(ASSESS_SOURCE, "GKAssess", env)
    local center = {
        eta = 0.8,
        state = { Position = Vector3.new(0, 2, 0), Velocity = Vector3.new(0, 0, -30) },
        placement = { PlacementDifficulty = 20 },
        root = { Position = Vector3.new(0, 2, 2) },
        context = context,
    }
    local corner = table.clone(center)
    corner.eta = 0.18
    corner.placement = { PlacementDifficulty = 95 }
    corner.state = { Position = Vector3.new(3.5, 4.2, 0), Velocity = Vector3.new(0, 10, -100) }
    local plan = {
        kind = "DIVE",
        contact = { clearance = 0.8, miss = 0.2, time = 0.12 },
    }
    local centerScore = assess(center, plan, nil)
    local cornerScore = assess(corner, plan, nil)
    assert(centerScore.DangerScore >= 0 and centerScore.DangerScore <= 100,
        "danger score was outside 0-100")
    assert(cornerScore.ReactionUrgency > centerScore.ReactionUrgency,
        "fast near shot did not increase reaction urgency")
    assert(cornerScore.PlacementDifficulty > centerScore.PlacementDifficulty,
        "corner placement did not increase placement difficulty")
    assert(centerScore.SaveFeasibility > 0 and centerScore.SaveFeasibility <= 100,
        "save feasibility was not calibrated")
end)

test("keeper assessment tracks position, movement, diving, and recovery", function()
    local env = {
        GKS = { controller = nil, jump = nil, postDiveRoot = nil },
        GKCfg = GKCfg,
        Vector3 = Vector3,
        GKFlat = function(value) return Vector3.new(value.X, 0, value.Z) end,
        GKVec = function(value)
            return typeof(value) == "Vector3"
        end,
    }
    local keeper = compileFunction(KEEPER_SOURCE, "GKKeeperAssessment", env)
    local context = {
        right = Vector3.new(1, 0, 0),
        goal = { Position = Vector3.new(0, 2, 0) },
    }
    local leftFrame = {
        root = { Position = Vector3.new(-2, 2, 2) },
        rootCF = nil,
        movementVelocity = Vector3.new(-4, 0, 0),
        context = context,
        state = { Position = Vector3.new(-3, 2, 0) },
    }
    local rightFrame = table.clone(leftFrame)
    rightFrame.movementVelocity = Vector3.new(4, 0, 0)
    rightFrame.root = { Position = Vector3.new(2, 2, 2) }
    local left = keeper(leftFrame)
    local right = keeper(rightFrame)
    assert(left.Exists and left.MovementDirection == "LEFT",
        "keeper left movement was not detected")
    assert(right.Exists and right.MovementDirection == "RIGHT",
        "keeper right movement was not detected")

    env.GKS.controller = { marker = "diving" }
    local diving = keeper(leftFrame)
    assert(diving.State == "DIVING", "active dive state was not detected")
    env.GKS.controller = nil
    env.GKS.postDiveRoot = leftFrame.root
    local recovering = keeper(leftFrame)
    assert(recovering.State == "RECOVERING", "recovery state was not detected")
end)

test("planner stabilizes left/right dive switching within the grace period", function()
    local state = {
        lastPlan = {
            action = "DIVE_LEFT",
            zone = "MIDDLE_LEFT",
            flightKey = "ball:1",
            switchUntil = os.clock() + 1,
            plan = { kind = "DIVE", name = "left", contact = { time = 0.2, miss = 0.2 } },
        },
    }
    local env = {
        GKS = state,
        GKCfg = GKCfg,
        GK = {
            ActionName = function(plan)
                if plan and plan.kind == "DIVE" then
                    if plan.name == "left" then return "DIVE_LEFT" end
                    if plan.name == "right" then return "DIVE_RIGHT" end
                end
                return plan and plan.kind or "NONE"
            end,
            Assess = function() return { DangerScore = 50 } end,
        },
        GKActionName = function(plan)
            if plan and plan.kind == "DIVE" then
                if plan.name == "left" then return "DIVE_LEFT" end
                if plan.name == "right" then return "DIVE_RIGHT" end
            end
            return plan and plan.kind or "NONE"
        end,
        GKAssess = function() return { DangerScore = 50 } end,
        os = os,
    }
    env.GKNum = function(value) return type(value) == "number" and value == value end
    local stabilize = compileFunction(STABILIZE_SOURCE, "GKStabilizePlan", env)
    local frame = {
        eta = 0.8,
        flightKey = "ball:1",
        placement = { Zone = "MIDDLE_LEFT" },
    }
    local right = { kind = "DIVE", name = "right", contact = { time = 0.2, miss = 0.2 } }
    local selected = stabilize(frame, right, nil)
    assert(selected.name == "left",
        "planner switched from left to right inside the stabilization grace")
end)

test("snapshot predicts fast and slow direct shots", function()
    for _, seconds in ipairs({ 0.22, 0.9 }) do
        local frame = makeSnapshot(straightShot(seconds, 0, 0))
        assert(frame and frame.eta and math.abs(frame.eta - seconds) < 0.02,
            "crossing ETA did not match deterministic trajectory")
    end
end)

test("snapshot accepts high, low, and both corner trajectories", function()
    for _, target in ipairs({
        { x = 0, y = 2.4 },
        { x = 0, y = -1.6 },
        { x = -3.5, y = 0 },
        { x = 3.5, y = 0 },
    }) do
        local frame = makeSnapshot(straightShot(0.65, target.x, target.y))
        assert(frame and frame.goalPosition, "valid goal trajectory was rejected")
    end
end)

test("snapshot predicts a curved trajectory", function()
    local fixture = makeFixture({
        path = function(t)
            local x = -3 + 6 * math.clamp(t / 0.8, 0, 1)
            return Vector3.new(x, 2, 10 * (1 - t / 0.8))
        end,
    })
    local frame = makeSnapshot(fixture)
    assert(frame and frame.goalPosition and frame.goalPosition.X > 2.8,
        "curved endpoint was not reflected in the crossing")
end)

test("snapshot ignores a rebound away from the goal", function()
    local fixture = makeFixture({
        path = function(t)
            local z = t < 0.35 and 10 - 20 * t or 3 + 10 * (t - 0.35)
            return Vector3.new(0, 2, z)
        end,
    })
    local frame = makeSnapshot(fixture)
    assert(frame and not frame.goalPosition, "rebounding ball was classified as a shot")
end)

test("snapshot reflects a late deflection", function()
    local fixture = makeFixture({
        path = function(t)
            local x = t < 0.5 and 0 or 10 * (t - 0.5)
            return Vector3.new(x, 2, 10 * (1 - t / 0.8))
        end,
    })
    local frame = makeSnapshot(fixture)
    assert(frame and frame.goalPosition and math.abs(frame.goalPosition.X - 3) < 0.1,
        "late trajectory change was not predicted")
end)

test("snapshot handles own goals, disabled own goals, and teammate backpasses", function()
    local ownGoal = straightShot(0.7, 0, 0, { blockedTeam = "Home", ownGoalsEnabled = true })
    local ownFrame = makeSnapshot(ownGoal)
    assert(ownFrame and ownFrame.goalPosition, "enabled own-goal crossing was missed")

    local disabled = straightShot(0.7, 0, 0, { blockedTeam = "Home", ownGoalsEnabled = false })
    local disabledFrame = makeSnapshot(disabled)
    assert(disabledFrame and not disabledFrame.goalPosition,
        "own-goal fallback ignored the disabled-own-goal state")

    local backpass = straightShot(0.7, 0, 0, { owner = 2 })
    local backpassFrame = makeSnapshot(backpass)
    assert(not backpassFrame, "owned teammate backpass was treated as an unowned shot")
end)

test("snapshot processes consecutive shots without reusing trajectory state", function()
    local first = makeSnapshot(straightShot(0.5, -2, 0, { sequence = 1, ballId = 7 }))
    local second = makeSnapshot(straightShot(0.8, 2, 0, { sequence = 2, ballId = 8 }))
    assert(first and second and first.flightKey ~= second.flightKey,
        "consecutive shots reused a trajectory identity")
end)

test("snapshot profiles mock prediction work", function()
    local fixture = straightShot(1.5, 1, 0)
    local began = os.clock()
    local frame, counts = makeSnapshot(fixture)
    local elapsed = os.clock() - began
    assert(frame and frame.goalPosition, "profile fixture did not cross the goal")
    print(string.format(
        "[PROFILE] mock GKSnapshot elapsed=%.6f s physicsStateCalls=%d crossingSamples=%d",
        elapsed, counts.physics, counts.predictionSamples
    ))
end)

local function plannerEnvironment(fixture, counters)
    local env
    env = {
        GKS = { queueEstimate = 0.05, nextJumpAt = 0 },
        GK = {
            StabilizePlan = function(_, plan) return plan end,
            Assess = function() return { DangerScore = 50 } end,
        },
        GKM = {
            Dive = { Constants = {
                Distance = 8,
                InitialVerticalVelocity = 0,
                GravityStudsPerSecondSquared = -10,
                HitboxCurveSeconds = 0.55,
            } },
            Physics = {
                GetStateAtTime = function(_, timestamp)
                    counters.physics += 1
                    local t = timestamp - fixture.startTime
                    return {
                        Position = fixture.positionAt(t),
                        Velocity = fixture.velocityAt(t),
                    }
                end,
            },
        },
        GKNum = function(v) return type(v) == "number" and v == v and math.abs(v) < math.huge end,
        GKVec = function(v)
            return typeof(v) == "Vector3"
                and type(v.X) == "number" and type(v.Y) == "number" and type(v.Z) == "number"
        end,
        GKFlat = function(v) return Vector3.new(v.X, 0, v.Z) end,
        GKPrepareAssist = function() return nil end,
        GKStabilizePlan = function(_, plan) return plan end,
        GKAssess = function() return { DangerScore = 50 } end,
        GKActionName = function(plan) return plan and plan.kind or "NONE" end,
        GKCurvature = function() return 0 end,
        GKClampScore = function(value) return math.floor(math.clamp(value, 0, 100) + 0.5) end,
        GKKeeperAssessment = function() return { Exists = true, State = "STANDING" } end,
        GKDirections = function() return { "forward", "left", "right" } end,
        GKMakeDive = function(f, kind, delay, name)
            counters.candidates = (counters.candidates or 0) + 1
            local x = name == "left" and -1 or (name == "right" and 1 or 0)
            return {
                kind = kind,
                name = name,
                delay = delay,
                direction = Vector3.new(x, 0, 0),
                origin = f.rootCF,
                queueDelay = env.GKS.queueEstimate,
            }
        end,
        GKInspect = function(f, plan, points, requireContact)
            counters.inspections += 1
            local hitTime, minimumMiss, clearance = nil, math.huge, 0
            local root = f.rootCF.Position
            local halfX, halfY, halfZ = 1.2, 1.4, 1.0
            for _, point in ipairs(points) do
                local t = point.t
                local elapsed = math.max(0, t - (plan.delay or 0))
                local keeperX = root.X + (plan.direction and plan.direction.X or 0) * math.min(8, elapsed * 4.4)
                local keeperY = root.Y
                if plan.kind == "JUMP" or plan.kind == "JUMP_DIVE" then
                    local jumpTime = math.max(0, t - (plan.queueDelay or 0))
                    keeperY += math.max(0, f.jumpSpeed * jumpTime - 0.5 * f.gravity * jumpTime * jumpTime)
                end
                local dx = math.max(math.abs(point.p.X - keeperX) - halfX - f.radius, 0)
                local dy = math.max(math.abs(point.p.Y - keeperY) - halfY - f.radius, 0)
                local dz = math.max(math.abs(point.p.Z - root.Z) - halfZ - f.radius, 0)
                local miss = math.sqrt(dx * dx + dy * dy + dz * dz)
                minimumMiss = math.min(minimumMiss, miss)
                local insideX = math.abs(point.p.X - keeperX) <= halfX + f.radius
                local insideY = math.abs(point.p.Y - keeperY) <= halfY + f.radius
                local insideZ = math.abs(point.p.Z - root.Z) <= halfZ + f.radius
                if insideX and insideY and insideZ and not hitTime then
                    hitTime = t
                end
                if insideX and insideY and insideZ then
                    clearance = math.max(clearance, math.min(
                        (halfX + f.radius - math.abs(point.p.X - keeperX)) / (halfX + f.radius),
                        (halfY + f.radius - math.abs(point.p.Y - keeperY)) / (halfY + f.radius),
                        (halfZ + f.radius - math.abs(point.p.Z - root.Z)) / (halfZ + f.radius)
                    ))
                end
            end
            if minimumMiss == math.huge then minimumMiss = 100 end
            if requireContact and not hitTime then return nil end
            return { time = hitTime, miss = minimumMiss, clearance = math.max(0, clearance) }
        end,
        os = os,
        Vector3 = Vector3,
        GKCfg = GKCfg,
    }
    setmetatable(env, { __index = _G })
    env.GKCost = compileFunction(COST_SOURCE, "GKCost", env)
    env.GKEvaluateDive = compileFunction(EVALUATE_SOURCE, "GKEvaluateDive", env)
    env.GKChoose = compileFunction(CHOOSE_SOURCE, "GKChoose", env)
    env.GKSampleFlight = compileFunction(SAMPLE_SOURCE, "GKSampleFlight", env)
    return env
end

local function planShot(fixture)
    local counters = { physics = 0, inspections = 0, candidates = 0 }
    local frame = makeSnapshot(fixture)
    assert(frame and frame.eta, "fixture did not produce an authoritative crossing")
    frame.gravity = 25
    frame.jumpSpeed = 15
    local env = plannerEnvironment(fixture, counters)
    local plan = compileFunction(PLAN_SOURCE, "GKPlan", env)(frame)
    return plan, frame, counters
end

local function positioningEnvironment(blocked)
    local counts = { pathChecks = 0, detours = 0, moves = 0 }
    local state = {
        moveOwned = nil,
        allowPositioning = true,
        manualMoveUntil = 0,
        posKey = nil,
        posTarget = nil,
        posActive = false,
        detourSide = nil,
        detourUntil = 0,
    }
    local env
    env = {
        GKCfg = GKCfg,
        GKS = state,
        GKM = { Controllers = { IsLanded = function() return true end } },
        GKNum = function(value) return type(value) == "number" and value == value end,
        GKFlat = function(v) return Vector3.new(v.X, 0, v.Z) end,
        GKUnit = function(v) return Vector3.new(v.X, 0, v.Z).Unit end,
        GKInputActive = function() return false end,
        GKBlocked = function() return nil end,
        GKStopMove = function() state.moveOwned = nil end,
        GKExclusions = function() return {} end,
        GKGoalHalfWidth = function() return 4 end,
        GKBarricadeDepth = function() return 0 end,
        GKClampTarget = function(_, target) return target end,
        GKPathFree = function()
            counts.pathChecks += 1
            return not blocked
        end,
        GKDetourSide = function()
            counts.detours += 1
            return Vector3.new(1, 0, 0)
        end,
        GKWriteMove = function(_, vector)
            state.moveOwned = vector
            counts.moves += 1
            return true
        end,
        os = os,
        Vector3 = Vector3,
        math = math,
    }
    setmetatable(env, { __index = _G })
    return compileFunction(POSITION_SOURCE, "GKPosition", env), state, counts
end

local function diveRequestEnvironment(pending, noFreshSnapshot, noContact)
    local character = {}
    local now = 2
    local goal = {}
    local sourceTrajectory = { sequence = 1 }
    local fresh = {
        character = character,
        root = { Position = Vector3.new(0, 2, 2) },
        humanoid = {},
        eta = 0.5,
        readClock = 1.95,
        sourceTrajectory = sourceTrajectory,
        flightKey = "9:1",
        context = { goal = goal },
        ballId = 9,
        at = 100,
        state = { Position = Vector3.new(0, 2, 2) },
    }
    local frame = {
        character = character,
        root = fresh.root,
        humanoid = fresh.humanoid,
        eta = 0.5,
        readClock = 1.95,
        sourceTrajectory = sourceTrajectory,
        flightKey = "9:1",
        context = fresh.context,
        ballId = 9,
        at = 100,
        state = fresh.state,
    }
    local counts = { makeDive = 0, sends = 0, inspectCalls = 0, finish = nil, finishCalls = 0 }
    local state = {
        leaseId = 0,
        nextActionAt = 0,
        controller = nil,
        lockName = nil,
        lockHeld = false,
        pending = pending,
        jump = nil,
        moveOwned = nil,
    }
    local controller = { marker = "first" }
    local env = {
        GKCfg = table.clone(GKCfg),
        GKS = state,
        IS_LocalPlayer = { Character = character },
        GKNum = function(value) return type(value) == "number" and value == value end,
        GKFlat = function(v) return Vector3.new(v.X, 0, v.Z) end,
        GKInputActive = function() return false end,
        GKBlocked = function() return nil end,
        GKStopMove = function() end,
        GKSnapshot = function()
            if noFreshSnapshot then return nil end
            return fresh
        end,
        GKSameTrajectory = function(a, b) return a == b or a.sequence == b.sequence end,
        GKNoteReplan = function() end,
        GKMakeDive = function(_, kind, delay, name)
            counts.makeDive += 1
            return {
                kind = kind,
                delay = delay,
                name = name,
                token = name,
                choice = {},
                direction = Vector3.new(1, 0, 0),
                basis = {},
                origin = {},
            }
        end,
        GKPrepareAssist = function() return nil end,
        GKSampleFlight = function() return {} end,
        GKDiveConstant = function(_, fallback) return fallback end,
        GKInspect = function()
            counts.inspectCalls += 1
            if noContact then return nil end
            return { time = 0.1, miss = 0, clearance = 0.5 }
        end,
        GKExclusions = function() return {} end,
        GKDiveRoot = function(_, _, t) return { Position = Vector3.new(t, 2, 2) } end,
        GKPathBlocked = function() return false end,
        GKReleaseJump = function() end,
        GKFinishMotion = function()
            counts.finishCalls += 1
            state.controller = nil
        end,
        GKM = {
            Dive = {
                Constants = {
                    HitboxCurveSeconds = 0.55,
                    RepeatDelaySeconds = 0.65,
                    DurationSeconds = 0.6,
                },
                Run = function(_, _, _, _, options)
                    counts.finish = options.Finish
                    return controller
                end,
                GetMotionSample = function() return {} end,
            },
            Movement = {
                LockMovement = function() end,
                UnlockMovement = function() end,
            },
            Actions = { GoalkeeperDive = function() return {} end },
            Protocol = {
                Send = function(command)
                    counts.sends += 1
                    command.ActionId = 77
                    return 77
                end,
            },
        },
        os = { clock = function() return now end },
    }
    env.GKCfg.manualFirst = false
    env.GKCfg.silentPresentation = true
    env.GKCfg.plannerSampleMaxAge = 0.09
    env.GKCfg.diveBypassEta = 0.3
    env.GKCfg.diveBypassRange = 6
    env.GKCfg.rejectCooldownFloor = 0.25
    return compileFunction(DIVE_REQUEST_SOURCE, "GKRequestDive", env), state, counts, frame
end

local function jumpRequestEnvironment()
    local character = {}
    local now = 2
    local goal = {}
    local trajectory = { sequence = 4 }
    local frame = {
        character = character,
        root = { Position = Vector3.new(0, 2, 2) },
        humanoid = {},
        rootCF = { Position = Vector3.new(0, 2, 2) },
        context = { goal = goal },
        state = { Position = Vector3.new(0, 4, 4) },
        sourceTrajectory = trajectory,
        flightKey = "9:4",
        eta = 0.45,
        readClock = 1.95,
        landed = true,
        jumpSpeed = 15,
        gravity = 25,
        radius = 0.4,
    }
    local state = { jump = nil, nextJumpAt = 0, nextPlanAt = 0, queueEstimate = 0.05, moveOwned = nil }
    local env = {
        GKCfg = table.clone(GKCfg),
        GKS = state,
        IS_LocalPlayer = { Character = character },
        GKNum = function(value) return type(value) == "number" and value == value end,
        GKInputActive = function() return false end,
        GKBlocked = function() return nil end,
        GKStopMove = function() end,
        GKSnapshot = function() return frame end,
        GKSameTrajectory = function(a, b) return a == b or a.sequence == b.sequence end,
        GKNoteReplan = function() end,
        GKIsAbnormallyAirborne = function() return false end,
        GKMakeDive = function(_, kind, delay, name)
            return { kind = kind, delay = delay, name = name, choice = {}, origin = {} }
        end,
        GKPrepareAssist = function() return nil end,
        GKSampleFlight = function() return {} end,
        GKInspect = function() return { time = 0.1, miss = 0, clearance = 0.4 } end,
        GKM = { Movement = {
            Jump = function() return true end,
            ReleaseJump = function() end,
        } },
        os = { clock = function() return now end },
    }
    env.GKCfg.manualFirst = false
    local request = compileFunction(JUMP_REQUEST_SOURCE, "GKRequestJump", env)
    local followup = compileFunction(JUMP_FOLLOWUP_SOURCE, "GKRequestJumpFollowup", env)
    local setNow = function(value) now = value end
    return request, followup, state, frame, setNow, env
end

local function positionFrame(rootZ, options)
    options = options or {}
    local goal = { Position = Vector3.new(0, 2, 0) }
    return {
        character = {},
        root = { Position = Vector3.new(0, 2, rootZ) },
        humanoid = {},
        rootCF = { Position = Vector3.new(0, 2, rootZ) },
        readClock = os.clock(),
        eta = options.eta,
        goalPosition = options.goalPosition,
        coverTarget = options.coverTarget,
        coverOwner = options.coverOwner,
        flightKey = "fixture",
        state = { Position = options.ballPosition or Vector3.new(0, 2, -2) },
        context = {
            goal = goal,
            forward = Vector3.new(0, 0, 1),
            right = Vector3.new(1, 0, 0),
        },
    }
end

test("planner prefers a sufficiently safe stationary save", function()
    local fixture = straightShot(0.7, 0, 0)
    local counters = { physics = 0, inspections = 0 }
    local env = plannerEnvironment(fixture, counters)
    env.GKS.moveOwned = nil
    local plan = compileFunction(PLAN_SOURCE, "GKPlan", env)({
        state = fixture.state,
        rootCF = { Position = Vector3.new(0, 2, 2) },
        context = context,
        eta = 0.7,
        readClock = os.clock(),
        at = fixture.startTime,
        world = fixture.world,
        radius = 0.4,
        movementVelocity = Vector3.zero,
        landed = true,
        jumpSpeed = 15,
        gravity = 25,
    })
    assert(plan and plan.kind == "HOLD", "planner selected an unnecessary action over a safe hold")
    assert(counters.physics > 0 and counters.inspections > 0, "planner did not evaluate the fixture")
end)

test("planner selects lateral dives for reachable corner shots", function()
    for _, target in ipairs({
        { x = -3, y = 0, name = "left" },
        { x = 3, y = 0, name = "right" },
        { x = -3, y = -1, name = "left" },
        { x = 3, y = -1, name = "right" },
    }) do
        local fixture = straightShot(0.7, target.x, target.y)
        local counters = { physics = 0, inspections = 0 }
        local env = plannerEnvironment(fixture, counters)
        local plan = compileFunction(PLAN_SOURCE, "GKPlan", env)({
            state = fixture.state,
            rootCF = { Position = Vector3.new(0, 2, 2) },
            context = context,
            eta = 0.7,
            readClock = os.clock(),
            at = fixture.startTime,
            world = fixture.world,
            radius = 0.4,
            movementVelocity = Vector3.zero,
            landed = true,
            jumpSpeed = 15,
            gravity = 25,
        })
        assert(plan and plan.kind == "DIVE" and plan.name == target.name,
            "planner failed to choose the reachable side dive")
    end
end)

test("planner selects a jump when it alone covers a high ball", function()
    local fixture = straightShot(0.7, 0, 3.4)
    local counters = { physics = 0, inspections = 0 }
    local env = plannerEnvironment(fixture, counters)
    local plan = compileFunction(PLAN_SOURCE, "GKPlan", env)({
        state = fixture.state,
        rootCF = { Position = Vector3.new(0, 2, 2) },
        context = context,
        eta = 0.7,
        readClock = os.clock(),
        at = fixture.startTime,
        world = fixture.world,
        radius = 0.4,
        movementVelocity = Vector3.zero,
        landed = true,
        jumpSpeed = 15,
        gravity = 25,
    })
    assert(plan and plan.kind == "JUMP", "planner did not select a feasible jump")
end)

test("planner intercepts very fast rising high shots", function()
    local scenarios = {
        { seconds = 0.28, x = 0, height = 3.4, expected = "JUMP" },
        { seconds = 0.45, x = -3, height = 3.4, expected = "JUMP_DIVE" },
        { seconds = 0.45, x = 3, height = 3.4, expected = "JUMP_DIVE" },
        { seconds = 0.16, x = 0, height = 3.4, expected = "JUMP" },
        { seconds = 0.45, x = 0, height = 3.8, expected = "JUMP" },
    }
    for _, scenario in ipairs(scenarios) do
        local plan, frame = planShot(fastRisingShot(scenario.seconds, scenario.x, scenario.height))
        assert(frame.state.Velocity.Y > 6, "fixture did not have a rapid vertical rise")
        assert(frame.state.Position.Y - frame.rootCF.Position.Y < 2.0,
            "fixture did not reproduce the old current-height gate")
        assert(plan and plan.kind == scenario.expected,
            string.format("expected %s for fast high shot (t=%.2f x=%.1f y=%.1f), got %s",
                scenario.expected, scenario.seconds, scenario.x, scenario.height,
                plan and plan.kind or "no plan"))
    end
end)

test("planner does not force an unreachable high-shot response", function()
    local plan = planShot(fastRisingShot(0.1, 0, 3.8))
    assert(plan == nil, "planner chose an action without a feasible contact window")
end)

test("jump-dive candidate retains and revalidates its follow-up", function()
    local request, followup, state, frame, setNow, env = jumpRequestEnvironment()
    local started = request(frame, {
        kind = "JUMP_DIVE",
        delay = 0.15,
        name = "left",
        useAssist = false,
    })
    assert(started and state.jump.followup and state.jump.followup.name == "left",
        "jump request did not retain the validated dive intent")
    state.jump.airborne = true
    state.jump.launched = 2
    local diveCalls = 0
    env.GKRequestDive = function(_, plan, force)
        diveCalls += 1
        assert(plan.name == "left" and not force, "stored dive direction was not retained")
        return true
    end
    assert(not followup(frame), "follow-up dive started before its planned relative delay")
    assert(diveCalls == 0, "follow-up action was dispatched early")
    setNow(2.1)
    assert(followup(frame), "validated follow-up dive was not requested at its due time")
    assert(diveCalls == 1 and state.jump.followup == nil,
        "completed follow-up remained scheduled")

    local request2, followup2, state2, frame2, setNow2, env2 = jumpRequestEnvironment()
    assert(request2(frame2, { kind = "JUMP_DIVE", delay = 0.15, name = "right" }),
        "second jump request failed")
    state2.jump.airborne = true
    state2.jump.launched = 2
    setNow2(2.1)
    local staleCalls = 0
    env2.GKRequestDive = function() staleCalls += 1; return true end
    frame2.sourceTrajectory = { sequence = 8 }
    assert(not followup2(frame2) and state2.jump.followup == nil and staleCalls == 0,
        "follow-up action survived a trajectory identity change")
end)

test("duplicate dive requests are suppressed for the pending ball", function()
    local request, state, counts, frame = diveRequestEnvironment({
        id = 77,
        ballId = 9,
        expiresAt = 10,
    })
    local accepted = request(frame, { kind = "DIVE", delay = 0, name = "right" }, false)
    assert(not accepted and counts.makeDive == 0 and counts.sends == 0,
        "duplicate request was dispatched before the pending action expired")
    assert(state.pending.id == 77, "duplicate suppression discarded the in-flight action")
end)

test("dive request is rejected without a fresh snapshot", function()
    local request, _, counts, frame = diveRequestEnvironment(nil, true)
    local accepted = request(frame, { kind = "DIVE", delay = 0, name = "right" }, false)
    assert(not accepted and counts.makeDive == 0 and counts.sends == 0,
        "dive request dispatched using only the stale planning frame")
end)

test("urgent dive cannot bypass predicted contact validation", function()
    local request, _, counts, frame = diveRequestEnvironment(false, false, true)
    local started = request(frame, { kind = "DIVE", delay = 0, name = "forward" }, true)
    assert(not started, "urgent dive started without a predicted contact")
    assert(counts.inspectCalls == 1, "urgent dive skipped hitbox/contact inspection")
    assert(counts.sends == 0, "urgent dive dispatched an impossible action")

    local validRequest, _, validCounts, validFrame = diveRequestEnvironment(false, false, false)
    assert(validRequest(validFrame, { kind = "DIVE", delay = 0, name = "forward" }, true),
        "urgent dive with feasible contact was not dispatched")
    assert(validCounts.inspectCalls == 1 and validCounts.sends == 1,
        "urgent dive did not preserve validated emergency execution")
end)

test("stale dive lease completion cannot clear a newer controller", function()
    local request, state, counts, frame = diveRequestEnvironment(nil)
    local accepted = request(frame, { kind = "DIVE", delay = 0, name = "right" }, false)
    assert(accepted and counts.finish and counts.sends == 1, "mock dive did not dispatch")
    assert(state.pending and state.pending.id == 77,
        "local protocol dispatch was incorrectly treated as a confirmed save")
    local oldFinish = counts.finish
    state.leaseId += 1
    local newer = { marker = "newer" }
    state.controller = newer
    oldFinish()
    assert(state.controller == newer and counts.finishCalls == 0,
        "stale completion mutated the newer dive lease")
end)

test("positioning validates home, post, cover, and recovery targets", function()
    local position, state = positioningEnvironment(false)

    position(positionFrame(10), 1 / 60)
    assert(math.abs(state.posTarget.Z - GKCfg.homeDepth) < 0.001
        and math.abs(state.posTarget.X) < 0.001, "home target was not centered at configured depth")

    for _, side in ipairs({ -1, 1 }) do
        state.posKey, state.posTarget = nil, nil
        position(positionFrame(10, {
            eta = 0.6,
            goalPosition = Vector3.new(side * 3.5, 4.5, 0),
        }), 1 / 60)
        assert(math.abs(state.posTarget.X - side * 2) < 0.001,
            "near-post threat target exceeded the configured safe lateral coverage")
    end

    state.posKey, state.posTarget = nil, nil
    position(positionFrame(10, {
        coverTarget = Vector3.new(1.5, 2, 6),
        coverOwner = 9,
    }), 1 / 60)
    assert(math.abs(state.posTarget.X - 1.5) < 0.001
        and math.abs(state.posTarget.Z - 6) < 0.001, "carrier cover target was not applied")

    state.posKey, state.posTarget = nil, nil
    position(positionFrame(20), 1 / 60)
    assert(math.abs(state.posTarget.Z - GKCfg.homeDepth) < 0.001
        and state.moveOwned.Z < 0, "over-advanced keeper did not recover toward home")
end)

test("positioning selects an obstacle detour when the direct path is blocked", function()
    local position, state, counts = positioningEnvironment(true)
    local began = os.clock()
    position(positionFrame(10), 1 / 60)
    local elapsed = os.clock() - began
    assert(counts.pathChecks > 0 and counts.detours == 1,
        "blocked route did not invoke a detour")
    assert(state.detourSide and state.detourSide.X == 1 and state.moveOwned,
        "detour was not retained in the script movement command")
    print(string.format("[PROFILE] mock GKPosition elapsed=%.6f s pathQueries=%d detourCalls=%d",
        elapsed, counts.pathChecks, counts.detours))
end)

test("planner profiles deterministic sample and candidate work", function()
    local fixture = straightShot(0.4, 3, 0)
    local counters = { physics = 0, inspections = 0, candidates = 0 }
    local env = plannerEnvironment(fixture, counters)
    local frame = {
        state = fixture.state,
        rootCF = { Position = Vector3.new(0, 2, 2) },
        context = context,
        eta = 0.4,
        readClock = os.clock(),
        at = fixture.startTime,
        world = fixture.world,
        radius = 0.4,
        movementVelocity = Vector3.zero,
        landed = true,
        jumpSpeed = 15,
        gravity = 25,
    }
    local began = os.clock()
    local plan = compileFunction(PLAN_SOURCE, "GKPlan", env)(frame)
    local elapsed = os.clock() - began
    assert(plan ~= nil, "urgent deterministic shot had no plan")
    assert(counters.physics > 0 and counters.inspections > 0,
        "planner work counters were not incremented")
    print(string.format(
        "[PROFILE] mock GKPlan elapsed=%.6f s physicsSamples=%d candidates=%d hitboxChecks=%d raycasts=0",
        elapsed, counters.physics, counters.candidates, counters.inspections
    ))
end)

test("jump-dive follow-up deadline honors its planned delay", function()
    local deadline = compileFunction(DEADLINE_SOURCE, "GKPlannerDeadline", {
        GKCfg = GKCfg,
        GKNum = function(value) return type(value) == "number" and value == value end,
        os = os,
    })
    local frame = { eta = 0.7, readClock = 10, plannerAnchor = 10 }
    local plan = { kind = "JUMP_DIVE", delay = 0.05 }
    local nextPlan = deadline(frame, plan)
    assert(math.abs(nextPlan - (frame.readClock + plan.delay)) < 0.0001,
        "jump-dive follow-up was left waiting for the normal plan interval")
end)

test("action observer distinguishes catch, rejection, and no response", function()
    local callbacks = {}
    local tracked = 0
    local function makeRemote(name)
        return {
            IsA = function(_, className)
                return className == "RemoteEvent" or className == "UnreliableRemoteEvent"
            end,
            OnClientEvent = {
                Connect = function(_, callback)
                    callbacks[name] = callback
                    return { name = name }
                end,
            },
        }
    end
    local stateRemote = makeRemote("state")
    local tackleRemote = makeRemote("tackle")
    local ball = {
        FindFirstChild = function(_, name)
            return name == "State" and stateRemote or (name == "Tackle" and tackleRemote or nil)
        end,
    }
    local remotes = { FindFirstChild = function(_, name) return name == "Ball" and ball or nil end }
    local finishCalls, stopCalls = 0, 0
    local now = 10
    local gks = {
        pending = { id = 12, ballId = 3, expiresAt = 20 },
        nextActionAt = 0,
    }
    local env = {
        GK = { Enabled = true },
        GKS = gks,
        GKCfg = { rejectCooldownFloor = 0.25 },
        GKNum = function(value) return type(value) == "number" and value == value end,
        IS_ReplicatedStorage = { FindFirstChild = function(_, name) return name == "Remotes" and remotes or nil end },
        IS_Track = function() tracked += 1 end,
        IS_LocalPlayer = { UserId = 1, Character = {} },
        IS_Workspace = { GetServerTimeNow = function() return 101 end },
        GKM = { Presentation = { Stop = function() stopCalls += 1 end } },
        GKFinishMotion = function(cancel)
            assert(cancel, "rejection did not cancel the active motion")
            finishCalls += 1
        end,
        os = { clock = function() return now end },
    }
    compileFunction(OBSERVER_SOURCE, "GKConnectObservers", env)()
    assert(tracked == 2 and callbacks.state and callbacks.tackle, "remote observers did not connect")
    assert(gks.pending.id == 12, "dispatch/local acknowledgement was mistaken for server acceptance")

    callbacks.state({
        Kind = "Owned",
        OwnerUserId = 2,
        IsDiveCatch = true,
        BallId = 3,
    })
    assert(gks.pending.id == 12, "another player's ownership confirmed a save")
    callbacks.state({
        Kind = "Owned",
        OwnerUserId = 1,
        IsDiveCatch = true,
        BallId = 3,
    })
    assert(gks.pending == nil, "matching authoritative catch did not clear pending state")

    gks.pending = { id = 42, ballId = 8, expiresAt = 20 }
    callbacks.tackle({
        Protocol = "ActionCommand",
        Phase = "ExecuteRejected",
        Command = { ActionId = 41 },
        CooldownRemainingSeconds = 0.5,
    })
    assert(gks.pending.id == 42 and gks.nextActionAt == 0,
        "unmatched rejection changed the pending action")
    callbacks.tackle({
        Protocol = "ActionCommand",
        Phase = "ExecuteRejected",
        Command = { ActionId = 42 },
        CooldownRemainingSeconds = 0.5,
        CooldownEndsAt = 102,
    })
    assert(gks.pending == nil and gks.nextActionAt == 11,
        "matching rejection did not apply server cooldown")
    assert(finishCalls == 1 and stopCalls == 1, "rejection did not stop local dive presentation")
end)

print("Deterministic GK physics/planner suite passed")
"""

for token, source in sources.items():
    test_script = test_script.replace(token, lua_literal(source))
test_script = test_script.replace("GK.Assess", "GKAssess")
test_script = test_script.replace("GK.StabilizePlan", "GKStabilizePlan")
test_script = test_script.replace("GK.ActionName", "GKActionName")
test_script = test_script.replace(
    "local function straightShot",
    GKCfgDeclaration + "\nlocal function straightShot",
)

with tempfile.TemporaryDirectory(prefix="illegal-soccer-gk-physics-") as temp_dir:
    test_file = Path(temp_dir) / "test_gk_physics.luau"
    test_file.write_text(test_script)
    start = time.perf_counter()
    try:
        subprocess.run(["luau", str(test_file)], check=True, cwd=ROOT)
    except subprocess.CalledProcessError:
        lines = test_script.splitlines()
        print("\n".join(f"{index + 1}: {lines[index]}" for index in range(480, min(492, len(lines)))))
        raise
    print(f"Host harness wall time: {time.perf_counter() - start:.6f}s")
