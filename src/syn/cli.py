"""SYN command-line interface for local administration, stdio MCP, hooks and config snippets."""
import argparse
import os
from pathlib import Path
import sys

from cryptography.fernet import Fernet

from .core import ArchiveEnvelope, Store
from .hooks import client_snippet, run_hook_cli


def main():
    parser = argparse.ArgumentParser(prog="syn")
    parser.add_argument("--db", default=os.environ.get("SYN_DB", "data/syn.db"))
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("generate-key")
    sub.add_parser("init")

    space = sub.add_parser("create-space")
    space.add_argument("id")
    space.add_argument("name")

    grant = sub.add_parser("grant")
    grant.add_argument("principal")
    grant.add_argument("space")
    grant.add_argument("role", choices=["reader", "writer", "owner"])

    sub.add_parser("serve")

    cfg = sub.add_parser("mcp-config")
    cfg.add_argument("client", choices=["claude-code", "claude-desktop", "gemini", "codex", "antigravity", "chatgpt"])
    cfg.add_argument("--url", default=os.environ.get("SYN_URL", "http://127.0.0.1:8765"))
    cfg.add_argument("--space", default="project")

    hook = sub.add_parser("hook")
    hook.add_argument("hook_action", choices=["context", "capture"])
    hook.add_argument("--url", default=os.environ.get("SYN_URL", "http://127.0.0.1:8765"))
    hook.add_argument("--token-env", default="SYN_TOKEN")
    hook.add_argument("--space", default="project")
    hook.add_argument("--query", default="")
    hook.add_argument("--k", type=int, default=6)
    hook.add_argument("--source", default="cli-hook")

    args = parser.parse_args()
    if args.action == "generate-key":
        print(Fernet.generate_key().decode())
        return
    if args.action == "mcp-config":
        print(client_snippet(args.client, args.url, space=args.space))
        return
    if args.action == "hook":
        sys.exit(run_hook_cli(args))

    key = os.environ.get("SYN_ARCHIVE_KEY")
    if not key:
        parser.error("SYN_ARCHIVE_KEY fehlt")
    if args.action == "init":
        Path(args.db).parent.mkdir(parents=True, exist_ok=True)
    store = Store(args.db, ArchiveEnvelope(key.encode()))
    if args.action == "create-space":
        store.create_space(args.id, args.name)
    elif args.action == "grant":
        store.grant(args.principal, args.space, args.role)
    elif args.action == "serve":
        principal = os.environ.get("SYN_PRINCIPAL")
        if not principal:
            parser.error("SYN_PRINCIPAL fehlt")
        from .server import make_server
        make_server(store, principal).run(transport="stdio")


if __name__ == "__main__":
    main()
