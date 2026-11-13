"""Mask SQL*Plus boundary commands without moving source offsets or touching SQL literals."""

import re

DIRECTIVE = re.compile(
    r"^[ \t]*(?:(?:REM(?:ARK)?|PROMPT|SET|SPOOL|WHENEVER|DEFINE|UNDEFINE|ACCEPT|COLUMN|"
    r"CONNECT|CONN|EXIT|DISCONNECT|HOST|START)\b|@@?|/[ \t]*(?:\r?\n)?$)",
    re.IGNORECASE,
)
DOLLAR = re.compile(r"\$(?:[A-Za-z_][A-Za-z_0-9]*)?\$")
ALTERNATIVE = re.compile(r"(?:nq|q)'(.)", re.IGNORECASE)


def mask_sqlplus(text: str) -> tuple[str, bool]:
    boundary, found, quoted = True, False, None
    backslash_escape = False
    lines = []
    for line in text.splitlines(keepends=True):
        if boundary and quoted is None and DIRECTIVE.match(line):
            lines.append("".join(c if c in "\r\n" else " " for c in line))
            found = True
            continue
        lines.append(line)
        i = 0
        while i < len(line):
            if quoted is not None:
                if line.startswith(quoted, i):
                    if len(quoted) == 1 and line.startswith(quoted * 2, i):
                        i += 2
                        continue
                    i += len(quoted)
                    quoted = None
                    backslash_escape = False
                elif backslash_escape and line[i] == "\\":
                    i += 2
                else:
                    i += 1
                continue
            char = line[i]
            if line.startswith("--", i):
                break
            if line.startswith("/*", i):
                quoted = "*/"
                i += 2
                continue
            if char.isspace():
                i += 1
                continue
            if char == ";":
                boundary = True
                i += 1
                continue
            boundary = False
            if char in "'\"`":
                quoted = char
                # Oracle/standard SQL doubles quotes. Only explicit PostgreSQL E strings
                # use backslash escapes; a Windows path must not hide the next statement.
                backslash_escape = (
                    char == "'"
                    and line[i - 1 : i].lower() == "e"
                    and (i < 2 or not (line[i - 2].isalnum() or line[i - 2] == "_"))
                )
            elif (i == 0 or not (line[i - 1].isalnum() or line[i - 1] == "_")) and (
                match := ALTERNATIVE.match(line, i)
            ):
                delimiter = match[1]
                quoted = {"[": "]", "{": "}", "(": ")", "<": ">"}.get(delimiter, delimiter) + "'"
                i = match.end()
                continue
            elif char == "$" and (match := DOLLAR.match(line, i)):
                quoted = match[0]
                i = match.end()
                continue
            i += 1
    return "".join(lines), found
