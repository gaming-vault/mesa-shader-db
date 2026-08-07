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
IFS=$'\n'

fossils_dir=$1
databases=`find -L "$fossils_dir" -type f -name "*.foz" | sort -`

tmpdir=`mktemp -d --tmpdir fossil_replay.XXXX`
fail=0
cleanup() {
    if [ $fail == "0" ]; then
        rm -rf "$tmpdir"
    fi
}
trap cleanup EXIT

: "${FOSSIL_REPLAY_TIMEOUT:=90}"

first_db=`head -n 1 <<< $databases`
fossilize-replay ${@:3} "$first_db" --graphics-pipeline-range 0 0 --compute-pipeline-range 0 0 --raytracing-pipeline-range 0 0 2>&1 | grep "Chose GPU:" -A1

rm -f "$2" "$tmpdir/fossil_replay.txt"

for db in $databases; do
    # Append stdout/stderr to file to reduce spam
    echo -n "Replaying $db"
    echo "Replaying $db" >> "$tmpdir/fossil_replay.txt"
    rm -f "$tmpdir/fossil_replay.csv"

    start_time_ns=$(date +%s%N)
    fossilize-replay --timeout-seconds $FOSSIL_REPLAY_TIMEOUT --enable-pipeline-stats "$tmpdir/fossil_replay.csv" ${@:3} "$db" 1>&2 2>> "$tmpdir/fossil_replay.txt"
    end_time_ns=$(date +%s%N)

    # Check for failures
    if [ ! -e "$tmpdir/fossil_replay.csv" ]; then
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
    cat "$tmpdir/fossil_replay.csv" >> "$2"
done
rm -f "$tmpdir/fossil_replay.csv"
