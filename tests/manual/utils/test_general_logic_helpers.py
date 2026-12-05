def get_is_reasoning(mdl):
    mdl_lower = mdl.lower()
    return (
        (mdl_lower.startswith("o") and ("o1" in mdl_lower or "o3" in mdl_lower))
        or "reason" in mdl_lower
        or "think" in mdl_lower
        or "flash-lite" in mdl_lower
    )


print("deepseek/deepseek-r1:", get_is_reasoning("deepseek/deepseek-r1"))
print("deepseek-r1:", get_is_reasoning("deepseek-r1"))
print("o3-mini:", get_is_reasoning("o3-mini"))
