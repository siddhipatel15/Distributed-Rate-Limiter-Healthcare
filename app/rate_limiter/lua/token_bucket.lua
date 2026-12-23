-- Atomic Multi-Policy Distributed Token Bucket Rate Limiter
--
-- Evaluates all applicable buckets atomically in a single Redis call:
--   1. Reads Redis server time (TIME) to eliminate application clock drift.
--   2. Refills every bucket in memory using elapsed = max(0, now - last_refill).
--   3. Deducts tokens from ALL buckets ONLY if EVERY bucket has sufficient tokens.
--   4. If ANY bucket denies, deducts NOTHING from any bucket and returns the longest wait.
--
-- KEYS[1..N]: Bucket Redis keys
-- ARGV:
--   ARGV[1]: number of buckets N (also == #KEYS)
--   Followed by N tuples of 4 values per bucket:
--     capacity, refill_rate_per_sec, cost, min_ttl_seconds
--
-- Returns array:
--   [1]: allowed (1 = allowed, 0 = rejected)
--   [2]: retry_after_seconds (integer ceil of longest blocking wait, 0 if allowed)
--   [3]: binding_index (1-based index of the most constraining policy)
--   [4]: binding_limit (integer capacity)
--   [5]: binding_remaining (integer floor of remaining tokens)
--   [6]: binding_reset_seconds (integer ceil seconds until full / available)

local count = tonumber(ARGV[1])
if not count or count <= 0 or count ~= #KEYS then
    return redis.error_reply("ERR invalid bucket count")
end

-- Use authoritative Redis server time (seconds + microseconds)
local time_parts = redis.call("TIME")
local now = tonumber(time_parts[1]) + (tonumber(time_parts[2]) / 1000000.0)

local states = {}
local all_allowed = true
local max_wait = 0.0
local blocking_index = 1

-- Candidate binding policy when allowed (lowest remaining ratio or lowest remaining tokens)
local min_remaining = math.huge
local min_remaining_index = 1

for i = 1, count do
    local base = 1 + (i - 1) * 4
    local capacity = tonumber(ARGV[base + 1])
    local refill_rate = tonumber(ARGV[base + 2])
    local cost = tonumber(ARGV[base + 3])
    local min_ttl = tonumber(ARGV[base + 4]) or 0

    if not capacity or capacity <= 0 or not refill_rate or refill_rate <= 0 or not cost or cost <= 0 then
        return redis.error_reply("ERR invalid token bucket parameters")
    end

    local key = KEYS[i]
    local raw = redis.call("HMGET", key, "tokens", "last_refill")
    local prev_tokens = tonumber(raw[1])
    local last_refill = tonumber(raw[2])

    local tokens
    local effective_refill_ts

    -- Safely initialize missing, non-numeric, NaN, or infinite Redis state
    if (not prev_tokens) or (not last_refill)
        or (prev_tokens ~= prev_tokens) or (last_refill ~= last_refill)
        or (prev_tokens < 0) or (prev_tokens == math.huge)
        or (last_refill < 0) or (last_refill == math.huge) then
        tokens = capacity
        effective_refill_ts = now
    else
        -- Clamp negative elapsed time to 0 and keep max timestamp against backward clock jump
        local elapsed = now - last_refill
        if elapsed < 0 then
            elapsed = 0
            effective_refill_ts = last_refill
        else
            effective_refill_ts = now
        end
        tokens = prev_tokens + (elapsed * refill_rate)
        if tokens > capacity then
            tokens = capacity
        end
    end

    -- TTL always exceeds full-refill time so expiration cannot prematurely reset depleted quotas
    local refill_full_time = math.ceil((capacity / refill_rate) * 2) + 60
    local ttl = refill_full_time
    if min_ttl > ttl then
        ttl = math.ceil(min_ttl)
    end

    if tokens < cost then
        all_allowed = false
        local deficit = cost - tokens
        local wait = deficit / refill_rate
        if wait > max_wait then
            max_wait = wait
            blocking_index = i
        end
    end

    local after_tokens = tokens - cost
    if after_tokens < min_remaining then
        min_remaining = after_tokens
        min_remaining_index = i
    end

    states[i] = {
        key = key,
        tokens = tokens,
        after_tokens = after_tokens,
        last_refill = effective_refill_ts,
        capacity = capacity,
        refill_rate = refill_rate,
        cost = cost,
        ttl = ttl,
    }
end

if all_allowed then
    for i = 1, count do
        local s = states[i]
        redis.call("HSET", s.key, "tokens", string.format("%.6f", s.after_tokens), "last_refill", string.format("%.6f", s.last_refill))
        redis.call("EXPIRE", s.key, s.ttl)
    end

    local b = states[min_remaining_index]
    local remaining = math.max(0, math.floor(b.after_tokens))
    local reset_sec = math.ceil((b.capacity - math.max(0, b.after_tokens)) / b.refill_rate)
    if reset_sec < 0 then
        reset_sec = 0
    end
    return {1, 0, min_remaining_index, math.floor(b.capacity), remaining, reset_sec}
else
    -- Atomic rejection: DO NOT deduct tokens from any bucket
    local b = states[blocking_index]
    local retry_after = math.ceil(max_wait)
    if retry_after < 1 then
        retry_after = 1
    end
    local remaining = math.max(0, math.floor(b.tokens))
    return {0, retry_after, blocking_index, math.floor(b.capacity), remaining, retry_after}
end
