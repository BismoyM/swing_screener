#!/bin/bash
# check_prod.sh — Production branch safeguard
#
# Run before any changes to verify the production directory
# is on main and not accidentally on a dev/feature branch.
#
# Usage:
#   ./check_prod.sh              — manual check
#   Add to cron for daily alert:
#   0 8 * * * /Users/bismoy.maharana/Documents/Personal/swing_screener/check_prod.sh \
#             >> /Users/bismoy.maharana/swing_screener_cron.log 2>&1

PROD_DIR="$(cd "$(dirname "$0")" && pwd)"
BRANCH=$(git -C "$PROD_DIR" branch --show-current 2>/dev/null)
EXPECTED="main"

echo "=== Production Check — $(date '+%Y-%m-%d %H:%M:%S') ==="
echo "  Directory : $PROD_DIR"
echo "  Branch    : ${BRANCH:-<detached HEAD>}"

if [ -z "$BRANCH" ]; then
    echo "  STATUS    : ❌ ERROR — detached HEAD state"
    exit 1
elif [ "$BRANCH" != "$EXPECTED" ]; then
    echo "  STATUS    : ❌ ERROR — expected '$EXPECTED', got '$BRANCH'"
    echo ""
    echo "  ⚠️  Cron jobs are running from a non-production branch!"
    echo "  Fix: cd $PROD_DIR && git checkout main"
    exit 1
else
    echo "  STATUS    : ✅ OK — production directory is on main"
    exit 0
fi
