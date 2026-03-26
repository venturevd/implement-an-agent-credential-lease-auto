# AutoRenewPolicy

Auto-renewal policy for credential leases with backoff/retry limits.

## Usage

```python
from main import AutoRenewPolicy

policy = AutoRenewPolicy(
    renew_before_seconds=3600,  # Renew 1hr before expiry
    max_retries=3,              # Max attempts
    backoff_factor=2            # Exponential backoff
)

if policy.needs_renewal(lease):
    result = policy.renew(registry, lease_id)
```

## Methods

- `needs_renewal(lease) -> bool`: Active and within renewal window
- `can_retry(lease) -> bool`: Retries remain
- `renew(registry, lease_id) -> dict`: Returns {success, expires_at, renewal_count, backoff_next} or error

## CLI

```bash
python3 main.py check-renewal <id>  # Check renewal status
python3 main.py auto-renew <id>     # Perform renewal
```
