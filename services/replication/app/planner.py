def choose_nodes(chunk_id: int, nodes: list[str], count: int) -> list[str]:
    names = sorted(set(nodes))
    if not names:
        return []
    start = chunk_id % len(names)
    return (names[start:] + names[:start])[:count]
