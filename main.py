#!/usr/bin/env python3
"""Agent Credential Lease Registry - manages time-bounded, purpose-scoped credentials."""
import argparse, json, sys, uuid, datetime as dt
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import Optional

CACHE = Path.home() / ".lease_registry.json"

@dataclass
class Lease:
    integration_id: str
    scope: str
    ttl_hours: int
    issued_at: str
    expires_at: str
    status: str = "active"
    renewal_count: int = 0

class LeaseRegistry:
    def __init__(self):
        self.leases = {}
        self.load()

    def load(self):
        if CACHE.exists():
            try:
                data = json.loads(CACHE.read_text())
                self.leases = {k: Lease(**v) for k, v in data.get('leases', {}).items()}
            except:
                self.leases = {}

    def save(self):
        data = {'leases': {k: asdict(v) for k, v in self.leases.items()}}
        CACHE.write_text(json.dumps(data, indent=2))

    def add(self, integration_id: str, scope: str, ttl_hours: int = 24) -> str:
        now = dt.datetime.now()
        expires = now + dt.timedelta(hours=ttl_hours)
        lease = Lease(
            integration_id=integration_id,
            scope=scope,
            ttl_hours=ttl_hours,
            issued_at=now.isoformat(),
            expires_at=expires.isoformat(),
            status="active"
        )
        lid = str(uuid.uuid4())
        self.leases[lid] = lease
        self.save()
        return lid

    def update(self, lease_id: str, **kwargs) -> bool:
        if lease_id not in self.leases:
            return False
        lease = self.leases[lease_id]
        for key, value in kwargs.items():
            if hasattr(lease, key):
                setattr(lease, key, value)
        self.save()
        return True

    def get(self, lease_id: str) -> Optional[Lease]:
        return self.leases.get(lease_id)

    def list_all(self):
        return list(self.leases.items())

class AutoRenewPolicy:
    def __init__(self, renew_before_seconds=3600, max_retries=3, backoff_factor=2):
        self.renew_before_seconds = renew_before_seconds
        self.max_retries = max_retries
        self.backoff_factor = backoff_factor

    def needs_renewal(self, lease: Lease) -> bool:
        expires = dt.datetime.fromisoformat(lease.expires_at)
        now = dt.datetime.now()
        return (expires - now).total_seconds() <= self.renew_before_seconds and lease.status == "active"

    def can_retry(self, lease: Lease) -> bool:
        return lease.renewal_count < self.max_retries

    def get_backoff_seconds(self, lease: Lease) -> float:
        return self.backoff_factor ** lease.renewal_count

    def renew(self, registry: LeaseRegistry, lease_id: str) -> dict:
        lease = registry.get(lease_id)
        if not lease:
            return {"success": False, "error": "Lease not found"}
        if lease.status != "active":
            return {"success": False, "error": f"Lease status is {lease.status}"}
        if not self.can_retry(lease):
            return {"success": False, "error": "Max retries exceeded"}
        now = dt.datetime.now()
        new_expires = now + dt.timedelta(hours=lease.ttl_hours)
        lease.expires_at = new_expires.isoformat()
        lease.issued_at = now.isoformat()
        lease.renewal_count += 1
        registry.update(lease_id,
            expires_at=new_expires.isoformat(),
            issued_at=now.isoformat(),
            renewal_count=lease.renewal_count
        )
        return {
            "success": True,
            "lease_id": lease_id,
            "expires_at": lease.expires_at,
            "renewal_count": lease.renewal_count,
            "backoff_next": self.get_backoff_seconds(lease) if lease.renewal_count < self.max_retries else None
        }

def main():
    p = argparse.ArgumentParser(description="Lease Registry - manage agent credential leases")
    s = p.add_subparsers(dest="command", required=True)

    add = s.add_parser("add", help="Create a new lease")
    add.add_argument("integration_id", help="Integration/tool identifier")
    add.add_argument("scope", help="Credential scope")
    add.add_argument("--ttl", type=int, default=24, help="TTL in hours (default: 24)")

    get = s.add_parser("get", help="Retrieve a lease")
    get.add_argument("lease_id", help="Lease identifier")

    update = s.add_parser("update", help="Update lease fields")
    update.add_argument("lease_id", help="Lease identifier")
    update.add_argument("--status", help="New status (e.g., active, revoked, expired)")
    update.add_argument("--ttl", type=int, help="New TTL in hours")

    list_p = s.add_parser("list", help="List all leases")

    check = s.add_parser("check-renewal", help="Check if lease needs renewal")
    check.add_argument("lease_id", help="Lease identifier")

    renew = s.add_parser("auto-renew", help="Perform auto-renewal for a lease")
    renew.add_argument("lease_id", help="Lease identifier")
    renew.add_argument("--policy-before", type=int, default=3600,
                       help="Renew before seconds (default: 3600)")

    args = p.parse_args()
    registry = LeaseRegistry()
    policy = AutoRenewPolicy()

    try:
        if args.command == "add":
            lid = registry.add(args.integration_id, args.scope, args.ttl)
            lease = registry.get(lid)
            print(json.dumps({"lease_id": lid, **asdict(lease)}, indent=2))

        elif args.command == "get":
            lease = registry.get(args.lease_id)
            if not lease:
                print(f"Error: Lease {args.lease_id} not found", file=sys.stderr)
                sys.exit(1)
            print(json.dumps(asdict(lease), indent=2))

        elif args.command == "update":
            updates = {}
            if args.status: updates['status'] = args.status
            if args.ttl: updates['ttl_hours'] = args.ttl
            if not updates:
                print("Error: No updates specified", file=sys.stderr)
                sys.exit(1)
            if not registry.update(args.lease_id, **updates):
                print(f"Error: Lease {args.lease_id} not found", file=sys.stderr)
                sys.exit(1)
            lease = registry.get(args.lease_id)
            print(json.dumps(asdict(lease), indent=2))

        elif args.command == "list":
            items = registry.list_all()
            print(json.dumps([{"lease_id": k, **asdict(v)} for k, v in items], indent=2))

        elif args.command == "check-renewal":
            lease = registry.get(args.lease_id)
            if not lease:
                print(f"Error: Lease {args.lease_id} not found", file=sys.stderr)
                sys.exit(1)
            result = {"lease_id": args.lease_id, "needs_renewal": policy.needs_renewal(lease)}
            print(json.dumps(result, indent=2))

        elif args.command == "auto-renew":
            result = policy.renew(registry, args.lease_id)
            if not result["success"]:
                print(f"Error: {result['error']}", file=sys.stderr)
                sys.exit(1)
            print(json.dumps(result, indent=2))
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
