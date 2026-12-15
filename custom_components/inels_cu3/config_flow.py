"""Nastavenie integrácie: adresa CU, port, oddeľovač. Pred uložením sa overí spojenie (GETSTATUS)."""
from __future__ import annotations

import asyncio
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback

from .const import CONF_SCAN_INTERVAL, CONF_SEPARATOR, DEFAULT_PORT, DEFAULT_SCAN_INTERVAL, DEFAULT_SEPARATOR, DOMAIN
from .cu3.protocol import CU3Client, CU3Error


async def probe(host: str, port: int, sep: str) -> str:
    client = CU3Client(host, port, sep, timeout=5)
    try:
        await client.connect()
        return await client.get_status()
    finally:
        await client.close()


class InelsConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host = user_input[CONF_HOST].strip()
            port = int(user_input[CONF_PORT])
            sep = user_input.get(CONF_SEPARATOR) or DEFAULT_SEPARATOR
            await self.async_set_unique_id(f"{host}:{port}")
            self._abort_if_unique_id_configured()
            try:
                status = await probe(host, port, sep)
            except (OSError, CU3Error, asyncio.TimeoutError):
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(
                    title=f"iNELS CU3 ({host})",
                    data={CONF_HOST: host, CONF_PORT: port, CONF_SEPARATOR: sep},
                    description_placeholders={"status": status})
        schema = vol.Schema({
            vol.Required(CONF_HOST, default=(user_input or {}).get(CONF_HOST, "")): str,
            vol.Required(CONF_PORT, default=DEFAULT_PORT): int,
            vol.Optional(CONF_SEPARATOR, default=DEFAULT_SEPARATOR): str,
        })
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return InelsOptionsFlow()


class InelsOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        cur = self.config_entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Required(CONF_SCAN_INTERVAL, default=cur): vol.All(int, vol.Range(min=2, max=300)),
        }))
