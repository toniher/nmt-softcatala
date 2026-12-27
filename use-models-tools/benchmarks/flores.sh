#!/usr/bin/env bash
#
# Translates FLORES-200 devtest with every Softcatalà model under two sets of
# library versions and compares BLEU, chrF, output and speed. Docker only.
# Both sides use the nmt_sc code of the working tree; only the pins differ.
#
#   BENCH_DIR=...    models, data and results (default: ../nmt-flores-bench, ~2.5 GB)
#   BASE_REF=...     git ref with the "old" library versions
#                    (default: the last commit whose versions differ from NEW_REF)
#   NEW_REF=...      git ref with the "new" one (default: HEAD)
#   MODELS="..."     pairs to run (default: all, including cat-spa/spa-cat)
#   JOBS=4           translations run at once, 4 threads each
#   SPEED_MODELS=... pairs timed alone afterwards (3 runs of 200 sentences)
#
# Interrupted runs resume: finished translations are kept.

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
BENCH_DIR="$(realpath -m "${BENCH_DIR:-$REPO/../nmt-flores-bench}")"
NEW_REF="${NEW_REF:-HEAD}"
JOBS="${JOBS:-4}"
SPEED_MODELS="${SPEED_MODELS-eng-cat cat-eng cat-jpn}"
NOISE_MODELS="eng-cat cat-jpn deu-cat"
IMAGE=python:3.12.16-slim-bookworm

mkdir -p "$BENCH_DIR"/{dl,models,flores,home,req}

# Library versions at a git ref, one per line. Older commits have requirements.txt.
pins() {
    local dir=use-models-tools toml
    if toml="$(git -C "$REPO" show "$1:$dir/pyproject.toml" 2>/dev/null)"; then
        docker run --rm -i "$IMAGE" python -c 'import sys, tomllib
print(*tomllib.load(sys.stdin.buffer)["project"]["dependencies"], sep="\n")' <<< "$toml"
    else
        git -C "$REPO" show "$1:$dir/requirements.txt"
    fi
}

NEW_PINS="$(pins "$NEW_REF")"
if [ -z "${BASE_REF:-}" ]; then
    for ref in $(git -C "$REPO" log --format=%h "$NEW_REF" -- \
                 use-models-tools/pyproject.toml use-models-tools/requirements.txt); do
        [ "$(pins "$ref")" = "$NEW_PINS" ] || { BASE_REF=$ref; break; }
    done
    [ -n "${BASE_REF:-}" ] || { echo "No commit with other library versions; set BASE_REF." >&2; exit 1; }
fi
OLD_PINS="$(pins "$BASE_REF")"
echo "$OLD_PINS" > "$BENCH_DIR/req/old.txt"
echo "$NEW_PINS" > "$BENCH_DIR/req/new.txt"
echo "sacrebleu[ja]==2.6.0" > "$BENCH_DIR/req/score.txt"

# Reuse the download script with a manifest that also has the commented-out pairs.
cp "$REPO/models/download-models.sh" "$BENCH_DIR/dl/"
sed -E 's/^#((cat-spa|spa-cat)-)/\1/' "$REPO/models/models.list" > "$BENCH_DIR/dl/models.list"
MODELS="${MODELS:-$(grep -oE '^[a-z]{3}-[a-z]{3}' "$BENCH_DIR/dl/models.list" | xargs)}"

# Results are only reused when pins, code and models are all unchanged.
KEY="$(cd "$REPO" && cat "$BENCH_DIR"/req/{old,new}.txt "$BENCH_DIR/dl/models.list" \
        use-models-tools/nmt_sc/*.{py,srx} use-models-tools/benchmarks/flores.py | sha1sum | cut -c1-10)"
OUT="results/$KEY"
mkdir -p "$BENCH_DIR/$OUT/speed"

run() {
    docker run --rm -i --user "$(id -u):$(id -g)" \
        -v "$REPO":/repo:ro -v "$BENCH_DIR":/bench \
        -e HOME=/bench/home -e PYTHONPATH=/repo/use-models-tools -e PYTHONDONTWRITEBYTECODE=1 \
        -e CTRANSLATE_INTRA_THREADS=4 -w /bench "$IMAGE" bash -euo pipefail -c "$1"
}

echo "== environments (old: $BASE_REF, new: $NEW_REF)"
run 'for e in old new score; do
    [ -x venv-$e/bin/python ] && cmp -s req/$e.txt venv-$e/req.txt && continue
    python -m venv --clear venv-$e
    venv-$e/bin/pip install -q --disable-pip-version-check -r req/$e.txt
    cp req/$e.txt venv-$e/req.txt
done'

echo "== FLORES-200"
run '[ -d flores/flores200_dataset ] || python -c "
import tarfile, urllib.request
url = \"https://dl.fbaipublicfiles.com/nllb/flores200_dataset.tar.gz\"
with urllib.request.urlopen(url) as r, tarfile.open(fileobj=r, mode=\"r|gz\") as t:
    t.extractall(\"flores\", filter=\"data\")
"'

echo "== models"
MODELS="$MODELS" MODELS_DIR="$BENCH_DIR/models" "$BENCH_DIR/dl/download-models.sh"

FLORES=/repo/use-models-tools/benchmarks/flores.py

echo "== translate ($JOBS at a time)"
tasks=""
for p in $MODELS; do tasks+="old $p old"$'\n'"new $p new"$'\n'; done
for p in $NOISE_MODELS; do
    case " $MODELS " in *" $p "*) tasks+="old $p old2"$'\n' ;; esac
done
printf '%s' "$tasks" | run "xargs -P $JOBS -n 3 bash -c '
    [ -f $OUT/\$1.\$2 ] || venv-\$0/bin/python $FLORES translate \$1 $OUT/\$1.\$2'"

echo "== speed (one at a time)"
speed=""
for i in 1 2 3; do
    for p in $SPEED_MODELS; do
        case " $MODELS " in *" $p "*) speed+="old $p $i"$'\n'"new $p $i"$'\n' ;; esac
    done
done
printf '%s' "$speed" | run "xargs -r -n 3 bash -c '
    f=$OUT/speed/\$1.\$0.\$2
    [ -f \$f ] || venv-\$0/bin/python $FLORES translate --limit 200 \$1 \$f'"

echo "== score"
run "venv-score/bin/python $FLORES score $OUT"
echo "Report: $BENCH_DIR/$OUT/report.md"
