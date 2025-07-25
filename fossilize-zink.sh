#!/usr/bin/env bash
# Copyright © 2019 Intel Corporation
# Copyright © 2025 Igalia S.L.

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

# A script that can be used to create vulkan fossils for shader-db
# dumps using zink.  Call it from the base of shader-db, with an arg
# of the collection of GL shaders (all in leaf directories, we
# assume).

shader_db_dir="$(dirname "$(readlink -f "${0}")")"

if [ -z "$FOSSILIZE_BUILD_PATH" ]; then
    FOSSILIZE_BUILD_PATH="$HOME/source/Fossilize"
fi

export VK_LAYER_PATH="$FOSSILIZE_BUILD_PATH/layer:$VK_LAYER_PATH"
export VK_INSTANCE_LAYERS="VK_LAYER_fossilize"
export MESA_LOADER_DRIVER_OVERRIDE=zink

if [ -z "$1" ]; then
    BASE=shaders
else
    BASE=$1
fi

set -ex
for app in `find $BASE -type d`; do
    # Check that it's a leaf directory, so we dont do .
    if [ `find $app -type d | wc -l` -eq 1 ] && [ `find $app -type f | grep shader_test | wc -l` -ne 0 ]; then
	echo $app

	export FOSSILIZE_DUMP_PATH="$shader_db_dir/fossils/zink/$app"
	mkdir -p `dirname $FOSSILIZE_DUMP_PATH`

	# Capture fossils, but if we crash out then delete whatever we'd captured.
	./run $app > /dev/null || rm -f $shader_db_dir/fossils/zink/*$app.foz
    fi
done

