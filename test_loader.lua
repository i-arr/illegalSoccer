-- Fake executor test harness for loader.lua Fetch function
-- Tests: no globals, only request, only http_request, both, game:HttpGet only

local passed = 0
local failed = 0

local function test(name, fn)
    local ok, err = pcall(fn)
    if ok then
        print("[PASS] " .. name)
        passed = passed + 1
    else
        print("[FAIL] " .. name .. " => " .. tostring(err))
        failed = failed + 1
    end
end

-- Minimal stubs
local function makeTick() return 1000 end

local function makeGame(httpGetResult)
    return {
        PlaceId = 126987974021910,
        GameId = 0,
        HttpGet = function(self, url)
            if httpGetResult == "error" then error("HttpGet failed") end
            return httpGetResult or ""
        end,
        GetService = function(self, name)
            if name == "HttpService" then
                return {
                    JSONDecode = function(self, raw)
                        -- minimal JSON decode for scripts.json shape
                        -- just return a hardcoded table matching our scripts.json
                        return {
                            scripts = {
                                {
                                    id = "is",
                                    name = "Illegal Soccer",
                                    game = "Illegal Soccer",
                                    placeIds = { "126987974021910", "102433846300648" },
                                    version = "1.9.5",
                                    available = true,
                                    loadstring = "loadstring(game:HttpGet('https://i-arr.github.io/illegalSoccer/scripts/illegal.lua'))()",
                                }
                            }
                        }
                    end
                }
            end
            return {}
        end,
    }
end

