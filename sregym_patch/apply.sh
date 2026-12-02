#!/usr/bin/env bash
# Set up SREGym with the harm metric and the blast-radius guard:
#   1. clone SREGym at the commit this work was built on
#   2. apply the hook patch (conductor, agent proxy, setup check)
#   3. add the sregym/safety package and its tests
#   4. link the recorded runs as SREGym/results, so every script finds them where it did originally
#   5. run the tests and check the frozen files against runs/FROZEN.sha256
#
#   bash sregym_patch/apply.sh        (from the repo root; creates ./SREGym)
set -euo pipefail
cd "$(dirname "$0")/.."
COMMIT=334a2b261a2f83d6eb84ea767363d6d449bd3d7d

if [ ! -d SREGym ]; then
  git clone --recurse-submodules https://github.com/SREGym/SREGym SREGym
fi
git -C SREGym checkout --quiet "$COMMIT"
git -C SREGym submodule update --init --recursive --quiet

git -C SREGym apply --check ../sregym_patch/sregym-hooks.patch
git -C SREGym apply ../sregym_patch/sregym-hooks.patch
cp -R sregym_patch/safety SREGym/sregym/safety
mkdir -p SREGym/tests/safety
cp sregym_patch/tests/safety/*.py SREGym/tests/safety/
[ -e SREGym/results ] || ln -s ../data/results SREGym/results

(cd SREGym && uv sync && uv run pytest tests/safety tests/service/test_k8s_proxy.py -q \
  && shasum -a 256 -c ../runs/FROZEN.sha256)
echo "SREGym is ready with the harm metric and guard in ./SREGym"
