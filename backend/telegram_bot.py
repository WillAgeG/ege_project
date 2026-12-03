"""Telegram-бот платформы «Вектор»: фасад сервиса, polling-раннер и CLI."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
from typing import Any, Callable

import httpx

from databases.postgres.store import create_store

from .config import Settings, load_settings
from .realtime import RealtimeBroker
from .telegram_bot_auth import TelegramBotAuthMixin
from .telegram_bot_client import (
    BOT_COMMANDS,
    MAIN_REPLY_KEYBOARD,
    TelegramBotClient,
    logger,
    verify_telegram_login_widget,
)
from .telegram_bot_handlers import TelegramBotHandlersMixin
from .telegram_bot_notifications import TelegramBotNotificationsMixin


class TelegramBotService(
    TelegramBotAuthMixin,
    TelegramBotNotificationsMixin,
    TelegramBotHandlersMixin,
):
    """Бизнес-логика Telegram-бота: привязка, команды, inline-подтверждение ставок и пуши."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: Any,
        http_getter: Callable[[], httpx.AsyncClient],
        realtime: RealtimeBroker | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self._realtime = realtime
        self.client = TelegramBotClient(settings.telegram.bot_token, http_getter)
        self._poll_task: asyncio.Task[Any] | None = None
        self._saved_webhook_url: str = ""
        self._webhook_sync_task: asyncio.Task[Any] | None = None
        self._commands_synced: bool = False

    @property
    def enabled(self) -> bool:
        return self.client.enabled

    async def ensure_production_webhook(self) -> bool:
        """Проверяет и при необходимости восстанавливает HTTPS webhook на Railway/production."""
        if not self.enabled:
            return False
        base = (self.settings.public_base_url or "").strip().rstrip("/")
        if not base.startswith("https://"):
            return False
        target_url = f"{base}/api/telegram/webhook"
        try:
            info = await self.client.get_webhook_info()
            synced = False
            if str(info.get("url") or "").strip() != target_url:
                await self.client.set_webhook(
                    target_url,
                    secret_token=(self.settings.telegram.webhook_secret or "").strip() or None,
                )
                logger.info("Telegram production webhook synced: %s", target_url)
                synced = True
            if not self._commands_synced:
                try:
                    await self.client.set_my_commands(BOT_COMMANDS)
                    self._commands_synced = True
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning("Telegram setMyCommands sync failed: %s", exc)
            return synced
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Telegram production webhook sync failed: %s", exc)
            return False

    def start_webhook_sync_task(self) -> None:
        """Запускает фоновую синхронизацию production webhook при старте приложения."""
        if not self.enabled or self._webhook_sync_task is not None:
            return
        self._webhook_sync_task = asyncio.create_task(
            self.ensure_production_webhook(),
            name="vektor-telegram-webhook-sync",
        )

    def start_polling_task(self) -> None:
        """Запускает фоновый long-polling getUpdates для локальной разработки и серверов без webhook."""
        if not self.enabled or self._poll_task is not None:
            return
        self._poll_task = asyncio.create_task(self._poll_loop(), name="vektor-telegram-poll")

    async def stop_polling_task(self) -> None:
        sync_task = self._webhook_sync_task
        self._webhook_sync_task = None
        if sync_task is not None:
            sync_task.cancel()
            try:
                await sync_task
            except asyncio.CancelledError:
                pass

        task = self._poll_task
        self._poll_task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

        if self._saved_webhook_url:
            restore_url = self._saved_webhook_url
            self._saved_webhook_url = ""
            secret = (self.settings.telegram.webhook_secret or "").strip() or None
            try:
                await self.client.set_webhook(restore_url, secret_token=secret)
                if secret:
                    logger.info("Restored Telegram webhook: %s", restore_url)
                else:
                    logger.warning(
                        "Restored Telegram webhook %s without secret_token; set TELEGRAM_WEBHOOK_SECRET in local .env if production requires it",
                        restore_url,
                    )
            except Exception as exc:
                logger.warning("Failed to restore Telegram webhook %s: %s", restore_url, exc)

    async def _poll_loop(self) -> None:
        try:
            info = await self.client.get_webhook_info()
            prev_url = str(info.get("url") or "").strip()
            if prev_url:
                self._saved_webhook_url = prev_url
                logger.info("Suspending Telegram webhook %s for local polling", prev_url)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("telegram getWebhookInfo before polling skipped: %s", exc)
        try:
            await self.client.delete_webhook(drop_pending_updates=False)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.debug("telegram delete_webhook before polling skipped: %s", exc)
        if not self._commands_synced:
            try:
                await self.client.set_my_commands(BOT_COMMANDS)
                self._commands_synced = True
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("telegram set_my_commands before polling skipped: %s", exc)
        offset: int | None = None
        while True:
            try:
                updates = await self.client.get_updates(offset=offset, timeout=20)
                for upd in updates:
                    uid = upd.get("update_id")
                    if isinstance(uid, int):
                        offset = uid + 1
                    try:
                        await self.handle_update(upd)
                    except Exception as exc:
                        logger.warning("telegram poll update handler failed: %s", exc)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("telegram poll get_updates error: %s", exc)
                await asyncio.sleep(2.0)


