"""What a prompt lists: its skills (a chat's <agent_skills> block, v2's chat prompt, else the
Skills section every other run reads) and the tools a chat finds in its <dynamic_tool_catalog>."""

import re


def skill_list(instructions: str) -> str:
    """The chat's <agent_skills> block, or the Skills section up to its first blank line."""
    if "<agent_skills>\n" in instructions:
        start = instructions.index("<agent_skills>\n")
        return instructions[start : instructions.index("</agent_skills>", start)]
    start = instructions.index("# Skills\n")
    end = instructions.find("\n\n", start)
    return instructions[start : end if end != -1 else len(instructions)]


def catalog_tools(instructions: str) -> set[str]:
    """The tools of Atlas's namespaces a chat's <dynamic_tool_catalog> lists: those it may use
    beyond the 21 it sends."""
    start = instructions.index("<dynamic_tool_catalog>")
    listed = instructions[start : instructions.index("</dynamic_tool_catalog>", start)]
    found: list[str] = re.findall(r'tools="([^"]+)"', listed)
    return {name for names in found for name in names.split(",")}
