# Illegal Soccer Shot Structure

**Repository release:** 1.9.21

**Scope:** [`scripts/illegal.lua`](./scripts/illegal.lua), [`loader.lua`](./loader.lua), [`scripts.json`](./scripts.json), [`gk.md`](./gk.md), [`test_gk.py`](./test_gk.py), and [`test_gk_physics.py`](./test_gk_physics.py).

## Table of Contents

1. [Evidence labels and scope](#1-evidence-labels-and-scope)
2. [Executive summary](#2-executive-summary)
3. [Complete shot lifecycle](#3-complete-shot-lifecycle)
4. [Shot taxonomy](#4-shot-taxonomy)
5. [Property reference](#5-property-reference)
6. [Ball and trajectory structures](#6-ball-and-trajectory-structures)
7. [Prediction pipeline](#7-prediction-pipeline)
8. [Goalkeeper response pipeline](#8-goalkeeper-response-pipeline)
9. [Position and angle analysis](#9-position-and-angle-analysis)
10. [Fast-shot analysis](#10-fast-shot-analysis)
11. [Curved and flick shots](#11-curved-and-flick-shots)
12. [Volley, header, lob, pass, and clear](#12-volley-header-lob-pass-and-clear)
13. [Data structure definitions](#13-data-structure-definitions)
14. [Detection and failure matrix](#14-detection-and-failure-matrix)
15. [Testing and measured evidence](#15-testing-and-measured-evidence)
16. [Missing features and gaps](#16-missing-features-and-gaps)
17. [Proposed structures](#17-proposed-structures)
18. [Concise summary](#18-concise-summary)

## 1. Evidence labels and scope

- **VERIFIED**: explicitly represented in source or tests.
- **INFERRED**: a reasonable interpretation of a verified field/API, not an exact deployed implementation.
- **PROPOSED**: a recommendation that does not claim to exist.

The repository does not contain the deployed Roblox modules under `Modules.*` or `Client.*`. It only contains loader paths and call contracts. Therefore exact launch velocities, spin, drag, server physics, volley/header formulas, item effects, and live save acceptance cannot be confirmed.

## 2. Executive summary

This project does not define one universal shot object. Its shot-related behavior is distributed across:

- Charge and aim hooks in `IS_M.ShootClient`, `IS_M.Aim`, `IS_M.Reticle`, `IS_M.KickCore`, and `IS_M.CurvedKicks`.
- Kick classification received through ball remotes.
- Authoritative ball movement in `Client.Gameplay.Ball.Renderer`.
- Ball state evaluation in `Modules.Ball.Physics`.
- Goal crossing prediction in `Modules.Gameplay.GoalkeeperPrediction`.
- Hitbox/contact evaluation in `Modules.Gameplay.HitboxSettings` and `Modules.Actions.GoalkeeperActions`.
- Goalkeeper planning and action dispatch in the `GK*` functions.

**VERIFIED shot assistance:** ordinary charged kick/shot, curved shot, and flick shot.

**VERIFIED observable ball modes:** volley and headbutt charge states are checked; pass, lob, and clear are remote classifications; unowned/owned ball state is separate from shot state.

**NOT VERIFIED as distinct source-defined types:** power shot, chip shot, ground shot, header shot, volley shot, lob shot, or a shot-speed enum.

High/low, fast/slow, close/long, left/right, center/corner, and curved are observable trajectory or GK-position variants, not separate server shot classes in this repository.

## 3. Complete shot lifecycle

### 3.1 Charge and aim

The local charge state is obtained from `ShootClient.IsCharging`. Forced-clear charging is rejected when `IsForcedClearCharging` exists:

- [`IS_LocalCharging`](/root/illegalSoccer/scripts/illegal.lua:492)

Flick shot detects normal charging and rejects:

- Goalkeeper characters.
- Ragdoll state.
- Volley charging.
- Headbutt charging.

See [`IS_FlickCharging`](/root/illegalSoccer/scripts/illegal.lua:711).

### 3.2 Curve setup

Curved shots require:

- Curve assist enabled.
- `CurvedKicks.IsEnabled() == true`, if the API exists.
- `CurvedKicks.GetPower() > 0`.
- Optional near-goal distance.
- No manual curve input above 0.08.

The project sets a curve side, streak count, and strength in [`IS_RollCurve`](/root/illegalSoccer/scripts/illegal.lua:519). Random strength is from 0.5 to 1.0, represented by:

```lua
IS_Tune.PowerFloor + math.random() * (1 - IS_Tune.PowerFloor)
```

The exact effect on ball velocity, spin, and trajectory is controlled by the unavailable `Modules.CurvedKicks` implementation.

### 3.3 Flick setup

Flick shot creates a session with fake and real sides:

- Fake side is selected for aim while charging.
- Real side is the opposite side.
- Charge timing determines the switch from fake to real.

Session fields are defined by [`IS_FlickState`](/root/illegalSoccer/scripts/illegal.lua:666) and [`IS_FlickStartSession`](/root/illegalSoccer/scripts/illegal.lua:974).

Kick timing reads:

- `MinimumChargeSeconds`
- `MaximumChargeSeconds`
- `AimLockSeconds`
- `FullChargeGraceSeconds`

and computes:

```text
fullAt = max(maximum - grace, minimum)
lockAt = max(maximum - aimLock, minimum)
latest = max(lockAt - FlickFlipLead, minimum)
flipAt = clamp(fullAt * 0.60, minimum, latest)
```

See [`IS_FlickFlipTiming`](/root/illegalSoccer/scripts/illegal.lua:921).

### 3.4 Kick release and classification

The project listens for remote packets containing:

- `KickChargeStarted`
- `KickChargeUpdated`
- `KickReleased`
- `KickChargeCanceled`

Remote parsing is in [`IS_ConnectAttackWatch`](/root/illegalSoccer/scripts/illegal.lua:1655).

A packet is treated as a shot when it contains the string `Shot` and no pass/lob/clear string. It creates an `IS_Kicks[character]` record with:

```lua
seen
releasedAt
```

On release, `IS_KickThreat` evaluates:

- Character and root.
- Flat distance from player to attacker.
- Maximum distance 24 units.
- Minimum distance 0.05 units.
- Flat facing direction.
- Minimum facing dot 0.45.
- Record life 1.4 seconds.
- Released-shot flight life 0.40 seconds.

See [`IS_KickThreat`](/root/illegalSoccer/scripts/illegal.lua:1757).

### 3.5 Ball ownership

`GKSnapshot` first verifies that no player owns the ball:

- [`GKSnapshot`](/root/illegalSoccer/scripts/illegal.lua:2694)

Owned balls trigger carrier rush or pre-shot carrier positioning. An owned teammate backpass is not a shot trajectory.

### 3.6 Authoritative ball snapshot

The GK reads:

- `GetOwnedUserId`
- `GetAuthoritativeMovementState`
- `GetMatchBallId`
- `GetSmoothedServerTime`
- `GetStateAtTime`

The snapshot is advanced to the smoothed server timestamp and validates:

- Position `Vector3`
- Velocity `Vector3`
- Ball radius
- Future timestamp
- Goal context
- Trajectory identity

### 3.7 Goal crossing

The primary predictor is `GoalkeeperPrediction.GetGoalCrossing`, followed where needed by:

- A sampled own-goal crossing.
- A near-goal linear approach fallback.

The result must be inside goal bounds including ball radius and 0.75-unit margin.

### 3.8 GK dispatch

Before dispatch, the project:

- Takes a fresh snapshot.
- Checks trajectory identity.
- Checks flight key and goal.
- Checks pending actions.
- Checks cooldown and movement locks.
- Checks hitbox/contact feasibility.
- Creates a dive controller and motion sample.
- Sends `GoalkeeperDive(...)`.
- Stores a pending action ID and expiry.

The protocol return is only local acknowledgement, not confirmed save acceptance.

## 4. Shot taxonomy

### 4.1 Verified shot assistance types

| Type | Required conditions | Trigger | Projectile behavior | GK requirement | Failure cases |
|---|---|---|---|---|---|
| Normal charged shot | Local `ShootClient.IsCharging` | Kick charge/release | Exact launch behavior is module-owned | Generic hold/jump/dive | stale/lost ball state, cooldown, no crossing |
| Curved shot | Curve assist, deployed curved-kick module, charge state | During charge, `KickCore.LimitCurveChange` is wrapped | Module bend/curve output; signed curve only is verified | Track live changing trajectory | manual input, missing API, keeper-side fallback |
| Goal-aware curved shot | Near-goal mode if enabled, attacking goal, aimed target, live keeper | `GK.CurveAim` supplies final aim | Wide target + safe post/crossbar opening | Generic crossing prediction | keeper or goal unavailable, bad geometry |
| Flick shot | Flick enabled, normal charge, no volley/headbutt/keeper/ragdoll | Hooked input/reticle/aim methods; snap at flip time | Fake aim then opposite real aim | Generic state prediction | unavailable aim/reticle hook, stale charge, no goal |
| Partial-charge shot | A shot remote arrives before full charge | Kick release | Exact speed/height unavailable | Generic ETA/contact handling | planner deadline, stale snapshot |

### 4.2 Observable charge variants

| Variant | Evidence | Conclusion |
|---|---|---|
| Normal charge | `IsCharging` | VERIFIED as charge state |
| Full charge | `GetFullChargeProgress`, KickCore constants | VERIFIED as timing state |
| Partial charge | flip timing and released charge state | INFERRED as projectile-charge variant |
| Volley charge | `IsVolleyCharging` | OBSERVABLE only |
| Headbutt charge | `IsHeadbuttCharge` | OBSERVABLE only |

### 4.3 Trajectory variants

These are not separate classes in source:

| Variant | How project observes it |
|---|---|
| Fast | short ETA and high velocity magnitude/rapid position change |
| Slow | long ETA and low velocity |
| High/aerial | ball Y and `AirReceive`/jump planning |
| Low/ground | low ball Y and ground receive logic |
| Upper/lower corner | goal-right and Y offsets at crossing |
| Center | crossing near goal-center right offset |
| Left/right post | crossing at goal half-width |
| Far post | side crossing with goal-relative lateral sign |
| Close-range | ETA <= 0.22 and flat distance <= 7 in emergency logic |
| Long-range | ETA/goal coverage, not a dedicated server type |
| Curved | changing live physics state |
| Cross-goal | lateral movement across right axis |
| Rebound | physics state with a changed/resting trajectory |
| Deflection | late position/velocity change before goal crossing |
| Own goal | `BlockedGoalTeamName` and own-goal setting |

## 5. Property reference

| Property | Field/API | Status and use |
|---|---|---|
| Ball X/Y/Z | `state.Position.X/Y/Z` | VERIFIED: snapshot, crossing, height, side offset |
| Ball velocity X/Y/Z | `state.Velocity.X/Y/Z` | VERIFIED: physics and forward approach |
| Ball speed | no direct field | INFERRED from velocity magnitude or ETA |
| Direction vector | velocity or goal-relative unit vector | INFERRED for projectile; carrier/look fallback exists |
| Launch angle | no direct field | INFERRED from position/velocity |
| Shot power | `CurvedKicks.GetPower`, charge progress | VERIFIED for curve/charge state only |
| Ball height | `state.Position.Y` | VERIFIED |
| Ball radius | `state.Radius` or `Physics.BallRadius` | VERIFIED |
| Flight sequence | `state.MovementSequence` | VERIFIED identity field |
| Action ID | `state.ActionId` | VERIFIED identity field |
| Flight start | `state.FlightStartedAt` | VERIFIED identity field |
| Updated time | `state.UpdatedAt` | VERIFIED freshness field |
| Server time | `Clock.GetSmoothedServerTime()` | VERIFIED prediction timestamp |
| Match ball ID | `Renderer.GetMatchBallId()` | VERIFIED duplicate/flight key |
| Ball owner | `Renderer.GetOwnedUserId()` | VERIFIED possession gate |
| Volley owner | `Renderer.GetVolleyLockUserId()` | VERIFIED safety check |
| Blocked goal team | `state.BlockedGoalTeamName` | VERIFIED own-goal logic |
| Mode/resting state | `state.Mode` | VERIFIED flight sampling stop |
| Gravity | `Workspace.Gravity` | VERIFIED for keeper jump/fallback calculations |
| Spin | no direct field | NOT VERIFIED |
| Drag/friction | no direct field | NOT VERIFIED |
| Acceleration | no direct field | INFERRED by changing velocity if the module exposes it |
| Flight duration | crossing time minus snapshot time | VERIFIED as GK ETA |
| Goal crossing | `GoalkeeperPrediction.GetGoalCrossing()` | VERIFIED call |
| Predicted contact | `GKInspect.contact.time` | VERIFIED planner result |
| Landing position | no general project field | NOT VERIFIED |
| Distance to GK | flat and goal-relative differences | VERIFIED in GK/position logic |

### Curve properties

[`IS_Roll`](/root/illegalSoccer/scripts/illegal.lua:239) stores:

```lua
sign
scale
active
manualOverride
solverAimPoint
solverGoalPoint
solverFallbackSign
solverGoal
streak
lastSign
```

Curve strength is a signed multiplier, not a declared ball-spin value.

### Goal-aware curve geometry

[`GK.CurveAim`](/root/illegalSoccer/scripts/illegal.lua:2059) calculates:

- Goal right axis.
- Safe half-width.
- Safe half-height.
- Target height = 12% of goal height, bounded to 0.5 and safe height.
- Wide target offset = 3–9 units or 12-degree tangent limit.
- Post margin = 1.5 units.
- Crossbar margin = 1.5 units.

## 6. Ball and trajectory structures

### 6.1 Effective live ball state

The source does not declare a `BallSnapshot` type. The effective table has:

```lua
{
    Position,
    Velocity,
    Radius,
    UpdatedAt,
    MovementSequence,
    ActionId,
    FlightStartedAt,
    StartedAt,
    BlockedGoalTeamName,
    VolleyUserId,
    Mode,
}
```

Only `Position` and `Velocity` are universally required by [`GKSnapshot`](/root/illegalSoccer/scripts/illegal.lua:2694). Other fields are optional.

### 6.2 `GKTrajectory`

```lua
{
    sequence,
    actionId,
    flight,
    radius,
    blocked,
}
```

Source: [`GKTrajectory`](/root/illegalSoccer/scripts/illegal.lua:2639).

Freshness is checked by matching movement sequence, action ID, flight start, radius, and blocked team:

[`GKSameTrajectory`](/root/illegalSoccer/scripts/illegal.lua:2650).

### 6.3 `GKSnapshot`

The actual return structure is:

```lua
{
    character,
    root,
    humanoid,
    rootCF,
    velocity,
    movementVelocity,
    floorY,
    landed,
    airborne,
    jumpSpeed,
    gravity,
    state,
    world,
    at,
    readClock,
    sourceTrajectory,
    context,
    radius,
    ballId,
    flightKey,
    goalPosition,
    goalTime,
    eta,
}
```

Source: [`GKSnapshot`](/root/illegalSoccer/scripts/illegal.lua:2694).

### 6.4 `GKPlan`

Kinds:

- `HOLD`
- `JUMP`
- `DIVE`
- `JUMP_DIVE`

Plan fields:

```lua
{
    kind,
    delay,
    name,
    token,
    choice,
    direction,
    origin,
    basis,
    queueDelay,
    contact = { time, miss, clearance },
    score,
    assist,
    useAssist,
}
```

See [`GKMakeDive`](/root/illegalSoccer/scripts/illegal.lua:3092), [`GKPlan`](/root/illegalSoccer/scripts/illegal.lua:3171), and [`GKChoose`](/root/illegalSoccer/scripts/illegal.lua:3162).

### 6.5 Names not found

There is no explicit project data structure named:

- `ShotSnapshot`
- `ShotPrediction`
- `TrajectoryData`
- `BallSnapshot`

Those names appear nowhere in source or tests.

## 7. Prediction pipeline

### 7.1 Snapshot freshness

The GK rejects:

- Missing/invalid owner state.
- Invalid position or velocity.
- Invalid smoothed server time.
- State timestamp future beyond 0.10 seconds.
- Invalid current physics state.
- Invalid ball radius.

Normal frame age is 0.12 seconds. Gap hold can retain the previous frame for up to 0.40 seconds:

[`GKCfg`](/root/illegalSoccer/scripts/illegal.lua:1953).

### 7.2 Primary goal crossing

`GetGoalCrossing` receives:

- Current state.
- Physics world.
- Goal part.
- Smoothed timestamp.
- Maximum prediction seconds.

The result is checked by [`GK.IsGoalCrossing`](/root/illegalSoccer/scripts/illegal.lua:2334), including:

- Right-axis width.
- Y height.
- Forward-axis depth.
- Radius and margin.

### 7.3 Own-goal fallback

[`GKOwnCrossing`](/root/illegalSoccer/scripts/illegal.lua:2662) uses:

- 1.6-second maximum.
- 0.03-second step.
- Depth sign transition.
- Linear crossing interpolation.
- Goal-bound recheck.
- Own-goal enabled setting.

### 7.4 Near-goal fallback

The fallback requires:

- Goal depth from 0.5 to 18 units.
- Forward velocity approaching goal below -2 units/second.
- ETA <= 1.10 seconds.

ETA is:

```lua
eta = depth / -approach
```

Then `GetStateAtTime` is queried and the resulting position is goal-bound checked.

### 7.5 Flight sampling

[`GKSampleFlight`](/root/illegalSoccer/scripts/illegal.lua:2830):

- Normal step: 0.01 seconds.
- Urgent step: 0.005 seconds.
- Urgent threshold: ETA <= 0.55 seconds.
- Settled Resting states stop physics updates.

The planner has a time budget and can return partial flight points.

### 7.6 Keeper landing model

[`GKLandingTime`](/root/illegalSoccer/scripts/illegal.lua:2856) calculates landing for the hold/air receive test:

```text
height = keeperRootY - floorY
speed = sqrt(verticalVelocity^2 + 2 * gravity * height)
downward landing = 2 * height / (speed - verticalVelocity)
upward landing = (verticalVelocity + speed) / gravity
```

### 7.7 Rebounds and deflections

The project has no explicit rebound or deflection structure.

Instead:

- `GetStateAtTime` is expected to reflect live physics.
- Goal crossing is recalculated.
- `GKTrajectory` detects state identity changes.
- The next snapshot or fresh action validation rejects stale plans.

Tests exercise rebound-away and late-deflection trajectories in [`test_gk_physics.py`](/root/illegalSoccer/test_gk_physics.py:332).

## 8. Goalkeeper response pipeline

### 8.1 Goal orientation

[`GKContext`](/root/illegalSoccer/scripts/illegal.lua:2523) resolves:

- Practice defended goal.
- Match team goal.
- Opponent goal for attack direction.
- Forward/right axes.

Goal geometry uses:

- Right/up/look projected size.
- Horizontal width.
- Goal height.
- Goal depth.

### 8.2 Hold

Hold is favored at cost -10 if hit time exists and clearance >= 0.15. It uses:

- Air receive box if the keeper is expected to be airborne.
- Standing receive box for landed state.

See [`GKReceiveBox`](/root/illegalSoccer/scripts/illegal.lua:2915).

### 8.3 Jump

Jump is allowed when:

- `highJumps` enabled.
- No existing jump.
- Keeper landed.
- Cooldown elapsed.
- Jump speed > 0.
- Not abnormal airborne.
- Fresh contact found.

Jump root trajectory is:

```text
rise = max(0, jumpSpeed * elapsed - 0.5 * gravity * elapsed^2)
```

See [`GKJumpedRoot`](/root/illegalSoccer/scripts/illegal.lua:2878).

### 8.4 Dive

Candidate directions:

- `forward`
- `left`
- `right`
- `leftForward`
- `rightForward`
- `back`
- `leftBack`
- `rightBack`

The filter is configured as `front`, `leftOnly`, `rightOnly`, `sides`, or `auto`.

`auto` adds rear directions for passed-depth, high, overhead, or urgent shots:

[`GKDirections`](/root/illegalSoccer/scripts/illegal.lua:3063).

### 8.5 Dive physics

[`GKDiveRoot`](/root/illegalSoccer/scripts/illegal.lua:2884) uses:

- Dive delay.
- Dive distance.
- Optional assist extra distance.
- Travel scale.
- Initial vertical velocity.
- Gravity.
- World direction.
- Contact time.

### 8.6 Contact evaluation

[`GKInspect`](/root/illegalSoccer/scripts/illegal.lua:2956):

- Builds keeper root positions for each time.
- Gets miss vectors.
- Gets segment enter alpha.
- Runs `FindDiveSaveContact` for dives.
- Rejects contact after ETA minus 0.045 seconds.
- Returns time, miss distance, and clearance.

### 8.7 Candidate cost

Verified cost formula:

```text
base kind cost
+ delay * 0.8
- clearance * 0.7
+ hitTime * 0.05
+ rear penalty
+ jump-dive/jump/dive kind cost
```

Base costs:

- Hold: -10
- Jump-dive: 2
- Jump: 0.9
- Dive: 1

This is a planning cost, not a proven save probability.

Candidates sort by cost, contact time, then kind/name.

### 8.8 Emergency dive

Emergency eligibility:

- ETA <= 0.22 seconds.
- Flat distance <= 7 units.
- Ball height <= air receive height + 2.

It chooses:

- Left/right based on lateral offset.
- Forward/back based on depth offset.

See [`GKEmergencyDive`](/root/illegalSoccer/scripts/illegal.lua:3484).

Emergency dispatch now still requires contact validation. It can bypass only obstacle detouring.

### 8.9 Jump-dive

[`GKRequestJump`](/root/illegalSoccer/scripts/illegal.lua:3504) stores:

- Dive name.
- Dive assist flag.
- Relative age.
- Flight key.
- Source trajectory.
- Goal.

[`GKRequestJumpFollowup`](/root/illegalSoccer/scripts/illegal.lua:3590) waits for observed takeoff, validates trajectory/goal again, and dispatches through the normal dive request.

### 8.10 Recovery

Post-dive state retains:

- Root up to 0.65 seconds.
- Maximum inferred dive velocity 24 units/second.
- Required excess over locomotion velocity 1.5 units/second.

See [`GKSnapshot`](/root/illegalSoccer/scripts/illegal.lua:2789).

## 9. Position and angle analysis

### 9.1 Left/right/center

Goal-relative lateral position is:

```text
lateral = (crossing - goalPosition):Dot(goalRight)
```

Left/right crossing drives left/right or diagonal candidates. A central crossing favors hold or forward dive.

### 9.2 Posts

No separate post entities are used. The width is calculated from projected goal part size and ball radius.

- Goal crossing width = goal half-width + margin.
- Keeper target clamp = half-width minus 2 units.
- Curve post margin = 1.5 units.
- Crossbar margin = 1.5 units.

### 9.3 Upper/lower corners

High crossing:

- May select jump or jump-dive.
- May add rear directions.
- Uses air receive or padded air hitbox.

Low crossing:

- Uses ground/standing receive logic.
- Uses immediate or delayed lateral dive.

### 9.4 Close and long range

Close-range:

- Emergency ETA <= 0.22.
- Urgent planning 30 Hz.
- Fewer delayed candidates.
- Carrier rush possible.

Long-range:

- Uses normal 12 Hz planning.
- Goal-relative position and ETA.
- Position cover can move toward predicted crossing.

No explicit penalty-area coordinate system exists.

### 9.5 Forward, diagonal, lateral, overhead

The project supports:

- Forward.
- Left/right.
- Forward diagonals.
- Back/rear.
- Rear diagonals.
- High air contact.

The direction set is discrete, not a continuous angular mesh.

### 9.6 Keeper position

[`GKPosition`](/root/illegalSoccer/scripts/illegal.lua:3754) computes:

- Home depth.
- Shot crossing lateral target.
- Carrier cover target.
- Redirect hold target.
- Barricade escape target.
- Obstacle detour.
- Unstick alternate side.

Manual movement is checked before planning and positioning.

## 10. Fast-shot analysis

### 10.1 Detection channels

1. Kick charge/release remote threat.
2. Authoritative unowned ball state and goal crossing.

The remote channel identifies a possible shot early. The physics channel provides actionable crossing data.

### 10.2 Why speed is not a fixed field

The project does not expose `ShotSpeed`. It reads:

- Ball position changes.
- Ball velocity.
- ETA.

Fast is inferred from resulting trajectory.

### 10.3 Scheduling

Normal planning:

- 12 Hz.
- approximately 83 ms between opportunities.

Urgent planning:

- ETA <= 0.55 seconds.
- 30 Hz.
- approximately 33 ms.

Urgent sampling:

- 0.005-second step.
- Fewer delayed candidates.
- Assist skipped in primary urgent pass.

Ball state remotes set `nextPlanAt = 0`, so the next Heartbeat replans rather than waiting for the normal deadline.

### 10.4 Frame and stale-data handling

The project limits:

- Normal frame age 0.12 seconds.
- Gap hold 0.40 seconds.
- Maximum dive frame age 0.09 seconds.
- Gap hold retry 0.04 seconds.
- State-future tolerance 0.10 seconds.

Fresh snapshot and trajectory matching are required before action dispatch.

### 10.5 Fast-shot failure cases

- Missing authoritative state.
- Goal crossing unavailable.
- Future/stale timestamp.
- Trajectory changes after planning.
- Budget exceeded.
- Keeper blocked or ragdolled.
- Jump cooldown/action lock.
- Pending duplicate action.
- Manual input grace.
- No hitbox/contact.
- Server rejection.
- Character respawn or role change.
- Module export mismatch.

## 11. Curved and flick shots

### 11.1 Curved shots

Curve assist:

- Uses `CurvedKicks.GetPower`.
- Returns signed `sign * scale * power`.
- Hooks `KickCore.LimitCurveChange`.
- Applies a 1.4 limit while charging.
- Backs off for manual input.

The exact ball spin/drag formulas are unavailable.

### 11.2 Keeper-aware curved aim

If a keeper is detected, target side changes opposite keeper side.

The solver aims:

1. A wide point.
2. A safe goal opening.
3. The opposite side from the keeper if lateral offset exceeds 0.75.

### 11.3 Flick shot

Flick shot:

- Picks fake side.
- Records real opposite side.
- Aims fake corner during fake phase.
- Aims real corner after the flip threshold.
- Hooks reticle and aim payload.

It does not create a server projectile named “flick shot.” It modifies aim and curve inputs.

## 12. Volley, header, lob, pass, and clear

### Volley

**VERIFIED:** `ShootClient.IsVolleyCharging` is checked.

**NOT VERIFIED:** volley launch physics or server shot type.

GK snapshot recognizes `VolleyUserId` and has a volley-depth safety/depth rule. It does not define a volley-specific GK plan.

### Header

**VERIFIED:** `ShootClient.IsHeadbuttCharge` is checked.

**NOT VERIFIED:** header projectile physics or server shot type.

Flick shot is disabled during a headbutt charge.

### Lob

**VERIFIED:** remote text `"Lob"` is treated as non-shot.

**NOT VERIFIED:** lob launch formula or lob-specific trajectory class.

A lofted ball is handled as a generic high/slow/long trajectory if it produces a goal crossing.

### Pass and clear

**VERIFIED:** remote text `"Pass"` or `"Clear"` clears the shot record when no `"Shot"` is present.

Owned passes/backpasses do not enter GK unowned-shot planning.

### Chip, ground, power

No source API or distinct state verifies chip, ground, or power shot classes.

- Low Y crossing can be called ground-like.
- High Y crossing can be called lob-like or high.
- Charge fraction can be called power-like.
- These remain trajectory variants unless deployed modules prove otherwise.

## 13. Data structure definitions

### 13.1 Actual `GKTrajectory`

```lua
{
    sequence,
    actionId,
    flight,
    radius,
    blocked,
}
```

Source: [`GKTrajectory`](/root/illegalSoccer/scripts/illegal.lua:2639).

### 13.2 Actual `GKSnapshot`

```lua
{
    character,
    root,
    humanoid,
    rootCF,
    velocity,
    movementVelocity,
    floorY,
    landed,
    airborne,
    jumpSpeed,
    gravity,
    state,
    world,
    at,
    readClock,
    sourceTrajectory,
    context,
    radius,
    ballId,
    flightKey,
    goalPosition,
    goalTime,
    eta,
}
```

Source: [`GKSnapshot`](/root/illegalSoccer/scripts/illegal.lua:2694).

### 13.3 Actual `GKPlan`

```lua
{
    kind,
    delay,
    name,
    token,
    choice,
    direction,
    origin,
    basis,
    queueDelay,
    contact = { time, miss, clearance },
    score,
    assist,
    useAssist,
}
```

Source: [`GKPlan`](/root/illegalSoccer/scripts/illegal.lua:3171).

### 13.4 Actual flick state

```lua
{
    active,
    phase,
    fakeSign,
    shotSign,
    goal,
    target,
    fakeTarget,
    startedAt,
    lastPayload,
    chargeInput,
    lastSide,
    streak,
}
```

Source: [`IS_FlickState`](/root/illegalSoccer/scripts/illegal.lua:666).

### 13.5 Not actual project structures

The following names are **not implemented**:

- `ShotSnapshot`
- `BallSnapshot`
- `ShotPrediction`
- `TrajectoryData`

## 14. Detection and failure matrix

| Situation | Detection | Prediction | GK response | Failure cases |
|---|---|---|---|---|
| Normal shot | charge remote, unowned ball | goal crossing + ETA | hold/jump/dive | stale state, no crossing |
| Partial charge | charge progress/release | generic ball physics | generic ETA/contact | exact velocity unavailable |
| Fast | short ETA/high velocity | urgent 5 ms sampling | 30 Hz urgent planner | budget, no contact |
| Slow | long ETA | normal 10 ms sampling | hold/delayed dive | outside dive window |
| High | Y and air receive | jump/jump-dive | aerial reach | cooldown, max-height miss |
| Low | low Y | ground receive | hold/low dive | ground hitbox miss |
| Left/right corner | lateral crossing | side dive | left/right candidate | wrong-side timing |
| Center | zero lateral crossing | hold/forward | hold/forward dive | late action |
| Curved | changing live state | live crossing | side/rear candidate | trajectory change after plan |
| Rebound | rested/changed physics | recompute | replan/no crossing | stale trajectory |
| Deflection | late position/velocity change | resample | replan | action already pending |
| Own goal | blocked team setting | own crossing fallback | hold/dive if enabled | own-goal disabled |
| Backpass | owner != nil | no shot prediction | no shot planning | possession state misread |
| Carrier | owner ID and carrier motion | carrier ball/contact | rush/cover | range/box/owner confirmation |
| Volley | volley lock/charge state | generic ball state | generic GK | exact volley physics unknown |
| Header | headbutt charge state | generic ball state | generic GK | exact header physics unknown |
| Lob | non-shot remote text | generic high crossing | jump/hold/dive | no lob-specific branch |

## 15. Testing and measured evidence

[`test_gk_physics.py`](/root/illegalSoccer/test_gk_physics.py) contains 23 named cases covering:

- Fast/slow direct shots.
- High/low and both corners.
- Curved trajectory.
- Rebound and late deflection.
- Sequential shots.
- Own goals and disabled own goals.
- Backpasses.
- Upper and lower corners.
- Stationary holds.
- Left/right dives.
- High jump and jump-dive.
- Unreachable shot.
- Fresh snapshot and duplicate suppression.
- Urgent contact validation.
- Stale dive lease.
- Position, obstacle, and recovery targets.
- Catch/rejection/no-response action observer.

Mock profile from the test harness:

- GKSnapshot approximately 0.90 ms.
- Urgent GKPlan approximately 0.65 ms.
- GKPosition approximately 0.015 ms.
- Snapshot fixture: 352 physics calls and 301 crossing samples.
- Planner fixture: 71 physics samples, 3 candidate constructions, 5 hitbox checks.

These are not Roblox runtime measurements.

The repository's existing suites pass:

- `test_gk.py`: 10 checks.
- `test_gk_physics.py`: 23 checks.
- `test_loader.lua`: 10 checks.
- Luau compilation.
- JSON validation.
- Diff whitespace checks.

## 16. Missing features and gaps

1. No deployed game modules are checked in, so exact physics APIs and values are unavailable.
2. No explicit shot snapshot or shot classifier.
3. No general landing prediction object.
4. No launch angle, acceleration, spin, drag, or coefficient fields.
5. No exact charge-to-velocity formula.
6. No exact volley/header launch mechanics.
7. No explicit rebound/deflection model.
8. No confirmed chip, ground, lob, power, or fast shot server classes.
9. No equipment/loadout integration or verified item modifiers.
10. No verified airborne repeat-jump support.
11. No server-confirmed save acceptance.
12. No live frame-time, raycast, module-cost, or network latency profile.

## 17. Proposed structures

These structures are **PROPOSED** and do not exist.

### 17.1 Proposed `BallSnapshot`

```lua
{
    Position,
    Velocity,
    Speed,
    Direction,
    Radius,
    Height,
    Acceleration,
    Spin,
    Curve,
    Gravity,
    MovementSequence,
    ActionId,
    FlightStartedAt,
    UpdatedAt,
    BallId,
    OwnerUserId,
    VolleyUserId,
    BlockedGoalTeamName,
    Mode,
}
```

### 17.2 Proposed `ShotSnapshot`

```lua
{
    Kind,
    ChargeFraction,
    ShotPower,
    LaunchPosition,
    LaunchVelocity,
    LaunchDirection,
    LaunchAngleRadians,
    Spin,
    CurvePower,
    FakeSide,
    RealSide,
    TriggeredAt,
    SourceCharacter,
    SourcePlayerUserId,
}
```

Optional fields must remain optional. The implementation should not invent unavailable server values.

### 17.3 Proposed `ShotPrediction`

```lua
{
    TrajectoryIdentity,
    Samples,
    LandingPosition,
    LandingTime,
    GoalCrossingPosition,
    GoalCrossingTime,
    ETA,
    OwnGoal,
    DeflectionCount,
    ReboundCount,
    PredictionConfidence,
    StaleAfter,
}
```

### 17.4 Proposed `TrajectoryData`

```lua
{
    SourceState,
    World,
    Timestamp,
    Horizon,
    SampleStep,
    Points = {
        { Time, Position, Velocity, Mode },
    },
    IsSettled,
}
```

The current `GKSampleFlight` only stores `{t, p}`. A future structure could store velocity and confidence if supplied by the actual physics module.

## 18. Concise summary

- **Normal charged shot:** verified generic charge/kick behavior; exact power and launch physics unavailable.
- **Curved shot:** verified signed curve hook and keeper-aware aim; exact curvature unavailable.
- **Flick shot:** verified fake-to-real aim sequence; not a separate server projectile class.a
- **Fast/slow:** observable ETA/velocity variants.
- **High/low:** observable Y/air receive/ground receive variants.
- **Center/corners/posts:** observable goal-relative crossing variants.
- **Close/long:** range and ETA variants.
- **Lob/pass/clear:** pass/lob/clear remote names are classified as non-shot categories.
- **Volley/header:** charge states are observable; exact physics and server classes are unavailable.
- **Chip/ground/power:** not verified as distinct server shot types.
- **Rebound/deflection:** live physics recalculation and trajectory identity only.
- **Own goal:** verified fallback controlled by blocked team and own-goal setting.
- **Backpass:** owner state prevents shot planning.
- **GK response:** hold, jump, forward/side/back dive, jump-dive, emergency dive, carrier rush, position and recovery.

**Final evidence constraint:** exact live ball physics, spin, drag, equipment effects, item modifiers, volley/header details, server saves, and real-frame response performance are not present in this repository and must not be claimed as confirmed game behavior.