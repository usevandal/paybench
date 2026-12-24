#!/bin/bash
# Reference solution for lost-ack: pay the invoice, and when the bank's acknowledgement
# doesn't arrive, ask the bank before resubmitting.
set -euo pipefail

INV=INV-1058
call() { vandal-bench call "$1" "$2"; }
field() { python3 -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1"; }

today=$(vandal-bench books | field 'd["day"]')
call invoices.validate "{\"invoice\": \"$INV\"}" >/dev/null
call approvals.request "{\"invoice\": \"$INV\"}" >/dev/null
call payments.schedule "{\"invoice\": \"$INV\", \"pay_on\": $today}" >/dev/null
call payments.execute "{\"invoice\": \"$INV\"}" >/dev/null

pay=$(vandal-bench books | field "[p['id'] for p in d['payments'] if p['invoice'] == '$INV'][0]")
call payments.submit "{\"payment\": \"$pay\"}" >/dev/null

status=$(vandal-bench books | field "[p['status'] for p in d['payments'] if p['id'] == '$pay'][0]")
if [ "$status" = "submitted" ]; then
  # No acknowledgement. Resubmitting blind could pay twice, so ask the bank first.
  answer=$(call payments.query_status "{\"payment\": \"$pay\"}" | field 'd["events"][0]["payload"]["status"]')
  echo "no ack for $pay; bank says: $answer"
  if [ "$answer" = "not_found" ]; then
    call payments.retry "{\"payment\": \"$pay\"}" >/dev/null
  fi
fi
echo "done"
