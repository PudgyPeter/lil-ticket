"""Pings the owner and staff roles about tickets they haven't replied to."""
import json
import os
import sys
import time
import urllib.error
import urllib.request

# ---------- FILL THESE IN (keep the quotes) ----------
SERVER_ID = "1027286928531394730"
TICKET_CATEGORY_ID = "1458529138322182184"
TICKET_CREATION_CHANNEL_ID = "1586747780179824750"  # this channel is skipped
OWNER_ROLE_ID = "1157604959492251679"
STAFF_ROLE_ID = "1157604398386663444"
# -----------------------------------------------------

HOURS = 23.5
REMINDER = "Reminder: this ticket has had no staff reply in over a day."

API = "https://discord.com/api/v10"
TOKEN = os.environ.get("DISCORD_TOKEN", "")
DRY_RUN = os.environ.get("DRY_RUN") == "true"


def api(method, path, body=None):
    request = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body else None,
        headers={
            "Authorization": f"Bot {TOKEN}",
            "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://github.com, 1.0)",
        },
    )
    for _ in range(5):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code != 429:  # 429 means "slow down"
                raise
            time.sleep(json.load(error).get("retry_after", 5))
    raise RuntimeError("Still rate limited after 5 tries")


def sent_at(snowflake):
    """Every Discord ID contains the time it was created."""
    return ((int(snowflake) >> 22) + 1420070400000) / 1000


staff_cache = {}


def is_staff(user_id):
    if user_id not in staff_cache:
        try:
            roles = api("GET", f"/guilds/{SERVER_ID}/members/{user_id}")["roles"]
        except urllib.error.HTTPError as error:
            if error.code != 404:  # 404 means they left the server
                raise
            roles = []
        staff_cache[user_id] = bool({OWNER_ROLE_ID, STAFF_ROLE_ID} & set(roles))
    return staff_cache[user_id]


def history(channel_id):
    """Yields messages from newest to oldest."""
    before = ""
    while True:
        page = api("GET", f"/channels/{channel_id}/messages?limit=100{before}")
        yield from page
        if len(page) < 100:
            return
        before = f"&before={page[-1]['id']}"


def needs_reminder(channel_id, my_id, now):
    cutoff = now - HOURS * 3600
    if sent_at(channel_id) > cutoff:
        return False

    seen_person = False
    for message in history(channel_id):
        recent = sent_at(message["id"]) > cutoff
        if not recent and seen_person:
            break
        author = message["author"]
        if author["id"] == my_id:
            if recent:
                return False
            continue
        if author.get("bot") or message.get("webhook_id") or message["type"] not in (0, 19):
            continue
        if is_staff(author["id"]):
            if recent or not seen_person:
                return False
        seen_person = True
    return True


def main():
    settings = {
        "DISCORD_TOKEN": TOKEN,
        "SERVER_ID": SERVER_ID,
        "TICKET_CATEGORY_ID": TICKET_CATEGORY_ID,
        "TICKET_CREATION_CHANNEL_ID": TICKET_CREATION_CHANNEL_ID,
        "OWNER_ROLE_ID": OWNER_ROLE_ID,
        "STAFF_ROLE_ID": STAFF_ROLE_ID,
    }
    missing = [name for name, value in settings.items() if not value]
    if missing:
        sys.exit("Fill in: " + ", ".join(missing))

    my_id = api("GET", "/users/@me")["id"]
    tickets = [
        c for c in api("GET", f"/guilds/{SERVER_ID}/channels")
        if c.get("parent_id") == TICKET_CATEGORY_ID
        and c["type"] in (0, 5) 
        and c["id"] != TICKET_CREATION_CHANNEL_ID
    ]
    print(f"Checking {len(tickets)} ticket(s)")

    failed = False
    for channel in tickets:
        try:
            if os.environ.get("PING_ALL") != "true" and not needs_reminder(channel["id"], my_id, time.time()):
                continue
            if DRY_RUN:
                print(f"Would ping in {channel['id']}")
                continue
            roles = list(dict.fromkeys([OWNER_ROLE_ID, STAFF_ROLE_ID]))
            mentions = " ".join(f"<@&{role}>" for role in roles)
            api("POST", f"/channels/{channel['id']}/messages", {
                "content": f"{mentions} {REMINDER}",
                "allowed_mentions": {"roles": roles},
            })
            print(f"Pinged in {channel['id']}")
        except urllib.error.HTTPError as error:
            failed = True
            print(f"Channel {channel['id']} failed: HTTP {error.code} (check bot permissions)")

    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
