#!/bin/bash
set -e

machine=$1
color=$2

stream_container() {
    container=$1
    prefix="\x1b[${color}m[$machine/$container]\x1b[0m "

    docker logs -f --tail 10 "$container" </dev/null 2>&1 \
        | sed -u 's/127\.0\.0\.1 - - //g; s/127\.0\.0\.1 //g' \
        | sed -u "s|^|$prefix|"
}

# one stream per running container
while IFS= read -r container; do
    stream_container "$container" &
done < <(docker ps --format '{{.Names}}')

wait
