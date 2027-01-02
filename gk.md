# Goalkeeper (Auto GK) Structure

This document describes the goalkeeper subsystem in [`scripts/illegal.lua`](./scripts/illegal.lua). The source is authoritative for implementation details and tuning values.

## Adaptive full-goal coverage update

The current source adds a goal-relative placement classifier and calibrated threat metrics to `GKSnapshot`:

- `GKPlacement` divides actual goal-relative width and height into the nine requested zones using ball-radius-adjusted half-width and half-height.
- `GKAssess` calculates `DangerScore`, `PlacementDifficulty`, `ReactionUrgency`, `SaveFeasibility`, curvature estimate, and keeper state.
- `GKKeeperAssessment` reports whether the local verified keeper exists, position, orientation, movement direction, diving/jump/recovery state, distance from ball, and distance from goal.
- `GKStabilizePlan` suppresses left/right dive switching within a short grace period unless the trajectory/zone changes.
- `GKDebugUpdate` optionally draws the crossing point and a beam to the current ball, with a BillboardGui showing zone/action/scores/ETA/keeper state/rejection reason.

These metrics are estimates, not live save probabilities. `DangerScore` combines placement difficulty, speed, urgency, and missed-save uncertainty; it does not claim that a probability is actual.

## Entry points and lifecycle

