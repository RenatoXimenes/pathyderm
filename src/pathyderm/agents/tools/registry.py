import inspect
import logging
from collections.abc import Callable
from typing import Any, ClassVar

agent_logger = logging.getLogger("PathRAG_Agent")


class ToolRegistry:
    """
    Central Tool Registration (Tool Registry).
    Replaces the giant switch-case and breaks the circular dependency.
    Tools self-register using the @register_tool. decorator
    """

    _registry: ClassVar[dict[str, Callable]] = {}

    @classmethod
    def register(cls, name: str) -> Callable:
        """
        Decorator to record an asynchronous function as a tool.
        """

        def decorator(func: Callable) -> Callable:
            if not inspect.iscoroutinefunction(func):
                raise ValueError(f"Tool {name} must be an async function")
            cls._registry[name] = func
            agent_logger.debug(f"[ToolRegistry] Registered tool: {name}")
            return func

        return decorator

    @classmethod
    async def dispatch(cls, tool_name: str, **kwargs) -> Any:
        """
        Call in the registered tool.
        """
        func = cls._registry.get(tool_name)
        if not func:
            raise KeyError(f"Tool '{tool_name}' not found in the registry.")

        # Latent Intelligence: Dynamic Dependencies Injection
        # Each extracted tool (search, code, doc) has a unique signature (kwargs, rag_instance, namespace, etc.)
        # We extract the signature of the function and pass only the arguments it supports.
        sig = inspect.signature(func)
        bound_kwargs = {}
        for param_name, param in sig.parameters.items():
            if param_name in kwargs:
                bound_kwargs[param_name] = kwargs[param_name]
            elif param.default is not inspect.Parameter.empty:
                bound_kwargs[param_name] = param.default
            # If you're not in the kwargs and you don't have default, the function will burst TypeError like before

        return await func(**bound_kwargs)

    @classmethod
    def get_registered_tools(cls) -> list[str]:
        return list(cls._registry.keys())


# Public alias for simple use
register_tool = ToolRegistry.register
