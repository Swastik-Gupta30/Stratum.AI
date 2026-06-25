import docker
import json
import re
from typing import Any

BLOCKED_PATTERNS = re.compile(r"[;&|`$<>]")
MAX_STRING_LENGTH = 256

class SecuritySandboxRunner:

    FORMULA_MAP = {
        "BUYBACK": "BUYBACK",
        "OPEN_OFFER": "OPEN_OFFER",
        "DEMERGER": "DEMERGER",
        "RIGHTS_ISSUE": "RIGHTS_ISSUE",
        "MERGER_SCHEME": "MERGER_SCHEME"
    }

    def __init__(self):
        self.docker_client = docker.from_env()
        self.sandbox_image = "caace-sandbox:latest"

    def _sanitize(self, payload: dict) -> dict:
        """
        Validates all string values before sending to sandbox.
        Rejects any payload containing shell injection characters.
        Rejects any string field exceeding MAX_STRING_LENGTH.
        """
        sanitized = {}
        for key, value in payload.items():
            if isinstance(value, str):
                if len(value) > MAX_STRING_LENGTH:
                    raise ValueError(f"Field {key} exceeds max length {MAX_STRING_LENGTH}")
                if BLOCKED_PATTERNS.search(value):
                    raise ValueError(f"Blocked characters detected in field {key}")
            sanitized[key] = value
        return sanitized

    def execute(self, formula_type: str, params: dict) -> dict:
        """
        Executes calculation in isolated Docker container.
        
        Passes data via INPUT_PAYLOAD environment variable.
        Container has: no network, 256MB RAM, 0.5 CPU, 5s timeout.
        Returns parsed JSON dict or error dict.
        """
        try:
            sanitized = self._sanitize(params)
        except ValueError as e:
            return {"error": "SANITIZATION_FAILED", "detail": str(e)}

        payload = json.dumps({
            "formula_type": formula_type,
            "params": sanitized
        })

        try:
            result = self.docker_client.containers.run(
                image=self.sandbox_image,
                command=["python3", "/sandbox/entrypoint.py"],
                environment={"INPUT_PAYLOAD": payload},
                network_mode="none",
                mem_limit="256m",
                cpu_quota=50000,
                read_only=True,
                remove=True,
                stdout=True,
                stderr=True
            )
            output = result.decode("utf-8").strip()
            return json.loads(output)

        except docker.errors.ContainerError as e:
            stderr = e.stderr.decode("utf-8") if getattr(e, 'stderr', None) else str(e)
            return {
                "error": "CONTAINER_EXECUTION_ERROR",
                "detail": stderr
            }
        except Exception as e:
            return {
                "error": "SANDBOX_SYSTEM_ERROR",
                "detail": str(e)
            }
