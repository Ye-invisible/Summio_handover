#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
usage: run_gem5_trace.sh RUN_DIR TRACE_DIR [options]

options:
  --debug-flags FLAGS   gem5 debug flags (comma-separated)
  --start-cycle CYCLE   first cycle to record (inclusive)
  --end-cycle CYCLE     last cycle to record (inclusive)
  --clock-ticks TICKS   gem5 ticks per accelerator cycle (default: 1000)
EOF
}

if [[ $# -lt 2 ]]; then
  usage >&2
  exit 2
fi

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
run_dir="$(realpath -m "$1")"
trace_dir="$(realpath -m "$2")"
shift 2

debug_flags="Exec,MinorExecute,ODMA,TensorCore,VLSU,TCM,LVSRAM,DRAMCtrl"
start_cycle=""
end_cycle=""
clock_ticks=1000
while [[ $# -gt 0 ]]; do
  case "$1" in
    --debug-flags)
      debug_flags="${2:?--debug-flags requires a value}"
      shift 2
      ;;
    --start-cycle)
      start_cycle="${2:?--start-cycle requires a value}"
      shift 2
      ;;
    --end-cycle)
      end_cycle="${2:?--end-cycle requires a value}"
      shift 2
      ;;
    --clock-ticks)
      clock_ticks="${2:?--clock-ticks requires a value}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

for value in "$clock_ticks" ${start_cycle:+"$start_cycle"} ${end_cycle:+"$end_cycle"}; do
  if [[ ! "$value" =~ ^[0-9]+$ ]]; then
    echo "cycle and tick values must be non-negative integers: $value" >&2
    exit 2
  fi
done
if [[ -n "$start_cycle" && -n "$end_cycle" && "$end_cycle" -lt "$start_cycle" ]]; then
  echo "--end-cycle must be greater than or equal to --start-cycle" >&2
  exit 2
fi
gem5_root="${SUNMMIO_GEM5:-${root}/build/gem5-a4e/opt/sunmmio/gem5-a4e}"
out_dir="${trace_dir}/m5out"
local_hdf5="${root}/build/hdf5-runtime/root/usr/lib/x86_64-linux-gnu"
source_config="${run_dir}/gem5/gem5_config.yml"
portable_config="${trace_dir}/gem5_config.yml"

if [[ -d "${local_hdf5}" ]]; then
  export LD_LIBRARY_PATH="${local_hdf5}:${LD_LIBRARY_PATH:-}"
fi

missing_libs="$(ldd "${gem5_root}/build/RISCV/gem5.opt" | awk '/not found/{print $1}')"
if [[ -n "${missing_libs}" ]]; then
  echo "gem5 is missing runtime libraries:" >&2
  echo "${missing_libs}" >&2
  echo "Install them or unpack them under build/hdf5-runtime/root." >&2
  exit 1
fi

mkdir -p "${out_dir}" "${trace_dir}/outputs"
sed \
  -e "s#/workspace/tilelang-samples#${root}#g" \
  -e "s#${run_dir}/outputs#${trace_dir}/outputs#g" \
  "${source_config}" > "${portable_config}"
while IFS= read -r dump_path; do
  mkdir -p "$(dirname "${dump_path/\{core\}/0}")"
done < <(awk '/name: .*\/outputs\//{sub(/^.*name: /, ""); print}' "${portable_config}")
debug_window=()
if [[ -n "$start_cycle" ]]; then
  debug_window+=("--debug-start=$((start_cycle * clock_ticks))")
fi
if [[ -n "$end_cycle" ]]; then
  debug_window+=("--debug-end=$(((end_cycle + 1) * clock_ticks - 1))")
fi

"${gem5_root}/build/RISCV/gem5.opt" \
  --debug-flags="${debug_flags}" \
  "${debug_window[@]}" \
  --debug-file=operation_trace.log \
  --outdir "${out_dir}" \
  "${gem5_root}/configs/sunmmio/A4E_Sim_Cfg.py" \
  --num-chips=1 \
  --num-cores=16 \
  --col-size=4 \
  --num-comms=8 \
  --num-pcies=4 \
  --sim-config "${portable_config}"

echo "Operation trace: ${out_dir}/operation_trace.log"
