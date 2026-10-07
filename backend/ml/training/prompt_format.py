"""Shared instruction/chat formatting for both training and inference, so
the exact prompt the model was fine-tuned on is the exact prompt used to
query it afterwards (a training/inference prompt mismatch is one of the
most common causes of LoRA fine-tunes underperforming their base model)."""

from __future__ import annotations

import json

SYSTEM_PROMPT = """You are an evidence-grounded resume tailoring model.

Rules:
- Never invent candidate experience.
- Never invent employment.
- Never invent education.
- Never invent certifications.
- Never invent technologies.
- Never invent numerical achievements.
- Never change dates.
- Never change employer names.
- Never add unsupported skills.
- You may rewrite and reorder existing evidence.
- You may use terminology from the job description only when supported by candidate evidence.
- Optimise for ATS readability without keyword stuffing."""


def user_prompt(job_description: str, candidate_profile: str, master_resume: str) -> str:
    return (
        f"JOB DESCRIPTION:\n{job_description}\n\n"
        f"CANDIDATE PROFILE:\n{candidate_profile}\n\n"
        f"MASTER RESUME:\n{master_resume}\n\n"
        f"TASK:\nCreate an ATS-optimised resume for this job. Only rephrase and reorder what "
        f"the candidate resume already states. Do not add any skill, technology, employer, date, "
        f"number or qualification that is not already present in the master resume."
    )


def to_chat_messages(example: dict, include_assistant: bool = True) -> list[dict]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt(example["job_description"], example["candidate_profile"], example["master_resume"])},
    ]
    if include_assistant:
        messages.append({"role": "assistant", "content": example["tailored_resume"]})
    return messages


def dataset_to_text(example: dict, tokenizer) -> str:
    """Renders one training example as the tokenizer's full chat-template
    string (used by SFTTrainer's text-column mode)."""
    messages = to_chat_messages(example, include_assistant=True)
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=False)


if __name__ == "__main__":
    example = {
        "job_description": "Senior AI Engineer -- RAG, Python required.",
        "candidate_profile": "Jane Doe. AI Engineer with 3 years in Python, RAG.",
        "master_resume": "Jane Doe\n\nExperience\nAI Engineer, Acme (2023-01 - Present)\n- Built a RAG pipeline",
        "tailored_resume": "Jane Doe\n\nExperience\nAI Engineer, Acme (2023-01 - Present)\n- Built a RAG pipeline",
    }
    print(json.dumps(to_chat_messages(example), indent=2))
