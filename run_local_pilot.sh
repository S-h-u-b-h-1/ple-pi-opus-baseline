#!/bin/bash
# Run manually from a terminal that already has local Docker and Ollama access.
set -eu

case "${1:-}" in
  --run|--prepare|--start-services) mode="$1" ;;
  *) echo "Usage: bash run_local_pilot.sh --prepare|--run|--start-services"; exit 2 ;;
esac

source_dir="$(cd -- "$(dirname -- "$0")" && pwd)"
kit_dir="${PLE_KIT:-/tmp/axis-ple-current-20261130/ple-kit}"
credential_file="${PLE_LOCAL_ENV:-/tmp/axis-ple-current-20261130/runtime-setup/private/local.env}"
study_dir="${PLE_STUDY_WORK:-$source_dir/../paired-pilot-$(date +%Y%m%d-%H%M%S)-$$}"
python_bin="$kit_dir/.venv/bin/python"

if [[ ! -x "$python_bin" ]]; then
  echo "STOP: the existing kit Python is unavailable: $python_bin" >&2
  exit 1
fi

export UV_CACHE_DIR="${UV_CACHE_DIR:-/tmp/ple-entry-review-20261201/uv-cache}"
args=("$source_dir/run_study.py" --kit "$kit_dir" --work "$study_dir")
if [[ "$mode" != --prepare ]]; then
  echo "Checking existing services before four local pilot runs. No paid provider is configured."
  docker_info="$(docker info --format 'Docker {{.ServerVersion}}: {{.NCPU}} CPUs, {{.MemTotal}} bytes RAM')" || exit 1
  printf '%s\n' "$docker_info"
  if [[ "$mode" == --start-services ]]; then
    exec "$python_bin" "$source_dir/run_with_local_services.py" --kit "$kit_dir" \
      --work "$study_dir" --env-file "$credential_file"
  fi
  ollama list || exit 1
  args+=(--env-file "$credential_file" --run)
fi
printf 'Study output: %s\n' "$study_dir"
exec "$python_bin" "${args[@]}"
