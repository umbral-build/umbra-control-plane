#!/usr/bin/env python3
"""Short-lived, read-only GitHub App tokens for a public builder run.

The App key never reaches a job that runs private code:

  mint     In the `mint` job (builder code only). Signs an App JWT with
           openssl, mints one installation token per organisation with
           contents:read, limited to the named repositories (--repo
           org/name) or, for the company layout, to the whole installation
           (--org name), and writes them sealed with CI_SEAL_KEY to the
           job output named by --output. Each check job gets its own
           output, so one job revoking its tokens never cuts off another.
  open     In a check job. Unseals the tokens, masks them, keeps each in a
           0600 file and makes this script Git's credential helper for
           github.com, so clones and Cargo's Git fetches need no token in
           an argument, URL or environment variable.
  revoke   Revokes every opened token and removes the helper. Check jobs
           call it before any check runs.
  credential get   Git's credential helper (reads the org from the path).

Standard library plus openssl only. Nothing secret is printed, and errors
name only the organisation and HTTP status.
"""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

API = "https://api.github.com"
NAME = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,99})$")
TOKEN = re.compile(r"^[!-~]{20,4096}$")  # printable, no whitespace
STORE = Path(os.environ.get("RUNNER_TEMP", tempfile.gettempdir())) / "gh-tokens"


class Failure(Exception):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api(method: str, path: str, bearer: str, body: dict | None = None) -> tuple[int, dict]:
    request = urllib.request.Request(
        API + path, method=method,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {bearer}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "umbral-build"})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=20) as response:
            text = response.read()
            return response.status, json.loads(text) if text else {}
    except urllib.error.HTTPError as error:
        return error.code, {}
    except (urllib.error.URLError, TimeoutError, ValueError):
        return 0, {}


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def app_jwt(app_id: str, pem: str) -> str:
    now = int(time.time())
    message = (b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()) + "."
               + b64url(json.dumps({"iat": now - 60, "exp": now + 540, "iss": app_id}).encode()))
    with tempfile.TemporaryDirectory() as scratch:
        key = Path(scratch) / "key.pem"
        key.touch(mode=0o600)
        key.write_text(pem)
        signed = subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(key)],
                                input=message.encode(), capture_output=True)
    if signed.returncode:
        raise Failure("CI_APP_PRIVATE_KEY is not a usable RSA private key")
    return f"{message}.{b64url(signed.stdout)}"


# Hex, not base64: a job output that happens to contain a masked secret
# (the numeric App ID, say) is dropped by the runner.
def seal(plain: bytes, key: str) -> str:
    result = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", "200000", "-salt",
                             "-pass", "env:CI_SEAL_KEY"], input=plain, capture_output=True,
                            env={**os.environ, "CI_SEAL_KEY": key})
    if result.returncode:
        raise Failure("could not seal the tokens")
    return result.stdout.hex()


def unseal(sealed: str, key: str) -> bytes:
    try:
        data = bytes.fromhex(sealed.strip())
    except ValueError:
        raise Failure("sealed tokens are missing or malformed (did the mint job run?)") from None
    result = subprocess.run(["openssl", "enc", "-d", "-aes-256-cbc", "-pbkdf2", "-iter", "200000",
                             "-pass", "env:CI_SEAL_KEY"], input=data,
                            capture_output=True, env={**os.environ, "CI_SEAL_KEY": key})
    if result.returncode:
        raise Failure("could not unseal the tokens (CI_SEAL_KEY differs from the mint job's?)")
    return result.stdout


def required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value.strip():
        raise Failure(f"{name} is not set")
    return value


