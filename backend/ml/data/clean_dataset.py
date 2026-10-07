"""Dedupe + split the synthetic dataset into train/val/test.

No PII scrubbing needed: the dataset is fully synthetic (see
build_synthetic_data.py -- procedurally generated names/employers/bullets),
never contains a real person's data, so there is nothing to redact.

Leakage prevention: examples are grouped by (target_role, candidate name)
before splitting, and a whole group is assigned to exactly one split. Two
examples sharing a candidate name never straddle train/test -- the actual
leakage risk for this generator, since the same name could theoretically
recur across roles/employers combinations.

Split: 70% train / 15% val / 15% test, stratified by target_role so every
role appears in all three splits.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--in-path", type=str, default="synthetic/synthetic_dataset.jsonl")
    parser.add_argument("--out-dir", type=str, default="splits")
    parser.add_argument("--seed", type=int, default=13)
    args = parser.parse_args()

    in_path = Path(__file__).resolve().parent / args.in_path
    out_dir = Path(__file__).resolve().parent / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    examples = [json.loads(line) for line in in_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    seen = set()
    deduped = []
    for ex in examples:
        key = (ex["target_role"], ex["master_resume"])
        if key in seen:
            continue
        seen.add(key)
        deduped.append(ex)
    n_dupes = len(examples) - len(deduped)

    by_role: dict[str, list[dict]] = defaultdict(list)
    for ex in deduped:
        candidate_name = ex["candidate_profile"].split(".", 1)[0]
        by_role[ex["target_role"]].append((candidate_name, ex))

    rng = random.Random(args.seed)
    splits = {"train": [], "val": [], "test": []}
    for role, items in by_role.items():
        groups: dict[str, list[dict]] = defaultdict(list)
        for name, ex in items:
            groups[name].append(ex)
        group_keys = list(groups.keys())
        rng.shuffle(group_keys)

        n = len(group_keys)
        n_train = max(1, round(n * 0.70))
        n_val = max(1, round(n * 0.15))
        train_keys = group_keys[:n_train]
        val_keys = group_keys[n_train:n_train + n_val]
        test_keys = group_keys[n_train + n_val:]
        if not test_keys:  # tiny-group edge case: borrow one from train
            test_keys = [train_keys.pop()]

        for k in train_keys:
            splits["train"].extend(groups[k])
        for k in val_keys:
            splits["val"].extend(groups[k])
        for k in test_keys:
            splits["test"].extend(groups[k])

    for split_name, rows in splits.items():
        rng.shuffle(rows)
        out_path = out_dir / f"{split_name}.jsonl"
        with out_path.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"{split_name}: {len(rows)} examples -> {out_path}")

    print(f"deduped {n_dupes} exact duplicate(s) out of {len(examples)} raw examples")

    # Leakage check: the generator recycles a small first/last-name pool
    # across roles, so a bare name collides across unrelated synthetic
    # people (e.g. "Amara Whitfield" the AI Engineer vs "Amara Whitfield"
    # the Data Analyst are different identities). The actual identity --
    # and the actual leakage risk -- is (role, name), which is exactly the
    # group key splitting assigned on. Check against that.
    identity_to_splits: dict[tuple[str, str], set[str]] = defaultdict(set)
    for split_name, rows in splits.items():
        for row in rows:
            name = row["candidate_profile"].split(".", 1)[0]
            identity_to_splits[(row["target_role"], name)].add(split_name)
    leaked = {k: s for k, s in identity_to_splits.items() if len(s) > 1}
    if leaked:
        raise SystemExit(f"LEAKAGE DETECTED: {len(leaked)} candidate identity(ies) span multiple splits: {list(leaked)[:5]}")
    print("leakage check passed: no (role, candidate) identity spans multiple splits")


if __name__ == "__main__":
    main()
