#!/bin/sh
set -eu
cd /app
git apply /solution/patch.diff