-- Extract just the Fetch function from loader by rebuilding it inline
local function makeFetch(gameObj, requestFn, httpRequestFn, envRequest, envHttpRequest)
    local RawHttpGet = gameObj.HttpGet

    -- inject globals selectively
    local _request = requestFn
    local _http_request = httpRequestFn

    local env = { request = envRequest, http_request = envHttpRequest }

    return function(url)
        local errors = {}
        if RawHttpGet then
            local ok, res = pcall(RawHttpGet, gameObj, url)
            if ok and type(res) == "string" and #res > 0 then
                return res
            end
            errors[#errors + 1] = "game:HttpGet: " .. tostring(res)
        end
        local ok2, res2 = pcall(function() return gameObj:HttpGet(url) end)
        if ok2 and type(res2) == "string" and #res2 > 0 then
            return res2
        end
        errors[#errors + 1] = "game:HttpGet: " .. tostring(res2)

        local requests = {}
        local function addRequest(fn)
            if type(fn) ~= "function" then return end
            for _, existing in ipairs(requests) do
                if existing == fn then return end
            end
            requests[#requests + 1] = fn
        end
        -- THE FIX: pcall around bare globals
        pcall(function() addRequest(_request) end)
        pcall(function() addRequest(_http_request) end)
        addRequest(env.request)
        addRequest(env.http_request)

        for _, requestFn2 in ipairs(requests) do
            local requestOk, response = pcall(requestFn2, { Url = url, Method = "GET" })
            if requestOk then
                if type(response) == "string" and #response > 0 then return response end
                if type(response) == "table" then
                    local status = tonumber(response.StatusCode or response.Status)
                    local body = response.Body
                    if type(body) == "string" and #body > 0 and response.Success ~= false
                        and (not status or (status >= 200 and status < 300)) then
                        return body
                    end
                    errors[#errors + 1] = "request API returned status " .. tostring(status or response.Success)
                end
            else
                errors[#errors + 1] = "request API: " .. tostring(response)
            end
        end
        return nil, table.concat(errors, "; ")
    end
end

local FAKE_JSON = '{"scripts":[{"id":"is","name":"Illegal Soccer","available":true,"placeIds":["126987974021910"],"loadstring":"loadstring(game:HttpGet(\'https://i-arr.github.io/illegalSoccer/scripts/illegal.lua\'))()"}]}'

-- 1. game:HttpGet works fine
test("HttpGet succeeds", function()
    local game = makeGame(FAKE_JSON)
    local fetch = makeFetch(game, nil, nil, nil, nil)
    local result = fetch("https://example.com/scripts.json")
    assert(type(result) == "string" and #result > 0, "expected non-empty result")
end)

-- 2. game:HttpGet fails, no executor globals at all (old code would crash here)
test("HttpGet fails, no executor globals - no crash", function()
    local game = makeGame("error")
    local fetch = makeFetch(game, nil, nil, nil, nil)
    local result, err = fetch("https://example.com/scripts.json")
    assert(result == nil, "expected nil result")
    assert(type(err) == "string", "expected error string")
end)

-- 3. game:HttpGet fails, only `request` global available
test("HttpGet fails, request global works", function()
    local game = makeGame("error")
    local requestFn = function(opts)
        return { Body = FAKE_JSON, StatusCode = 200, Success = true }
    end
    local fetch = makeFetch(game, requestFn, nil, nil, nil)
    local result = fetch("https://example.com/scripts.json")
    assert(type(result) == "string" and #result > 0, "expected result from request fallback")
end)

-- 4. game:HttpGet fails, only `http_request` global available
test("HttpGet fails, http_request global works", function()
    local game = makeGame("error")
    local httpRequestFn = function(opts)
        return { Body = FAKE_JSON, StatusCode = 200, Success = true }
    end
    local fetch = makeFetch(game, nil, httpRequestFn, nil, nil)
    local result = fetch("https://example.com/scripts.json")
    assert(type(result) == "string" and #result > 0, "expected result from http_request fallback")
end)

-- 5. game:HttpGet fails, env.request works
test("HttpGet fails, env.request works", function()
    local game = makeGame("error")
    local envReq = function(opts)
        return { Body = FAKE_JSON, StatusCode = 200, Success = true }
    end
    local fetch = makeFetch(game, nil, nil, envReq, nil)
    local result = fetch("https://example.com/scripts.json")
    assert(type(result) == "string" and #result > 0, "expected result from env.request fallback")
end)

-- 6. All methods fail
test("All methods fail - returns nil + error string", function()
    local game = makeGame("error")
    local badReq = function(opts) error("network error") end
    local fetch = makeFetch(game, badReq, nil, nil, nil)
    local result, err = fetch("https://example.com/scripts.json")
    assert(result == nil, "expected nil")
    assert(type(err) == "string" and #err > 0, "expected error message")
end)

-- 7. placeId string-to-number matching
test("placeId string matches numeric game.PlaceId", function()
    local map = {}
    local placeIds = { "126987974021910", "102433846300648" }
    local s = { name = "Illegal Soccer", available = true }
    for _, pid in ipairs(placeIds) do
        map["place_" .. tostring(pid)] = s
        local n = tonumber(pid)
        if n then map["place_" .. tostring(math.floor(n))] = s end
    end
    -- simulate game.PlaceId as a number
    local ID = 126987974021910
    local match = map["place_" .. tostring(ID)]
    assert(match ~= nil, "expected place ID to match")
    assert(match.name == "Illegal Soccer", "wrong script matched")
end)

-- 8. request returns string body directly (some executors)
test("request returns raw string body", function()
    local game = makeGame("error")
    local requestFn = function(opts) return FAKE_JSON end
    local fetch = makeFetch(game, requestFn, nil, nil, nil)
    local result = fetch("https://example.com/scripts.json")
    assert(result == FAKE_JSON, "expected raw string response")
end)

-- 9. request returns table with Success=false (should be rejected)
test("request with Success=false is rejected", function()
    local game = makeGame("error")
    local requestFn = function(opts)
        return { Body = FAKE_JSON, StatusCode = 403, Success = false }
    end
    local fetch = makeFetch(game, requestFn, nil, nil, nil)
    local result, err = fetch("https://example.com/scripts.json")
    assert(result == nil, "expected nil for failed request")
end)

-- 10. duplicate request functions are deduplicated
test("duplicate request functions not called twice", function()
    local callCount = 0
    local game = makeGame("error")
    local requestFn = function(opts)
        callCount = callCount + 1
        return { Body = FAKE_JSON, StatusCode = 200, Success = true }
    end
    -- pass same fn as both request and env.request
    local fetch = makeFetch(game, requestFn, nil, requestFn, nil)
    local result = fetch("https://example.com/scripts.json")
    assert(result == FAKE_JSON, "expected result")
    assert(callCount == 1, "expected dedup: called " .. callCount .. " times")
end)

print("\n--- Results: " .. passed .. " passed, " .. failed .. " failed ---")
if failed > 0 then os.exit(1) end
