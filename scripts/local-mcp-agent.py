"""Fully local MCP agent: an Ollama model answers questions using only the kb MCP tools.

The server is launched exactly as `.mcp.json` describes (the Docker watcher by default), and the
model sees the server's own instructions and tool schemas, nothing else. Each answer is reported
with whether its cited string was actually returned by a tool, so fabricated citations show up.

    bash scripts/kb-wsl.sh python scripts/local-mcp-agent.py --model gpt-oss:20b "question" ...
"""

import argparse
import json
import os
import re
import time
from pathlib import Path

import anyio
import httpx
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

FORMAT = (
    "Answer only from kb tool results; never invent keys or citations. Reply with one paragraph "
    "naming the natural key (nkey) of the answering unit, then a final line "
    '"Citation: <citation>" copied exactly from a tool result.'
)
CITATION = re.compile(r"[\w.-]+@[0-9a-f]{7,40}:[^\s`#]+#L\d+-L\d+")


def compact(result, limit=12000):
    """Tool output for the model: structured JSON with long source bodies trimmed."""
    if result.is_error:
        return json.dumps({"error": " ".join(item.text for item in result.content)})
    data = result.structured_content or {}
    for hit in data.get("hits", []) + data.get("parts", []):
        hit["content"] = hit["content"][:1500]
    return json.dumps(data)[:limit]


async def ask(session, tools, instructions, question, args):
    messages = [
        {"role": "system", "content": f"{instructions}\n\n{FORMAT}"},
        {"role": "user", "content": question},
    ]
    seen, calls = "", []
    async with httpx.AsyncClient(trust_env=False, timeout=600) as http:
        for turn in range(1, args.max_turns + 1):
            response = await http.post(
                f"{args.ollama}/api/chat",
                json={
                    "model": args.model,
                    "messages": messages,
                    "tools": tools,
                    "stream": False,
                    "keep_alive": "10m",
                    "options": {"num_ctx": args.num_ctx, "temperature": 0},
                },
            )
            response.raise_for_status()
            message = response.json()["message"]
            messages.append(message)
            if not message.get("tool_calls"):
                answer = message.get("content", "")
                cited = CITATION.findall(answer.splitlines()[-1] if answer else "")
                return {
                    "answer": answer,
                    "turns": turn,
                    "tool_calls": calls,
                    "citation": cited[-1] if cited else None,
                    "citation_from_tool": bool(cited) and cited[-1] in seen,
                }
            for call in message["tool_calls"]:
                name, arguments = call["function"]["name"], call["function"]["arguments"]
                calls.append(name)
                output = compact(await session.call_tool(name, arguments))
                seen += output
                messages.append({"role": "tool", "tool_name": name, "content": output})
    return {
        "answer": None,
        "turns": args.max_turns,
        "tool_calls": calls,
        "citation": None,
        "citation_from_tool": False,
    }


async def main(args):
    server = json.loads(Path(args.mcp_config).read_text())["mcpServers"]["kb"]
    parameters = StdioServerParameters(command=server["command"], args=server["args"])
    with open(os.devnull, "w") as quiet:
        async with stdio_client(parameters, errlog=quiet) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=300) as session:
                instructions = (await session.initialize()).instructions or ""
                tools = [
                    {
                        "type": "function",
                        "function": {
                            "name": tool.name,
                            "description": tool.description,
                            "parameters": tool.input_schema,
                        },
                    }
                    for tool in (await session.list_tools()).tools
                ]
                for question in args.questions:
                    started = time.monotonic()
                    result = await ask(session, tools, instructions, question, args)
                    result.update(
                        question=question,
                        model=args.model,
                        seconds=round(time.monotonic() - started, 1),
                    )
                    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--model", required=True, help="Ollama model with tool calling")
    parser.add_argument("--mcp-config", default=".mcp.json")
    parser.add_argument(
        "--ollama", default=os.environ.get("KB_OLLAMA_URL", "http://127.0.0.1:11434")
    )
    parser.add_argument("--num-ctx", type=int, default=16384)
    parser.add_argument("--max-turns", type=int, default=8)
    anyio.run(main, parser.parse_args())
