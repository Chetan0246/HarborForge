#!/usr/bin/env bash
set -u

mkdir -p /logs/verifier
printf '0.0000\n' > /logs/verifier/reward.txt
rm -f /tmp/p2p.xml /tmp/f2p.xml /tmp/p2p.exit /tmp/f2p.exit

set +e
cp /tests/test_feature_*.py /app/tests/ >/logs/verifier/copy.log 2>&1

python3 -c 'import json; print("\n".join(json.load(open("/tests/pass_to_pass.json"))))' > /tmp/p2p.list 2>/logs/verifier/p2p-manifest.log
p2p_ready=$?
mapfile -t P2P < /tmp/p2p.list
if [ "$p2p_ready" -eq 0 ] && [ "${#P2P[@]}" -gt 0 ]; then
  timeout 240 python3 -m pytest -q --tb=short --junitxml=/tmp/p2p.xml "${P2P[@]}" > /logs/verifier/p2p.log 2>&1
  printf '%s\n' "$?" > /tmp/p2p.exit
else
  printf '2\n' > /tmp/p2p.exit
fi

python3 -c 'import json; print("\n".join(json.load(open("/tests/fail_to_pass.json"))))' > /tmp/f2p.list 2>/logs/verifier/f2p-manifest.log
f2p_ready=$?
mapfile -t F2P < /tmp/f2p.list
if [ "$f2p_ready" -eq 0 ] && [ "${#F2P[@]}" -gt 0 ]; then
  timeout 240 python3 -m pytest -q --tb=short --junitxml=/tmp/f2p.xml "${F2P[@]}" > /logs/verifier/f2p.log 2>&1
  printf '%s\n' "$?" > /tmp/f2p.exit
else
  printf '2\n' > /tmp/f2p.exit
fi

python3 /tests/grade.py > /logs/verifier/grade.log 2>&1
status=$?
if [ "$status" -ne 0 ] || [ ! -s /logs/verifier/reward.txt ]; then
  printf '0.0000\n' > /logs/verifier/reward.txt
fi

exit 0
