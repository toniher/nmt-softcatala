"""FLORES-200 comparison of two library sets. Run through flores.sh."""
import argparse
import glob
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

LINES = 1012
LANGS = dict(cat="cat_Latn", deu="deu_Latn", eng="eng_Latn", eus="eus_Latn", fra="fra_Latn",
             glg="glg_Latn", ita="ita_Latn", jpn="jpn_Jpan", nld="nld_Latn", oci="oci_Latn",
             por="por_Latn", spa="spa_Latn")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read().split("\n")[:-1]


def devtest(bench, lang):
    return read(f"{bench}/flores/flores200_dataset/devtest/{LANGS[lang]}.devtest")


def translate(args):
    # Imported here: the scoring environment does not have these.
    import ctranslate2
    import lxml.etree
    import regex
    from nmt_sc.ctranslate import CTranslate

    source = devtest(args.bench, args.pair[:3])[:args.limit]
    model = CTranslate(f"{args.bench}/models", args.pair)
    model.translate_parallel(source[0])  # warm-up, outside the timing
    errors = []

    def one(sentence):
        try:
            return model.translate_parallel(sentence).replace("\n", " ")
        except Exception as e:
            errors.append(f"{type(e).__name__}: {e}")
            return ""

    start = time.time()
    with ThreadPoolExecutor(model.inter_threads) as executor:
        result = list(executor.map(one, source))
    seconds = time.time() - start
    assert len(result) == min(args.limit, LINES), f"{args.pair}: {len(result)} lines"

    meta = dict(pair=args.pair, seconds=round(seconds, 2), lines=len(result), errors=len(errors),
                first_error=errors[0] if errors else None, ctranslate2=ctranslate2.__version__,
                lxml=lxml.etree.__version__, regex=regex.__version__)
    with open(args.output + ".json", "w", encoding="utf-8") as f:
        json.dump(meta, f)
    # Written last and atomically: its presence marks the run as complete.
    with open(args.output + ".tmp", "w", encoding="utf-8") as f:
        f.write("".join(line + "\n" for line in result))
    os.replace(args.output + ".tmp", args.output)
    print(json.dumps(meta), flush=True)


def meta(path):
    with open(path + ".json", encoding="utf-8") as f:
        return json.load(f)


def score(args):
    from sacrebleu.metrics import BLEU, CHRF

    out, rows, samples = args.results, [], []
    for old_path in sorted(glob.glob(f"{out}/*.old")):
        pair = os.path.basename(old_path)[:7]
        new_path = f"{out}/{pair}.new"
        source, reference = devtest(args.bench, pair[:3]), devtest(args.bench, pair[4:])
        old, new = read(old_path), read(new_path)
        assert len(old) == len(new) == len(reference) == LINES, pair
        bleu = BLEU(tokenize="ja-mecab" if pair[4:] == "jpn" else "13a")
        scores = [metric.corpus_score(hyp, [reference]).score
                  for metric in (bleu, CHRF()) for hyp in (old, new)]
        different = [i for i in range(LINES) if old[i] != new[i]]
        rows.append((pair, *scores, len(different), meta(old_path)["errors"], meta(new_path)["errors"]))
        samples += [f"{pair} {i + 1}\n  src {source[i]}\n  old {old[i]}\n  new {new[i]}\n"
                    for i in different[:20]]

    report = ["Versions: " + "; ".join(
        f"{env} " + ", ".join(f"{k} {meta(glob.glob(f'{out}/*.{env}')[0])[k]}"
                              for k in ("ctranslate2", "lxml", "regex"))
        for env in ("old", "new")), "",
        "| pair | BLEU old | BLEU new | chrF old | chrF new | lines differing | errors old/new |",
        "|---|---|---|---|---|---|---|"]
    report += [f"| {r[0]} | {r[1]:.2f} | {r[2]:.2f} | {r[3]:.2f} | {r[4]:.2f} | {r[5]} | {r[6]}/{r[7]} |"
               for r in rows]
    mean = [sum(r[i] for r in rows) / len(rows) for i in range(1, 5)]
    report += [f"| **mean ({len(rows)})** | {mean[0]:.3f} | {mean[1]:.3f} | {mean[2]:.3f} | {mean[3]:.3f} "
               f"| {sum(r[5] for r in rows)} | {sum(r[6] for r in rows)}/{sum(r[7] for r in rows)} |", ""]

    for path in sorted(glob.glob(f"{out}/*.old2")):
        pair = os.path.basename(path)[:7]
        different = sum(a != b for a, b in zip(read(path), read(f"{out}/{pair}.old")))
        report.append(f"Noise control {pair}: old run twice, {different} lines differ")

    speed = {}
    for path in glob.glob(f"{out}/speed/*.json"):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        env = os.path.basename(path).split(".")[1]
        speed.setdefault(data["pair"], {}).setdefault(env, []).append(data["seconds"])
    if speed:
        report += ["", "| speed, run alone | old s (median) | new s (median) | change |", "|---|---|---|---|"]
        for pair, times in sorted(speed.items()):
            old, new = (sorted(times[env])[len(times[env]) // 2] for env in ("old", "new"))
            report.append(f"| {pair} | {old:.2f} | {new:.2f} | {100 * (new - old) / old:+.1f}% |")

    for name, text in (("report.md", report), ("differences.txt", samples)):
        with open(f"{out}/{name}", "w", encoding="utf-8") as f:
            f.write("\n".join(text) + "\n")
    print("\n".join(report))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--bench", default="/bench")
    commands = parser.add_subparsers(required=True)
    command = commands.add_parser("translate")
    command.add_argument("pair")
    command.add_argument("output")
    command.add_argument("--limit", type=int, default=LINES)
    command.set_defaults(run=translate)
    command = commands.add_parser("score")
    command.add_argument("results")
    command.set_defaults(run=score)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
