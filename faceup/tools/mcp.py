"""Минимальный MCP-клиент по stdio (JSON-RPC 2.0, newline-delimited).

Серверы задаются в /mcp: name -> {"command": "..."} (или "url" —包名 npm).
Инструменты серверов регистрируются как mcp__<server>__<tool> и попадают
в системный промпт. Без внешних библиотек.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
import urllib.request


class MCPError(RuntimeError):
    pass


class MCPClient:
    """Один долгоживущий процесс на сервер, синхронные вызовы JSON-RPC."""

    def __init__(self, name: str, command: str, timeout: float = 30) -> None:
        self.name = name
        self.command = command
        self.timeout = timeout
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._seq = 0
        self._failed = False
        self._tools: list[dict] | None = None

    def _start(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            return
        self._proc = subprocess.Popen(
            ["/bin/sh", "-c", self.command],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, bufsize=1)
        self._seq += 1
        rid = self._seq
        self._send({"jsonrpc": "2.0", "id": rid, "method": "initialize",
                    "params": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {},
                        "clientInfo": {"name": "FaceUpHarness",
                                       "version": "0.1.1"}}})
        self._read(rid)
        self._notify("notifications/initialized", {})

    def _send(self, obj: dict) -> None:
        assert self._proc is not None
        self._proc.stdin.write(json.dumps(obj) + "\n")
        self._proc.stdin.flush()

    def _read(self, rid: int) -> dict:
        assert self._proc is not None
        while True:
            line = self._proc.stdout.readline()
            if not line:
                raise MCPError(f"{self.name}: сервер закрыл поток")
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("id") == rid:
                if "error" in msg:
                    raise MCPError(f"{self.name}: {msg['error']}")
                return msg.get("result") or {}

    def _request(self, method: str, params: dict) -> dict:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                self._start()
            self._seq += 1
            rid = self._seq
            self._send({"jsonrpc": "2.0", "id": rid,
                        "method": method, "params": params})
            return self._read(rid)

    def _notify(self, method: str, params: dict) -> None:
        with self._lock:
            self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def list_tools(self) -> list[dict]:
        """Список инструментов сервера [{name, description, inputSchema}]."""
        if self._failed:
            return []
        try:
            result = self._request("tools/list", {})
            self._tools = result.get("tools", [])
            return self._tools
        except (MCPError, OSError, ValueError):
            self._failed = True
            return []

    def call(self, tool: str, arguments: dict) -> dict:
        if self._failed:
            raise MCPError(f"{self.name}: сервер недоступен")
        result = self._request("tools/call",
                               {"name": tool, "arguments": arguments})
        parts = [c.get("text", "") for c in result.get("content", [])
                 if isinstance(c, dict) and c.get("type") == "text"]
        text = "\n".join(str(p) for p in parts)
        return {"ok": not result.get("isError", False),
                "summary": f"mcp {self.name}/{tool}",
                "output": text[:8000]}

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
            except OSError:
                pass
            self._proc = None


class RemoteMCPClient:
    """Streamable HTTP MCP (JSON-RPC через POST), без OAuth-флоу.

    Токен берётся из поля token или env-переменной token_env. Для OAuth
    нужно externally полученный token — интерактивного логина здесь нет.
    """

    def __init__(self, name: str, url: str, token: str = "",
                 token_env: str = "") -> None:
        self.name = name
        self.url = url
        self.token = token or (os.environ.get(token_env, "") if token_env
                               else "")
        self._seq = 0
        self._tools: list[dict] | None = None

    def _rpc(self, method: str, params: dict) -> dict:
        self._seq += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._seq,
                           "method": method, "params": params}).encode()
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        req = urllib.request.Request(self.url, data=body, headers=headers)
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
        if raw.lstrip().startswith("event:") or "data:" in raw[:40]:
            for line in raw.splitlines():
                if line.startswith("data:"):
                    msg = json.loads(line[5:].strip())
                    if msg.get("id") == self._seq:
                        return msg.get("result") or {}
            return {}
        msg = json.loads(raw)
        if "error" in msg:
            raise MCPError(f"{self.name}: {msg['error']}")
        return msg.get("result") or {}

    def list_tools(self) -> list[dict]:
        self._tools = self._rpc("tools/list", {}).get("tools", [])
        return self._tools

    def call(self, tool: str, arguments: dict) -> dict:
        result = self._rpc("tools/call",
                           {"name": tool, "arguments": arguments})
        text = "\n".join(str(c.get("text", "")) for c in
                          result.get("content", []) if isinstance(c, dict))
        return {"ok": not result.get("isError", False),
                "summary": f"mcp {self.name}/{tool}", "output": text[:8000]}

    def close(self) -> None:
        pass


class MCPManager:
    """Все настроенные серверы + маршрутизация mcp__<server>__<tool>."""

    PREFIX = "mcp__"

    def __init__(self, servers: dict[str, dict] | None = None) -> None:
        self.servers = servers or {}
        self._clients: dict[str, MCPClient] = {}
        self._tools: dict[str, tuple[str, str]] = {}

    def _client(self, name: str):
        if name not in self._clients:
            info = self.servers.get(name) or {}
            url = str(info.get("url") or "")
            is_remote = (info.get("type") == "remote"
                         or url.startswith(("http://", "https://")))
            if is_remote:
                self._clients[name] = RemoteMCPClient(
                    name, url, str(info.get("token", "")),
                    str(info.get("token_env", "")))
            else:
                cmd = info.get("command") or url
                self._clients[name] = MCPClient(name, str(cmd))
        return self._clients[name]

    def tools(self) -> dict[str, str]:
        """Имя тула -> описание для системного промпта."""
        if not self._tools:
            for name, info in self.servers.items():
                if not (info or {}).get("enabled", True):
                    continue
                for t in self._client(name).list_tools():
                    key = f"{self.PREFIX}{name}__{t.get('name', '')}"
                    self._tools[key] = str(t.get("description", ""))[:160]
        return self._tools

    def call(self, tool: str, args: dict) -> dict | None:
        if not tool.startswith(self.PREFIX):
            return None
        rest = tool[len(self.PREFIX):]
        if "__" not in rest:
            return {"ok": False, "summary": "неверное имя MCP-тула",
                    "output": ""}
        server, name = rest.split("__", 1)
        info = self.servers.get(server)
        if info is None or not (info or {}).get("enabled", True):
            return {"ok": False, "summary": f"MCP '{server}' не настроен",
                    "output": ""}
        try:
            return self._client(server).call(name, args)
        except MCPError as e:
            return {"ok": False, "summary": str(e), "output": ""}

    def close(self) -> None:
        for c in self._clients.values():
            c.close()
