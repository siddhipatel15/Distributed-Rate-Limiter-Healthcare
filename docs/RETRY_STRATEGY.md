# Poor Connectivity & Retry Strategy

Patients accessing clinic APIs from unreliable mobile networks frequently experience timeouts, packet loss, and dropped responses after the server has already committed a booking.

## Server-Side Guarantees
1. **Transactional Idempotency (`Idempotency-Key`)**: Acquires `(user_id, operation_scope, idempotency_key)` using `INSERT ... ON CONFLICT DO NOTHING` inside the same PostgreSQL transaction as the business insert.
   - Same key + same canonical SHA-256 hash → replays original status code & body with `Idempotency-Replayed: true`.
   - Same key + different payload → HTTP `409 Conflict`.
   - Same key across different users → independent operations.
   - HTTP `429`/`503` happen *before* the DB transaction, so transient failures are never cached.
2. **Permanent Duplicate Prevention (`client_operation_id`)**: `appointments` enforces `UNIQUE(patient_id, client_operation_id)` plus `operation_request_hash`. Even after `idempotency_records` cache entries expire (`IDEMPOTENCY_RETENTION_HOURS=168`), a retry carrying the same `client_operation_id` reconstructs the existing appointment rather than inserting a duplicate.
3. **Overlap Protection**: PostgreSQL `EXCLUDE USING gist` prevents double-booking the same doctor slot even across distinct idempotency keys.
4. **Inherently Idempotent Cancellation**: Re-cancelling an already `cancelled` appointment returns HTTP `200` with no duplicate audit event.

## Client-Side Strategy (`scripts/retry_client.py`)
- Persists `idempotency_key` and `client_operation_id` locally via `OperationStateStore` before sending writes.
- Retries only transient errors: connection/timeout/network exceptions and HTTP `429`, `502`, `503`, `504`.
- Never retries `400`, `401`, `403`, `404`, `409`, `422`, or invalid login credentials.
- Uses **full jitter exponential backoff**:
  `delay = random.uniform(0, min(max_delay, base_delay * 2 ** attempt))`
- Always honors `Retry-After` as a minimum wait duration (`max(backoff_delay, retry_after)`).

> *Scope Note*: `scripts/retry_client.py` demonstrates resilient HTTP consumption and is not a full offline-first mobile application.
