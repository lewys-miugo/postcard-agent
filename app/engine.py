from typing import Any, Callable

from app.logger import get_logger

logger = get_logger("engine")


StepFn = Callable[[dict[str, Any], dict[str, Any]], dict[str, Any]]


class WorkflowRunner:
    def __init__(self, registry: dict[str, StepFn]) -> None:
        self.registry = registry

    def run(self, workflow_cfg: dict[str, Any], initial_ctx: dict[str, Any]) -> dict[str, Any]:
        ctx = dict(initial_ctx)

        for step in workflow_cfg.get("steps", []):
            step_name = step["name"]
            if step_name not in self.registry:
                raise ValueError(f"Unknown step: {step_name}")

            logger.info(
                "run_step",
                extra={"extra_json": {"step": step_name}},
            )
            ctx = self.registry[step_name](ctx, step)

            if ctx.get("status") in {"rejected", "failed"}:
                return ctx

        return ctx
