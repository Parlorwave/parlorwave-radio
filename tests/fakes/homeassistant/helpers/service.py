"""The real core's admin service registration
(homeassistant.helpers.service.async_register_admin_service), reduced to
its one rule -- copied from the 2026.9 core's _async_admin_handler:

    if call.context.user_id:
        user = await hass.auth.async_get_user(call.context.user_id)
        if user is None:
            raise UnknownUser(context=call.context)
        if not user.is_admin:
            raise Unauthorized(context=call.context)

The real core is what proves the rule (ha/tests_core); this lets the
stdlib harness see WHICH services are registered through it."""

from __future__ import annotations

import inspect

from homeassistant.exceptions import Unauthorized, UnknownUser


def async_register_admin_service(hass, domain, service, service_func,
                                 schema=None, supports_response=None):
    async def admin_handler(call):
        if call.context.user_id:
            user = await hass.auth.async_get_user(call.context.user_id)
            if user is None:
                raise UnknownUser(context=call.context)
            if not user.is_admin:
                raise Unauthorized(context=call.context)
        result = service_func(call)
        if inspect.isawaitable(result):
            return await result
        return result

    admin_handler.requires_admin = True
    hass.services.async_register(domain, service, admin_handler, schema=schema,
                                 supports_response=supports_response)
