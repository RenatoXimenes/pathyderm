"""
Skill Loader — Load and apply Skills to the agent.

Inspirado no Claude Code: "Skills are markdown files that define reusable prompts
and workflows. When you type /skill-name, Claude loads that skill's instructions
and executes the described task."

Allows you to create reusable research workflows like Markdown files
which modify the system prompt and filter agent tools.
"""

import logging
import os
import re
from dataclasses import dataclass, field

agent_logger = logging.getLogger("pathrag_agent")

# Standard skill directory.
# Solve for <repo_root>/.agent/skills (the real place where SKILL.md live).
# The old path (<repo_root>/kills) did not exist, so the feature became mute.
_REPO_ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
_SKILLS_DIR = os.environ.get("PATHRAG_SKILLS_DIR") or os.path.join(_REPO_ROOT, ".agent", "skills")


@dataclass
class Skill:
    """It represents a loaded skill."""

    name: str
    description: str = ""
    allowed_tools: list[str] = field(default_factory=list)
    system_prompt_addon: str = ""
    default_top_k: int = 0
    model_override: str = ""
    body: str = ""


def _parse_frontmatter(content: str) -> tuple[dict, str]:
    """Extracts YAML frontmatter from Markdown content.

    Returns:
        (metadata_dict, body_text)
    """
    if not content.startswith("---"):
        return {}, content

    end_idx = content.find("---", 3)
    if end_idx == -1:
        return {}, content

    frontmatter = content[3:end_idx].strip()
    body = content[end_idx + 3 :].strip()

    # Simplified YAML Parse (without import pyyaml)
    metadata = {}
    for line in frontmatter.split("\n"):
        line = line.strip()
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip()
        value = value.strip().strip('"').strip("'")

        # Treats single lists separated by comma
        if "," in value and key in ("allowed_tools",):
            metadata[key] = [v.strip() for v in value.split(",") if v.strip()]
        else:
            metadata[key] = value

    return metadata, body


def list_skills(skills_dir: str = "") -> list[dict]:
    """List all available skills.

    Returns:
        List of dicts with name and description of each skill.
    """
    base = skills_dir or _SKILLS_DIR
    base = os.path.abspath(base)

    if not os.path.isdir(base):
        return []

    skills = []
    for entry in sorted(os.listdir(base)):
        skill_md = os.path.join(base, entry, "SKILL.md")
        if os.path.isfile(skill_md):
            try:
                with open(skill_md, encoding="utf-8") as f:
                    content = f.read(2000)  # Read only frontmatter + start
                meta, _ = _parse_frontmatter(content)
                skills.append(
                    {
                        "name": entry,
                        "description": meta.get("description", ""),
                    }
                )
            except Exception as e:
                agent_logger.warning(f"Erro lendo skill '{entry}': {e}")

    return skills


def load_skill(name: str, skills_dir: str = "") -> Skill | None:
    """Loads a skill by name.

    Args:
        name: Skills name (directory name).
        skills_dir: Base directory (optional, uses default).

    Returns:
        Skill loaded or None if not found.
    """
    base = skills_dir or _SKILLS_DIR
    base = os.path.abspath(base)

    skill_md = os.path.join(base, name, "SKILL.md")
    if not os.path.isfile(skill_md):
        agent_logger.warning(f"Skill '{name}' não encontrada em {base}")
        return None

    try:
        with open(skill_md, encoding="utf-8") as f:
            content = f.read()

        meta, body = _parse_frontmatter(content)

        allowed_tools = meta.get("allowed_tools", [])
        if isinstance(allowed_tools, str):
            allowed_tools = [t.strip() for t in allowed_tools.split(",") if t.strip()]

        return Skill(
            name=name,
            description=meta.get("description", ""),
            allowed_tools=allowed_tools,
            system_prompt_addon=meta.get("system_prompt_addon", ""),
            default_top_k=int(meta.get("default_top_k", 0)),
            model_override=meta.get("model_override", ""),
            body=body,
        )
    except Exception as e:
        agent_logger.error(f"Erro carregando skill '{name}': {e}")
        return None


def apply_skill(
    skill: Skill, system_prompt: str, tools_schema: list[dict]
) -> tuple[str, list[dict]]:
    """Apply a skill to the system prompt and schema tools.

    Args:
        skill: Skill carregada.
        system_prompt: Current agent prompt system.
        tools_schema: List of agent tool schemas.

    Returns:
        (system_prompt_modificado, tools_filtradas)
    """
    # 1. Inject skill instructions into system prompt
    skill_section = f"\n\n# Skill Ativa: {skill.name}\n"
    if skill.description:
        skill_section += f"> {skill.description}\n\n"
    if skill.body:
        skill_section += skill.body + "\n"
    if skill.system_prompt_addon:
        skill_section += f"\n{skill.system_prompt_addon}\n"

    modified_prompt = system_prompt + skill_section

    # 2. Filtra tools se a skill define allowed_tools
    if skill.allowed_tools:
        # Always includes submit_answer (required to close)
        allowed = set(skill.allowed_tools) | {"submit_answer"}
        filtered_tools = [t for t in tools_schema if t["function"]["name"] in allowed]

        agent_logger.info(
            f"[Skill '{skill.name}'] Tools filtradas: {len(filtered_tools)}/{len(tools_schema)} "
            f"({', '.join(skill.allowed_tools)})"
        )
    else:
        filtered_tools = tools_schema

    agent_logger.info(
        f"[Skill '{skill.name}'] Ativada. Instruções injetadas ({len(skill.body)} chars)."
    )

    return modified_prompt, filtered_tools


def detect_skill_in_query(query: str) -> tuple[str | None, str]:
    """Detects skill prefix in the user's query.

    Formatos suportados:
        /skill:contractual review what is the fine?
        /contractual review what is the fine?

    Returns:
        (skill_name ou None, query_limpa)
    """
    # Format: /skill:name or /name
    match = re.match(r"^/(?:skill:)?([a-zA-Z0-9_-]+)\s+(.*)", query, re.DOTALL)
    if match:
        return match.group(1), match.group(2).strip()
    return None, query
