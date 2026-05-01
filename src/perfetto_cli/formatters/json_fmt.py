from __future__ import annotations

import json

from perfetto_cli.types import CommandResult


def format_json(result: CommandResult) -> str:
    return json.dumps(result.to_dict(), ensure_ascii=False)
