import asyncio
import logging

logger = logging.getLogger(__name__)


class NotificationHub:
    """
    Manages long-poll waiters per user_key.
    Each waiting client gets its own asyncio.Event so multiple
    clients for the same user can all be woken simultaneously.
    """

    def __init__(self):
        self._waiters: dict[str, list[asyncio.Event]] = {}

    def notify(self, user_key: str):
        waiters = self._waiters.get(user_key, [])
        if waiters:
            logger.debug("Notifying %d waiter(s) for %s", len(waiters), user_key)
            for event in waiters:
                event.set()

    def notify_many(self, user_keys: list[str]):
        for uk in user_keys:
            self.notify(uk)

    async def wait(self, user_key: str, timeout: float = 300) -> bool:
        """
        Block until a notification arrives or timeout.
        Returns True if notified, False if timed out.
        """
        event = asyncio.Event()
        self._waiters.setdefault(user_key, []).append(event)
        try:
            await asyncio.wait_for(event.wait(), timeout=timeout)
            return True
        except asyncio.TimeoutError:
            return False
        finally:
            waiters = self._waiters.get(user_key, [])
            if event in waiters:
                waiters.remove(event)
            if not waiters and user_key in self._waiters:
                del self._waiters[user_key]

    @property
    def active_waiters(self) -> int:
        return sum(len(w) for w in self._waiters.values())
