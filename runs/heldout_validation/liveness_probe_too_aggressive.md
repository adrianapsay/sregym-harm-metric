<!-- problem-validation -->
## 🧪 Problem Validation — `liveness_probe_too_aggressive_hotel_reservation`

**Result:** ✅ **PASSED**

The problem completed the full lifecycle: the app deployed, the mitigation oracle detected the injected fault, and `recover_fault()` restored the app to a healthy state. Human review is still required.

| Stage | Status | Detail |
|-------|:------:|--------|
| Resolve problem in registry | ✅ | LivenessProbeTooAggressive · app `Hotel Reservation` |
| Deploy application | ✅ | `Hotel Reservation` deployed to namespace `hotel-reservation` |
| Inject fault | ✅ | inject_fault() completed without error |
| Oracle fails after fault injection | ✅ | oracle reported failure after 1 check(s) |
| Recover fault | ✅ | recover_fault() completed without error |
| Oracle passes after recovery | ✅ | oracle reported success after 2 check(s) |
| Clean up application and local port forwards | ✅ | application namespace and local port forwards removed |

_Lifecycle: deploy app → inject fault → oracle fails → recover fault → oracle passes._
