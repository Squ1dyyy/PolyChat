from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Optional

import httpx


def _login_or_register(client: httpx.Client, base: str, login: str, pwd: str) -> str:
	"""Return an access_token. Register the user if they do not exist yet."""
	r = client.post(f"{base}/auth/login", json={"login": login, "password": pwd})
	if r.status_code == 401:
		r = client.post(f"{base}/auth/register", json={"login": login, "password": pwd})
		r.raise_for_status()
	else:
		r.raise_for_status()
	token = r.json()["access_token"]
	assert token, "empty access_token in response"
	return token


def _create_chat(client: httpx.Client, base: str, token: str) -> str:
	r = client.post(
		f"{base}/chats",
		headers={"Authorization": f"Bearer {token}"},
		json={"title": "stream-smoke-test"},
	)
	r.raise_for_status()
	return r.json()["id"]


def _consume_stream(
	client: httpx.Client, base: str, token: str, chat_id: str, text: str, timeout: float
) -> tuple[str, float, float]:
	"""Return (answer, time_to_first_chunk, total_time)."""
	t0 = time.time()
	deltas: list[str] = []
	done = False
	error: Optional[str] = None
	first_at: Optional[float] = None

	with client.stream(
		"POST",
		f"{base}/chats/{chat_id}/stream",
		headers={
			"Authorization": f"Bearer {token}",
			"Content-Type": "application/json",
		},
		json={"text": text},
		timeout=timeout,
	) as r:
		assert r.status_code == 200, f"expected 200, got {r.status_code}: {r.read()!r}"
		ctype = r.headers.get("content-type", "")
		assert "text/event-stream" in ctype, f"unexpected content-type: {ctype!r}"

		for line in r.iter_lines():
			if not line.startswith("data: "):
				continue
			payload = json.loads(line[6:])
			if first_at is None:
				first_at = time.time() - t0
			if "delta" in payload:
				deltas.append(payload["delta"])
			elif payload.get("done"):
				done = True
			elif "error" in payload:
				error = payload["error"]

	assert error is None, f"stream returned an error: {error}"
	assert done, "did not receive the final {\"done\": true}"
	assert deltas, "stream finished without any delta"
	assert first_at is not None
	return "".join(deltas), first_at, time.time() - t0


def _check_persisted(
	client: httpx.Client, base: str, token: str, chat_id: str, expected_user: str, expected_assistant: str
) -> None:
	"""Background persistence is async — give it ~3s and retry."""
	headers = {"Authorization": f"Bearer {token}"}
	deadline = time.time() + 3.0
	msgs: list[dict] = []
	while time.time() < deadline:
		msgs = client.get(f"{base}/chats/{chat_id}/messages", headers=headers).json()
		if len(msgs) >= 2:
			break
		time.sleep(0.2)

	assert len(msgs) == 2, f"expected 2 messages, found {len(msgs)}: {msgs!r}"
	by_role = {m["role"]: m for m in msgs}
	assert "user" in by_role and "assistant" in by_role, f"role mismatch: {list(by_role)}"
	assert by_role["user"]["text"] == expected_user, (
		f"user.text mismatch: {by_role['user']['text']!r} != {expected_user!r}"
	)
	assert by_role["assistant"]["text"] == expected_assistant, (
		f"assistant.text mismatch: {by_role['assistant']['text']!r} != {expected_assistant!r}"
	)


def main() -> int:
	ap = argparse.ArgumentParser(description=__doc__)
	ap.add_argument("--base", default="http://127.0.0.1:8000")
	ap.add_argument("--login", default="testuser")
	ap.add_argument("--pwd", default="testpass123")
	ap.add_argument("--text", default="Hello, how are you?")
	ap.add_argument("--timeout", type=float, default=60.0)
	args = ap.parse_args()

	with httpx.Client(timeout=args.timeout) as client:
		print(f"[1/4] login as {args.login!r} @ {args.base}")
		token = _login_or_register(client, args.base, args.login, args.pwd)

		print("[2/4] create fresh chat")
		chat_id = _create_chat(client, args.base, token)
		print(f"      chat_id = {chat_id}")

		print(f"[3/4] stream POST /chats/{chat_id}/stream")
		answer, first_at, total = _consume_stream(
			client, args.base, token, chat_id, args.text, args.timeout
		)
		print(f"      first-chunk: {first_at:.2f}s  total: {total:.2f}s")
		print(f"      answer: {answer!r}")

		print("[4/4] verify persisted messages")
		_check_persisted(client, args.base, token, chat_id, args.text, answer)
		print("      OK — 2 messages persisted (user + assistant)")

	print("\nPASS")
	return 0


if __name__ == "__main__":
	try:
		sys.exit(main())
	except AssertionError as e:
		print(f"\nFAIL: {e}", file=sys.stderr)
		sys.exit(1)
	except httpx.HTTPError as e:
		print(f"\nFAIL: HTTP error: {e}", file=sys.stderr)
		sys.exit(1)