- [`GK`](./scripts/illegal.lua#L1926) stores the enabled state, lazy-load status, and load error.
- [`GKSetEnabled`](./scripts/illegal.lua#L4460) is called by the Auto GK UI toggle. Enabling lazy-loads goalkeeper modules; a load/API failure turns the feature back off and reports the error. Disabling releases owned movement, jump, and dive state.
- [`GKLoad`](./scripts/illegal.lua#L2276) loads goalkeeper-specific modules on demand into `GKM`.
- [`GKTick`](./scripts/illegal.lua#L4265) is the main update loop, called from `Heartbeat` at [line 4673](./scripts/illegal.lua#L4673).
- [`GKReapplyMove`](./scripts/illegal.lua#L4209) reapplies script-owned movement during `RenderStepped` and `PreSimulation`, unless a manual input or dive takes priority.
- [`GKReleaseAll`](./scripts/illegal.lua#L2452) clears movement ownership, jump state, active motion/lock state, cached plans, and positioning state. It is also used when the player stops being the keeper or the script unloads.

The feature is off by default. The main game modules and the goalkeeper-specific modules are separate load groups; GK modules are not required unless Auto GK is enabled.

## Runtime data

- `GKM` is the cache of modules used by the goalkeeper.
- `GKS` stores transient runtime state: action and planning deadlines, current dive/jump, movement ownership, manual-input grace periods, pending remote action, rush target, cover target, obstacle detour, and cached frames.
- `GKCfg` contains planner, movement, rush, timing, and safety tunables. UI controls update a small subset; most tuning values are internal constants.
- `GK_RP` and `GK_BarrierRP` are raycast filters for obstacle/path checks and barricade-depth checks.
- `GK_SafeDepth` and `GK_Excl` cache barricade depth and raycast exclusions.

### Lazy-loaded module paths

`GKLoad` requires modules through the shared module loader. It stops at the first missing module and stores its path in `GK.Detail`.

| Group | Module paths |
| --- | --- |
| Dive actions | `Modules.Actions.GoalkeeperDive`, `Modules.Actions.GoalkeeperDiveAssist`, `Modules.Actions.ActionCommands`, `Modules.Actions.ActionRemoteProtocol`, `Modules.Actions.ActionLocks`, `Modules.Actions.GoalkeeperActions` |
| Ball and contact prediction | `Modules.Ball.Physics`, `Modules.Gameplay.HitboxSettings`, `Modules.Gameplay.GoalkeeperPrediction` |
| Match and actors | `Modules.Gameplay.MatchSettings`, `Modules.Characters.CharacterControllers`, `Modules.Characters.Grounding`, `Modules.Characters.Ragdoll`, `Modules.Characters.Actors`, `Modules.Characters.CharacterMotion` |
| Client/game state | `Client.Gameplay.Ball.Renderer`, `Client.Gameplay.ActorTeams`, `Client.Gameplay.PracticeSession`, `Client.Gameplay.Player.Movement`, `Client.Gameplay.Actions.GoalkeeperDivePresentation`, `Client.Gameplay.Actions.SlideTackleInput`, `Client.Gameplay.Actions.Dodge`, `Client.Gameplay.KickoffFreeze`, `Client.Gameplay.Replay.GoalReplay`, `Client.Player.CharacterMotionSmoothing`, `Client.Gameplay.Player.GoalkeeperRole` |

## Decision and execution flow

1. **Validate player state.** `GKTick` requires Auto GK to be enabled and loaded, a living character, and goalkeeper status. It releases owned state when the character becomes invalid or the player leaves the keeper role. It also respects action locks, ragdoll/suspension, round transitions, manual slides/dodges, and active dives.
2. **Read ball ownership.**
   - When another player owns the ball, GK may evaluate an opponent carrier rush, then position for pre-shot coverage or an outside-angle redirect.
   - When the local player owns it, automatic goalkeeper movement stops.
   - When the ball is unowned, GK snapshots the authoritative ball state and runs the shot planner. This ownership gate avoids treating an owned teammate backpass as a free-shot dive.
3. **Build a shot snapshot.** [`GKSnapshot`](./scripts/illegal.lua#L2694) verifies ownership, reads authoritative ball physics and smoothed server time, resolves the defended goal, and predicts a goal crossing. It also handles own-goal rules, a sampled own-crossing fallback, and a near-goal approach fallback. The snapshot includes the ball trajectory identity, keeper movement/jump state, goal context, and estimated time to crossing.
4. **Plan a response.** [`GKPlan`](./scripts/illegal.lua#L3171) samples the predicted ball flight and tests a hold, a high jump, immediate dives, and delayed dives in permitted directions. Hitbox/contact checks estimate save time, miss distance, and clearance. Candidate scoring favors a safe hold when possible, then compares dive direction, delay, jump cost, and contact quality. Planning has a time budget and a faster urgent mode for near shots.
5. **Revalidate and execute.** [`GKRequestDive`](./scripts/illegal.lua#L3335) takes a fresh snapshot, verifies the trajectory and target goal are still current, checks action locks/cooldowns and contact again, then locks movement, runs the dive controller, builds and sends the action command, and records the pending action. Emergency dives may bypass the path detour check, but still require a fresh predicted hitbox/contact; actions without feasible contact are rejected. Jump plans use [`GKRequestJump`](./scripts/illegal.lua#L3504); jump-dive plans retain a follow-up which [`GKRequestJumpFollowup`](./scripts/illegal.lua#L3590) delays until observed takeoff, then sends through the same fresh dive validation. `GKUpdateJump` estimates takeoff queue delay.
6. **Position between actions.** [`GKPosition`](./scripts/illegal.lua#L3754) selects a home, predicted-shot, carrier-cover, or barricade-escape target. It smooths targets and movement, clamps targets against obstacles, and computes detours. `GKUnstick` detects stalled movement and tries alternate clear directions.

### Carrier rush

[`GKTryRush`](./scripts/illegal.lua#L4041) checks the opponent ball owner, team/keeper roles, carrier-to-ball distance, carrier movement, goal-box bounds, and configured range. [`GKRushPlan`](./scripts/illegal.lua#L3984) evaluates dive directions against carrier contact and path clearance before committing. A short repeated-owner confirmation prevents a single transient ownership read from triggering a rush.

### Goal and trajectory geometry

`GKContext` resolves the defended goal from practice state or the player’s team, and establishes forward/right axes. `GKGoalHalfWidth`, `GKGoalHalfHeight`, and `GK.IsGoalCrossing` handle oriented goal bounds. `GKOwnCrossing` samples physics as a fallback for a potential own-goal crossing. Barricade-depth and raycast helpers inform safe positioning and path checks.

## Safety, input, and presentation

- **Manual movement first:** when enabled, WASD input pauses script positioning and returns movement control to the player.
- **Manual action grace:** E, Space, or Q input pauses GK actions briefly and stops owned positioning movement. These are gameplay-input overrides, not feature-toggle hotkeys.
- **Abnormal airborne guard:** `GKIsAbnormallyAirborne` blocks jump planning when the keeper is excessively high/ascending, preventing unwanted flying jumps.
- **Trajectory freshness:** plans are discarded or recomputed if the ball’s movement sequence/action/flight changes or the goal context changes.
- **Remote feedback:** [`GKConnectObservers`](./scripts/illegal.lua#L4160) watches ball state and tackle rejection events when available. Rejections clear the current action and honor the server cooldown.
- **Silent GK:** `GKCfg.silentPresentation` skips only the local `Presentation.Play` call when a dive is sent; prediction and server save actions remain active.

## UI controls

The Auto GK controls are defined near [line 4885](./scripts/illegal.lua#L4885):

- **Auto GK:** enables the subsystem; default off.
- **Silent GK Mode:** suppresses local dive presentation; default off.
- **Rush Carrier:** enables carrier rush; default on.
- **Rush Range:** adjusts the rush distance and derived close range.
- **Auto Position:** enables positioning and pre-shot cover together.
- **Manual movement first:** lets player movement input take priority; default on.

There are no keyboard toggles for Auto GK. The keyboard inputs above only preserve manual gameplay control.

## Supported action and positioning matrix

| Capability | Source-supported behavior | Limits |
| --- | --- | --- |
| Standing/hold save | Uses standing/air receive hitboxes and can prefer a sufficiently clear stationary interception. | Depends on deployed hitbox/contact module behavior. |
| High jump | Uses current Humanoid `JumpPower` or `JumpHeight`, gravity, grounding, cooldown, and predicted contact. | Starts only while landed; airborne jump initiation is not supported by this path. |
| Dive | Tests forward, left/right, and forward-diagonal directions; automatic mode may add back and back-diagonal directions for passed, high, overhead, or urgent balls. | Filter settings can restrict directions; only the configured set is evaluated. |
| Jump then dive | Evaluated when `jumpDive` is enabled; retained follow-up waits for observed takeoff and is revalidated before dispatch. | Requires both actions and their timing to be supported by deployed modules. |
| Emergency dive | Uses the normal fresh trajectory and contact validation; urgency may bypass obstacle detouring only. | Cannot execute without predicted contact before the goal buffer. |
| Carrier rush | Uses the role-dive action after repeated owner confirmation, contact/path checks, and range/box restrictions. | Opponent carrier action; not a shot trajectory response. |
| Recovery/positioning | Supports home, shot-crossing alignment, carrier cover/redirect, barricade escape, and unstick movement. | No separate user-selectable near-post/far-post or aggressive/defensive mode exists. Coverage is inferred from goal-relative coordinates. |

Shot directions and approach positions are handled through goal-oriented coordinates, the live physics prediction, and candidate contact checks; the source does not define an exhaustive set of named shot zones or guarantee a save for every trajectory.

## Equipment and item verification

- No goalkeeper inventory, loadout, or equipment module/API appears in the local GK module list or source.
- The planner reads live Humanoid jump power/height and workspace gravity, dive constants, hitbox dimensions, ball radius, and optional dive-assist output. It does not associate these values with named items or verify their source.
- The repository includes a separate `Modules.Items.BarricadeStrikes` path used to discover obstacle-boundary parts; it provides no verified goalkeeper equipment/effect contract.
- Roblox client modules are not present locally, so item names/effects and whether equipment modifiers are reflected in the sampled runtime values cannot be established. No item-specific reach, speed, jump, or cooldown changes were added.

## Audit findings

The following are confirmed from the local source and were addressed:

- **Manual movement was not consistently authoritative.** Shot planning, dive execution, and jump execution could proceed while movement input was active. Manual movement is now checked before planning and again around action validation/dispatch.
- **A stale-frame grace period could renew itself.** The gap-hold bridge refreshed the source frame timestamp, allowing repeated stale-frame reuse. The bridge now retains the original timestamp and expires against it.
- **Blocked movement could remain active.** Several blocked/manual states returned without releasing Auto GK's owned move command. Those exits now stop the command.
- **Jump could rely on an old plan after a failed fresh read.** Jump execution now requires a fresh snapshot, matching character/trajectory/goal, and a final safety check.
- **Rush could select an unverified fallback.** Rush now requires predicted contact and a clear path; no alignment-only or contact-free fallback is accepted.
- **Planner work could exceed its intended time budget.** Flight sampling and candidate generation now observe a bounded budget, with urgent shots using fewer delayed candidates.
- **Action/lifecycle state could outlive its context.** Dive leases are generation-checked, character replacement releases old state, and pending actions expire to prevent stale callbacks or duplicate actions from persisting indefinitely.
- **Lazy loading did not validate API compatibility.** All 26 module paths are now loaded in deterministic order. Required exports and key data shapes for the core module interfaces are checked before Auto GK is marked loaded; some optional/presentation interfaces are not individually validated. Runtime safety-check failures fail closed, and unhandled GK callback errors stop the feature with a notification.
- **Own-goal-disabled fallback paths bypassed the setting.** The authoritative crossing prediction was skipped when own goals were disabled, but the sampled own-crossing and near-goal approach fallbacks could still classify that trajectory as a save threat. Both fallback paths now honor the same setting.
- **Fast rising shots could suppress jump candidates.** `GKPlan` gated jumping on the ball's current height and lateral distance from the keeper, even when the predicted trajectory entered jump reach near the goal. Those prefilters are removed; grounded/cooldown/action prerequisites remain, and the production contact evaluator must find an actual interception before a jump is selected.
- **A jump-dive plan did not retain its dive.** `GKRequestJump` previously sent only the jump and discarded the selected follow-up direction/delay. It now stores that intent, waits for observed takeoff and the planned relative delay, checks the same trajectory/goal, then uses `GKRequestDive` for fresh snapshot, contact, lock, and protocol validation.
- **Emergency dives could skip physical contact validation.** The emergency path passed `force = true`, bypassing both hitbox/contact inspection and path clearance. It now bypasses only path detouring; fresh contact inspection remains mandatory, preventing dispatch when no feasible interception is predicted.

These are code-path findings, not live-game reproduction results. In particular, action requests are still confirmed only through the local protocol response and available rejection observers; without the server/runtime, actual save acceptance cannot be established here.

## Dependency verification

- The local source lists 26 lazy-loaded modules and their use sites. The implementation checks required methods and key constants/hitbox data for core dependencies before marking Auto GK loaded; this is not a full semantic contract test of every module.
- The actual Roblox `ReplicatedStorage` and client module implementations are not in this repository. Their current existence, exact exports, argument contracts, and compatibility with the deployed game build could not be independently verified.
- Runtime validation checks the observed interfaces; it cannot prove deeper semantics or server behavior.

## Performance and remaining audit risks

- Planner CPU work now has an elapsed-time budget, samples less work for urgent shots, and checks the budget during flight sampling and candidate generation.
- The planner still performs flight/contact/path evaluation on replanning ticks; trajectory caching and profiling in a live match remain follow-up work. No measured frame-time or allocation profile is available here.
- A final local mock run measured `GKSnapshot` at about 1.06 ms with 352 physics-state calls (301 prediction samples); the fixture's prediction mock samples every 5 ms, while production `GKOwnCrossing` samples every 30 ms. This exposes repeated state queries in the snapshot path, but does not establish their cost with the deployed physics module.
- The same mock run measured urgent `GKPlan` at about 0.614 ms, with 71 physics-state samples, 3 candidate constructions, and 5 mocked hitbox inspections. The planner itself issued no raycasts in this path. A mocked `GKPosition` path check took about 0.012 ms and issued one stubbed path query plus one stubbed detour call; neither is a live raycast measurement.
- Goal orientation, server-time freshness, own-goal handling, rebounds/deflections, and hitbox geometry have source-level guards and logic, but their accuracy across real match states has not been demonstrated with Roblox's physics/module implementations.
- Obstacle avoidance, barricade detection, home/pre-shot/carrier positioning, and rush recovery have not been exercised in a live field. They remain gameplay validation items rather than confirmed regressions.

## Reaction timing

`GKTick` is connected to `Heartbeat`. Its normal planning deadline uses `planRate = 12` (about 83 ms between plan opportunities); when ETA is within `urgentWindow = 0.55` seconds, it uses `urgentRate = 30` (about 33 ms). Ball movement/removal observer events set `nextPlanAt = 0`, so the next Heartbeat can replan without waiting for the normal deadline; the observer does not run planning directly. Delayed `DIVE` and `JUMP_DIVE` plans also set the next deadline to their planned action time, avoiding an extra normal-rate wait before a jump-dive follow-up. The deterministic deadline fixture moves a 50 ms planned follow-up from the normal 83 ms deadline to 50 ms (about 33 ms earlier by scheduling calculation); this is not a measured in-game latency. Immediate execution then takes a new snapshot and rechecks contact before dispatch, intentionally trading repeated prediction work for freshness. The observed mock timing numbers above do not include Roblox scheduling, actual module execution, remote transit, or server response.

## Regression tests and coverage

`test_gk.py` extracts and executes selected production Luau functions with mocked interfaces. It covers manual movement gating for planning/dive/jump, fresh-snapshot requirements, blocked-movement cleanup, stale gap-hold expiry, character replacement cleanup, pending-action expiry, fail-closed safety API errors, and invalid module exports. `test_gk_physics.py` currently runs 27 deterministic snapshot/planner/position/action cases. `test_loader.lua` covers the shared HTTP/module loader.

`test_gk_physics.py` runs the production snapshot, flight sampler, planner, positioning function, jump/dive requests, and remote observer against deterministic fixture trajectories and mocked Roblox modules. It covers fast/slow shots, rapid high rises, crossbar and upper-corner shots, very short ETA, high vertical velocity, upper/lower lateral corners, curved motion, rebounds, late deflections, different approach angles, sequential shots, own goals and disabled own goals, teammate backpasses, hold/jump/jump-dive/dive choices, no-feasible-contact behavior, home/post/carrier/recovery positioning, obstacle detours, fresh/duplicate requests, stale dive leases, rejection cooldowns, and delayed/no responses.

The planner tests use a simplified mocked hitbox/contact evaluator; this validates candidate selection flow but not the game's true hitbox semantics. Position tests stub collision/raycast results. The suite does not simulate actual Roblox ball physics, role/round transitions, respawns under engine scheduling, rush contacts, network latency distributions, or server save outcomes. Jump requests still require the keeper to be landed; whether the deployed Movement module supports a new jump while airborne could not be verified. Full gameplay accuracy and frame-time/allocation profiling remain unverified until the game interfaces are available.

## Prioritized follow-up

1. Run the GK load/API checks against the current deployed 26 modules and resolve any legitimate interface differences.
2. Add deterministic fixtures for ball trajectories and goal crossings, including rebounds, deflections, own-goals, and backpasses.
3. Exercise server acceptance/rejection, action locks, role/round changes, and respawn cleanup in a Roblox test environment.
4. Profile planner CPU time and allocations in a live match before considering trajectory caching or further optimization.

## Full-goal coverage matrix

The following matrix is the deterministic coverage contract for mocked goal geometry. It distinguishes tested mock behavior from live gameplay.

| Zone | Shot direction | Keeper positions | Interception directions | Deterministic status |
| --- | --- | --- | --- | --- |
| TOP_LEFT | upper-left crossing | center/left/right movement, diving/recovery | JUMP, JUMP_DIVE, DIVE_LEFT, DIVE_BACK | Mock planner/snapshot covered |
| TOP_CENTER | upper-center crossing | center/left/right movement | JUMP, JUMP_DIVE, DIVE_FORWARD | Mock snapshot/planner covered |
| TOP_RIGHT | upper-right crossing | center/left/right movement, diving/recovery | JUMP, JUMP_DIVE, DIVE_RIGHT, DIVE_BACK | Mock planner/snapshot covered |
| MIDDLE_LEFT | side-left crossing | left/right movement | HOLD, DIVE_LEFT, DIVE_LEFT_FORWARD | Mock planner/snapshot covered |
| CENTER | central crossing | center/left/right movement | HOLD, DIVE_FORWARD, JUMP | Mock hold/snapshot covered |
| MIDDLE_RIGHT | side-right crossing | left/right movement | HOLD, DIVE_RIGHT, DIVE_RIGHT_FORWARD | Mock planner/snapshot covered |
| BOTTOM_LEFT | low-left crossing | center/left/right movement | DIVE_LEFT, DIVE_LEFT_FORWARD, HOLD | Mock snapshot/planner covered |
| BOTTOM_CENTER | low-center crossing | center/left/right movement | HOLD, DIVE_FORWARD | Mock snapshot covered |
| BOTTOM_RIGHT | low-right crossing | center/left/right movement | DIVE_RIGHT, DIVE_RIGHT_FORWARD, HOLD | Mock snapshot/planner covered |

The matrix is not a claim of live 360-degree success. Roblox module hitbox semantics, true goalie reach, server rejections, and network latency remain external validation requirements.

## Implementation report

### Confirmed source improvements

- Added goal-radius-aware nine-zone placement classification to `GKSnapshot`.
- Added placement difficulty, reaction urgency, danger estimate, save-feasibility estimate, curvature estimate, and keeper-state assessment.
- Added adaptive top/bottom threat depth adjustment to `GKPosition`.
- Added short-grace dive-direction stabilization to reduce left/right oscillation.
- Added optional GK debug overlay and trajectory beam.
- Preserved fresh-snapshot validation, manual movement priority, action cooldown/lock handling, and server rejection handling.

### Before/after performance

The latest mock profile:

- Snapshot: approximately 1.06 ms in a host harness.
- Urgent planner: approximately 0.614 ms.
- Position: approximately 0.012 ms.

The placement and assessment changes add no full goal-raycast sweep or persistent per-frame allocation in the normal snapshot path. Debug mode creates one persistent crossing part, point attachment, origin attachment, beam, and BillboardGui only on first use.

### Test results

`test_gk.py` passed 10 checks. `test_gk_physics.py` currently passes 27 checks, including nine-zone classification, danger metrics, keeper left/right/diving/recovery state, and dive-switch stabilization. `test_loader.lua` passed 10 checks. Luau compilation and JSON validation passed.