def mint(argv: list[str]) -> None:
    repos: dict[str, list[str]] = {}
    whole: list[str] = []
    output = ""
    allow_missing = "--allow-missing" in argv
    words = [word for word in argv if word != "--allow-missing"]
    for flag, value in zip(words[::2], words[1::2]):
        if flag == "--repo":
            org, _, name = value.partition("/")
            if not (NAME.match(org) and NAME.match(name)):
                raise Failure("bad --repo")
            repos.setdefault(org.lower(), []).append(name)
        elif flag == "--org" and NAME.match(value):
            whole.append(value.lower())
        elif flag == "--output" and re.fullmatch(r"[a-z][a-z0-9_-]{0,30}", value):
            output = value
        else:
            raise Failure("usage: mint --output NAME (--repo org/name | --org org)... [--allow-missing]")
    if not output:
        raise Failure("mint needs --output NAME")
    app_id, pem, key = required("CI_APP_ID").strip(), required("CI_APP_PRIVATE_KEY"), required("CI_SEAL_KEY")
    if not app_id.isdigit():
        raise Failure("CI_APP_ID must be the numeric App ID")
    jwt = app_jwt(app_id, pem)
    tokens: dict[str, str] = {}
    for org in sorted(set(repos) | set(whole)):
        status, body = api("GET", f"/orgs/{org}/installation", jwt)
        if status != 200 or not isinstance(body.get("id"), int):
            message = f"no CI App installation readable on {org} (HTTP {status})"
            if allow_missing and org not in repos:
                print(f"::warning::{message}; skipped")
                continue
            raise Failure(message)
        request = {"permissions": {"contents": "read"}}
        if org not in whole:
            request["repositories"] = sorted(set(repos[org]))
        status, body = api("POST", f"/app/installations/{body['id']}/access_tokens", jwt, request)
        token, granted = body.get("token", ""), body.get("permissions", {})
        if status != 201 or not TOKEN.match(token):
            raise Failure(f"token request for {org} failed (HTTP {status})")
        print(f"::add-mask::{token}")
        if granted.get("contents") != "read" or any(
                level != "read" or scope not in ("contents", "metadata") for scope, level in granted.items()):
            api("DELETE", "/installation/token", token)
            raise Failure(f"token for {org} was not read-only; revoked")
        tokens[org] = token
        scope = "all repositories" if org in whole else f"{len(request['repositories'])} repositories"
        print(f"{output}: minted a 1-hour contents:read token for {org} ({scope})")
    sealed = seal(json.dumps(tokens).encode(), key)
    with open(os.environ["GITHUB_OUTPUT"], "a") as handle:
        handle.write(f"{output}={sealed}\n")


def git_config(*args: str) -> None:
    subprocess.run(["git", "config", "--global", *args], check=True, capture_output=True)


def open_tokens() -> None:
    tokens = json.loads(unseal(required("SEALED"), required("CI_SEAL_KEY")))
    for token in tokens.values():
        print(f"::add-mask::{token}", flush=True)
    STORE.mkdir(mode=0o700, parents=True, exist_ok=True)
    for org, token in tokens.items():
        if not NAME.match(org) or not TOKEN.match(token):
            raise Failure("unexpected sealed content")
        path = STORE / org
        path.touch(mode=0o600)
        path.write_text(token)
    helper = f"!{sys.executable} -I {Path(__file__).resolve()} credential"
    git_config("credential.https://github.com.helper", helper)
    git_config("credential.https://github.com.useHttpPath", "true")
    print(f"opened tokens for {len(tokens)} organisation(s)")


def revoke() -> None:
    revoked = failed = 0
    for path in sorted(STORE.glob("*")) if STORE.is_dir() else []:
        status, _ = api("DELETE", "/installation/token", path.read_text().strip())
        if status == 204:
            revoked += 1
        else:
            failed += 1
        path.unlink()
    subprocess.run(["git", "config", "--global", "--unset-all", "credential.https://github.com.helper"],
                   capture_output=True)
    print(f"revoked {revoked} token(s); {failed} already expired or failed")


def credential(operation: str) -> None:
    if operation != "get":
        return
    fields = dict(line.split("=", 1) for line in sys.stdin.read().splitlines() if "=" in line)
    if fields.get("protocol") != "https" or fields.get("host") != "github.com":
        return
    org = fields.get("path", "").split("/", 1)[0].lower()
    path = STORE / org
    if NAME.match(org) and path.is_file():
        print(f"username=x-access-token\npassword={path.read_text().strip()}\n")


def main() -> int:
    command, rest = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    try:
        if command == "mint":
            mint(rest)
        elif command == "open":
            open_tokens()
        elif command == "revoke":
            revoke()
        elif command == "credential":
            credential(rest[0] if rest else "")
        else:
            raise Failure("usage: tokens.py mint|open|revoke|credential")
    except Failure as error:
        print(f"::error::{error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
