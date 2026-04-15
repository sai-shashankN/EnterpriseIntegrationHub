#!/bin/bash
set -euo pipefail

echo "=== Enterprise Integration Hub Demo ==="

if [ -z "${API_KEY:-}" ]; then
  echo "API_KEY must be set before running the demo."
  exit 1
fi

echo "1. Checking gateway health..."
curl -s http://localhost:8000/health | python -m json.tool

echo "2. Creating a ticket..."
TICKET=$(curl -s -X POST http://localhost:8000/api/v1/tickets \
  -H "Content-Type: application/json" \
  -H "X-API-Key: $API_KEY" \
  -d '{
    "source_system": "api",
    "source_record_id": "DEMO-001",
    "idempotency_key": "demo-seed-001",
    "correlation_id": "demo-corr-001",
    "requester_name": "Synthetic Demo User",
    "requester_email": "synthetic.demo@example.test",
    "requester_department": "IT",
    "title": "Synthetic production API outage",
    "description": "Synthetic demo ticket for a production API outage requiring ops triage.",
    "requested_service": "ops",
    "priority_hint": "P1"
  }')
echo "$TICKET" | python -m json.tool
TICKET_ID=$(echo "$TICKET" | python -c "import sys, json; print(json.load(sys.stdin)['id'])")

echo "3. Viewing ticket events..."
curl -s "http://localhost:8000/api/v1/tickets/$TICKET_ID/events" \
  -H "X-API-Key: $API_KEY" | python -m json.tool

echo "4. Listing tickets by team..."
curl -s "http://localhost:8000/api/v1/tickets?assigned_team=ops_it" \
  -H "X-API-Key: $API_KEY" | python -m json.tool

echo "5. Checking module health..."
curl -s http://localhost:8001/health | python -m json.tool
curl -s http://localhost:8002/health | python -m json.tool
curl -s http://localhost:8003/health | python -m json.tool
curl -s http://localhost:8004/health | python -m json.tool

echo "6. Checking escalations..."
curl -s http://localhost:8000/api/v1/operator/escalations \
  -H "X-API-Key: $API_KEY" | python -m json.tool

echo "=== Demo Complete ==="
