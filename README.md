# illegalSoccer

The interface is in English. Features are controlled with on-screen toggles and buttons; keyboard shortcuts are disabled.

Launch the full script with `loadstring(game:HttpGet("https://i-arr.github.io/illegalSoccer/loader.lua"))()` or load `scripts/illegal.lua` directly. The `external/eazyuilib/eazyui.lua` URL is only a UI library and will not open the Illegal Soccer panel by itself.

The Striker tab's shot-placement and post-clearance controls tune keeper-aware predictive shots from Auto Intercept and keeper clears. **Flick Shot** remains available with a configurable fake side and streak limit. Curve Assist, One-tap Kick, and Perfect Charge have been removed.

**Auto Intercept** predicts an incoming ball's contact point and jump timing. After interception, it favors a keeper-aware goal shot inside the configurable shot range and otherwise kick-passes to the safest viable forward teammate, falling back to a goal-directed shot if no safe receiver is available. **Auto ball recovery** can move toward a predicted landing or rolling-ball intercept point after rebounds or missed attempts, while keyboard, gamepad, and touch movement take priority.

Movement options, including Infinite Stamina and Auto Dribble, are grouped in the Movement tab. Infinite Stamina applies when enabled and refreshes on character respawn rather than polling every second. Flick Shot has its own configurable same-side streak limit. Power boosts and unsavable-shot controls are not exposed because no supported game API for them was verified.

Auto GK derives goal depth from the goal part's horizontal dimensions, uses the ball or defended side to orient the goal for match and practice positions, and briefly factors measured horizontal momentum into its prediction after a dive.

The script fetches its UI library with `game:HttpGet`, then tries common executor request APIs if that fails. `CreateWindow` remains a direct call because wrapping this yielding UI startup call in `pcall` can prevent startup in some executors.

The main window opens before feature initialization and shows a startup status. If it stays on the startup message, check the executor console; that indicates initialization stopped before the features finished loading.

Lifecycle and server callbacks are stored on shared state to reduce top-level local-register usage for executor compilers with stricter limits.

Game modules are loaded with a protected direct `require` attempt followed by an asynchronous fallback. Missing or incompatible modules are reported by name and path in the executor console.
