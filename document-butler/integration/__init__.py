"""Hook-only Telegram synthetic pilot; importing it never opens cloud clients."""
from .pilot_intake import intake, post_admission


def pre_gateway_dispatch(event, **kwargs):
    return intake(event)


def setup(ctx):
    ctx.register_hook('pre_gateway_dispatch', pre_gateway_dispatch)
    ctx.register_hook('post_gateway_admission', post_admission)


# Hermes directory plugins call register(ctx); keep setup for explicit embedding.
register = setup
