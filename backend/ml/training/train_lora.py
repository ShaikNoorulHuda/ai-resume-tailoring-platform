"""QLoRA supervised fine-tuning of the resume-tailoring model.

Usage:
    python train_lora.py --config config.yaml
    python train_lora.py --config config.yaml --model Qwen/Qwen2.5-1.5B-Instruct --output_dir ../experiments/lora_v2

No hardcoded machine-specific paths: everything comes from config.yaml
(overridable per-flag), all paths are relative to this file's directory.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompt_format import dataset_to_text  # noqa: E402

THIS_DIR = Path(__file__).resolve().parent


def load_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=str, default="config.yaml")
    parser.add_argument("--model", type=str, default=None, help="override base_model")
    parser.add_argument("--output_dir", type=str, default=None, help="override training.output_dir")
    parser.add_argument("--num_train_epochs", type=float, default=None)
    parser.add_argument("--max_train_examples", type=int, default=None, help="debug: cap train set size")
    args = parser.parse_args()

    cfg = yaml.safe_load((THIS_DIR / args.config).read_text(encoding="utf-8"))
    if args.model:
        cfg["base_model"] = args.model
    if args.output_dir:
        cfg["training"]["output_dir"] = args.output_dir
    if args.num_train_epochs:
        cfg["training"]["num_train_epochs"] = args.num_train_epochs

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available():
        print("WARNING: no CUDA device visible. QLoRA 4-bit needs bitsandbytes' CUDA kernels; "
              "this will fail or fall back to something far slower on CPU. Aborting rather than "
              "silently training on CPU and reporting misleading timings.", file=sys.stderr)
        sys.exit(1)

    print(f"base_model={cfg['base_model']}")
    print(f"GPU: {torch.cuda.get_device_name(0)}, {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB VRAM")

    q = cfg["quantization"]
    bnb_config = BitsAndBytesConfig(
        load_in_4bit=q["load_in_4bit"],
        bnb_4bit_quant_type=q["bnb_4bit_quant_type"],
        bnb_4bit_compute_dtype=getattr(torch, q["bnb_4bit_compute_dtype"]),
        bnb_4bit_use_double_quant=q["bnb_4bit_use_double_quant"],
    )

    tokenizer = AutoTokenizer.from_pretrained(cfg["base_model"])
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(
        cfg["base_model"],
        quantization_config=bnb_config,
        device_map="auto",
        dtype=torch.bfloat16,
    )
    model.config.use_cache = False  # required for gradient checkpointing

    lc = cfg["lora"]
    lora_config = LoraConfig(
        r=lc["r"],
        lora_alpha=lc["lora_alpha"],
        lora_dropout=lc["lora_dropout"],
        target_modules=lc["target_modules"],
        bias=lc["bias"],
        task_type=lc["task_type"],
    )

    train_examples = load_jsonl(THIS_DIR / cfg["data"]["train_path"])
    val_examples = load_jsonl(THIS_DIR / cfg["data"]["val_path"])
    if args.max_train_examples:
        train_examples = train_examples[: args.max_train_examples]
        val_examples = val_examples[: min(len(val_examples), max(4, args.max_train_examples // 4))]

    train_texts = [dataset_to_text(ex, tokenizer) for ex in train_examples]
    val_texts = [dataset_to_text(ex, tokenizer) for ex in val_examples]
    train_ds = Dataset.from_dict({"text": train_texts})
    val_ds = Dataset.from_dict({"text": val_texts})
    print(f"train examples: {len(train_ds)}, val examples: {len(val_ds)}")

    t = cfg["training"]
    output_dir = str((THIS_DIR / t["output_dir"]).resolve())
    sft_config = SFTConfig(
        output_dir=output_dir,
        num_train_epochs=t["num_train_epochs"],
        per_device_train_batch_size=t["per_device_train_batch_size"],
        gradient_accumulation_steps=t["gradient_accumulation_steps"],
        learning_rate=t["learning_rate"],
        lr_scheduler_type=t["lr_scheduler_type"],
        warmup_ratio=t["warmup_ratio"],
        max_length=t["max_seq_length"],
        logging_steps=t["logging_steps"],
        eval_steps=t["eval_steps"],
        eval_strategy="steps",
        save_steps=t["save_steps"],
        save_total_limit=t["save_total_limit"],
        bf16=t["bf16"],
        gradient_checkpointing=t["gradient_checkpointing"],
        optim=t["optim"],
        report_to=t["report_to"],
        dataset_text_field="text",
        packing=False,
        seed=cfg["seed"],
    )

    trainer = SFTTrainer(
        model=model,
        args=sft_config,
        train_dataset=train_ds,
        eval_dataset=val_ds,
        peft_config=lora_config,
        processing_class=tokenizer,
    )

    start = time.time()
    train_result = trainer.train()
    elapsed = time.time() - start

    trainer.save_model(output_dir)
    tokenizer.save_pretrained(output_dir)

    metadata = {
        "base_model": cfg["base_model"],
        "lora_config": lc,
        "quantization": q,
        "training_config": t,
        "seed": cfg["seed"],
        "n_train_examples": len(train_ds),
        "n_val_examples": len(val_ds),
        "train_runtime_seconds": round(elapsed, 1),
        "final_train_loss": train_result.metrics.get("train_loss"),
        "gpu": torch.cuda.get_device_name(0),
    }
    (Path(output_dir) / "training_metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"done in {elapsed:.1f}s. adapter + metadata saved to {output_dir}")
    print(json.dumps(metadata, indent=2))


if __name__ == "__main__":
    main()
