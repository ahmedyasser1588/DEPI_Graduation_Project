_ROUTER_MODULES = {
    "base_router": "app.routes.base",
    "auth_router": "app.routes.auth",
    "workspaces_router": "app.routes.workspaces",
    "agents_router": "app.routes.agents",
    "data_router": "app.routes.data",
    "nlp_router": "app.routes.nlp",
    "chat_router": "app.routes.chat",
    "approvals_router": "app.routes.approvals",
    "deliverables_router": "app.routes.deliverables",
    "ops_router": "app.routes.ops",
    "admin_router": "app.routes.admin",
}


def __getattr__(name: str):
    """Lazily load routers so importing `app.routes.schemas` never triggers route->controller cycles."""
    module_path = _ROUTER_MODULES.get(name)
    if module_path:
        import importlib
        module = importlib.import_module(module_path)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = list(_ROUTER_MODULES.keys())
