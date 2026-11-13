"""Local-worker diff scaffold, corrected to consume status fields before paths."""

import re


def parse_name_status_z(data: bytes) -> set[str]:
    if not isinstance(data, bytes) or (data and not data.endswith(b"\0")):
        raise ValueError("Malformed Git diff")
    fields = data.split(b"\0")[:-1]
    result = set()
    index = 0
    try:
        while index < len(fields):
            status = fields[index].decode("ascii")
            index += 1
            if status in {"A", "M", "D", "T"}:
                count = 1
            elif re.fullmatch(r"[RC][0-9]{1,3}", status) and int(status[1:]) <= 100:
                count = 2
            else:
                raise ValueError("Malformed Git diff")
            if len(fields) - index < count:
                raise ValueError("Malformed Git diff")
            for raw in fields[index : index + count]:
                if not raw:
                    raise ValueError("Malformed Git diff")
                result.add(raw.decode("utf-8"))
            index += count
    except UnicodeError:
        raise ValueError("Malformed Git diff") from None
    return result
