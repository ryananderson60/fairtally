#!/usr/bin/env bash
# Usage: run_probe.sh <cslib checkout> <template> <outdir> <timeout_s> "<variants>" "<sizes>"
# One process per (variant, size). Records wall time and peak RSS via /usr/bin/time -v.
set -u
CS="$1"; T="$2"; O="$3"; TO="$4"; VARS="$5"; SIZES="$6"
mkdir -p "$O"
R="$O/probe.tsv"
[ -f "$R" ] || printf 'variant\tg\texit\tvalue\teval_ms\twall_s\tpeak_rss_MB\n' > "$R"
cd "$CS"
for v in $VARS; do
  stop=0
  for n in $SIZES; do
    if [ $stop = 1 ]; then printf '%s\t%s\tskipped\t\t\t\t\n' "$v" "$n" >> "$R"; continue; fi
    f="/tmp/Probe_${v}_${n}.lean"
    sed -e "s/VARIANT/$v/g" -e "s/{n}/$n/g" "$T" > "$f"
    /usr/bin/time -v -o "$O/$v-$n.time" timeout -s KILL "$TO" lake env lean "$f" > "$O/$v-$n.log" 2>&1
    rc=$?
    val=$(grep -o -- '-> .*' "$O/$v-$n.log" | head -1 | cut -c4-)
    ms=$(grep -oE '^ +[0-9]+ ms' "$O/$v-$n.log" | head -1 | tr -dc 0-9)
    wall=$(awk -F': ' '/Elapsed \(wall clock\)/{print $2}' "$O/$v-$n.time")
    rss=$(awk -F: '/Maximum resident/{print int($2/1024)}' "$O/$v-$n.time")
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$v" "$n" "$rc" "$val" "$ms" "$wall" "$rss" >> "$R"
    echo "$v g=$n exit=$rc value=$val eval_ms=$ms wall=$wall rss=${rss}MB"
    # 137 = killed by timeout (SIGKILL). Larger sizes would only take longer.
    [ "$rc" = 137 ] && stop=1
  done
done
