# Shot and Kick Upgrade Report

**Project:** Illegal Soccer / Streak

**Source release:** 1.9.25

**Implementation scope:** [`scripts/illegal.lua`](./scripts/illegal.lua), [`scripts.json`](./scripts.json), [`test_shot_kick.py`](./test_shot_kick.py), and existing GK/loader suites.

## 1. Existing Shot/Kick architecture

The existing source separates shot and kick behavior into:

- **Charge detection:** `IS_LocalCharging` calls `ShootClient.IsCharging` and optionally rejects forced-clear charging.
- **Curve assistance:** `IS_CurvePower`, `IS_RollCurve`, `IS_CurveTarget`, and `KickCore.LimitCurveChange`.
- **Flick shot:** fake/real corner aim sessions in `IS_FlickState`, with hooks on Aim, Reticle, ShootClient, and KickCore.
- **Goal aim:** tutorial/practice/match goal resolution and goal-aware curve aim.
- **Incoming kick detection:** `IS_ConnectAttackWatch` listens for kick-charge, kick-release, kick-cancel, and tackle remotes.
- **Threat evaluation:** `IS_KickThreat` evaluates opponent distance, facing direction, record age, and release flight time.
- **Streak integration:** `IS_DribbleTick` checks threats and issues the existing Dribble input through `Modules.Gameplay.Controls`.
- **Cooldown protection:** availability, cooldown, duplicate-root/kind, scan, and fire-gap guards remain in `IS_DribbleTick`.
- **Volley/header exclusion:** Flick shot rejects `ShootClient.IsVolleyCharging` and `ShootClient.IsHeadbuttCharge`.
- **Ball recovery:** existing GK and Dribble state tracking remain separate from shot execution.

The source does not own exact projectile launch physics. Those values remain in the unavailable deployed Roblox modules.

## 2. Identified weaknesses

The audit found that `IS_ConnectAttackWatch` classified remote strings, but it did not retain:

- A direction from charge/release packet arguments.
- A shot kind other than inferred remote text.
- A normalized charge/power fraction when a supported packet table or numeric value exposed it.
- A valid ball-contact check for incoming kick threat evaluation.

As a result, `IS_KickThreat` could fall back to attacker `LookVector` and classify a remote kick even when the ball was outside the expected contact range.

Other limits found and preserved rather than guessed:

- The deployed module has no explicit precision-shot, ground-shot, aerial-shot, power-shot, or quick-release API.
- Exact ball contact and projectile output remain unavailable.
- Charge-to-launch power mapping is controlled by deployed `KickCore` and `CurvedKicks`.
- Flick shot is verified as aim/curve input modification, not as a separate server projectile class.
- The repository cannot verify server save, ball, animation, or remote acceptance in live Roblox.

## 3. Features upgraded

### 3.1 Incoming kick metadata

Added verified packet parsing helpers:

- `IS_KickDirectionArg`
- `IS_KickKindArg`
- `IS_KickPowerArg`
- `IS_RecordKickPacket`

These helpers accept only:

- Unit or non-zero `Vector3` values.
- Table fields `Direction`, `AimDirection`, `ShotDirection`.
- Recognized kind fields `Kind`, `ShotKind`, `Action`, `Type`.
- Recognized kind strings `Shot`, `Volley`, `Header`, `Lob`, `Pass`, `Clear`.
- 0–1 numeric/table charge or power fields.

The release and charge branches now merge packet metadata into `IS_Kicks[character]` instead of storing only record age and release time.

### 3.2 Shot classification priority

If a packet contains both a non-shot label and `Shot`, `Shot` takes priority. This prevents a mixed packet from being dropped by the first pass/lob/clear label.

Volley and Header are recognized for metadata, but the Flick Shot feature continues to reject those charge states.

### 3.3 Packet direction

Charge and release packets now update the recorded kick direction when they expose a valid flat direction. Existing attacker `LookVector` fallback remains as the compatibility fallback.

### 3.4 Valid ball-contact guard

`IS_KickThreat` now verifies the character root and, when `Renderer.GetPosition` is available, rejects a threat if the flat ball/root gap exceeds `KickRange` (24 units).

This is a guard against invalid or stale incoming-kick records. It does not invent a ball-contact API or assume exact server contact geometry.

### 3.5 Flick targeting refresh

Flick target refresh now occurs once every 50 ms rather than only when goal/targets become missing. It still:

- Reuses the existing fake/real side state.
- Re-resolves the attacking goal.
- Recomputes goal corners.
- Preserves manual curve input precedence.