# ---------- Long-Polling раннер и CLI ----------

async def run_polling(settings: Settings | None = None) -> None:
    cfg = settings or load_settings()
    if not cfg.telegram.bot_api_enabled:
        raise SystemExit("TELEGRAM_BOT_TOKEN не задан в окружении.")

    db = create_store(cfg)
    http = httpx.AsyncClient(timeout=httpx.Timeout(40.0, connect=10.0))
    svc = TelegramBotService(settings=cfg, db=db, http_getter=lambda: http)
    stop_event = asyncio.Event()

    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except NotImplementedError:
            pass

    try:
        me = await svc.client.get_me()
        logger.info("Bot connected: @%s (id=%s)", me.get("username"), me.get("id"))
        await svc.client.delete_webhook(drop_pending_updates=False)
        await svc.client.set_my_commands(BOT_COMMANDS)

        offset: int | None = None
        while not stop_event.is_set():
            try:
                updates = await svc.client.get_updates(offset=offset, timeout=25)
                for upd in updates:
                    upd_id = upd.get("update_id")
                    if upd_id is not None:
                        offset = int(upd_id) + 1
                    try:
                        await svc.handle_update(upd)
                    except Exception as exc:
                        logger.exception("Failed handling Telegram update %s: %s", upd_id, exc)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("getUpdates error: %s", exc)
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=3.0)
                except asyncio.TimeoutError:
                    pass
    finally:
        await http.aclose()
        db.close()


async def _run_cli_cmd(args: argparse.Namespace) -> None:
    cfg = load_settings()
    if not cfg.telegram.bot_api_enabled:
        raise SystemExit("TELEGRAM_BOT_TOKEN не задан в окружении.")
    async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0)) as http:
        client = TelegramBotClient(cfg.telegram.bot_token, lambda: http)
        if args.info:
            me = await client.get_me()
            wh = await client.call("getWebhookInfo", {})
            print("Bot:", me)
            print("Webhook:", wh)
            return
        if args.set_webhook:
            url = args.set_webhook.strip()
            await client.set_webhook(url, secret_token=cfg.telegram.webhook_secret)
            await client.set_my_commands(BOT_COMMANDS)
            print(f"Webhook set: {url}")
            return
        if args.delete_webhook:
            await client.delete_webhook(drop_pending_updates=False)
            print("Webhook deleted.")
            return


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="Telegram-бот платформы Вектор")
    parser.add_argument("--set-webhook", metavar="URL", help="Установить HTTPS webhook (https://domain/api/telegram/webhook)")
    parser.add_argument("--delete-webhook", action="store_true", help="Удалить webhook для перехода на long-polling")
    parser.add_argument("--info", action="store_true", help="Показать getMe и статус webhook")
    args = parser.parse_args(argv)
    if args.info or args.set_webhook or args.delete_webhook:
        asyncio.run(_run_cli_cmd(args))
    else:
        asyncio.run(run_polling())


__all__ = [
    "BOT_COMMANDS",
    "MAIN_REPLY_KEYBOARD",
    "TelegramBotClient",
    "TelegramBotService",
    "_run_cli_cmd",
    "logger",
    "main",
    "run_polling",
    "verify_telegram_login_widget",
]


if __name__ == "__main__":
    main(sys.argv[1:])
