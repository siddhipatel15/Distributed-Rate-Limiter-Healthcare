# API Reference Summary

All business endpoints use the `/api/v1` prefix. Full interactive documentation is served at:
- Swagger UI: `http://localhost:8080/docs`
- ReDoc: `http://localhost:8080/redoc`
- Exported OpenAPI Spec: [`docs/openapi.json`](openapi.json)

## Response Envelope
Success:
```json
{
  "success": true,
  "data": { "...": "..." },
  "request_id": "uuid"
}
```
Error:
```json
{
  "success": false,
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Too many requests. Please try again later.",
    "retry_after": 30
  },
  "request_id": "uuid"
}
```

## Custom Headers
| Header | Direction | Description |
|---|---|---|
| `Authorization` | Request | `Bearer <jwt>` for protected routes |
| `Idempotency-Key` | Request | Stable client key (8–128 chars `[A-Za-z0-9._:-]`) required on `POST /appointments`, `POST /clinics`, `POST /doctors`, optional on cancel |
| `Idempotency-Replayed` | Response | `true` when response was replayed from durable storage |
| `Retry-After` | Response | Integer seconds (rounded up) to wait before retrying HTTP `429` or `503` |
| `X-RateLimit-Limit` | Response | Capacity of the binding token bucket |
| `X-RateLimit-Remaining` | Response | Integer floor of remaining tokens in the binding bucket |
| `X-RateLimit-Reset` | Response | Relative seconds until binding bucket is full (allowed) or usable (rejected) |
| `X-Request-ID` | Both | Correlation identifier |
| `X-Instance-ID` | Response | Backend instance ID (`api-1` / `api-2`) — disabled in production |

## Endpoints
| Method | Path | Auth / Role | Rate-Limit Policy | Notes |
|---|---|---|---|---|
| `GET` | `/health` | Public | None | Liveness probe |
| `GET` | `/ready` | Public | None | Checks Postgres + Redis |
| `GET` | `/metrics` | Internal / Token | None | Low-cardinality Prometheus metrics |
| `POST` | `/api/v1/auth/register` | Public | IP, Route, IP-Route | Always creates `patient` |
| `POST` | `/api/v1/auth/login` | Public | IP, Route, IP-Route + `login_attempts.lua` | Never fails open |
| `GET` | `/api/v1/auth/me` | JWT | IP, User, Route, User-Route | Current user profile |
| `GET` | `/api/v1/clinics` | Public | IP, Route, IP-Route (or User) | Paginated, filter by `city` |
| `GET` | `/api/v1/clinics/{clinic_id}` | Public | IP, Route, IP-Route (or User) | Normalized template |
| `POST` | `/api/v1/clinics` | `admin` | IP, User, Route, User-Route | Requires `Idempotency-Key` |
| `GET` | `/api/v1/doctors` | Public | IP, Route (`DOCTORS_*`), IP-Route | Paginated, filter by `clinic_id`, `specialization` |
| `GET` | `/api/v1/doctors/{doctor_id}` | Public | IP, Route (`DOCTORS_*`), IP-Route | Normalized template |
| `POST` | `/api/v1/doctors` | `admin` | IP, User, Route, User-Route | Requires `Idempotency-Key` |
| `POST` | `/api/v1/appointments` | JWT | IP, User, Route (`APPOINTMENT_*`), User-Route | Requires `Idempotency-Key` + `client_operation_id` |
| `GET` | `/api/v1/appointments` | JWT | IP, User, Route, User-Route | Patients see own; staff/admin see all |
| `GET` | `/api/v1/appointments/{appointment_id}` | JWT | IP, User, Route, User-Route | Ownership enforced |
| `POST` | `/api/v1/appointments/{appointment_id}/cancel` | JWT | IP, User, Route, User-Route | Inherently idempotent |
