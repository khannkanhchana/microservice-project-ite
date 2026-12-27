import asyncio
import base64
import json
import time
from app.core.exceptions import Problem


def expired(token):
    # Untrusted expiry hint only. NBC authenticates each lookup.
    try:
        payload = token.get_secret_value().split(".")[1]
        exp = json.loads(base64.urlsafe_b64decode(payload + "==="))["exp"]
        return float(exp) <= time.time()
    except (ValueError, IndexError, KeyError, TypeError, OverflowError):
        return False


class Tokens:
    def __init__(self, client, settings):
        self.client = client
        self.email = settings.bakong_email
        self.current = settings.bakong_token
        self.lock = asyncio.Lock()
        self.retry_after = 0

    async def issue(self, previous, code=None):
        async with self.lock:
            if code is None:
                if previous is not self.current:
                    return self.current
                if time.monotonic() < self.retry_after:
                    raise Problem(503, "Token renewal cooling down")
                self.retry_after = time.monotonic() + 30
                new = await self.client.renew(self.email)
            else:
                new = await self.client.verify(code)
            if expired(new) or not all(33 <= ord(ch) <= 126 for ch in new.get_secret_value()):
                raise Problem(502, "Invalid issued token")
            self.current = new
            return new

    async def lookup(self, method, *args):
        token = self.current
        if token is None:
            raise Problem(503, "Complete NBC enrollment or renew first")
        refreshed = expired(token)
        if refreshed:
            token = await self.issue(token)
        try:
            return await method(token, *args)
        except Problem as error:
            if refreshed or error.code != 6:
                raise
        return await method(await self.issue(token), *args)
