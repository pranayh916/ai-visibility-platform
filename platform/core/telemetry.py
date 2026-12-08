"""OpenTelemetry tracing foundation.

Configures a TracerProvider when OTEL_ENABLED=true. Does not claim production
observability is complete unless an actual OTLP exporter endpoint is configured.
"""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from core.config import Settings
from core.logging import get_logger

logger = get_logger(__name__)


def configure_telemetry(settings: Settings) -> dict[str, str | bool]:
    """Initialize OpenTelemetry tracer provider and report actual status."""
    if not settings.otel_enabled:
        return {
            "enabled": False,
            "exporter_configured": False,
            "service_name": settings.otel_service_name,
        }

    resource = Resource.create({"service.name": settings.otel_service_name})
    provider = TracerProvider(resource=resource)
    trace.set_tracer_provider(provider)
    exporter_configured = bool(settings.otel_exporter_otlp_endpoint.strip())
    logger.info(
        "OpenTelemetry TracerProvider initialized",
        extra={
            "event_type": "telemetry.init",
            "extra_data": {
                "service_name": settings.otel_service_name,
                "exporter_configured": exporter_configured,
            },
        },
    )
    return {
        "enabled": True,
        "exporter_configured": exporter_configured,
        "service_name": settings.otel_service_name,
    }


def get_tracer(name: str) -> trace.Tracer:
    return trace.get_tracer(name)
