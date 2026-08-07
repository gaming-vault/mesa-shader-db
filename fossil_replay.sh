#!/usr/bin/env bash
# Copyright © 2020 Valve Corporation

# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:

# The above copyright notice and this permission notice shall be included in
# all copies or substantial portions of the Software.

# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

# Usage: fossil_replay.sh fossils/ output.csv <arguments to pass to fossilize-replay>
# Runs each app in a separate fossilize-replay process as recommended and to
# handle separate Vulkan version requirements.
#
# The FOSSIL_REPLAY_TIMEOUT environment variable controls the timeout passed to
# Fossilize.
#
# The FOSSIL_REPLAY_PARALLEL environment variable controls whether GNU parallel is
# used. It defaults to using it when possible.
fossils_dir=$1
output=$2
args=${@:3}
databases=`find -L "$fossils_dir" -type f -name "*.foz" | sort -`

first_db=`head -n 1 <<< $databases`
fossilize-replay ${@:3} "$first_db" --graphics-pipeline-range 0 0 --compute-pipeline-range 0 0 --raytracing-pipeline-range 0 0 2>&1 | grep "Chose GPU:" -A1

# default to using parallel, if it exists
if parallel --version >/dev/null 2>&1; then
    parallel_exists=1
else
    parallel_exists=0
fi
: "${FOSSIL_REPLAY_PARALLEL:=$parallel_exists}"

tmpdir=`mktemp -d --tmpdir fossil_replay.XXXX`
fail=0
cleanup() {
    if [ $fail == "0" ]; then
        rm -rf "$tmpdir"
    fi
}
trap cleanup EXIT

# This script is generally used for development builds of Mesa, so there's no point in a persistent
# cache if we're not going to use it later.
# We keep it even after the script finishes to help debug cache bugs, though.
mkdir -p /tmp/foz_replay_cache/
export MESA_SHADER_CACHE_DIR=/tmp/foz_replay_cache/

: "${FOSSIL_REPLAY_TIMEOUT:=90}"

if [ $FOSSIL_REPLAY_PARALLEL != "0" ]; then
    rm -f "$output"

    # parallel seems to set XDG_CACHE_HOME to an empty string
    cmd="echo Replaying {} | tee \"$tmpdir/{#}.\"{/.}\".txt\" &&
unset XDG_CACHE_HOME &&
fossilize-replay --timeout-seconds $FOSSIL_REPLAY_TIMEOUT --enable-pipeline-stats \"$tmpdir/{#}.csv\" $args {} 1>&2 2>> \"$tmpdir/{#}.\"{/.}\".txt\" ||
{
    rm -f \"$tmpdir/{#}.csv\";
    grep \"Selected GPU does not support desired Vulkan API version.\" \"$tmpdir/{#}.\"{/.}\".txt\" >/dev/null || {
        echo Replay of {} failed;
        grep \"pipeline crashed or hung\" \"$tmpdir/{#}.\"{/.}\".txt\";
        exit 1;
    }
}"

    # Use grep to hide:
    # parallel: This job failed:
    # echo "Replaying ... && fossilize-replay --timeout-seconds 90 ...
    # It's not useful, since we're already printing our own error messages
    echo "$databases" | parallel --halt now,fail=1 --memfree 2G --load 90% $cmd 2>&1 | grep -vE "(parallel: This job failed)|(--timeout-seconds)"
    fail=${PIPESTATUS[1]}

    # Append to result CSV
    count=`echo "$databases" | wc -l`
    for idx in `seq $count`; do
        if [ -e "$tmpdir/$idx.csv" ]; then
            cat "$tmpdir/$idx.csv" >> "$output"
        fi
    done

    exit $fail
else
    rm -f "$output"

    IFS=$'\n'
    for db in $databases; do
        unset IFS

        # Append stdout/stderr to file to reduce spam
        echo -n "Replaying $db"
        echo "Replaying $db" >> "$tmpdir/fossil_replay.txt"
        rm -f "$tmpdir/fossil_replay.csv"

        start_time_ns=$(date +%s%N)
        fossilize-replay --timeout-seconds $FOSSIL_REPLAY_TIMEOUT --enable-pipeline-stats "$tmpdir/fossil_replay.csv" $args "$db" 1>&2 2>> "$tmpdir/fossil_replay.txt"
        end_time_ns=$(date +%s%N)

        # Check for failures
        if [ ! -e "$tmpdir/fossil_replay.csv" ]; then
            if tail -n2 "$tmpdir/fossil_replay.txt" | grep "Selected GPU does not support desired Vulkan API version." >/dev/null; then
                echo " skipped"
                continue
            fi
            rm -f "$tmpdir/fossil_replay.csv.__tmp.foz"
            echo " failed"
            grep "pipeline crashed or hung" "$tmpdir/fossil_replay.txt"
            fail=1
            exit 1
        else
            duration_ns=$(($end_time_ns-$start_time_ns))
            duration_s=$(($duration_ns/1000000000))
            duration_cs=$(($(($duration_ns/10000000))-$(($duration_s*100))))
            echo " took $duration_s.$(($duration_cs))s"
        fi

        # Append to result CSV
        cat "$tmpdir/fossil_replay.csv" >> "$output"
    done
fi
