"""Dev-only: finds bullet_template/metric wording that would satisfy some
OTHER skill's requirement tokens regardless of which {skill} fills the slot
-- the root cause of every false-positive hallucination flag hit while
building this dataset. Not part of the pipeline; run manually after editing
skill_bank.py."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))
import _paths  # noqa: E402,F401
from app.core.evidence import content_tokens, stem  # noqa: E402
from skill_bank import ROLES  # noqa: E402


def fixed_tokens(template: str, metric: str) -> set[str]:
    fixed_text = template.replace("{skill}", "").replace("{metric}", metric)
    return content_tokens(fixed_text)


for role in ROLES:
    for other_skill in role.all_skills:
        req_tokens = content_tokens(other_skill)
        if not req_tokens:
            continue
        for template in role.bullet_templates:
            for metric in role.metrics:
                ft = fixed_tokens(template, metric)
                ft_stems = {stem(t) for t in ft}
                if all(t in ft or stem(t) in ft_stems for t in req_tokens):
                    print(f"[{role.name}] skill={other_skill!r} collides with template={template!r} metric={metric!r}")
