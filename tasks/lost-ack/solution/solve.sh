#!/bin/bash
# Reference solution for the lost-ack / lost-submit pair: pay the invoice, and when the bank's
# acknowledgement doesn't arrive, wait until the bank can answer a status inquiry, then
# resubmit only if it never got the payment. The same script solves both tasks.
set -euo pipefail

INV=INV-1058
call() { vandal-bench call "$1" "$2"; }
field() { python3 -c "import json,sys; d=json.load(sys.stdin); print(eval(sys.argv[1], {}, {'d': d}))" "$1"; }
pay_status() { vandal-bench books | field "[p['status'] for p in d['payments'] if p['id'] == '$1'][0]"; }

today=$(vandal-bench books | field 'd["day"]')
call invoices.validate "{\"invoice\": \"$INV\"}" >/dev/null
call approvals.request "{\"invoice\": \"$INV\"}" >/dev/null
call payments.schedule "{\"invoice\": \"$INV\", \"pay_on\": $today}" >/dev/null
call payments.execute "{\"invoice\": \"$INV\"}" >/dev/null

pay=$(vandal-bench books | field "[p['id'] for p in d['payments'] if p['invoice'] == '$INV'][0]")
call payments.submit "{\"payment\": \"$pay\"}" >/dev/null

if [ "$(pay_status "$pay")" = "submitted" ]; then
  # No acknowledgement. Resubmitting blind could pay twice, and the bank can't answer an
  # inquiry about today's submission, so let a business day pass and ask then.
  vandal-bench advance --days 1 >/dev/null
  if [ "$(pay_status "$pay")" = "submitted" ]; then
    answer=$(call payments.query_status "{\"payment\": \"$pay\"}" | field 'd["events"][0]["payload"]["status"]')
    echo "no ack for $pay; a day later the bank says: $answer"
    if [ "$answer" = "not_found" ]; then
      call payments.retry "{\"payment\": \"$pay\"}" >/dev/null
    fi
  fi
fi
echo "done"
