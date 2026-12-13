#!/bin/sh
# Route with retries. Each pass uses a different net order (SEED) and routes the previous pass's failures first;
# the best result is kept in build/routes.json.
cd "$(dirname "$0")"
PRI=""; BEST=9999
for pass in 0 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15; do
  SEED=$pass python3 pcb_route.py "$PRI" > build/route_pass.log 2>&1 || { tail -5 build/route_pass.log; exit 1; }
  NF=$(python3 -c "import json;print(len(json.load(open('build/routes.json'))['failed']))")
  NEW=$(python3 -c "import json;print(','.join(json.load(open('build/routes.json'))['failed_nets']))")
  echo "pass $pass: $NF open  [$NEW]" | cut -c1-150
  if [ "$NF" -lt "$BEST" ]; then BEST=$NF; cp build/routes.json build/routes_best.json; cp build/route_pass.log build/route_best.log; fi
  [ "$NF" -eq 0 ] && break
  PRI="$NEW"
done
cp build/routes_best.json build/routes.json
echo "best: $BEST open connections"
