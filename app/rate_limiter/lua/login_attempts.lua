-- Atomic Login Brute-Force Protection Script (Sliding Window ZSET + Cooldown)
--
-- Modes (ARGV[1]):
--   "reserve":
--     Atomically checks cooldown, account attempt window, and IP attempt window.
--     If allowed, immediately reserves an attempt slot in both account and IP ZSETs
--     BEFORE password verification runs (prevents concurrent race-condition bypasses).
--     KEYS: [1]=account_attempts, [2]=ip_attempts, [3]=account_failures, [4]=account_cooldown
--     ARGV: "reserve", account_max, ip_max, window_sec, attempt_nonce
--     Returns: {allowed (1/0), retry_after_sec, scope_code ("ok"|"cooldown"|"account"|"ip"), server_now_ms}
--
--   "record_failure":
--     Records a failed password verification in the account failure sliding window.
--     If failed attempts >= max_failed_attempts, sets temporary cooldown key.
--     KEYS: [1]=account_failures, [2]=account_cooldown
--     ARGV: "record_failure", max_failed, window_sec, cooldown_sec, attempt_nonce
--     Returns: {fail_count, cooldown_activated (1/0), cooldown_sec}
--
--   "record_success":
--     Removes failure events AT OR BEFORE login_start_ms so concurrent newer failures
--     are NOT erased. Only clears cooldown if it was not refreshed after login_start_ms.
--     Does NOT reset the shared IP attempt counter.
--     KEYS: [1]=account_failures, [2]=account_cooldown
--     ARGV: "record_success", login_start_ms
--     Returns: {1}

local mode = ARGV[1]
local time_parts = redis.call("TIME")
local now_ms = (tonumber(time_parts[1]) * 1000) + math.floor(tonumber(time_parts[2]) / 1000)

if mode == "reserve" then
    local account_key = KEYS[1]
    local ip_key = KEYS[2]
    local fail_key = KEYS[3]
    local cooldown_key = KEYS[4]

    local account_max = tonumber(ARGV[2])
    local ip_max = tonumber(ARGV[3])
    local window_sec = tonumber(ARGV[4])
    local nonce = ARGV[5]

    local window_ms = window_sec * 1000
    local cutoff_ms = now_ms - window_ms

    -- 1. Check active temporary cooldown
    local cooldown_ttl = redis.call("PTTL", cooldown_key)
    if cooldown_ttl and cooldown_ttl > 0 then
        local retry_after = math.ceil(cooldown_ttl / 1000)
        return {0, math.max(1, retry_after), "cooldown", now_ms}
    end

    -- 2. Prune expired attempt entries
    redis.call("ZREMRANGEBYSCORE", account_key, "-inf", cutoff_ms)
    redis.call("ZREMRANGEBYSCORE", ip_key, "-inf", cutoff_ms)
    redis.call("ZREMRANGEBYSCORE", fail_key, "-inf", cutoff_ms)

    local ip_count = redis.call("ZCARD", ip_key)
    if ip_count >= ip_max then
        local oldest = redis.call("ZRANGE", ip_key, 0, 0, "WITHSCORES")
        local wait_ms = window_ms
        if oldest and #oldest >= 2 then
            wait_ms = (tonumber(oldest[2]) + window_ms) - now_ms
        end
        local retry_after = math.max(1, math.ceil(wait_ms / 1000))
        return {0, retry_after, "ip", now_ms}
    end

    local account_count = redis.call("ZCARD", account_key)
    if account_count >= account_max then
        local oldest = redis.call("ZRANGE", account_key, 0, 0, "WITHSCORES")
        local wait_ms = window_ms
        if oldest and #oldest >= 2 then
            wait_ms = (tonumber(oldest[2]) + window_ms) - now_ms
        end
        local retry_after = math.max(1, math.ceil(wait_ms / 1000))
        return {0, retry_after, "account", now_ms}
    end

    -- 3. Atomically reserve attempt slot in BOTH account and IP windows
    local member = tostring(now_ms) .. ":" .. nonce
    redis.call("ZADD", account_key, now_ms, member)
    redis.call("EXPIRE", account_key, window_sec + 60)

    redis.call("ZADD", ip_key, now_ms, member)
    redis.call("EXPIRE", ip_key, window_sec + 60)

    return {1, 0, "ok", now_ms}

elseif mode == "record_failure" then
    local fail_key = KEYS[1]
    local cooldown_key = KEYS[2]

    local max_failed = tonumber(ARGV[2])
    local window_sec = tonumber(ARGV[3])
    local cooldown_sec = tonumber(ARGV[4])
    local nonce = ARGV[5]

    local window_ms = window_sec * 1000
    local cutoff_ms = now_ms - window_ms

    redis.call("ZREMRANGEBYSCORE", fail_key, "-inf", cutoff_ms)
    local member = tostring(now_ms) .. ":" .. nonce
    redis.call("ZADD", fail_key, now_ms, member)
    local fail_ttl = math.max(window_sec, cooldown_sec) + 60
    redis.call("EXPIRE", fail_key, fail_ttl)

    local fail_count = redis.call("ZCARD", fail_key)
    local activated = 0
    if fail_count >= max_failed then
        redis.call("SET", cooldown_key, tostring(now_ms), "EX", cooldown_sec)
        activated = 1
    end
    return {fail_count, activated, cooldown_sec}

elseif mode == "record_success" then
    local fail_key = KEYS[1]
    local cooldown_key = KEYS[2]
    local login_start_ms = tonumber(ARGV[2])

    -- Delete only failures at or before the start of this successful verification
    redis.call("ZREMRANGEBYSCORE", fail_key, "-inf", login_start_ms)

    -- Clear cooldown only if it was set at or before login_start_ms
    local cooldown_ts = tonumber(redis.call("GET", cooldown_key))
    if cooldown_ts and cooldown_ts <= login_start_ms then
        redis.call("DEL", cooldown_key)
    end
    return {1}
else
    return redis.error_reply("ERR unknown login_attempts mode")
end
