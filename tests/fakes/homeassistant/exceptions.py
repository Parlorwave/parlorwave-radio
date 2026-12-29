class HomeAssistantError(Exception):
    pass


class ServiceNotFound(HomeAssistantError):
    pass


class ServiceValidationError(HomeAssistantError):
    """The real core's: the call itself can be corrected by the caller (HTTP 400)."""


class Unauthorized(HomeAssistantError):
    """The real core's: a user may not do what was asked."""

    def __init__(self, context=None, user_id=None, entity_id=None,
                 config_entry_id=None, perm_category=None, permission=None):
        super().__init__("Unauthorized")
        self.context = context
        self.user_id = user_id or getattr(context, "user_id", None)
        self.permission = permission


class UnknownUser(Unauthorized):
    """The real core's: the call names a user that does not exist."""


class ConfigEntryError(HomeAssistantError):
    """Setup failed for a reason a retry will not change."""


class ConfigEntryAuthFailed(ConfigEntryError):
    """The backend refused the stored credentials (starts reauth)."""


class ConfigEntryNotReady(HomeAssistantError):
    """Setup should be retried later."""
