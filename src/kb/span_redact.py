"""Coordinate-targeted secret redaction preserving line counts and surrounding identifiers."""

import re


def redact_findings(
    raw: bytes, findings: list[dict], *, is_properties: bool = False
) -> tuple[bytes, int]:
    encoding = "utf-8"
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        if is_properties:
            encoding = "iso-8859-1"
            text = raw.decode("iso-8859-1")
        else:
            raise ValueError("Cannot decode file for redaction") from None

    for item in findings:
        if (
            not isinstance(item, dict)
            or not isinstance(item.get("Secret"), str)
            or not item["Secret"]
        ):
            raise ValueError("Invalid finding")

    if not findings:
        return raw, 0

    lines = text.splitlines(keepends=True)
    line_offsets = [0]
    for line in lines:
        line_offsets.append(line_offsets[-1] + len(line))
    num_lines = len(lines)

    candidates: list[tuple[int, int, str]] = []
    unmatched: list[str] = []

    for item in sorted(findings, key=lambda f: len(f["Secret"]), reverse=True):
        secret = item["Secret"]
        start_line = item.get("StartLine")
        start_col = item.get("StartColumn")
        end_line = item.get("EndLine")

        matched_in_window = False
        if isinstance(start_line, int) and 1 <= start_line <= num_lines:
            if isinstance(start_col, int) and start_col >= 1:
                exact = line_offsets[start_line - 1] + (start_col - 1)
                if text[exact : exact + len(secret)] == secret:
                    candidates.append((exact, exact + len(secret), secret))
                    matched_in_window = True
            if not matched_in_window:
                last_line = min(
                    num_lines,
                    max(
                        end_line
                        if isinstance(end_line, int) and end_line >= start_line
                        else start_line,
                        start_line + secret.count("\n"),
                    ),
                )
                win_start = line_offsets[start_line - 1]
                win_end = line_offsets[last_line]
                window = text[win_start:win_end]
                for m in re.finditer(re.escape(secret), window):
                    candidates.append((win_start + m.start(), win_start + m.end(), secret))
                    matched_in_window = True
        else:
            unmatched.append(secret)
            continue

        if not matched_in_window:
            unmatched.append(secret)

    candidates.sort(key=lambda s: (s[0], -(s[1] - s[0])))
    kept: list[tuple[int, int, str]] = []
    for start, end, secret in candidates:
        if any(start < k_end and end > k_start for k_start, k_end, _ in kept):
            continue
        kept.append((start, end, secret))

    # Fallback only when a finding had missing/shifted coordinates and was not already covered.
    for secret in unmatched:
        for m in re.finditer(re.escape(secret), text):
            s_pos, e_pos = m.start(), m.end()
            if not any(s_pos < k_end and e_pos > k_start for k_start, k_end, _ in kept):
                kept.append((s_pos, e_pos, secret))
        kept.sort(key=lambda s: (s[0], -(s[1] - s[0])))

    parts = []
    cursor = 0
    for start, end, secret in kept:
        parts.append(text[cursor:start])
        parts.append("[REDACTED]" + ("\n" * secret.count("\n")))
        cursor = end
    parts.append(text[cursor:])
    return "".join(parts).encode(encoding), len(kept)
