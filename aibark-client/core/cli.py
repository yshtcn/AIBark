"""
CLI interface for AIBark client.
Supports querying messages from the command line (works on Windows exe and Linux).
"""
import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path

from .cache import LocalCache
from .sync import SyncService


def load_client_config() -> dict:
    config_paths = [
        Path.cwd() / "client.json",
        Path.home() / ".aibark" / "client.json",
    ]
    for p in config_paths:
        if p.exists():
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
    return {}


def format_message(msg: dict) -> str:
    ts = datetime.fromtimestamp(msg.get("created_at", 0)).strftime("%Y-%m-%d %H:%M:%S")
    title = msg.get("title", "")
    body = msg.get("body", "")
    group = msg.get("group_name", "")
    unread = " [NEW]" if not msg.get("is_read") else ""
    return f"[{ts}] [{group}]{unread} {title}\n  {body}\n"


def cmd_list(args, cache: LocalCache):
    """List messages, optionally filtered by group."""
    if args.group:
        messages = cache.get_messages_by_group(args.group, limit=args.limit)
    else:
        groups = cache.get_all_groups()
        messages = []
        for g in groups:
            messages.extend(cache.get_messages_by_group(g["group_name"], limit=args.limit))
        messages.sort(key=lambda m: m.get("created_at", 0), reverse=True)
        messages = messages[:args.limit]

    if args.json:
        print(json.dumps(messages, ensure_ascii=False, indent=2))
    else:
        for msg in messages:
            print(format_message(msg))


def cmd_groups(args, cache: LocalCache):
    """List all groups."""
    groups = cache.get_all_groups()
    if args.json:
        print(json.dumps(groups, ensure_ascii=False, indent=2))
    else:
        for g in groups:
            pin_mark = " [PINNED]" if g.get("pinned") else ""
            print(f"  {g['group_name']}{pin_mark} - {g['msg_count']} msgs, {g['unread_count']} unread")


def cmd_sync(args, cache: LocalCache):
    """Trigger sync."""
    config = load_client_config()
    server_url = args.server or config.get("server_url", "")
    user_key = args.key or config.get("user_key", "")

    if not server_url or not user_key:
        print("Error: server_url and user_key required (via args or client.json)")
        sys.exit(1)

    service = SyncService(server_url, user_key, cache)

    async def do_sync():
        if args.full:
            msgs = await service.sync_full()
            print(f"Full sync complete: {len(msgs)} messages")
        else:
            msgs = await service.sync_incremental()
            print(f"Incremental sync: {len(msgs)} new messages")

    asyncio.run(do_sync())


def main():
    parser = argparse.ArgumentParser(
        prog="aibark",
        description="AIBark Client - View and manage push notification messages",
    )
    parser.add_argument("--cache-dir", help="Local cache directory", default=None)
    parser.add_argument("--server", help="AIBark server URL")
    parser.add_argument("--key", help="User key (AU_ prefix)")
    parser.add_argument("--json", action="store_true", help="Output as JSON")

    sub = parser.add_subparsers(dest="command")

    list_p = sub.add_parser("list", help="List messages")
    list_p.add_argument("-g", "--group", help="Filter by group")
    list_p.add_argument("-n", "--limit", type=int, default=20, help="Max messages")

    sub.add_parser("groups", help="List all groups")

    sync_p = sub.add_parser("sync", help="Sync messages from server")
    sync_p.add_argument("--full", action="store_true", help="Full sync (clear local cache)")

    args = parser.parse_args()
    cache = LocalCache(args.cache_dir)

    if args.command == "list":
        cmd_list(args, cache)
    elif args.command == "groups":
        cmd_groups(args, cache)
    elif args.command == "sync":
        cmd_sync(args, cache)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