### 3.6 Streak compatibility

The existing Streak/Auto Dribble workflow remains unchanged:

- Threat scan remains at the existing 8 ms cadence.
- Dribble availability and cooldown checks remain.
- The duplicate threat root/kind guard remains.
- The 0.35-second fire gap remains.
- Manual charging continues to prevent Auto Dribble.
- Ragdoll, keeper, dodge, and cooldown checks remain.

The upgraded parser improves the quality of kick-threat metadata without adding a new remote or replacing the existing input action.

### 3.7 Register compatibility

To preserve the executor's 200-local-register constraint, the adaptive GK and kick packet helpers are attached to existing `GK` and `IS_Shared` tables instead of expanding the top-level local namespace. Luau compilation passed after this change.

## 4. New features implemented

The following features exist in source and are tested:

1. Packet-level shot/kick kind metadata.
2. Packet-level aim/direction metadata.
3. Packet-level normalized charge/power metadata.
4. Mixed Label/Shot priority.
5. Ball-position contact-range validation.
6. 50 ms flick target refresh.
7. Existing charge/release cancellation preservation.

No precision, power-shot, ground-shot, aerial-shot, quick-release, or server-physics feature was invented. The project only modifies features backed by existing APIs.

## 5. Files modified

- [`scripts/illegal.lua`](./scripts/illegal.lua)
  - Added kick packet direction/kind/power helpers.
  - Improved kick record and remote classification handling.
  - Added ball-position validity guard to `IS_KickThreat`.
  - Added periodic Flick Shot target refresh.
  - Updated source version to 1.9.23.
- [`scripts.json`](./scripts.json)
  - Updated manifest version to 1.9.23.
- [`test_shot_kick.py`](./test_shot_kick.py)
  - Added deterministic packet and incoming-kick tests.
- [`SHOT_KICK_REPORT.md`](./SHOT_KICK_REPORT.md)
  - Added this implementation report.

## 6. Test coverage

### 6.1 New deterministic tests

`test_shot_kick.py` covers:

- Flat `Vector3` direction normalization.
- Table-based direction extraction.
- Recognized Shot, Volley, Header, Lob, Pass, and Clear kinds.
- Unknown kick-kind rejection.
- Mixed Pass/Shot priority.
- 0–1 charge/power extraction.
- Out-of-range power rejection.
- Kick record metadata merge.
- Flick flip timing against KickCore constants.
- Stale/distant/invalid ball-contact kick rejection.
- Valid release detection.
- Released-kick flight expiry.

### 6.2 Existing tests

Before and after this upgrade, the existing suites were run:

- `test_gk.py`: 10 passed.
- `test_gk_physics.py`: 27 passed.
- `test_loader.lua`: 10 passed.
- Luau compilation passed.
- JSON manifest validation passed.
- Diff formatting passed.

The new shot/kick suite passes 7 named test sections.

## 7. Performance comparison

### Before

- Kick packet classification iterated remote arguments and stored no explicit direction/power/kind metadata.
- Kick threats fell back to attacker facing only.
- Flick targets refreshed only when missing.
- Existing GK host/mock profile remained about 0.614 ms for urgent planner and 1.060 ms for snapshot in the prior local run.

### After

- Kick parsing adds bounded argument/table scans only on charge/release events.
- No remote call is added.
- No repeated contact raycast or continuous physics loop is added.
- Flick targets refresh every 50 ms while actively charging.
- The existing Dribble scan remains at 8 ms.
- The full existing GK suite still passes with no performance regression observed in the host harness.
- Final local GK mock profile: snapshot about 1.031 ms, urgent planner about 0.631 ms, and position about 0.012 ms.

No live Roblox CPU, network, frame, or remote-latency benchmark is available.

## 8. Remaining limitations

- Exact deployed KickCore/CurvedKicks shot power mapping is unavailable.
- Exact ball-contact geometry and server ball/animation result are unavailable.
- Volley and header mechanics are detected only as charge states.
- Ground, aerial, precision, power, and quick-release behavior is not implemented as separate server mechanics.
- The parser can only use metadata the deployed remotes actually provide.
- Numeric remote arguments cannot be reliably distinguished from charge fractions or unrelated numbers; the source therefore accepts normalized 0–1 numeric values only.
- Live repeated-input behavior, Streak animations, and server compatibility require Roblox runtime testing.
- Live save and kick acceptance are not confirmed by mock tests.
