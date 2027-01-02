# illegalSoccer

The interface is in English. Features use on-screen controls, with Z for Auto Dribble, X for Flick Shot, and G for Auto GK by default.

Launch the full script with `loadstring(game:HttpGet("https://i-arr.github.io/illegalSoccer/loader.lua"))()` or load `scripts/illegal.lua` directly. The `external/eazyuilib/eazyui.lua` URL is only a UI library and will not open the Illegal Soccer panel by itself.

The Striker tab includes **Curve Assist** with preferred side, random side/strength, and near-goal settings, plus **Flick Shot** with fake-side controls. Infinite Stamina and Auto Dribble are also in this tab.

The **Visuals** tab contains Goal ESP. Main is kept minimal and shows the developer and UI-library credits.

Infinite Stamina applies when enabled and refreshes on character respawn rather than polling every second. Curve and Flick side repetition use a fixed two-shot limit. Power boosts and unsavable-shot controls are not exposed because no supported game API for them was verified.

Auto GK derives goal depth from the goal part's horizontal dimensions, uses the ball or defended side to orient the goal for match and practice positions, and briefly factors measured horizontal momentum into its prediction after a dive. **Silent GK Mode** hides the local dive presentation while leaving save prediction and action sending enabled.

The script fetches its UI library with `game:HttpGet`, then tries common executor request APIs if that fails. `CreateWindow` remains a direct call because wrapping this yielding UI startup call in `pcall` can prevent startup in some executors.

The main window opens before feature initialization and shows a startup status. If it stays on the startup message, check the executor console; that indicates initialization stopped before the features finished loading.

Lifecycle and server callbacks are stored on shared state to reduce top-level local-register usage for executor compilers with stricter limits.

Game modules are loaded with a protected direct `require` attempt followed by an asynchronous fallback. Missing or incompatible modules are reported by name and path in the executor console.
