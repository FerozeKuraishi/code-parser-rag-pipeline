"""Pure adjacent-range packing; local draft corrected against independent contracts."""


def pack_spans(data: bytes, spans: list[tuple[int, int]], fits) -> list[tuple[int, int]]:
    previous = None
    for start, end in spans:
        if not 0 <= start < end <= len(data) or (previous is not None and start != previous):
            raise ValueError("Invalid or disconnected structural source ranges")
        previous = end
    if not spans:
        return []
    packed = []
    start, end = spans[0]
    for upcoming, stop in spans[1:]:
        if fits(data[start:stop]):
            end = stop
        else:
            packed.append((start, end))
            start, end = upcoming, stop
    return [*packed, (start, end)]
